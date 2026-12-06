"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CalendarClock } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type { ProductionPlan } from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

export default function ProductionSchedulePage() {
  const { notify } = useToast();
  const [plans, setPlans] = useState<ProductionPlan[]>([]);
  const [loading, setLoading] = useState(true);

  const loadSchedule = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiRequest<{ plans: ProductionPlan[] }>("/api/v1/production/plans");
      setPlans(res.plans.filter((p) => p.status !== "cancelled"));
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load production schedule.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadSchedule();
  }, [loadSchedule]);

  const grouped = plans.reduce<Record<string, ProductionPlan[]>>((acc, p) => {
    (acc[p.scheduled_date] ||= []).push(p);
    return acc;
  }, {});
  const dates = Object.keys(grouped).sort();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <CalendarClock className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Production Schedule
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Chronological schedule of planned, approved, and active feed mill production runs across authorized branches.
          </p>
        </div>
        <Link href="/admin/production/plans" className="inline-flex min-h-11 items-center rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900">
          Manage Plans
        </Link>
      </div>

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">Loading schedule...</div>
      ) : dates.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
          No scheduled production runs found.
        </div>
      ) : (
        <div className="space-y-4">
          {dates.map((d) => (
            <div key={d} className="rounded-xl border border-slate-200 bg-white shadow-xs">
              <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-5 py-3">
                <h2 className="font-mono text-sm font-bold text-slate-900">{d}</h2>
                <span className="text-xs font-semibold text-slate-500">{grouped[d].length} run(s)</span>
              </div>
              <div className="divide-y divide-slate-100">
                {grouped[d].map((p) => (
                  <div key={p.id} className="flex flex-wrap items-center justify-between gap-4 px-5 py-3.5 text-sm">
                    <div>
                      <p className="font-semibold text-slate-900">
                        {p.plan_number} · {p.finished_product_name}
                      </p>
                      <p className="text-xs text-slate-500">
                        {p.branch_name} ({p.production_warehouse_name}) · Formula {p.formula_code} v{p.formula_version_snapshot}
                      </p>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-mono text-xs font-bold text-emerald-900">{p.planned_quantity_kg} KG</span>
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold capitalize text-slate-800">
                        {p.priority}
                      </span>
                      <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold capitalize text-emerald-900">
                        {p.status.replace("_", " ")}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
