"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Archive, CheckCircle2, Eye, FlaskConical, Plus, Trash2 } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { InventoryProduct } from "@/lib/inventory-types";
import type { ProductionFormula } from "@/lib/production-types";
import { ModalDialog } from "@/components/ModalDialog";
import { useToast } from "@/components/ToastProvider";

interface DraftIngredientRow {
  raw_material_id: string;
  quantity_kg: string;
}

export default function FormulasPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canManage = hasPermission("production.manage_formulas");

  const [formulas, setFormulas] = useState<ProductionFormula[]>([]);
  const [finishedProducts, setFinishedProducts] = useState<InventoryProduct[]>([]);
  const [rawMaterials, setRawMaterials] = useState<InventoryProduct[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    finished_product_id: "",
    formula_code: "",
    name: "",
    status: "active" as "draft" | "active",
    wastage_allowance_pct: "0",
    acceptable_variance_pct: "2",
    requires_qc: false,
    notes: "",
  });
  const [rows, setRows] = useState<DraftIngredientRow[]>([
    { raw_material_id: "", quantity_kg: "" },
  ]);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const qs = statusFilter ? `?status=${statusFilter}` : "";
      const [fRes, fpRes, rmRes] = await Promise.all([
        apiRequest<{ formulas: ProductionFormula[] }>(`/api/v1/production/formulas${qs}`),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=finished_product&include_inactive=false"
        ),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=raw_material&include_inactive=false"
        ),
      ]);
      setFormulas(fRes.formulas);
      setFinishedProducts(fpRes.products);
      setRawMaterials(rmRes.products);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load formulas.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const totalKg = rows.reduce((acc, r) => acc + (Number(r.quantity_kg) || 0), 0);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest("/api/v1/production/formulas", {
        method: "POST",
        body: {
          finished_product_id: form.finished_product_id,
          formula_code: form.formula_code.trim() || undefined,
          name: form.name.trim(),
          batch_size_kg: totalKg > 0 ? totalKg : undefined,
          status: form.status,
          wastage_allowance_pct: Number(form.wastage_allowance_pct || 0),
          acceptable_variance_pct: Number(form.acceptable_variance_pct || 2),
          requires_qc: form.requires_qc,
          notes: form.notes.trim() || undefined,
          items: rows.map((r, idx) => ({
            raw_material_id: r.raw_material_id,
            quantity_kg: Number(r.quantity_kg),
            sort_order: idx + 1,
          })),
        },
      });
      notify("success", `Formula "${form.name}" saved.`);
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to create formula.");
    } finally {
      setSaving(false);
    }
  }

  async function changeStatus(id: string, action: "activate" | "archive") {
    try {
      await apiRequest(`/api/v1/production/formulas/${id}/${action}`, { method: "POST" });
      notify("success", `Formula ${action === "activate" ? "activated" : "archived"}.`);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Status update failed.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <FlaskConical className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Formula / BOM Management
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Define versioned feed formulations linking Finished Feed Products to Raw Material ingredients with automatic percentage & batch-size validation.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            disabled={finishedProducts.length === 0 || rawMaterials.length === 0}
            onClick={() => {
              setForm({
                finished_product_id: finishedProducts[0]?.id || "",
                formula_code: "",
                name: "",
                status: "active",
                wastage_allowance_pct: "0",
                acceptable_variance_pct: "2",
                requires_qc: false,
                notes: "",
              });
              setRows([{ raw_material_id: rawMaterials[0]?.id || "", quantity_kg: "" }]);
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New Formula
          </button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <label htmlFor="f-status" className="text-sm font-medium text-slate-700">Status:</label>
        <select
          id="f-status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="min-h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm"
        >
          <option value="">All Versions</option>
          <option value="active">Active</option>
          <option value="draft">Draft</option>
          <option value="archived">Archived</option>
        </select>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading formulas...</div>
        ) : formulas.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No feed formulas created yet.
          </div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Feed formulas">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Code &amp; Version</th>
                  <th className="px-4 py-3">Formula Name</th>
                  <th className="px-4 py-3">Finished Feed</th>
                  <th className="px-4 py-3">Batch Size</th>
                  <th className="px-4 py-3">Ingredients</th>
                  <th className="px-4 py-3">QC</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {formulas.map((f) => (
                  <tr key={f.id}>
                    <td data-label="Code" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                      {f.formula_code} <span className="rounded bg-slate-100 px-1.5 py-0.5">v{f.version_number}</span>
                    </td>
                    <td data-label="Name" className="px-4 py-3 font-medium text-slate-900">{f.name}</td>
                    <td data-label="Product" className="px-4 py-3 text-slate-600">{f.finished_product_name}</td>
                    <td data-label="Batch Size" className="px-4 py-3 font-mono text-xs">{f.batch_size_kg} KG</td>
                    <td data-label="Items" className="px-4 py-3 text-slate-600">{f.items?.length ?? 0}</td>
                    <td data-label="QC" className="px-4 py-3 text-xs">
                      {f.requires_qc ? (
                        <span className="rounded-full bg-blue-100 px-2 py-0.5 font-semibold text-blue-900">Required</span>
                      ) : (
                        <span className="text-slate-400">Optional</span>
                      )}
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${
                        f.status === "active"
                          ? "bg-emerald-100 text-emerald-900"
                          : f.status === "draft"
                          ? "bg-amber-100 text-amber-900"
                          : "bg-slate-200 text-slate-700"
                      }`}>
                        {f.status}
                      </span>
                    </td>
                    <td data-label="Actions" className="px-4 py-3">
                      <div className="flex justify-end gap-2">
                        <Link
                          href={`/admin/production/formulas/${f.id}`}
                          className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700"
                        >
                          <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                          Details
                        </Link>
                        {canManage && f.status === "draft" && (
                          <button
                            type="button"
                            onClick={() => void changeStatus(f.id, "activate")}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-2.5 py-1 text-xs font-semibold text-white"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Activate
                          </button>
                        )}
                        {canManage && f.status === "active" && (
                          <button
                            type="button"
                            onClick={() => void changeStatus(f.id, "archive")}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 px-2.5 py-1 text-xs font-semibold text-slate-600"
                          >
                            <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                            Archive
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

      <ModalDialog open={modalOpen} title="Create Feed Formula (BOM)" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="frm-fp" className="mb-1 block text-sm font-medium text-slate-700">Finished Feed Product *</label>
              <select
                id="frm-fp"
                required
                value={form.finished_product_id}
                onChange={(e) => setForm({ ...form, finished_product_id: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select finished product...</option>
                {finishedProducts.map((p) => (
                  <option key={p.id} value={p.id}>{p.name} ({p.sku})</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="frm-code" className="mb-1 block text-sm font-medium text-slate-700">Formula Code (auto if blank)</label>
              <input
                id="frm-code"
                value={form.formula_code}
                onChange={(e) => setForm({ ...form, formula_code: e.target.value })}
                placeholder="FRM-00001"
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono uppercase"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="frm-name" className="mb-1 block text-sm font-medium text-slate-700">Formula Name *</label>
              <input
                id="frm-name"
                required
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="Broiler Starter Standard Formula"
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label htmlFor="frm-status" className="mb-1 block text-sm font-medium text-slate-700">Initial Status</label>
              <select
                id="frm-status"
                value={form.status}
                onChange={(e) => setForm({ ...form, status: e.target.value as "draft" | "active" })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="active">Active (Ready for Planning)</option>
                <option value="draft">Draft</option>
              </select>
            </div>
            <div>
              <label htmlFor="frm-var" className="mb-1 block text-sm font-medium text-slate-700">Acceptable Variance (%)</label>
              <input
                id="frm-var"
                type="text"
                inputMode="decimal"
                value={form.acceptable_variance_pct}
                onChange={(e) => setForm({ ...form, acceptable_variance_pct: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
          </div>

          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              id="frm-qc"
              type="checkbox"
              checked={form.requires_qc}
              onChange={(e) => setForm({ ...form, requires_qc: e.target.checked })}
              className="h-4 w-4 rounded border-slate-300 text-emerald-800"
            />
            Require passed Quality Control (QC) inspection before batch release/completion
          </label>

          <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase text-slate-600">Raw Material Ingredients</span>
              <button
                type="button"
                onClick={() => setRows([...rows, { raw_material_id: "", quantity_kg: "" }])}
                className="text-xs font-semibold text-emerald-800 hover:underline"
              >
                + Add Ingredient
              </button>
            </div>
            {rows.map((row, idx) => {
              const pct = totalKg > 0 && Number(row.quantity_kg) > 0
                ? ((Number(row.quantity_kg) / totalKg) * 100).toFixed(2)
                : "0.00";
              return (
                <div key={idx} className="grid grid-cols-12 items-center gap-2">
                  <select
                    aria-label={`Ingredient ${idx + 1}`}
                    required
                    value={row.raw_material_id}
                    onChange={(e) => {
                      const next = [...rows];
                      next[idx].raw_material_id = e.target.value;
                      setRows(next);
                    }}
                    className="col-span-6 min-h-10 rounded-lg border border-slate-300 bg-white px-2 text-sm"
                  >
                    <option value="">Select raw material...</option>
                    {rawMaterials.map((rm) => (
                      <option key={rm.id} value={rm.id}>{rm.name} ({rm.sku})</option>
                    ))}
                  </select>
                  <input
                    aria-label={`Quantity KG ${idx + 1}`}
                    type="text"
                    inputMode="decimal"
                    required
                    placeholder="KG"
                    value={row.quantity_kg}
                    onChange={(e) => {
                      const next = [...rows];
                      next[idx].quantity_kg = e.target.value;
                      setRows(next);
                    }}
                    className="col-span-3 min-h-10 rounded-lg border border-slate-300 bg-white px-2 text-sm"
                  />
                  <span className="col-span-2 font-mono text-xs text-slate-600">{pct}%</span>
                  <button
                    type="button"
                    disabled={rows.length <= 1}
                    onClick={() => setRows(rows.filter((_, i) => i !== idx))}
                    className="col-span-1 text-slate-400 hover:text-red-600 disabled:opacity-30"
                    aria-label="Remove ingredient"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              );
            })}
            <div className="pt-2 text-right font-mono text-xs font-bold text-emerald-900">
              Total Formula Batch Size: {totalKg.toFixed(2)} KG (100.00%)
            </div>
          </div>

          <div className="flex justify-end gap-3">
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
            >
              {saving ? "Saving..." : "Save Formula"}
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
