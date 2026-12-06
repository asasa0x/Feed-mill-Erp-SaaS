"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, RotateCcw, SlidersHorizontal } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type {
  InputUnit,
  InventoryProduct,
  StockAdjustment,
  Warehouse,
} from "@/lib/inventory-types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

const REASONS = [
  { value: "physical_correction", label: "Physical Stock Correction" },
  { value: "damaged_goods", label: "Damaged Goods" },
  { value: "expired_products", label: "Expired Products" },
  { value: "wastage", label: "Wastage / Moisture Loss" },
  { value: "counting_difference", label: "Counting Difference" },
  { value: "other_authorized", label: "Other Authorized Reason" },
];

export default function StockAdjustmentsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canAdjust = hasPermission("inventory.adjust");
  const canApprove = hasPermission("inventory.approve");

  const [branches, setBranches] = useState<Branch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [adjustments, setAdjustments] = useState<StockAdjustment[]>([]);
  const [loading, setLoading] = useState(true);

  const [form, setForm] = useState({
    branch_id: "",
    warehouse_id: "",
    product_id: "",
    adjustment_type: "decrease" as "increase" | "decrease",
    reason: "physical_correction",
    input_unit: "KG" as InputUnit,
    packaging_id: "",
    quantity: "",
    reference_number: `ADJ-${Date.now().toString().slice(-6)}`,
    require_approval: false,
    notes: "",
  });

  const [confirmCreate, setConfirmCreate] = useState(false);
  const [reverseTarget, setReverseTarget] = useState<StockAdjustment | null>(null);
  const [busy, setBusy] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bRes, wRes, pRes, aRes] = await Promise.all([
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>("/api/v1/inventory/products?include_inactive=false"),
        apiRequest<{ adjustments: StockAdjustment[] }>("/api/v1/inventory/adjustments"),
      ]);
      setBranches(bRes.branches.filter((b) => b.is_active));
      setWarehouses(wRes.warehouses);
      setProducts(pRes.products);
      setAdjustments(aRes.adjustments);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load adjustments.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const branchWarehouses = warehouses.filter((w) => w.branch_id === form.branch_id);
  const selectedProd = products.find((p) => p.id === form.product_id) || null;
  const pkgs = (selectedProd?.packagings || []).filter((pk) => pk.is_active);
  const selectedPkg = pkgs.find((pk) => pk.id === form.packaging_id) || pkgs[0] || null;

  async function submitAdjustment() {
    setBusy(true);
    try {
      await apiRequest("/api/v1/inventory/adjustments", {
        method: "POST",
        body: {
          branch_id: form.branch_id,
          warehouse_id: form.warehouse_id,
          product_id: form.product_id,
          reference_number: form.reference_number.trim(),
          adjustment_type: form.adjustment_type,
          reason: form.reason,
          input_unit: form.input_unit,
          quantity: form.quantity,
          packaging_id: form.input_unit === "BAG" ? selectedPkg?.id || undefined : undefined,
          require_approval: form.require_approval,
          notes: form.notes.trim() || undefined,
        },
      });
      notify("success", "Stock adjustment recorded.");
      setConfirmCreate(false);
      setForm((prev) => ({
        ...prev,
        quantity: "",
        reference_number: `ADJ-${Date.now().toString().slice(-6)}`,
      }));
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Adjustment failed.");
      setConfirmCreate(false);
    } finally {
      setBusy(false);
    }
  }

  async function approveAdj(id: string) {
    try {
      await apiRequest(`/api/v1/inventory/adjustments/${id}/approve`, { method: "POST" });
      notify("success", "Adjustment approved and posted.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Approval failed.");
    }
  }

  async function reverseAdj() {
    if (!reverseTarget) return;
    setBusy(true);
    try {
      await apiRequest(`/api/v1/inventory/adjustments/${reverseTarget.id}/reverse`, {
        method: "POST",
        body: { reason: "Authorized reversal of posted stock adjustment." },
      });
      notify("success", `Adjustment ${reverseTarget.reference_number} reversed cleanly.`);
      setReverseTarget(null);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Reversal failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <SlidersHorizontal className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Controlled Stock Adjustments
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Every adjustment preserves previous, delta, and new stock quantities. Posted adjustments cannot be deleted—use reversals for corrections.
        </p>
      </div>

      {canAdjust && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setConfirmCreate(true);
          }}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
        >
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <select
              required
              aria-label="Branch"
              value={form.branch_id}
              onChange={(e) => setForm({ ...form, branch_id: e.target.value, warehouse_id: "" })}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
            >
              <option value="">Select branch...</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
            <select
              required
              aria-label="Warehouse"
              value={form.warehouse_id}
              onChange={(e) => setForm({ ...form, warehouse_id: e.target.value })}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
            >
              <option value="">Select warehouse...</option>
              {branchWarehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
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
                  packaging_id: p?.packagings?.[0]?.id || "",
                });
              }}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
            >
              <option value="">Select product...</option>
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.sku})
                </option>
              ))}
            </select>
            <select
              aria-label="Adjustment direction"
              value={form.adjustment_type}
              onChange={(e) =>
                setForm({ ...form, adjustment_type: e.target.value as "increase" | "decrease" })
              }
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
            >
              <option value="decrease">Decrease Stock (-)</option>
              <option value="increase">Increase Stock (+)</option>
            </select>
            <select
              aria-label="Adjustment reason"
              value={form.reason}
              onChange={(e) => setForm({ ...form, reason: e.target.value })}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
            >
              {REASONS.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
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
              aria-label="Quantity"
              placeholder={`Quantity (${form.input_unit})`}
              value={form.quantity}
              onChange={(e) => setForm({ ...form, quantity: e.target.value })}
              className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm"
            />
            <input
              required
              aria-label="Reference"
              value={form.reference_number}
              onChange={(e) => setForm({ ...form, reference_number: e.target.value })}
              className="min-h-11 rounded-lg border border-slate-300 px-3 font-mono text-sm"
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-4">
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={form.require_approval}
                onChange={(e) => setForm({ ...form, require_approval: e.target.checked })}
                className="h-4 w-4 accent-emerald-800"
              />
              Queue for supervisor approval before posting
            </label>
            <button
              type="submit"
              className="min-h-11 rounded-lg bg-emerald-800 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
            >
              Submit Adjustment
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Adjustment Audit History</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : adjustments.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No adjustments recorded yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Stock adjustments">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Ref / Reason</th>
                  <th className="px-4 py-3">Product / Warehouse</th>
                  <th className="px-4 py-3">Previous → New (KG)</th>
                  <th className="px-4 py-3">Delta</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {adjustments.map((a) => (
                  <tr key={a.id}>
                    <td data-label="Ref" className="px-4 py-3">
                      <div className="font-mono text-xs font-semibold text-slate-900">
                        {a.reference_number}
                      </div>
                      <div className="text-xs capitalize text-slate-500">
                        {a.reason.replaceAll("_", " ")}
                      </div>
                    </td>
                    <td data-label="Product" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{a.product_name}</div>
                      <div className="text-xs text-slate-500">
                        {a.branch_name} · {a.warehouse_name}
                      </div>
                    </td>
                    <td data-label="Stock" className="px-4 py-3 font-mono text-xs text-slate-700">
                      {a.previous_stock_kg} → {a.new_stock_kg} KG
                    </td>
                    <td
                      data-label="Delta"
                      className={`px-4 py-3 font-mono text-xs font-semibold ${
                        a.adjustment_kg.startsWith("-") ? "text-red-700" : "text-emerald-800"
                      }`}
                    >
                      {a.adjustment_kg} KG
                    </td>
                    <td data-label="Status" className="px-4 py-3 text-xs font-semibold capitalize">
                      {a.status.replace("_", " ")}
                    </td>
                    <td data-label="Actions" className="px-4 py-3">
                      <div className="flex justify-end gap-2">
                        {a.status === "pending_approval" && canApprove && (
                          <button
                            type="button"
                            onClick={() => void approveAdj(a.id)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-2.5 py-1 text-xs font-semibold text-white"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Approve
                          </button>
                        )}
                        {a.status === "posted" && canApprove && (
                          <button
                            type="button"
                            onClick={() => setReverseTarget(a)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-900"
                          >
                            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                            Reverse
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmCreate}
        title="Confirm Stock Adjustment?"
        description={`Apply ${form.adjustment_type} adjustment (${form.quantity} ${form.input_unit}) for ${selectedProd?.name || "selected product"} (Ref: ${form.reference_number}).`}
        confirmLabel="Confirm Adjustment"
        destructive={form.adjustment_type === "decrease"}
        busy={busy}
        onConfirm={() => void submitAdjustment()}
        onCancel={() => setConfirmCreate(false)}
      />

      <ConfirmDialog
        open={Boolean(reverseTarget)}
        title="Reverse posted adjustment?"
        description={`Creates an immutable compensating reversal transaction for ${reverseTarget?.reference_number}.`}
        confirmLabel="Post Reversal"
        destructive
        busy={busy}
        onConfirm={() => void reverseAdj()}
        onCancel={() => setReverseTarget(null)}
      />
    </div>
  );
}
