"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ClipboardCheck,
  ClipboardList,
  Factory,
  Gauge,
  PackageCheck,
  RefreshCw,
  Trash2,
  Wrench,
} from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type { ProductionDashboardData } from "@/lib/production-types";

export default function ProductionDashboardPage() {
  const [data, setData] = useState<ProductionDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<ProductionDashboardData>("/api/v1/production/dashboard");
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load production dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const m = data?.metrics;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Gauge className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Production Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Real-time manufacturing overview synchronized with multi-branch inventory and quality control.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void loadDashboard()}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Refresh
          </button>
          <Link
            href="/admin/production/plans"
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
          >
            <ClipboardList className="h-4 w-4" aria-hidden="true" />
            New Plan
          </Link>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
          Loading live production metrics...
        </div>
      ) : (
        <>
          {/* KPI Grid */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
                <span>Today&apos;s Planned</span>
                <ClipboardList className="h-4 w-4 text-emerald-700" aria-hidden="true" />
              </div>
              <p className="mt-2 font-mono text-2xl font-bold text-slate-900">
                {m?.todays_planned_kg ?? "0"} KG
              </p>
              <p className="mt-1 text-xs text-slate-500">Pending plans: {m?.pending_plans ?? 0}</p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
                <span>Today&apos;s Completed</span>
                <PackageCheck className="h-4 w-4 text-emerald-700" aria-hidden="true" />
              </div>
              <p className="mt-2 font-mono text-2xl font-bold text-emerald-900">
                {m?.todays_completed_kg ?? "0"} KG
              </p>
              <p className="mt-1 text-xs text-slate-500">Total batches: {m?.total_batches ?? 0}</p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
                <span>In-Progress Batches</span>
                <Wrench className="h-4 w-4 text-amber-600" aria-hidden="true" />
              </div>
              <p className="mt-2 font-mono text-2xl font-bold text-slate-900">
                {m?.in_progress_batches ?? 0}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Variance flagged: {m?.flagged_variance_batches ?? 0}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
                <span>Pending QC / Wastage</span>
                <ClipboardCheck className="h-4 w-4 text-blue-700" aria-hidden="true" />
              </div>
              <p className="mt-2 font-mono text-2xl font-bold text-slate-900">
                {m?.pending_qc_inspections ?? 0} QC
              </p>
              <p className="mt-1 flex items-center gap-1 text-xs text-slate-500">
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                Wastage: {m?.total_wastage_kg ?? "0"} KG
              </p>
            </div>
          </div>

          {/* Raw Material Shortages Alert */}
          {(data?.raw_material_shortages?.length ?? 0) > 0 && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-5 shadow-xs">
              <div className="flex items-center justify-between gap-3">
                <h2 className="flex items-center gap-2 text-base font-semibold text-amber-950">
                  <AlertTriangle className="h-5 w-5 text-amber-700" aria-hidden="true" />
                  Raw Material Shortages for Active Plans ({data?.raw_material_shortages.length})
                </h2>
                <Link
                  href="/admin/production/requirements"
                  className="text-xs font-semibold text-amber-900 underline"
                >
                  Check Requirements
                </Link>
              </div>
              <div className="mt-3 erp-table-wrapper" tabIndex={0} role="region" aria-label="Raw material shortages">
                <table className="erp-table text-left text-sm">
                  <thead>
                    <tr className="border-b border-amber-200 text-xs font-semibold uppercase text-amber-900">
                      <th className="px-3 py-2">Raw Material</th>
                      <th className="px-3 py-2">Required (KG)</th>
                      <th className="px-3 py-2">Available (KG)</th>
                      <th className="px-3 py-2">Shortage (KG)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-amber-200/70">
                    {data?.raw_material_shortages.map((s) => (
                      <tr key={`${s.branch_id}-${s.raw_material_id}`}>
                        <td data-label="Material" className="px-3 py-2 font-medium text-amber-950">
                          {s.raw_material_name} ({s.raw_material_sku})
                        </td>
                        <td data-label="Required" className="px-3 py-2 font-mono text-xs">{s.required_kg} KG</td>
                        <td data-label="Available" className="px-3 py-2 font-mono text-xs">{s.available_kg} KG</td>
                        <td data-label="Shortage" className="px-3 py-2 font-mono text-xs font-bold text-red-700">
                          -{s.shortage_kg} KG
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Output by Product & Recent Activity */}
          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
              <div className="border-b border-slate-200 px-5 py-3.5">
                <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
                  <Factory className="h-4 w-4 text-emerald-800" aria-hidden="true" />
                  Production Output by Product
                </h2>
              </div>
              {!data?.output_by_product?.length ? (
                <div className="p-8 text-center text-sm text-slate-500">
                  No production output recorded yet.
                </div>
              ) : (
                <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Output by product">
                  <table className="erp-table text-left text-sm">
                    <thead>
                      <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                        <th className="px-4 py-3">Finished Feed</th>
                        <th className="px-4 py-3">Batches</th>
                        <th className="px-4 py-3">Good Output</th>
                        <th className="px-4 py-3">Rejected</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {data.output_by_product.map((p) => (
                        <tr key={p.finished_product_id}>
                          <td data-label="Product" className="px-4 py-3 font-medium text-slate-900">
                            {p.product_name}{" "}
                            <span className="font-mono text-xs text-slate-500">({p.product_sku})</span>
                          </td>
                          <td data-label="Batches" className="px-4 py-3">{p.batch_count}</td>
                          <td data-label="Good KG" className="px-4 py-3 font-mono text-xs font-semibold text-emerald-900">
                            {p.total_output_kg} KG
                          </td>
                          <td data-label="Rejected" className="px-4 py-3 font-mono text-xs text-red-700">
                            {p.total_rejected_kg} KG
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
              <div className="border-b border-slate-200 px-5 py-3.5">
                <h2 className="text-base font-semibold text-slate-900">Recent Production Activity</h2>
              </div>
              {!data?.recent_activity?.length ? (
                <div className="p-8 text-center text-sm text-slate-500">
                  No production activity logged yet.
                </div>
              ) : (
                <ul className="divide-y divide-slate-100">
                  {data.recent_activity.map((ev) => (
                    <li key={ev.id} className="flex items-start justify-between gap-3 px-5 py-3 text-sm">
                      <div>
                        <p className="font-medium capitalize text-slate-900">
                          {ev.action.replace(/_/g, " ")}
                        </p>
                        <p className="text-xs text-slate-500">
                          By {ev.actor_name || "System"} · {ev.entity_type}
                        </p>
                      </div>
                      <span className="shrink-0 font-mono text-xs text-slate-400">
                        {ev.created_at ? ev.created_at.slice(0, 16).replace("T", " ") : ""}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
