"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RotateCcw } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { InputUnit, InventoryProduct, Warehouse } from "@/lib/inventory-types";
import type { ProductionBatch, ProductionMaterialIssue } from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

export default function MaterialReturnsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canReturn = hasPermission("production.issue_materials");

  const [batches, setBatches] = useState<ProductionBatch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [rawMaterials, setRawMaterials] = useState<InventoryProduct[]>([]);
  const [returns, setReturns] = useState<ProductionMaterialIssue[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    batch_id: "",
    warehouse_id: "",
    raw_material_id: "",
    input_unit: "KG" as InputUnit,
    quantity: "",
    reason: "Unused raw material returned to warehouse",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bRes, wRes, rmRes, rRes] = await Promise.all([
        apiRequest<{ batches: ProductionBatch[] }>("/api/v1/production/batches"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=raw_material&include_inactive=false"
        ),
        apiRequest<{ material_issues: ProductionMaterialIssue[] }>(
          "/api/v1/production/material-issues?movement_type=return"
        ),
      ]);
      setBatches(bRes.batches.filter((b) => ["approved", "in_progress", "paused"].includes(b.status)));
      setWarehouses(wRes.warehouses);
      setRawMaterials(rmRes.products);
      setReturns(rRes.material_issues);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load returns.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeBatch = batches.find((b) => b.id === form.batch_id);
  const branchWhs = activeBatch ? warehouses.filter((w) => w.branch_id === activeBatch.branch_id) : warehouses;

  async function submitReturn(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest(`/api/v1/production/batches/${form.batch_id}/material-returns`, {
        method: "POST",
        body: {
          warehouse_id: form.warehouse_id,
          reason: form.reason.trim(),
          items: [
            {
              raw_material_id: form.raw_material_id,
              input_unit: form.input_unit,
              quantity: Number(form.quantity),
            },
          ],
        },
      });
      notify("success", "Unused raw material returned to warehouse stock.");
      setForm((prev) => ({ ...prev, quantity: "" }));
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Return failed.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <RotateCcw className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Material Returns
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Return unused raw materials from active batches back to branch warehouses and restore stock balances cleanly.
        </p>
      </div>

      {canReturn && (
        <form onSubmit={submitReturn} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label htmlFor="mr-batch" className="mb-1 block text-sm font-medium text-slate-700">Batch *</label>
            <select id="mr-batch" required value={form.batch_id} onChange={(e) => setForm({ ...form, batch_id: e.target.value, warehouse_id: "" })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select batch...</option>
              {batches.map((b) => <option key={b.id} value={b.id}>{b.batch_number} — {b.finished_product_name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mr-wh" className="mb-1 block text-sm font-medium text-slate-700">Return Warehouse *</label>
            <select id="mr-wh" required value={form.warehouse_id} onChange={(e) => setForm({ ...form, warehouse_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select warehouse...</option>
              {branchWhs.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.code})</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mr-rm" className="mb-1 block text-sm font-medium text-slate-700">Raw Material *</label>
            <select id="mr-rm" required value={form.raw_material_id} onChange={(e) => setForm({ ...form, raw_material_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select material...</option>
              {rawMaterials.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.sku})</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mr-qty" className="mb-1 block text-sm font-medium text-slate-700">Return Quantity (KG) *</label>
            <input id="mr-qty" type="text" inputMode="decimal" required value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
          </div>
          <div>
            <label htmlFor="mr-reason" className="mb-1 block text-sm font-medium text-slate-700">Reason *</label>
            <input id="mr-reason" required value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
          </div>
          <div className="flex items-end">
            <button type="submit" disabled={saving} className="min-h-11 w-full rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900">
              {saving ? "Posting Return..." : "Post Material Return"}
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Returned Materials Log</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : returns.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No material returns recorded yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Material returns history">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Ref / Batch</th>
                  <th className="px-4 py-3">Warehouse</th>
                  <th className="px-4 py-3">Returned Items</th>
                  <th className="px-4 py-3">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {returns.map((ret) => (
                  <tr key={ret.id}>
                    <td data-label="Ref" className="px-4 py-3 font-mono text-xs">
                      <div className="font-bold text-slate-900">{ret.reference_number}</div>
                      <div className="text-slate-500">{ret.batch_number}</div>
                    </td>
                    <td data-label="Warehouse" className="px-4 py-3 text-slate-600">{ret.warehouse_name}</td>
                    <td data-label="Items" className="px-4 py-3 text-xs">
                      {(ret.items || []).map((it) => (
                        <div key={it.id}>{it.raw_material_name}: <strong>+{it.quantity_kg} KG</strong></div>
                      ))}
                    </td>
                    <td data-label="Reason" className="px-4 py-3 text-xs text-slate-600">{ret.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
