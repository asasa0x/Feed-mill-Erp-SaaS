"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Coins } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { BatchCosts, ProductionBatch } from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

export default function ProductionCostsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canViewCosts = hasPermission("production.view_costs");

  const [batches, setBatches] = useState<ProductionBatch[]>([]);
  const [batchId, setBatchId] = useState("");
  const [costs, setCosts] = useState<BatchCosts | null>(null);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    cost_type: "labor" as "labor" | "electricity" | "packaging_expense" | "overhead" | "other",
    description: "",
    amount: "",
    is_estimated: false,
  });

  const loadBatches = useCallback(async () => {
    try {
      const res = await apiRequest<{ batches: ProductionBatch[] }>("/api/v1/production/batches");
      setBatches(res.batches);
      if (res.batches[0] && !batchId) setBatchId(res.batches[0].id);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load batches.");
    }
  }, [batchId, notify]);

  const loadCosts = useCallback(async (id: string) => {
    if (!id || !canViewCosts) return;
    try {
      const res = await apiRequest<{ costs: BatchCosts }>(`/api/v1/production/batches/${id}/costs`);
      setCosts(res.costs);
    } catch {
      setCosts(null);
    }
  }, [canViewCosts]);

  useEffect(() => {
    void loadBatches();
  }, [loadBatches]);

  useEffect(() => {
    if (batchId) void loadCosts(batchId);
  }, [batchId, loadCosts]);

  async function addExpense(e: React.FormEvent) {
    e.preventDefault();
    if (!batchId) return;
    setSaving(true);
    try {
      const res = await apiRequest<{ costs: BatchCosts }>(`/api/v1/production/batches/${batchId}/costs`, {
        method: "POST",
        body: {
          cost_type: form.cost_type,
          description: form.description.trim(),
          amount: Number(form.amount),
          is_estimated: form.is_estimated,
        },
      });
      setCosts(res.costs);
      setForm({ cost_type: "labor", description: "", amount: "", is_estimated: false });
      notify("success", "Production expense recorded.");
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to record expense.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <Coins className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Production Cost Details
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Review verified raw material cost snapshots (estimated vs actual) and log direct production expenses. Missing raw material costs are never invented.
        </p>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <label htmlFor="cost-batch" className="mb-1 block text-sm font-medium text-slate-700">Select Batch</label>
        <select id="cost-batch" value={batchId} onChange={(e) => setBatchId(e.target.value)} className="min-h-11 w-full max-w-md rounded-lg border border-slate-300 bg-white px-3 text-sm">
          <option value="">Select batch...</option>
          {batches.map((b) => <option key={b.id} value={b.id}>{b.batch_number} — {b.finished_product_name}</option>)}
        </select>
      </div>

      {costs && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">Estimated Material Cost</p>
              <p className="mt-1 font-mono text-lg font-bold text-slate-900">
                {costs.estimated_material_cost ?? "Unverified"}
              </p>
              <p className="text-xs text-slate-500">Est / KG: {costs.estimated_cost_per_kg ?? "—"}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">Actual Verified Material Cost</p>
              <p className="mt-1 font-mono text-lg font-bold text-emerald-900">
                {costs.actual_material_cost ?? "Unverified"}
              </p>
              <p className="text-xs text-slate-500">
                {costs.actual_material_cost_verified ? "Verified from issue WAC" : "Missing issue cost data"}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">Additional Actual Expenses</p>
              <p className="mt-1 font-mono text-lg font-bold text-slate-900">{costs.additional_actual_expenses}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">Total Actual &amp; Cost / KG</p>
              <p className="mt-1 font-mono text-lg font-bold text-emerald-900">{costs.total_actual_cost ?? "Unverified"}</p>
              <p className="text-xs text-slate-500">Actual / KG: {costs.actual_cost_per_kg ?? "—"}</p>
            </div>
          </div>

          {canViewCosts && (
            <form onSubmit={addExpense} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label htmlFor="ce-type" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Expense Type</label>
                <select id="ce-type" value={form.cost_type} onChange={(e) => setForm({ ...form, cost_type: e.target.value as typeof form.cost_type })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm">
                  <option value="labor">Labor</option>
                  <option value="electricity">Electricity / Power</option>
                  <option value="packaging_expense">Packaging Bags</option>
                  <option value="overhead">Plant Overhead</option>
                  <option value="other">Other</option>
                </select>
              </div>
              <div>
                <label htmlFor="ce-desc" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Description *</label>
                <input id="ce-desc" required value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Shift labor / power meter" className="min-h-11 w-full rounded-lg border border-slate-300 px-3 text-sm" />
              </div>
              <div>
                <label htmlFor="ce-amt" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Amount *</label>
                <input id="ce-amt" type="text" inputMode="decimal" required value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3 text-sm" />
              </div>
              <div className="flex items-end">
                <button type="submit" disabled={saving} className="min-h-11 w-full rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">
                  {saving ? "Adding..." : "Add Expense"}
                </button>
              </div>
            </form>
          )}
        </>
      )}
    </div>
  );
}
