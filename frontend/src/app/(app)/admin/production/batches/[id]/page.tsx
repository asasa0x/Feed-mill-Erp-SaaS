"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, CheckCircle2, PauseCircle, PlayCircle, Wrench, XCircle } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  BatchCosts,
  BatchVariance,
  ProductionBatch,
  ProductionMaterialIssue,
  ProductionOutput,
  ProductionWastage,
  QualityCheck,
} from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

interface BatchDetailResponse {
  batch: ProductionBatch;
  material_issues: ProductionMaterialIssue[];
  outputs: ProductionOutput[];
  wastage: ProductionWastage[];
  quality_checks: QualityCheck[];
  variance: BatchVariance;
  costs: BatchCosts | null;
  audit_trail: Array<{ id: string; action: string; actor_name?: string; created_at?: string | null }>;
}

export default function BatchDetailPage() {
  const params = useParams<{ id: string }>();
  const { hasPermission } = useAuth();
  const { notify } = useToast();

  const [detail, setDetail] = useState<BatchDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const loadDetail = useCallback(async () => {
    if (!params?.id) return;
    setLoading(true);
    try {
      const res = await apiRequest<BatchDetailResponse>(`/api/v1/production/batches/${params.id}`);
      setDetail(res);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load batch details.");
    } finally {
      setLoading(false);
    }
  }, [params?.id, notify]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  async function triggerAction(action: "approve" | "start" | "pause" | "complete" | "cancel") {
    if (!detail) return;
    setBusy(true);
    try {
      await apiRequest(`/api/v1/production/batches/${detail.batch.id}/${action}`, {
        method: "POST",
        body: action === "cancel" ? { reason: "Cancelled from batch screen" } : undefined,
      });
      notify("success", `Batch ${action} succeeded.`);
      await loadDetail();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : `Batch ${action} failed.`);
    } finally {
      setBusy(false);
    }
  }

  const b = detail?.batch;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link href="/admin/production/batches" className="mb-2 inline-flex items-center gap-1 text-xs font-semibold text-emerald-800 hover:underline">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Production Batches
          </Link>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Wrench className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Batch Details {b ? `— ${b.batch_number}` : ""}
          </h1>
        </div>
        {b && (
          <div className="flex flex-wrap gap-2">
            {b.status === "draft" && hasPermission("production.create_batch") && (
              <button type="button" disabled={busy} onClick={() => void triggerAction("approve")} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-emerald-800 px-3.5 py-2 text-xs font-semibold text-white">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Approve
              </button>
            )}
            {(b.status === "approved" || b.status === "paused") && hasPermission("production.start_batch") && (
              <button type="button" disabled={busy} onClick={() => void triggerAction("start")} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-blue-700 px-3.5 py-2 text-xs font-semibold text-white">
                <PlayCircle className="h-4 w-4" aria-hidden="true" /> {b.status === "paused" ? "Resume" : "Start Batch"}
              </button>
            )}
            {b.status === "in_progress" && hasPermission("production.start_batch") && (
              <button type="button" disabled={busy} onClick={() => void triggerAction("pause")} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-900">
                <PauseCircle className="h-4 w-4" aria-hidden="true" /> Pause
              </button>
            )}
            {(b.status === "in_progress" || b.status === "paused") && hasPermission("production.complete_batch") && (
              <button type="button" disabled={busy} onClick={() => void triggerAction("complete")} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-emerald-800 px-3.5 py-2 text-xs font-semibold text-white">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Complete Batch
              </button>
            )}
            {!["completed", "cancelled"].includes(b.status) && hasPermission("production.start_batch") && (
              <button type="button" disabled={busy} onClick={() => void triggerAction("cancel")} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-semibold text-red-700">
                <XCircle className="h-4 w-4" aria-hidden="true" /> Cancel
              </button>
            )}
          </div>
        )}
      </div>

      {loading || !detail || !b ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          {loading ? "Loading batch..." : "Batch not found."}
        </div>
      ) : (
        <>
          <div className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <p className="text-xs font-semibold uppercase text-slate-500">Product &amp; Formula Snapshot</p>
              <p className="mt-1 font-semibold text-slate-900">{b.finished_product_name}</p>
              <p className="font-mono text-xs text-slate-500">
                {b.formula_snapshot?.formula_code} v{b.formula_version_snapshot}
              </p>
            </div>
            <div>
              <p className="text-xs font-semibold uppercase text-slate-500">Planned vs Actual Output</p>
              <p className="mt-1 font-mono text-sm font-bold text-emerald-900">
                {b.actual_output_kg} / {b.planned_quantity_kg} KG
              </p>
              <p className="text-xs text-slate-500">Rejected: {b.rejected_output_kg} KG</p>
            </div>
            <div>
              <p className="text-xs font-semibold uppercase text-slate-500">Materials &amp; Yield</p>
              <p className="mt-1 font-mono text-xs text-slate-900">
                Issued: {b.total_issued_kg} · Ret: {b.total_returned_kg} KG
              </p>
              <p className="text-xs text-slate-600">
                Yield: <strong>{b.yield_pct ? `${b.yield_pct}%` : "—"}</strong> · Eff: <strong>{b.efficiency_pct ? `${b.efficiency_pct}%` : "—"}</strong>
              </p>
            </div>
            <div>
              <p className="text-xs font-semibold uppercase text-slate-500">Status &amp; QC Gate</p>
              <p className="mt-1 text-sm font-semibold capitalize text-slate-900">{b.status.replace("_", " ")}</p>
              <p className="text-xs capitalize text-slate-600">
                QC: {b.qc_status.replace("_", " ")} {b.variance_flagged ? "· Variance Flagged" : ""}
              </p>
            </div>
          </div>

          {/* Ingredient Variance */}
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5">
              <h2 className="text-base font-semibold text-slate-900">Ingredient Consumption &amp; Variance</h2>
            </div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Batch ingredient variance">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Raw Material</th>
                    <th className="px-4 py-3">Planned KG</th>
                    <th className="px-4 py-3">Issued KG</th>
                    <th className="px-4 py-3">Returned KG</th>
                    <th className="px-4 py-3">Actual Consumed</th>
                    <th className="px-4 py-3">Variance</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {detail.variance.ingredients.map((ing) => (
                    <tr key={ing.raw_material_id}>
                      <td data-label="Material" className="px-4 py-3 font-medium text-slate-900">{ing.raw_material_name}</td>
                      <td data-label="Planned" className="px-4 py-3 font-mono text-xs">{ing.planned_kg} KG</td>
                      <td data-label="Issued" className="px-4 py-3 font-mono text-xs">{ing.issued_kg} KG</td>
                      <td data-label="Returned" className="px-4 py-3 font-mono text-xs">{ing.returned_kg} KG</td>
                      <td data-label="Consumed" className="px-4 py-3 font-mono text-xs font-semibold">{ing.actual_consumed_kg} KG</td>
                      <td data-label="Variance" className={`px-4 py-3 font-mono text-xs font-bold ${ing.exceeds_limit ? "text-red-700" : "text-slate-700"}`}>
                        {ing.variance_kg} KG ({ing.variance_pct}%)
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Audit Trail */}
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5">
              <h2 className="text-base font-semibold text-slate-900">Batch History &amp; Audit Trail</h2>
            </div>
            <ul className="divide-y divide-slate-100">
              {detail.audit_trail.map((ev) => (
                <li key={ev.id} className="flex items-center justify-between px-5 py-3 text-sm">
                  <span className="font-medium capitalize text-slate-900">{ev.action.replace(/_/g, " ")}</span>
                  <span className="text-xs text-slate-500">
                    {ev.actor_name} · {ev.created_at?.slice(0, 16).replace("T", " ")}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </div>
  );
}
