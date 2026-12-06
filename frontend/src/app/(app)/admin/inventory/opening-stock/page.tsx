"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ClipboardList } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type {
  InputUnit,
  InventoryProduct,
  OpeningStockItem,
  Warehouse,
} from "@/lib/inventory-types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

export default function OpeningStockPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canCreate = hasPermission("inventory.opening_stock");

  const [branches, setBranches] = useState<Branch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [rows, setRows] = useState<OpeningStockItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    branch_id: "",
    warehouse_id: "",
    product_id: "",
    input_unit: "BAG" as InputUnit,
    packaging_id: "",
    quantity: "",
    opening_date: new Date().toISOString().slice(0, 10),
    reference_number: `OPN-${Date.now().toString().slice(-6)}`,
    unit_cost_per_kg: "",
    notes: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bRes, wRes, pRes, oRes] = await Promise.all([
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>("/api/v1/inventory/products?include_inactive=false"),
        apiRequest<{ opening_balances: OpeningStockItem[] }>("/api/v1/inventory/opening-stock"),
      ]);
      setBranches(bRes.branches.filter((b) => b.is_active));
      setWarehouses(wRes.warehouses);
      setProducts(pRes.products);
      setRows(oRes.opening_balances);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load opening stock.");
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
  const qtyNum = Number(form.quantity || 0);
  const eqKg =
    qtyNum > 0
      ? form.input_unit === "BAG" && selectedPkg
        ? (qtyNum * Number(selectedPkg.kg_per_bag)).toFixed(2)
        : qtyNum.toFixed(2)
      : "0.00";

  async function submitOpening() {
    setSaving(true);
    try {
      await apiRequest("/api/v1/inventory/opening-stock", {
        method: "POST",
        body: {
          branch_id: form.branch_id,
          warehouse_id: form.warehouse_id,
          product_id: form.product_id,
          input_unit: form.input_unit,
          quantity: form.quantity,
          packaging_id: form.input_unit === "BAG" ? selectedPkg?.id || undefined : undefined,
          opening_date: form.opening_date,
          reference_number: form.reference_number.trim(),
          unit_cost_per_kg: form.unit_cost_per_kg || undefined,
          notes: form.notes.trim() || undefined,
        },
      });
      notify("success", "Opening stock posted to immutable ledger.");
      setConfirmOpen(false);
      setForm((prev) => ({
        ...prev,
        quantity: "",
        reference_number: `OPN-${Date.now().toString().slice(-6)}`,
      }));
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to post opening stock.");
      setConfirmOpen(false);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <ClipboardList className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Opening Stock Entry
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Record initial warehouse stock balances. Each product + warehouse allows one opening entry; subsequent corrections use Stock Adjustments.
        </p>
      </div>

      {canCreate && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setConfirmOpen(true);
          }}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
        >
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="op-branch" className="mb-1 block text-sm font-medium text-slate-700">
                Branch *
              </label>
              <select
                id="op-branch"
                required
                value={form.branch_id}
                onChange={(e) => setForm({ ...form, branch_id: e.target.value, warehouse_id: "" })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select branch...</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="op-wh" className="mb-1 block text-sm font-medium text-slate-700">
                Warehouse *
              </label>
              <select
                id="op-wh"
                required
                value={form.warehouse_id}
                onChange={(e) => setForm({ ...form, warehouse_id: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select warehouse...</option>
                {branchWarehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} ({w.code})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="op-prod" className="mb-1 block text-sm font-medium text-slate-700">
                Product *
              </label>
              <select
                id="op-prod"
                required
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
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select product...</option>
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.sku})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="op-unit" className="mb-1 block text-sm font-medium text-slate-700">
                Unit *
              </label>
              <select
                id="op-unit"
                value={form.input_unit}
                onChange={(e) => setForm({ ...form, input_unit: e.target.value as InputUnit })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="KG">KG (Loose)</option>
                <option value="BAG" disabled={pkgs.length === 0}>
                  BAG (Configured Packaging)
                </option>
              </select>
            </div>
            {form.input_unit === "BAG" && (
              <div>
                <label htmlFor="op-pkg" className="mb-1 block text-sm font-medium text-slate-700">
                  Packaging *
                </label>
                <select
                  id="op-pkg"
                  value={selectedPkg?.id || ""}
                  onChange={(e) => setForm({ ...form, packaging_id: e.target.value })}
                  className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
                >
                  {pkgs.map((pk) => (
                    <option key={pk.id} value={pk.id}>
                      {pk.label} ({pk.kg_per_bag} KG)
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div>
              <label htmlFor="op-qty" className="mb-1 block text-sm font-medium text-slate-700">
                Opening Quantity ({form.input_unit}) *
              </label>
              <input
                id="op-qty"
                type="text"
                inputMode="decimal"
                required
                value={form.quantity}
                onChange={(e) => setForm({ ...form, quantity: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label htmlFor="op-date" className="mb-1 block text-sm font-medium text-slate-700">
                Opening Date *
              </label>
              <input
                id="op-date"
                type="date"
                required
                value={form.opening_date}
                onChange={(e) => setForm({ ...form, opening_date: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label htmlFor="op-ref" className="mb-1 block text-sm font-medium text-slate-700">
                Reference Number *
              </label>
              <input
                id="op-ref"
                required
                value={form.reference_number}
                onChange={(e) => setForm({ ...form, reference_number: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono"
              />
            </div>
            <div>
              <label htmlFor="op-cost" className="mb-1 block text-sm font-medium text-slate-700">
                Unit Cost / KG (optional)
              </label>
              <input
                id="op-cost"
                type="text"
                inputMode="decimal"
                value={form.unit_cost_per_kg}
                onChange={(e) => setForm({ ...form, unit_cost_per_kg: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm">
            <span>
              Equivalent Authoritative Stock:{" "}
              <strong className="font-mono text-emerald-900">{eqKg} KG</strong>
            </span>
            <button
              type="submit"
              className="min-h-11 rounded-lg bg-emerald-800 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
            >
              Post Opening Stock
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Recorded Opening Balances</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : rows.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No opening stock entries yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Opening stock records">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Date / Ref</th>
                  <th className="px-4 py-3">Warehouse</th>
                  <th className="px-4 py-3">Product</th>
                  <th className="px-4 py-3">Entry Qty</th>
                  <th className="px-4 py-3">Opening KG</th>
                  <th className="px-4 py-3">Recorded By</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td data-label="Ref" className="px-4 py-3">
                      <div className="font-mono text-xs font-semibold text-slate-900">
                        {r.reference_number}
                      </div>
                      <div className="text-xs text-slate-500">{r.opening_date}</div>
                    </td>
                    <td data-label="Warehouse" className="px-4 py-3 text-slate-600">
                      {r.branch_name} · {r.warehouse_name}
                    </td>
                    <td data-label="Product" className="px-4 py-3 font-medium text-slate-900">
                      {r.product_name}
                    </td>
                    <td data-label="Entry Qty" className="px-4 py-3 text-slate-600">
                      {r.input_unit === "BAG"
                        ? `${r.bag_quantity} × ${r.kg_per_bag_snapshot} KG`
                        : `${r.input_quantity} KG (Loose)`}
                    </td>
                    <td data-label="Opening KG" className="px-4 py-3 font-mono text-xs font-semibold text-emerald-900">
                      {r.opening_kg} KG
                    </td>
                    <td data-label="User" className="px-4 py-3 text-slate-600">
                      {r.created_by_name}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Post immutable opening stock?"
        description={`Record ${eqKg} KG opening stock for ${selectedProd?.name || "selected product"} (Ref: ${form.reference_number}). Duplicate opening entries for the same product and warehouse are prohibited.`}
        confirmLabel="Post Opening Stock"
        destructive={false}
        busy={saving}
        onConfirm={() => void submitOpening()}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
}
