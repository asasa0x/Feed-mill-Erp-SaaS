"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Activity } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { BatchVariance, ProductionBatch } from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

export default function MaterialConsumptionPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canRecord = hasPermission("production.record_consumption");

  const [batches, setBatches] = useState<ProductionBatch[]>([]);
  const [batchId, setBatchId] = useState("");
  const [variance, setVariance] = useState<BatchVariance | null>(null);
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  const loadBatches = useCallback(async () => {
    try {
      const res = await apiRequest<{ batches: ProductionBatch[] }>("/api/v1/production/batches");
      const active = res.batches.filter((b) => ["approved", "in_progress", "paused"].includes(b.status));
      setBatches(active);
      if (active[0] && !batchId) setBatchId(active[0].id);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load batches.");
    }
  }, [batchId, notify]);

  const loadVariance = useCallback(async (id: string) => {
    if (!id) {
      setVariance(null);
      return;
    }
    try {
      const res = await apiRequest<{ variance: BatchVariance }>(`/api/v1/production/batches/${id}/variance`);
      setVariance(res.variance);
      const next: Record<string, string> = {};
      for (const ing of res.variance.ingredients) {
        next[ing.raw_material_id] = ing.actual_consumed_kg;
      }
      setInputs(next);
    } catch {
      setVariance(null);
    }
  }, []);

  useEffect(() => {
    void loadBatches();
  }, [loadBatches]);

  useEffect(() => {
    if (batchId) void loadVariance(batchId);
  }, [batchId, loadVariance]);

  async function saveConsumption(e: React.FormEvent) {
    e.preventDefault();
    if (!batchId || !variance) return;
    setSaving(true);
    try {
      const issuedItems = variance.ingredients
        .filter((i) => Number(i.issued_kg) > 0)
        .map((i) => ({
          raw_material_id: i.raw_material_id,
          actual_consumed_kg: Number(inputs[i.raw_material_id] || 0),
        }));
      await apiRequest(`/api/v1/production/batches/${batchId}/consumption`, {
        method: "POST",
        body: { items: issuedItems },
      });
      notify("success", "Actual raw material consumption updated & variance recalculated.");
      await loadVariance(batchId);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to save consumption.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <Activity className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Material Consumption
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Record actual raw material quantities consumed per production batch and compare against planned BOM requirements.
        </p>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <label htmlFor="con-batch" className="mb-1 block text-sm font-medium text-slate-700">Select Active Batch</label>
        <select id="con-batch" value={batchId} onChange={(e) => setBatchId(e.target.value)} className="min-h-11 w-full max-w-md rounded-lg border border-slate-300 bg-white px-3 text-sm">
          <option value="">Select batch...</option>
          {batches.map((b) => <option key={b.id} value={b.id}>{b.batch_number} — {b.finished_product_name}</option>)}
        </select>
      </div>

      {variance && (
        <form onSubmit={saveConsumption} className="rounded-xl border border-slate-200 bg-white shadow-xs">
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Material consumption table">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Raw Material</th>
                  <th className="px-4 py-3">Planned (KG)</th>
                  <th className="px-4 py-3">Net Issued (KG)</th>
                  <th className="px-4 py-3">Actual Consumed (KG)</th>
                  <th className="px-4 py-3">Variance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {variance.ingredients.map((ing) => (
                  <tr key={ing.raw_material_id}>
                    <td data-label="Material" className="px-4 py-3 font-medium text-slate-900">{ing.raw_material_name}</td>
                    <td data-label="Planned" className="px-4 py-3 font-mono text-xs">{ing.planned_kg} KG</td>
                    <td data-label="Issued" className="px-4 py-3 font-mono text-xs">{ing.issued_kg} KG</td>
                    <td data-label="Consumed" className="px-4 py-3">
                      <input
                        type="text"
                        inputMode="decimal"
                        disabled={!canRecord || Number(ing.issued_kg) <= 0}
                        value={inputs[ing.raw_material_id] ?? ""}
                        onChange={(e) => setInputs({ ...inputs, [ing.raw_material_id]: e.target.value })}
                        className="min-h-9 w-32 rounded-md border border-slate-300 px-2.5 font-mono text-xs disabled:bg-slate-100"
                      />
                    </td>
                    <td data-label="Variance" className={`px-4 py-3 font-mono text-xs font-bold ${ing.exceeds_limit ? "text-red-700" : "text-slate-700"}`}>
                      {ing.variance_kg} KG ({ing.variance_pct}%)
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {canRecord && (
            <div className="flex justify-end border-t border-slate-200 p-4">
              <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-900">
                {saving ? "Saving..." : "Record Actual Consumption"}
              </button>
            </div>
          )}
        </form>
      )}
    </div>
  );
}
