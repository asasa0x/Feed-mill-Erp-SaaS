"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Trash2 } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { InventoryProduct } from "@/lib/inventory-types";
import type { ProductionBatch, ProductionWastage } from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

export default function WastageVariancePage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canRecord = hasPermission("production.record_wastage");

  const [batches, setBatches] = useState<ProductionBatch[]>([]);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [wastage, setWastage] = useState<ProductionWastage[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    batch_id: "",
    product_id: "",
    wastage_stage: "processing" as ProductionWastage["wastage_stage"],
    wastage_kg: "",
    reason: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bRes, pRes, wRes] = await Promise.all([
        apiRequest<{ batches: ProductionBatch[] }>("/api/v1/production/batches"),
        apiRequest<{ products: InventoryProduct[] }>("/api/v1/inventory/products?include_inactive=false"),
        apiRequest<{ wastage: ProductionWastage[] }>("/api/v1/production/wastage"),
      ]);
      setBatches(bRes.batches);
      setProducts(pRes.products);
      setWastage(wRes.wastage);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load wastage & variance.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function submitWastage(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest(`/api/v1/production/batches/${form.batch_id}/wastage`, {
        method: "POST",
        body: {
          product_id: form.product_id,
          wastage_stage: form.wastage_stage,
          wastage_kg: Number(form.wastage_kg),
          reason: form.reason.trim(),
        },
      });
      notify("success", "Production wastage logged.");
      setForm((prev) => ({ ...prev, wastage_kg: "", reason: "" }));
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to log wastage.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <Trash2 className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Wastage &amp; Production Variance
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Log material/process wastage and monitor planned vs actual output variance, yield percentage, and variance flags without altering historical formulas.
        </p>
      </div>

      {canRecord && (
        <form onSubmit={submitWastage} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-5">
          <div>
            <label htmlFor="w-batch" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Batch *</label>
            <select id="w-batch" required value={form.batch_id} onChange={(e) => setForm({ ...form, batch_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm">
              <option value="">Select batch...</option>
              {batches.filter((b) => !["completed", "cancelled"].includes(b.status)).map((b) => (
                <option key={b.id} value={b.id}>{b.batch_number}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="w-prod" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Material / Feed *</label>
            <select id="w-prod" required value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm">
              <option value="">Select product...</option>
              {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="w-stage" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Stage *</label>
            <select id="w-stage" value={form.wastage_stage} onChange={(e) => setForm({ ...form, wastage_stage: e.target.value as ProductionWastage["wastage_stage"] })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm">
              <option value="raw_material">Raw Material</option>
              <option value="processing">Processing / Milling</option>
              <option value="packaging">Packaging / Bagging</option>
              <option value="output_reject">Output Reject</option>
            </select>
          </div>
          <div>
            <label htmlFor="w-kg" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Wastage KG &amp; Reason *</label>
            <div className="flex gap-2">
              <input id="w-kg" type="text" inputMode="decimal" required placeholder="KG" value={form.wastage_kg} onChange={(e) => setForm({ ...form, wastage_kg: e.target.value })} className="min-h-11 w-1/3 rounded-lg border border-slate-300 px-2 text-sm" />
              <input aria-label="Wastage reason" required placeholder="Reason" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} className="min-h-11 w-2/3 rounded-lg border border-slate-300 px-2 text-sm" />
            </div>
          </div>
          <div className="flex items-end">
            <button type="submit" disabled={saving} className="min-h-11 w-full rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">
              {saving ? "Logging..." : "Log Wastage"}
            </button>
          </div>
        </form>
      )}

      {/* Batch Yield & Variance Summary */}
      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Batch Yield &amp; Variance Monitor</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Batch variance monitor">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Batch</th>
                  <th className="px-4 py-3">Planned / Actual</th>
                  <th className="px-4 py-3">Output Variance</th>
                  <th className="px-4 py-3">Wastage</th>
                  <th className="px-4 py-3">Yield / Eff</th>
                  <th className="px-4 py-3">Review Flag</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {batches.map((b) => (
                  <tr key={b.id}>
                    <td data-label="Batch" className="px-4 py-3 font-mono text-xs font-bold">{b.batch_number}</td>
                    <td data-label="Qty" className="px-4 py-3 font-mono text-xs">{b.planned_quantity_kg} / {b.actual_output_kg} KG</td>
                    <td data-label="Variance" className="px-4 py-3 font-mono text-xs">{b.output_variance_kg} KG</td>
                    <td data-label="Wastage" className="px-4 py-3 font-mono text-xs text-red-700">{b.total_wastage_kg} KG</td>
                    <td data-label="Yield" className="px-4 py-3 font-mono text-xs">
                      {b.yield_pct ? `${b.yield_pct}%` : "—"} / {b.efficiency_pct ? `${b.efficiency_pct}%` : "—"}
                    </td>
                    <td data-label="Flag" className="px-4 py-3 text-xs">
                      {b.variance_flagged ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2.5 py-0.5 font-semibold text-red-800">
                          <AlertTriangle className="h-3 w-3" aria-hidden="true" /> Exceeds ±{b.acceptable_variance_pct}%
                        </span>
                      ) : (
                        <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 font-semibold text-emerald-900">Within Limit</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Wastage Records */}
      {wastage.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
          <div className="border-b border-slate-200 px-5 py-3.5">
            <h2 className="text-base font-semibold text-slate-900">Wastage Log ({wastage.length})</h2>
          </div>
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Wastage log">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Batch</th>
                  <th className="px-4 py-3">Product</th>
                  <th className="px-4 py-3">Stage</th>
                  <th className="px-4 py-3">Wastage KG</th>
                  <th className="px-4 py-3">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {wastage.map((w) => (
                  <tr key={w.id}>
                    <td data-label="Batch" className="px-4 py-3 font-mono text-xs">{w.batch_number}</td>
                    <td data-label="Product" className="px-4 py-3">{w.product_name}</td>
                    <td data-label="Stage" className="px-4 py-3 capitalize text-xs">{w.wastage_stage.replace("_", " ")}</td>
                    <td data-label="KG" className="px-4 py-3 font-mono text-xs font-bold text-red-700">{w.wastage_kg} KG</td>
                    <td data-label="Reason" className="px-4 py-3 text-xs text-slate-600">{w.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
