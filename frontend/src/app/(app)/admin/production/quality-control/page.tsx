"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ClipboardCheck, XCircle } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { ProductionBatch, QualityCheck } from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

export default function QualityControlPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canManage = hasPermission("production.manage_quality");
  const canApprove = hasPermission("production.approve_quality");

  const [batches, setBatches] = useState<ProductionBatch[]>([]);
  const [checks, setChecks] = useState<QualityCheck[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    batch_id: "",
    moisture_pct: "",
    protein_pct: "",
    fat_pct: "",
    fiber_pct: "",
    remarks: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bRes, qRes] = await Promise.all([
        apiRequest<{ batches: ProductionBatch[] }>("/api/v1/production/batches"),
        apiRequest<{ quality_checks: QualityCheck[] }>("/api/v1/production/quality-checks"),
      ]);
      setBatches(bRes.batches.filter((b) => b.status !== "cancelled"));
      setChecks(qRes.quality_checks);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load QC records.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function logInspection(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest(`/api/v1/production/batches/${form.batch_id}/quality-checks`, {
        method: "POST",
        body: {
          moisture_pct: form.moisture_pct ? Number(form.moisture_pct) : undefined,
          protein_pct: form.protein_pct ? Number(form.protein_pct) : undefined,
          fat_pct: form.fat_pct ? Number(form.fat_pct) : undefined,
          fiber_pct: form.fiber_pct ? Number(form.fiber_pct) : undefined,
          remarks: form.remarks.trim() || undefined,
        },
      });
      notify("success", "Quality inspection logged (pending authorized QC approval).");
      setForm({ batch_id: form.batch_id, moisture_pct: "", protein_pct: "", fat_pct: "", fiber_pct: "", remarks: "" });
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to log QC inspection.");
    } finally {
      setSaving(false);
    }
  }

  async function decide(checkId: string, decision: "passed" | "failed") {
    try {
      await apiRequest(`/api/v1/production/quality-checks/${checkId}/decision`, {
        method: "POST",
        body: { decision },
      });
      notify("success", `QC inspection marked as ${decision}.`);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "QC decision failed.");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <ClipboardCheck className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Quality Control (QC) Inspections
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Record laboratory moisture, protein, fat, and fiber checks. Batches requiring QC cannot be completed or released until approved.
        </p>
      </div>

      {canManage && (
        <form onSubmit={logInspection} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-6">
          <div className="lg:col-span-2">
            <label htmlFor="qc-batch" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Batch *</label>
            <select id="qc-batch" required value={form.batch_id} onChange={(e) => setForm({ ...form, batch_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm">
              <option value="">Select batch...</option>
              {batches.map((b) => <option key={b.id} value={b.id}>{b.batch_number} — {b.finished_product_name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="qc-moist" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Moisture %</label>
            <input id="qc-moist" type="text" inputMode="decimal" value={form.moisture_pct} onChange={(e) => setForm({ ...form, moisture_pct: e.target.value })} placeholder="11.5" className="min-h-11 w-full rounded-lg border border-slate-300 px-3 text-sm" />
          </div>
          <div>
            <label htmlFor="qc-prot" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Protein %</label>
            <input id="qc-prot" type="text" inputMode="decimal" value={form.protein_pct} onChange={(e) => setForm({ ...form, protein_pct: e.target.value })} placeholder="21.0" className="min-h-11 w-full rounded-lg border border-slate-300 px-3 text-sm" />
          </div>
          <div>
            <label htmlFor="qc-fat" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Fat / Fiber %</label>
            <div className="flex gap-1.5">
              <input id="qc-fat" aria-label="Fat percent" type="text" inputMode="decimal" value={form.fat_pct} onChange={(e) => setForm({ ...form, fat_pct: e.target.value })} placeholder="Fat" className="min-h-11 w-1/2 rounded-lg border border-slate-300 px-2 text-sm" />
              <input aria-label="Fiber percent" type="text" inputMode="decimal" value={form.fiber_pct} onChange={(e) => setForm({ ...form, fiber_pct: e.target.value })} placeholder="Fiber" className="min-h-11 w-1/2 rounded-lg border border-slate-300 px-2 text-sm" />
            </div>
          </div>
          <div className="flex items-end">
            <button type="submit" disabled={saving} className="min-h-11 w-full rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900">
              {saving ? "Logging..." : "Log Inspection"}
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Inspection &amp; Reinspection History</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : checks.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No quality inspections logged yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="QC inspection history">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Inspection / Round</th>
                  <th className="px-4 py-3">Batch &amp; Product</th>
                  <th className="px-4 py-3">Lab Metrics</th>
                  <th className="px-4 py-3">Inspector</th>
                  <th className="px-4 py-3">Status</th>
                  {canApprove && <th className="px-4 py-3 text-right">Approval</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {checks.map((q) => (
                  <tr key={q.id}>
                    <td data-label="Inspection" className="px-4 py-3 font-mono text-xs">
                      <div className="font-bold text-slate-900">{q.inspection_number}</div>
                      <div className="text-slate-500">Round #{q.inspection_round}</div>
                    </td>
                    <td data-label="Batch" className="px-4 py-3">
                      <div className="font-mono text-xs font-semibold">{q.batch_number}</div>
                      <div className="text-xs text-slate-500">{q.finished_product_name}</div>
                    </td>
                    <td data-label="Metrics" className="px-4 py-3 font-mono text-xs text-slate-700">
                      M: {q.moisture_pct ?? "—"}% · P: {q.protein_pct ?? "—"}% · Fat: {q.fat_pct ?? "—"}% · Fib: {q.fiber_pct ?? "—"}%
                    </td>
                    <td data-label="Inspector" className="px-4 py-3 text-xs text-slate-600">{q.inspector_name}</td>
                    <td data-label="Status" className="px-4 py-3 text-xs capitalize">
                      <span className={`rounded-full px-2.5 py-0.5 font-semibold ${
                        q.status === "passed"
                          ? "bg-emerald-100 text-emerald-900"
                          : q.status === "failed"
                          ? "bg-red-100 text-red-800"
                          : "bg-amber-100 text-amber-900"
                      }`}>
                        {q.status}
                      </span>
                    </td>
                    {canApprove && (
                      <td data-label="Approval" className="px-4 py-3">
                        {q.status === "pending" && (
                          <div className="flex justify-end gap-2">
                            <button type="button" onClick={() => void decide(q.id, "passed")} className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-2.5 py-1 text-xs font-semibold text-white">
                              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Pass
                            </button>
                            <button type="button" onClick={() => void decide(q.id, "failed")} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700">
                              <XCircle className="h-3.5 w-3.5" aria-hidden="true" /> Fail
                            </button>
                          </div>
                        )}
                      </td>
                    )}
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
