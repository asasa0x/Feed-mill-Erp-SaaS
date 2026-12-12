"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeftRight, CheckCircle2, Send, XCircle } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type {
  InputUnit,
  InventoryProduct,
  StockTransfer,
  Warehouse,
} from "@/lib/inventory-types";
import {
  deriveBranchesFromWarehouses,
  filterActiveWarehousesForBranch,
  mergeWarehouses,
  pickDefaultBranchId,
} from "@/lib/warehouse-utils";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { ModalDialog } from "@/components/ModalDialog";
import { useToast } from "@/components/ToastProvider";

export default function StockTransfersPage() {
  const { session, hasPermission } = useAuth();
  const { notify } = useToast();
  const canTransfer = hasPermission("inventory.transfer");

  const [branches, setBranches] = useState<Branch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [allOrgWarehouses, setAllOrgWarehouses] = useState<Warehouse[]>([]);
  const [srcWarehousesLoading, setSrcWarehousesLoading] = useState(false);
  const [dstWarehousesLoading, setDstWarehousesLoading] = useState(false);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [transfers, setTransfers] = useState<StockTransfer[]>([]);
  const [loading, setLoading] = useState(true);

  const [form, setForm] = useState({
    source_branch_id: "",
    source_warehouse_id: "",
    destination_branch_id: "",
    destination_warehouse_id: "",
    product_id: "",
    input_unit: "BAG" as InputUnit,
    packaging_id: "",
    quantity: "",
    transfer_reference: `TRF-${Date.now().toString().slice(-6)}`,
    notes: "",
  });

  const [dispatchTarget, setDispatchTarget] = useState<StockTransfer | null>(null);
  const [cancelTarget, setCancelTarget] = useState<StockTransfer | null>(null);
  const [receiveTarget, setReceiveTarget] = useState<StockTransfer | null>(null);
  const [receiveQty, setReceiveQty] = useState("");
  const [damagedKg, setDamagedKg] = useState("0");
  const [shortageKg, setShortageKg] = useState("0");
  const [busy, setBusy] = useState(false);

  const primaryBranchId =
    session?.user?.branch_assignments?.find((a) => a.is_active && a.is_primary)?.branch_id ||
    session?.user?.branch_assignments?.find((a) => a.is_active)?.branch_id ||
    null;

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bResult, wResult, allWResult, pResult, tResult] = await Promise.allSettled([
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false&for_transfer=true"),
        apiRequest<{ products: InventoryProduct[] }>("/api/v1/inventory/products?include_inactive=false"),
        apiRequest<{ transfers: StockTransfer[] }>("/api/v1/inventory/transfers"),
      ]);

      const loadedWarehouses =
        wResult.status === "fulfilled"
          ? wResult.value.warehouses.filter((w) => w.is_active !== false)
          : [];
      const loadedAllOrgWhs =
        allWResult.status === "fulfilled"
          ? allWResult.value.warehouses.filter((w) => w.is_active !== false)
          : loadedWarehouses;
      const activeBranches =
        bResult.status === "fulfilled"
          ? bResult.value.branches.filter((b) => b.is_active !== false)
          : deriveBranchesFromWarehouses(loadedWarehouses);

      setBranches(activeBranches);
      setWarehouses(loadedWarehouses);
      setAllOrgWarehouses(loadedAllOrgWhs);

      if (pResult.status === "fulfilled") setProducts(pResult.value.products);
      if (tResult.status === "fulfilled") setTransfers(tResult.value.transfers);

      if (wResult.status === "rejected" || tResult.status === "rejected") {
        const err =
          wResult.status === "rejected"
            ? wResult.reason
            : tResult.status === "rejected"
              ? tResult.reason
              : null;
        notify("error", err instanceof ApiError ? err.message : "Failed to load transfers.");
      }

      // Initialize source branch so active source warehouses populate immediately
      setForm((prev) => {
        const prevSrcValid =
          prev.source_branch_id &&
          activeBranches.some(
            (b) =>
              b.id === prev.source_branch_id ||
              (b.code && b.code.toLowerCase() === prev.source_branch_id.toLowerCase())
          );
        const nextSrcBranchId = prevSrcValid
          ? prev.source_branch_id
          : pickDefaultBranchId(activeBranches, loadedWarehouses, primaryBranchId);
        const matchingSrc = nextSrcBranchId
          ? filterActiveWarehousesForBranch(loadedWarehouses, nextSrcBranchId, activeBranches)
          : [];
        const prevSrcWhValid =
          prev.source_warehouse_id && matchingSrc.some((w) => w.id === prev.source_warehouse_id);
        const nextSrcWhId = prevSrcWhValid
          ? prev.source_warehouse_id
          : matchingSrc.length === 1
            ? matchingSrc[0].id
            : "";
        return {
          ...prev,
          source_branch_id: nextSrcBranchId,
          source_warehouse_id: nextSrcWhId,
          destination_warehouse_id:
            prev.destination_warehouse_id === nextSrcWhId ? "" : prev.destination_warehouse_id,
        };
      });
    } finally {
      setLoading(false);
    }
  }, [notify, primaryBranchId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Fetch active source warehouses whenever source branch initializes or changes
  useEffect(() => {
    if (!form.source_branch_id) return;
    let cancelled = false;
    setSrcWarehousesLoading(true);
    (async () => {
      try {
        const selectedBranch = branches.find(
          (b) =>
            b.id === form.source_branch_id ||
            (b.code && b.code.toLowerCase() === form.source_branch_id.toLowerCase())
        );
        const resolvedId = selectedBranch?.id || form.source_branch_id.trim();
        const isUuid =
          /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(resolvedId);
        const params = new URLSearchParams({ include_inactive: "false" });
        if (isUuid) {
          params.set("branch_id", resolvedId);
        } else {
          params.set("branch_code", resolvedId);
        }
        const res = await apiRequest<{ warehouses: Warehouse[] }>(
          `/api/v1/inventory/warehouses?${params.toString()}`
        );
        if (cancelled) return;
        const activeBranchWhs = (res.warehouses || []).filter((w) => w.is_active !== false);
        setWarehouses((prev) => mergeWarehouses(prev, activeBranchWhs));
        setForm((prev) => {
          if (prev.source_branch_id !== form.source_branch_id) return prev;
          const stillValid =
            prev.source_warehouse_id &&
            activeBranchWhs.some((w) => w.id === prev.source_warehouse_id);
          if (stillValid) return prev;
          const autoWh = activeBranchWhs.length === 1 ? activeBranchWhs[0].id : "";
          return {
            ...prev,
            source_warehouse_id: autoWh,
            destination_warehouse_id:
              prev.destination_warehouse_id === autoWh ? "" : prev.destination_warehouse_id,
          };
        });
      } catch {
        // Retain cached client-filtered warehouses if request fails
      } finally {
        if (!cancelled) setSrcWarehousesLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [form.source_branch_id, branches]);

  const destinationBranches = useMemo(() => {
    const derived = deriveBranchesFromWarehouses(allOrgWarehouses);
    const map = new Map<string, Branch>();
    for (const b of branches) map.set(b.id, b);
    for (const b of derived) {
      if (!map.has(b.id)) map.set(b.id, b);
    }
    return Array.from(map.values()).sort((a, b) => a.name.localeCompare(b.name));
  }, [branches, allOrgWarehouses]);

  // Fetch active destination warehouses when destination branch filter is selected
  useEffect(() => {
    if (!form.destination_branch_id) return;
    let cancelled = false;
    setDstWarehousesLoading(true);
    (async () => {
      try {
        const isUuid =
          /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
            form.destination_branch_id.trim()
          );
        const params = new URLSearchParams({
          include_inactive: "false",
          for_transfer: "true",
        });
        if (isUuid) {
          params.set("branch_id", form.destination_branch_id.trim());
        } else {
          params.set("branch_code", form.destination_branch_id.trim());
        }
        const res = await apiRequest<{ warehouses: Warehouse[] }>(
          `/api/v1/inventory/warehouses?${params.toString()}`
        );
        if (cancelled) return;
        const activeDstWhs = (res.warehouses || []).filter((w) => w.is_active !== false);
        setAllOrgWarehouses((prev) => mergeWarehouses(prev, activeDstWhs));
      } catch {
        // Retain cached org warehouses
      } finally {
        if (!cancelled) setDstWarehousesLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [form.destination_branch_id]);

  const srcWarehouses = useMemo(
    () => filterActiveWarehousesForBranch(warehouses, form.source_branch_id, branches),
    [warehouses, form.source_branch_id, branches]
  );

  const dstWarehouses = useMemo(() => {
    const base = form.destination_branch_id
      ? filterActiveWarehousesForBranch(
          allOrgWarehouses,
          form.destination_branch_id,
          destinationBranches
        )
      : allOrgWarehouses.filter((w) => w.is_active !== false);
    return base.filter((w) => w.id !== form.source_warehouse_id);
  }, [allOrgWarehouses, form.destination_branch_id, destinationBranches, form.source_warehouse_id]);
  const selectedProd = products.find((p) => p.id === form.product_id) || null;
  const pkgs = (selectedProd?.packagings || []).filter((pk) => pk.is_active);
  const selectedPkg = pkgs.find((pk) => pk.id === form.packaging_id) || pkgs[0] || null;

  async function handleCreateDraft(e: React.FormEvent) {
    e.preventDefault();
    const dstWh = allOrgWarehouses.find((w) => w.id === form.destination_warehouse_id);
    if (!dstWh) {
      notify("error", "Select a valid destination warehouse.");
      return;
    }
    setBusy(true);
    try {
      await apiRequest("/api/v1/inventory/transfers", {
        method: "POST",
        body: {
          source_branch_id: form.source_branch_id,
          source_warehouse_id: form.source_warehouse_id,
          destination_branch_id: dstWh.branch_id,
          destination_warehouse_id: dstWh.id,
          transfer_reference: form.transfer_reference.trim(),
          notes: form.notes.trim() || undefined,
          items: [
            {
              product_id: form.product_id,
              input_unit: form.input_unit,
              quantity: form.quantity,
              packaging_id: form.input_unit === "BAG" ? selectedPkg?.id || undefined : undefined,
            },
          ],
        },
      });
      notify("success", `Draft transfer ${form.transfer_reference} created.`);
      setForm((prev) => ({
        ...prev,
        quantity: "",
        transfer_reference: `TRF-${Date.now().toString().slice(-6)}`,
      }));
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to create transfer.");
    } finally {
      setBusy(false);
    }
  }

  async function confirmDispatch() {
    if (!dispatchTarget) return;
    setBusy(true);
    try {
      await apiRequest(`/api/v1/inventory/transfers/${dispatchTarget.id}/dispatch`, {
        method: "POST",
      });
      notify("success", `Transfer ${dispatchTarget.transfer_reference} dispatched (now in transit).`);
      setDispatchTarget(null);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Dispatch failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReceiveSubmit(e: React.FormEvent) {
    e.preventDefault();
    const item = receiveTarget?.items?.[0];
    if (!receiveTarget || !item) return;
    setBusy(true);
    try {
      await apiRequest(`/api/v1/inventory/transfers/${receiveTarget.id}/receive`, {
        method: "POST",
        body: {
          items: [
            {
              transfer_item_id: item.id,
              received_quantity: receiveQty || "0",
              damaged_kg: damagedKg || "0",
              shortage_kg: shortageKg || "0",
            },
          ],
        },
      });
      notify("success", `Receipt posted for transfer ${receiveTarget.transfer_reference}.`);
      setReceiveTarget(null);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Receipt failed.");
    } finally {
      setBusy(false);
    }
  }

  async function confirmCancel() {
    if (!cancelTarget) return;
    setBusy(true);
    try {
      await apiRequest(`/api/v1/inventory/transfers/${cancelTarget.id}/cancel`, {
        method: "POST",
      });
      notify("success", `Transfer ${cancelTarget.transfer_reference} cancelled.`);
      setCancelTarget(null);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Cancel failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <ArrowLeftRight className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Branch-to-Branch Stock Transfers
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Transfer stock between warehouses and branches with in-transit tracking, partial receipts, and damage or shortage logging.
        </p>
      </div>

      {canTransfer && (
        <form
          onSubmit={handleCreateDraft}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
        >
          <h2 className="text-base font-semibold text-slate-900">Create Draft Stock Transfer</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <select
              required
              aria-label="Source branch"
              value={form.source_branch_id}
              onChange={(e) => {
                const nextBranchId = e.target.value;
                const matching = filterActiveWarehousesForBranch(
                  warehouses,
                  nextBranchId,
                  branches
                );
                const autoWh = matching.length === 1 ? matching[0].id : "";
                setForm({
                  ...form,
                  source_branch_id: nextBranchId,
                  source_warehouse_id: autoWh,
                  destination_warehouse_id:
                    form.destination_warehouse_id === autoWh ? "" : form.destination_warehouse_id,
                });
              }}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
            >
              <option value="">Source Branch...</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.code})
                </option>
              ))}
            </select>
            <div className="flex flex-col">
              <select
                required
                aria-label="Source warehouse"
                disabled={!form.source_branch_id || (srcWarehousesLoading && srcWarehouses.length === 0)}
                value={form.source_warehouse_id}
                onChange={(e) => {
                  const nextSrcWh = e.target.value;
                  setForm({
                    ...form,
                    source_warehouse_id: nextSrcWh,
                    destination_warehouse_id:
                      form.destination_warehouse_id === nextSrcWh ? "" : form.destination_warehouse_id,
                  });
                }}
                className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm disabled:bg-slate-50 disabled:text-slate-500"
              >
                <option value="">
                  {!form.source_branch_id
                    ? "Select Source Branch first..."
                    : srcWarehousesLoading && srcWarehouses.length === 0
                      ? "Loading warehouses..."
                      : srcWarehouses.length === 0
                        ? "No active warehouses in this branch"
                        : "Source Warehouse..."}
                </option>
                {srcWarehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} ({w.code})
                  </option>
                ))}
              </select>
              {form.source_branch_id && !srcWarehousesLoading && srcWarehouses.length === 0 && (
                <p className="mt-1 text-xs text-amber-800">
                  No warehouse in this branch.{" "}
                  <Link href="/admin/inventory/warehouses" className="font-semibold underline">
                    Create Warehouse
                  </Link>
                </p>
              )}
            </div>
            <select
              aria-label="Destination branch"
              value={form.destination_branch_id}
              onChange={(e) => {
                const nextDstBranch = e.target.value;
                const matchingDst = nextDstBranch
                  ? filterActiveWarehousesForBranch(
                      allOrgWarehouses,
                      nextDstBranch,
                      destinationBranches
                    ).filter((w) => w.id !== form.source_warehouse_id)
                  : [];
                setForm({
                  ...form,
                  destination_branch_id: nextDstBranch,
                  destination_warehouse_id:
                    matchingDst.length === 1 ? matchingDst[0].id : "",
                });
              }}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
            >
              <option value="">All Destination Branches</option>
              {destinationBranches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} {b.code ? `(${b.code})` : ""}
                </option>
              ))}
            </select>
            <select
              required
              aria-label="Destination warehouse"
              disabled={dstWarehousesLoading && dstWarehouses.length === 0}
              value={form.destination_warehouse_id}
              onChange={(e) => {
                const dstId = e.target.value;
                const dstWh = allOrgWarehouses.find((w) => w.id === dstId);
                setForm({
                  ...form,
                  destination_warehouse_id: dstId,
                  destination_branch_id: dstWh?.branch_id || form.destination_branch_id,
                });
              }}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm disabled:bg-slate-50 disabled:text-slate-500"
            >
              <option value="">
                {dstWarehousesLoading && dstWarehouses.length === 0
                  ? "Loading destination warehouses..."
                  : dstWarehouses.length === 0
                    ? "No active destination warehouses"
                    : "Destination Branch / Warehouse..."}
              </option>
              {dstWarehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.branch_name} → {w.name} ({w.code})
                </option>
              ))}
            </select>
            <select
              required
              aria-label="Product"
              value={form.product_id}
              onChange={(e) => {
                const p = products.find((x) => x.id === e.target.value);
                setForm({
                  ...form,
                  product_id: e.target.value,
                  input_unit: p?.default_unit_code || "KG",
                  packaging_id: p?.packagings?.[0]?.id || "",
                });
              }}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
            >
              <option value="">Select Product...</option>
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.sku})
                </option>
              ))}
            </select>
            <select
              aria-label="Unit"
              value={form.input_unit}
              onChange={(e) => setForm({ ...form, input_unit: e.target.value as InputUnit })}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
            >
              <option value="KG">KG</option>
              <option value="BAG" disabled={pkgs.length === 0}>
                BAG
              </option>
            </select>
            {form.input_unit === "BAG" && (
              <select
                aria-label="Packaging"
                value={selectedPkg?.id || ""}
                onChange={(e) => setForm({ ...form, packaging_id: e.target.value })}
                className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
              >
                {pkgs.map((pk) => (
                  <option key={pk.id} value={pk.id}>
                    {pk.label} ({pk.kg_per_bag} KG)
                  </option>
                ))}
              </select>
            )}
            <input
              type="text"
              inputMode="decimal"
              required
              placeholder={`Quantity (${form.input_unit})`}
              value={form.quantity}
              onChange={(e) => setForm({ ...form, quantity: e.target.value })}
              className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm"
            />
            <input
              required
              value={form.transfer_reference}
              onChange={(e) => setForm({ ...form, transfer_reference: e.target.value })}
              className="min-h-11 rounded-lg border border-slate-300 px-3 font-mono text-sm"
            />
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={busy}
              className="min-h-11 rounded-lg bg-emerald-800 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
            >
              Create Draft Transfer
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Transfer Orders</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading transfers...</div>
        ) : transfers.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No stock transfers yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Stock transfers">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Reference</th>
                  <th className="px-4 py-3">Route</th>
                  <th className="px-4 py-3">Product &amp; Progress</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {transfers.map((t) => {
                  const it = t.items?.[0];
                  return (
                    <tr key={t.id}>
                      <td data-label="Reference" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                        {t.transfer_reference}
                      </td>
                      <td data-label="Route" className="px-4 py-3 text-xs text-slate-700">
                        <div>
                          <strong>From:</strong> {t.source_branch_name} ({t.source_warehouse_name})
                        </div>
                        <div>
                          <strong>To:</strong> {t.destination_branch_name} ({t.destination_warehouse_name})
                        </div>
                      </td>
                      <td data-label="Progress" className="px-4 py-3 text-xs">
                        <div className="font-semibold text-slate-900">{it?.product_name}</div>
                        <div className="text-slate-600">
                          Req: {it?.requested_kg} KG · Rcvd: {it?.received_kg} KG · In-Transit:{" "}
                          {it?.in_transit_remaining_kg} KG
                        </div>
                        {(Number(it?.damaged_kg) > 0 || Number(it?.shortage_kg) > 0) && (
                          <div className="text-red-700">
                            Damaged: {it?.damaged_kg} KG · Shortage: {it?.shortage_kg} KG
                          </div>
                        )}
                      </td>
                      <td data-label="Status" className="px-4 py-3 text-xs font-semibold capitalize">
                        {t.status.replace("_", " ")}
                      </td>
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex justify-end gap-1.5">
                          {t.status === "draft" && canTransfer && (
                            <button
                              type="button"
                              onClick={() => setDispatchTarget(t)}
                              className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-2.5 py-1 text-xs font-semibold text-white"
                            >
                              <Send className="h-3.5 w-3.5" aria-hidden="true" />
                              Dispatch
                            </button>
                          )}
                          {(t.status === "in_transit" || t.status === "partially_received") &&
                            canTransfer && (
                              <button
                                type="button"
                                onClick={() => {
                                  setReceiveTarget(t);
                                  setReceiveQty(
                                    it?.input_unit === "BAG" && Number(it.kg_per_bag_snapshot || 0) > 0
                                      ? String(
                                          Math.max(
                                            0,
                                            Math.floor(
                                              Number(it.in_transit_remaining_kg || 0) /
                                                Number(it.kg_per_bag_snapshot)
                                            )
                                          )
                                        )
                                      : it?.in_transit_remaining_kg || ""
                                  );
                                  setDamagedKg("0");
                                  setShortageKg("0");
                                }}
                                className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-2.5 py-1 text-xs font-semibold text-white"
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                                Receive
                              </button>
                            )}
                          {(t.status === "draft" || t.status === "in_transit") && canTransfer && (
                            <button
                              type="button"
                              onClick={() => setCancelTarget(t)}
                              className="inline-flex min-h-9 items-center gap-1 rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700"
                            >
                              <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                              Cancel
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={Boolean(dispatchTarget)}
        title="Dispatch Stock Transfer?"
        description={`Dispatching ${dispatchTarget?.transfer_reference} deducts stock from ${dispatchTarget?.source_warehouse_name} and moves it to In-Transit until confirmed by ${dispatchTarget?.destination_warehouse_name}.`}
        confirmLabel="Dispatch Stock"
        destructive={false}
        busy={busy}
        onConfirm={() => void confirmDispatch()}
        onCancel={() => setDispatchTarget(null)}
      />

      <ConfirmDialog
        open={Boolean(cancelTarget)}
        title="Cancel Stock Transfer?"
        description={`Cancelling ${cancelTarget?.transfer_reference} will safely return any unreceived in-transit stock back to the source warehouse.`}
        confirmLabel="Cancel Transfer"
        destructive
        busy={busy}
        onConfirm={() => void confirmCancel()}
        onCancel={() => setCancelTarget(null)}
      />

      <ModalDialog
        open={Boolean(receiveTarget)}
        title={`Confirm Receipt — ${receiveTarget?.transfer_reference || ""}`}
        onClose={() => setReceiveTarget(null)}
      >
        <form onSubmit={handleReceiveSubmit} className="space-y-4">
          <p className="text-sm text-slate-600">
            Remaining in transit:{" "}
            <strong>{receiveTarget?.items?.[0]?.in_transit_remaining_kg} KG</strong>.
            Partial receipts are supported.
          </p>
          <div>
            <label htmlFor="rcv-good" className="mb-1 block text-sm font-medium text-slate-700">
              Good Quantity Received ({receiveTarget?.items?.[0]?.input_unit || "KG"})
            </label>
            <input
              id="rcv-good"
              type="text"
              inputMode="decimal"
              required
              value={receiveQty}
              onChange={(e) => setReceiveQty(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
            />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="rcv-dmg" className="mb-1 block text-sm font-medium text-slate-700">
                Damaged (KG)
              </label>
              <input
                id="rcv-dmg"
                type="text"
                inputMode="decimal"
                value={damagedKg}
                onChange={(e) => setDamagedKg(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label htmlFor="rcv-short" className="mb-1 block text-sm font-medium text-slate-700">
                Shortage (KG)
              </label>
              <input
                id="rcv-short"
                type="text"
                inputMode="decimal"
                value={shortageKg}
                onChange={(e) => setShortageKg(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <button
              type="button"
              onClick={() => setReceiveTarget(null)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white"
            >
              {busy ? "Posting..." : "Confirm Receipt"}
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
