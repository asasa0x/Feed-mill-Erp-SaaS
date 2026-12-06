"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Eye, Plus, Wrench } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { ProductionBatch, ProductionPlan } from "@/lib/production-types";
import { ModalDialog } from "@/components/ModalDialog";
import { useToast } from "@/components/ToastProvider";

export default function ProductionBatchesPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canCreate = hasPermission("production.create_batch");

  const [batches, setBatches] = useState<ProductionBatch[]>([]);
  const [approvedPlans, setApprovedPlans] = useState<ProductionPlan[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [selectedPlanId, setSelectedPlanId] = useState("");
  const [batchNumber, setBatchNumber] = useState("");
  const [notes, setNotes] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const qs = statusFilter ? `?status=${statusFilter}` : "";
      const [bRes, pRes] = await Promise.all([
        apiRequest<{ batches: ProductionBatch[] }>(`/api/v1/production/batches${qs}`),
        apiRequest<{ plans: ProductionPlan[] }>("/api/v1/production/plans?status=approved"),
      ]);
      setBatches(bRes.batches);
      setApprovedPlans(pRes.plans);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load batches.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest("/api/v1/production/batches", {
        method: "POST",
        body: {
          plan_id: selectedPlanId,
          batch_number: batchNumber.trim() || undefined,
          notes: notes.trim() || undefined,
        },
      });
      notify("success", "Production batch created.");
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to create batch.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Wrench className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Production Batches
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Track manufacturing batches from approved plans through material issue, output receipt, QC inspection, and final completion.
          </p>
        </div>
        {canCreate && (
          <button
            type="button"
            disabled={approvedPlans.length === 0}
            onClick={() => {
              setSelectedPlanId(approvedPlans[0]?.id || "");
              setBatchNumber("");
              setNotes("");
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Create Batch from Plan
          </button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <label htmlFor="b-status" className="text-sm font-medium text-slate-700">Status:</label>
        <select
          id="b-status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="min-h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm"
        >
          <option value="">All Statuses</option>
          <option value="draft">Draft</option>
          <option value="approved">Approved</option>
          <option value="in_progress">In Progress</option>
          <option value="paused">Paused</option>
          <option value="completed">Completed</option>
          <option value="cancelled">Cancelled</option>
        </select>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading batches...</div>
        ) : batches.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No production batches yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Production batches">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Batch #</th>
                  <th className="px-4 py-3">Branch &amp; Product</th>
                  <th className="px-4 py-3">Planned / Actual</th>
                  <th className="px-4 py-3">Consumed / Yield</th>
                  <th className="px-4 py-3">QC Status</th>
                  <th className="px-4 py-3">Batch Status</th>
                  <th className="px-4 py-3 text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {batches.map((b) => (
                  <tr key={b.id}>
                    <td data-label="Batch #" className="px-4 py-3 font-mono text-xs font-bold text-slate-900">
                      {b.batch_number}
                      <div className="font-normal text-slate-500">v{b.formula_version_snapshot}</div>
                    </td>
                    <td data-label="Product" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{b.finished_product_name}</div>
                      <div className="text-xs text-slate-500">{b.branch_name}</div>
                    </td>
                    <td data-label="Output" className="px-4 py-3 font-mono text-xs">
                      <div>Plan: {b.planned_quantity_kg} KG</div>
                      <div className="font-semibold text-emerald-900">Out: {b.actual_output_kg} KG</div>
                    </td>
                    <td data-label="Yield" className="px-4 py-3 font-mono text-xs">
                      <div>Used: {b.total_consumed_kg} KG</div>
                      <div>Yield: {b.yield_pct ? `${b.yield_pct}%` : "—"}</div>
                    </td>
                    <td data-label="QC" className="px-4 py-3 text-xs capitalize">
                      <span className={`rounded-full px-2 py-0.5 font-semibold ${
                        b.qc_status === "passed"
                          ? "bg-emerald-100 text-emerald-900"
                          : b.qc_status === "failed"
                          ? "bg-red-100 text-red-800"
                          : b.qc_status === "pending"
                          ? "bg-amber-100 text-amber-900"
                          : "bg-slate-100 text-slate-600"
                      }`}>
                        {b.qc_status.replace("_", " ")}
                      </span>
                    </td>
                    <td data-label="Status" className="px-4 py-3 text-xs capitalize">
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-semibold text-slate-900">
                        {b.status.replace("_", " ")}
                      </span>
                    </td>
                    <td data-label="Action" className="px-4 py-3 text-right">
                      <Link
                        href={`/admin/production/batches/${b.id}`}
                        className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                        Open
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ModalDialog open={modalOpen} title="Create Production Batch" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div>
            <label htmlFor="cb-plan" className="mb-1 block text-sm font-medium text-slate-700">Approved Production Plan *</label>
            <select
              id="cb-plan"
              required
              value={selectedPlanId}
              onChange={(e) => setSelectedPlanId(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
            >
              <option value="">Select approved plan...</option>
              {approvedPlans.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.plan_number} — {p.finished_product_name} ({p.planned_quantity_kg} KG)
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="cb-num" className="mb-1 block text-sm font-medium text-slate-700">Batch Number (auto if blank)</label>
            <input
              id="cb-num"
              value={batchNumber}
              onChange={(e) => setBatchNumber(e.target.value)}
              placeholder="BTH-00001"
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono uppercase"
            />
          </div>
          <div>
            <label htmlFor="cb-notes" className="mb-1 block text-sm font-medium text-slate-700">Notes</label>
            <textarea id="cb-notes" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} className="w-full rounded-lg border border-slate-300 p-2.5" />
          </div>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setModalOpen(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700">Cancel</button>
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">{saving ? "Creating..." : "Create Batch"}</button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
