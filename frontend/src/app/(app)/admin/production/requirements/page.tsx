"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Scale } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type { Branch } from "@/lib/types";
import type { Warehouse } from "@/lib/inventory-types";
import type { MaterialRequirementPreview, ProductionFormula } from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

export default function MaterialRequirementsPage() {
  const { notify } = useToast();
  const [branches, setBranches] = useState<Branch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [formulas, setFormulas] = useState<ProductionFormula[]>([]);
  const [branchId, setBranchId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [formulaId, setFormulaId] = useState("");
  const [qty, setQty] = useState("1000");
  const [wastePct, setWastePct] = useState("0");
  const [preview, setPreview] = useState<MaterialRequirementPreview | null>(null);
  const [calculating, setCalculating] = useState(false);

  const loadRefs = useCallback(async () => {
    try {
      const [bRes, wRes, fRes] = await Promise.all([
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ formulas: ProductionFormula[] }>("/api/v1/production/formulas?status=active"),
      ]);
      const activeB = bRes.branches.filter((b) => b.is_active);
      setBranches(activeB);
      setWarehouses(wRes.warehouses);
      setFormulas(fRes.formulas);
      if (activeB[0]) setBranchId(activeB[0].id);
      if (fRes.formulas[0]) setFormulaId(fRes.formulas[0].id);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load reference data.");
    }
  }, [notify]);

  useEffect(() => {
    void loadRefs();
  }, [loadRefs]);

  async function calculate(e: React.FormEvent) {
    e.preventDefault();
    setCalculating(true);
    try {
      const res = await apiRequest<{ requirements: MaterialRequirementPreview }>(
        "/api/v1/production/requirements/preview",
        {
          method: "POST",
          body: {
            branch_id: branchId,
            formula_id: formulaId,
            planned_quantity_kg: Number(qty),
            source_warehouse_id: warehouseId || undefined,
            wastage_allowance_pct: Number(wastePct || 0),
          },
        }
      );
      setPreview(res.requirements);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Requirement calculation failed.");
    } finally {
      setCalculating(false);
    }
  }

  const branchWhs = warehouses.filter((w) => w.branch_id === branchId);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <Scale className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Material Requirements &amp; Availability
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Calculate exact raw material requirements against live Phase 2 warehouse stock balances and identify shortages before approving production.
        </p>
      </div>

      <form onSubmit={calculate} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-5">
        <div>
          <label htmlFor="req-branch" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Branch *</label>
          <select id="req-branch" required value={branchId} onChange={(e) => { setBranchId(e.target.value); setWarehouseId(""); }} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm">
            <option value="">Select branch...</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="req-wh" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Source Warehouse</label>
          <select id="req-wh" value={warehouseId} onChange={(e) => setWarehouseId(e.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm">
            <option value="">All Branch Warehouses</option>
            {branchWhs.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="req-frm" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Active Formula *</label>
          <select id="req-frm" required value={formulaId} onChange={(e) => setFormulaId(e.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm">
            <option value="">Select formula...</option>
            {formulas.map((f) => <option key={f.id} value={f.id}>{f.formula_code} v{f.version_number} ({f.name})</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="req-qty" className="mb-1 block text-xs font-semibold uppercase text-slate-600">Target KG / Wastage %</label>
          <div className="flex gap-2">
            <input id="req-qty" type="text" inputMode="decimal" required value={qty} onChange={(e) => setQty(e.target.value)} className="min-h-11 w-2/3 rounded-lg border border-slate-300 px-3 text-sm" />
            <input aria-label="Wastage allowance percent" type="text" inputMode="decimal" value={wastePct} onChange={(e) => setWastePct(e.target.value)} className="min-h-11 w-1/3 rounded-lg border border-slate-300 px-2 text-sm" />
          </div>
        </div>
        <div className="flex items-end">
          <button type="submit" disabled={calculating || !branchId || !formulaId} className="min-h-11 w-full rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50">
            {calculating ? "Checking..." : "Check Availability"}
          </button>
        </div>
      </form>

      {preview && (
        <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-3.5">
            <div className="text-sm">
              Expected Output: <strong className="font-mono">{preview.expected_output_kg} KG</strong>
              {preview.estimated_material_cost && (
                <span className="ml-4 text-slate-600">
                  Estimated Verified Cost: <strong className="font-mono">{preview.estimated_material_cost}</strong>
                </span>
              )}
            </div>
            <span className={`rounded-full px-3 py-1 text-xs font-semibold ${preview.has_shortage ? "bg-red-100 text-red-800" : "bg-emerald-100 text-emerald-900"}`}>
              {preview.has_shortage ? "Shortage Detected" : "All Materials Available"}
            </span>
          </div>
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Material requirements breakdown">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Raw Material</th>
                  <th className="px-4 py-3">Formula %</th>
                  <th className="px-4 py-3">Base Req</th>
                  <th className="px-4 py-3">Wastage Allow.</th>
                  <th className="px-4 py-3">Total Req</th>
                  <th className="px-4 py-3">Available</th>
                  <th className="px-4 py-3">Shortage</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {preview.items.map((it) => (
                  <tr key={it.raw_material_id}>
                    <td data-label="Material" className="px-4 py-3 font-medium text-slate-900">
                      {it.raw_material_name} ({it.raw_material_sku})
                    </td>
                    <td data-label="Percent" className="px-4 py-3 font-mono text-xs">{it.formula_percentage}%</td>
                    <td data-label="Base" className="px-4 py-3 font-mono text-xs">{it.required_kg} KG</td>
                    <td data-label="Wastage" className="px-4 py-3 font-mono text-xs">{it.wastage_allowance_kg} KG</td>
                    <td data-label="Total Req" className="px-4 py-3 font-mono text-xs font-semibold">{it.total_required_kg} KG</td>
                    <td data-label="Available" className="px-4 py-3 font-mono text-xs">{it.available_kg} KG</td>
                    <td data-label="Shortage" className={`px-4 py-3 font-mono text-xs font-bold ${it.is_short ? "text-red-700" : "text-emerald-800"}`}>
                      {it.is_short ? `-${it.shortage_kg} KG` : "0 KG"}
                    </td>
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
