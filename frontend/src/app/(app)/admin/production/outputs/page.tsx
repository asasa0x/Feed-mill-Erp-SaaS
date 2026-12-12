"use client";

import React, { useCallback, useEffect, useState } from "react";
import { PackageCheck } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { InputUnit, InventoryProduct, Warehouse } from "@/lib/inventory-types";
import type { ProductionBatch, ProductionOutput } from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

export default function ProductionOutputsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canRecord = hasPermission("production.record_output");

  const [batches, setBatches] = useState<ProductionBatch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [outputs, setOutputs] = useState<ProductionOutput[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    batch_id: "",
    warehouse_id: "",
    input_unit: "BAG" as InputUnit,
    packaging_id: "",
    quantity: "",
    loose_kg: "0",
    rejected_quantity_kg: "0",
    is_partial: false,
    notes: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bRes, wRes, pRes, oRes] = await Promise.all([
        apiRequest<{ batches: ProductionBatch[] }>("/api/v1/production/batches"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=finished_product&include_inactive=false"
        ),
        apiRequest<{ outputs: ProductionOutput[] }>("/api/v1/production/outputs"),
      ]);
      setBatches(bRes.batches.filter((b) => ["approved", "in_progress", "paused"].includes(b.status)));
      setWarehouses(wRes.warehouses);
      setProducts(pRes.products);
      setOutputs(oRes.outputs);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load production outputs.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeBatch = batches.find((b) => b.id === form.batch_id);
  const branchWhs = activeBatch ? warehouses.filter((w) => w.branch_id === activeBatch.branch_id) : warehouses;
  const prod = activeBatch ? products.find((p) => p.id === activeBatch.finished_product_id) : null;
  const pkgs = (prod?.packagings || []).filter((pk) => pk.is_active);
  const selPkg = pkgs.find((pk) => pk.id === form.packaging_id) || pkgs[0] || null;

  useEffect(() => {
    if (prod && pkgs.length === 0 && form.input_unit === "BAG") {
      setForm((prev) => ({ ...prev, input_unit: "KG", packaging_id: "" }));
    }
  }, [prod, pkgs.length, form.input_unit]);

  async function submitOutput(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest(`/api/v1/production/batches/${form.batch_id}/outputs`, {
        method: "POST",
        body: {
          warehouse_id: form.warehouse_id || activeBatch?.production_warehouse_id,
          input_unit: form.input_unit,
          quantity: Number(form.quantity || 0),
          packaging_id: form.input_unit === "BAG" && Number(form.quantity || 0) > 0 ? selPkg?.id : undefined,
          loose_kg: Number(form.loose_kg || 0),
          rejected_quantity_kg: Number(form.rejected_quantity_kg || 0),
          is_partial: form.is_partial,
          notes: form.notes.trim() || undefined,
        },
      });
      notify("success", "Finished feed output received into warehouse stock.");
      setForm((prev) => ({ ...prev, quantity: "", loose_kg: "0", rejected_quantity_kg: "0", notes: "" }));
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to record output.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <PackageCheck className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Production Output Receipt
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Receive finished feed products into finished-goods warehouses tracking physical bags, loose KG, and damaged/rejected quantities separately.
        </p>
      </div>

      {canRecord && (
        <form onSubmit={submitOutput} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="po-batch" className="mb-1 block text-sm font-medium text-slate-700">Batch *</label>
              <select
                id="po-batch"
                required
                value={form.batch_id}
                onChange={(e) => {
                  const b = batches.find((x) => x.id === e.target.value);
                  setForm({
                    ...form,
                    batch_id: e.target.value,
                    warehouse_id: b?.production_warehouse_id || "",
                    packaging_id: "",
                  });
                }}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select active batch...</option>
                {batches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.batch_number} — {b.finished_product_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="po-wh" className="mb-1 block text-sm font-medium text-slate-700">Destination Warehouse *</label>
              <select id="po-wh" required value={form.warehouse_id} onChange={(e) => setForm({ ...form, warehouse_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                <option value="">Select warehouse...</option>
                {branchWhs.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.code})</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="po-unit" className="mb-1 block text-sm font-medium text-slate-700">Primary Unit</label>
              <select id="po-unit" value={form.input_unit} onChange={(e) => setForm({ ...form, input_unit: e.target.value as InputUnit })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                <option value="BAG" disabled={pkgs.length === 0}>BAG (Packaged)</option>
                <option value="KG">KG (Bulk / Loose)</option>
              </select>
            </div>
            {form.input_unit === "BAG" && pkgs.length > 0 && (
              <div>
                <label htmlFor="po-pkg" className="mb-1 block text-sm font-medium text-slate-700">Bag Packaging</label>
                <select id="po-pkg" value={selPkg?.id || ""} onChange={(e) => setForm({ ...form, packaging_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                  {pkgs.map((pk) => <option key={pk.id} value={pk.id}>{pk.label} ({pk.kg_per_bag} KG)</option>)}
                </select>
              </div>
            )}
            <div>
              <label htmlFor="po-qty" className="mb-1 block text-sm font-medium text-slate-700">Good Qty ({form.input_unit})</label>
              <input id="po-qty" type="text" inputMode="decimal" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="po-loose" className="mb-1 block text-sm font-medium text-slate-700">Additional Loose KG</label>
              <input id="po-loose" type="text" inputMode="decimal" value={form.loose_kg} onChange={(e) => setForm({ ...form, loose_kg: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="po-rej" className="mb-1 block text-sm font-medium text-slate-700">Damaged / Rejected (KG)</label>
              <input id="po-rej" type="text" inputMode="decimal" value={form.rejected_quantity_kg} onChange={(e) => setForm({ ...form, rejected_quantity_kg: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input type="checkbox" checked={form.is_partial} onChange={(e) => setForm({ ...form, is_partial: e.target.checked })} className="h-4 w-4 rounded border-slate-300" />
              Mark as partial production completion
            </label>
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-900">
              {saving ? "Recording..." : "Receive Finished Output"}
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Production Output Receipts</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : outputs.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No outputs recorded yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Production output receipts">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Ref / Batch</th>
                  <th className="px-4 py-3">Finished Feed</th>
                  <th className="px-4 py-3">Warehouse</th>
                  <th className="px-4 py-3">Bags / Loose</th>
                  <th className="px-4 py-3">Good KG</th>
                  <th className="px-4 py-3">Rejected KG</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {outputs.map((o) => (
                  <tr key={o.id}>
                    <td data-label="Ref" className="px-4 py-3 font-mono text-xs">
                      <div className="font-bold text-slate-900">{o.reference_number}</div>
                      <div className="text-slate-500">{o.batch_number}</div>
                    </td>
                    <td data-label="Product" className="px-4 py-3 font-medium text-slate-900">{o.finished_product_name}</td>
                    <td data-label="Warehouse" className="px-4 py-3 text-slate-600">{o.warehouse_name}</td>
                    <td data-label="Breakdown" className="px-4 py-3 text-xs text-slate-600">
                      {Number(o.bag_quantity) > 0 ? `${o.bag_quantity} × ${o.kg_per_bag_snapshot} KG` : "0 bags"} · Loose: {o.loose_kg} KG
                    </td>
                    <td data-label="Good KG" className="px-4 py-3 font-mono text-xs font-bold text-emerald-900">
                      +{o.good_quantity_kg} KG
                    </td>
                    <td data-label="Rejected" className="px-4 py-3 font-mono text-xs text-red-700">
                      {o.rejected_quantity_kg} KG
                    </td>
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
