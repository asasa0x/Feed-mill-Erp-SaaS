"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2, ClipboardList, PlayCircle, Plus, XCircle } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type { InventoryProduct, Warehouse } from "@/lib/inventory-types";
import type { PlanPriority, ProductionFormula, ProductionPlan } from "@/lib/production-types";
import { ModalDialog } from "@/components/ModalDialog";
import { useToast } from "@/components/ToastProvider";

export default function ProductionPlansPage() {
  const router = useRouter();
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canCreate = hasPermission("production.create_plan");
  const canApprove = hasPermission("production.approve_plan");
  const canCreateBatch = hasPermission("production.create_batch");

  const [plans, setPlans] = useState<ProductionPlan[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [formulas, setFormulas] = useState<ProductionFormula[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    branch_id: "",
    production_warehouse_id: "",
    source_warehouse_id: "",
    finished_product_id: "",
    formula_id: "",
    planned_quantity_kg: "1000",
    wastage_allowance_pct: "0",
    priority: "normal" as PlanPriority,
    scheduled_date: new Date().toISOString().slice(0, 10),
    notes: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [plRes, bRes, wRes, pRes, fRes] = await Promise.all([
        apiRequest<{ plans: ProductionPlan[] }>("/api/v1/production/plans"),
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=finished_product&include_inactive=false"
        ),
        apiRequest<{ formulas: ProductionFormula[] }>("/api/v1/production/formulas?status=active"),
      ]);
      setPlans(plRes.plans);
      setBranches(bRes.branches.filter((b) => b.is_active));
      setWarehouses(wRes.warehouses);
      setProducts(pRes.products);
      setFormulas(fRes.formulas);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load production plans.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const branchWhs = warehouses.filter((w) => w.branch_id === form.branch_id);
  const productFormulas = formulas.filter((f) => f.finished_product_id === form.finished_product_id);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest("/api/v1/production/plans", {
        method: "POST",
        body: {
          branch_id: form.branch_id,
          production_warehouse_id: form.production_warehouse_id,
          source_warehouse_id: form.source_warehouse_id || undefined,
          finished_product_id: form.finished_product_id,
          formula_id: form.formula_id,
          planned_quantity_kg: Number(form.planned_quantity_kg),
          wastage_allowance_pct: Number(form.wastage_allowance_pct || 0),
          priority: form.priority,
          scheduled_date: form.scheduled_date,
          notes: form.notes.trim() || undefined,
        },
      });
      notify("success", "Production plan created (inventory not deducted until batch material issue).");
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to create plan.");
    } finally {
      setSaving(false);
    }
  }

  async function approvePlan(id: string) {
    try {
      await apiRequest(`/api/v1/production/plans/${id}/approve`, { method: "POST" });
      notify("success", "Production plan approved.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Approval failed.");
    }
  }

  async function cancelPlan(id: string) {
    try {
      await apiRequest(`/api/v1/production/plans/${id}/cancel`, {
        method: "POST",
        body: { reason: "Cancelled by planner" },
      });
      notify("success", "Production plan cancelled.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Cancel failed.");
    }
  }

  async function launchBatchFromPlan(planId: string) {
    try {
      const res = await apiRequest<{ batch: { id: string; batch_number: string } }>(
        "/api/v1/production/batches",
        { method: "POST", body: { plan_id: planId } }
      );
      notify("success", `Batch ${res.batch.batch_number} created from plan.`);
      router.push(`/admin/production/batches/${res.batch.id}`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Unable to create batch.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <ClipboardList className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Production Planning
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Plan feed manufacturing runs, review automatic raw material shortages, approve schedules, and launch production batches.
          </p>
        </div>
        {canCreate && (
          <button
            type="button"
            disabled={branches.length === 0 || formulas.length === 0}
            onClick={() => {
              const firstB = branches[0]?.id || "";
              const firstWh = warehouses.find((w) => w.branch_id === firstB)?.id || "";
              const firstFp = formulas[0]?.finished_product_id || products[0]?.id || "";
              const firstFrm = formulas.find((f) => f.finished_product_id === firstFp)?.id || "";
              setForm({
                branch_id: firstB,
                production_warehouse_id: firstWh,
                source_warehouse_id: "",
                finished_product_id: firstFp,
                formula_id: firstFrm,
                planned_quantity_kg: "1000",
                wastage_allowance_pct: "0",
                priority: "normal",
                scheduled_date: new Date().toISOString().slice(0, 10),
                notes: "",
              });
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New Production Plan
          </button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading plans...</div>
        ) : plans.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No production plans yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Production plans">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Plan # / Date</th>
                  <th className="px-4 py-3">Branch &amp; Warehouse</th>
                  <th className="px-4 py-3">Product &amp; Formula</th>
                  <th className="px-4 py-3">Planned Qty</th>
                  <th className="px-4 py-3">Material Stock</th>
                  <th className="px-4 py-3">Priority / Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {plans.map((p) => (
                  <tr key={p.id}>
                    <td data-label="Plan" className="px-4 py-3">
                      <div className="font-mono text-xs font-bold text-slate-900">{p.plan_number}</div>
                      <div className="text-xs text-slate-500">{p.scheduled_date}</div>
                    </td>
                    <td data-label="Branch" className="px-4 py-3 text-slate-600">
                      <div>{p.branch_name}</div>
                      <div className="text-xs text-slate-500">{p.production_warehouse_name}</div>
                    </td>
                    <td data-label="Product" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{p.finished_product_name}</div>
                      <div className="font-mono text-xs text-slate-500">
                        {p.formula_code} v{p.formula_version_snapshot}
                      </div>
                    </td>
                    <td data-label="Qty" className="px-4 py-3 font-mono text-xs font-semibold">
                      {p.planned_quantity_kg} KG
                    </td>
                    <td data-label="Stock" className="px-4 py-3 text-xs">
                      {p.has_shortage ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2.5 py-0.5 font-semibold text-red-800">
                          <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                          Shortage
                        </span>
                      ) : (
                        <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 font-semibold text-emerald-900">
                          Sufficient
                        </span>
                      )}
                    </td>
                    <td data-label="Status" className="px-4 py-3 text-xs capitalize">
                      <span className="font-semibold text-slate-900">{p.status.replace("_", " ")}</span>
                      <span className="ml-1.5 text-slate-500">({p.priority})</span>
                    </td>
                    <td data-label="Actions" className="px-4 py-3">
                      <div className="flex justify-end gap-2">
                        {canApprove && p.status === "planned" && (
                          <button
                            type="button"
                            onClick={() => void approvePlan(p.id)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-2.5 py-1 text-xs font-semibold text-white"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Approve
                          </button>
                        )}
                        {canCreateBatch && p.status === "approved" && (
                          <button
                            type="button"
                            onClick={() => void launchBatchFromPlan(p.id)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md bg-blue-700 px-2.5 py-1 text-xs font-semibold text-white"
                          >
                            <PlayCircle className="h-3.5 w-3.5" aria-hidden="true" />
                            Create Batch
                          </button>
                        )}
                        {canCreate && p.status === "planned" && (
                          <button
                            type="button"
                            onClick={() => void cancelPlan(p.id)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700"
                          >
                            <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                            Cancel
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ModalDialog open={modalOpen} title="Create Production Plan" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="pl-branch" className="mb-1 block text-sm font-medium text-slate-700">Branch *</label>
              <select
                id="pl-branch"
                required
                value={form.branch_id}
                onChange={(e) => {
                  const bid = e.target.value;
                  const firstW = warehouses.find((w) => w.branch_id === bid)?.id || "";
                  setForm({ ...form, branch_id: bid, production_warehouse_id: firstW, source_warehouse_id: "" });
                }}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select branch...</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>{b.name} ({b.code})</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="pl-wh" className="mb-1 block text-sm font-medium text-slate-700">Finished-Goods Warehouse *</label>
              <select
                id="pl-wh"
                required
                value={form.production_warehouse_id}
                onChange={(e) => setForm({ ...form, production_warehouse_id: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select warehouse...</option>
                {branchWhs.map((w) => (
                  <option key={w.id} value={w.id}>{w.name} ({w.code})</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="pl-fp" className="mb-1 block text-sm font-medium text-slate-700">Finished Feed Product *</label>
              <select
                id="pl-fp"
                required
                value={form.finished_product_id}
                onChange={(e) => {
                  const fpid = e.target.value;
                  const firstF = formulas.find((f) => f.finished_product_id === fpid)?.id || "";
                  setForm({ ...form, finished_product_id: fpid, formula_id: firstF });
                }}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select product...</option>
                {products.map((p) => (
                  <option key={p.id} value={p.id}>{p.name} ({p.sku})</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="pl-frm" className="mb-1 block text-sm font-medium text-slate-700">Active Formula *</label>
              <select
                id="pl-frm"
                required
                value={form.formula_id}
                onChange={(e) => setForm({ ...form, formula_id: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select active formula...</option>
                {productFormulas.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.formula_code} v{f.version_number} — {f.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="pl-qty" className="mb-1 block text-sm font-medium text-slate-700">Planned Quantity (KG) *</label>
              <input
                id="pl-qty"
                type="text"
                inputMode="decimal"
                required
                value={form.planned_quantity_kg}
                onChange={(e) => setForm({ ...form, planned_quantity_kg: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label htmlFor="pl-date" className="mb-1 block text-sm font-medium text-slate-700">Scheduled Date *</label>
              <input
                id="pl-date"
                type="date"
                required
                value={form.scheduled_date}
                onChange={(e) => setForm({ ...form, scheduled_date: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label htmlFor="pl-prio" className="mb-1 block text-sm font-medium text-slate-700">Priority</label>
              <select
                id="pl-prio"
                value={form.priority}
                onChange={(e) => setForm({ ...form, priority: e.target.value as PlanPriority })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="low">Low</option>
                <option value="normal">Normal</option>
                <option value="high">High</option>
                <option value="urgent">Urgent</option>
              </select>
            </div>
            <div>
              <label htmlFor="pl-src-wh" className="mb-1 block text-sm font-medium text-slate-700">Source Warehouse (optional)</label>
              <select
                id="pl-src-wh"
                value={form.source_warehouse_id}
                onChange={(e) => setForm({ ...form, source_warehouse_id: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">All Branch Warehouses</option>
                {branchWhs.map((w) => (
                  <option key={w.id} value={w.id}>{w.name} ({w.code})</option>
                ))}
              </select>
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setModalOpen(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700">
              Cancel
            </button>
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900">
              {saving ? "Saving..." : "Save Production Plan"}
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
