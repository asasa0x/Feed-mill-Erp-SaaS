"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ArrowUpFromLine, RotateCcw } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { InputUnit, InventoryProduct, Warehouse } from "@/lib/inventory-types";
import type { ProductionBatch, ProductionMaterialIssue } from "@/lib/production-types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

export default function MaterialIssuesPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canIssue = hasPermission("production.issue_materials");

  const [batches, setBatches] = useState<ProductionBatch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [rawMaterials, setRawMaterials] = useState<InventoryProduct[]>([]);
  const [issues, setIssues] = useState<ProductionMaterialIssue[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [reverseTarget, setReverseTarget] = useState<ProductionMaterialIssue | null>(null);

  const [form, setForm] = useState({
    batch_id: "",
    warehouse_id: "",
    raw_material_id: "",
    movement_type: "issue" as "issue" | "additional_issue",
    input_unit: "KG" as InputUnit,
    packaging_id: "",
    quantity: "",
    reason: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bRes, wRes, rmRes, iRes] = await Promise.all([
        apiRequest<{ batches: ProductionBatch[] }>("/api/v1/production/batches"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=raw_material&include_inactive=false"
        ),
        apiRequest<{ material_issues: ProductionMaterialIssue[] }>("/api/v1/production/material-issues"),
      ]);
      setBatches(bRes.batches.filter((b) => ["approved", "in_progress", "paused"].includes(b.status)));
      setWarehouses(wRes.warehouses);
      setRawMaterials(rmRes.products);
      setIssues(iRes.material_issues.filter((i) => i.movement_type !== "return"));
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load material issues.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeBatch = batches.find((b) => b.id === form.batch_id);
  const branchWhs = activeBatch ? warehouses.filter((w) => w.branch_id === activeBatch.branch_id) : warehouses;
  const selectedRm = rawMaterials.find((r) => r.id === form.raw_material_id);
  const pkgs = (selectedRm?.packagings || []).filter((p) => p.is_active);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest(`/api/v1/production/batches/${form.batch_id}/material-issues`, {
        method: "POST",
        body: {
          warehouse_id: form.warehouse_id,
          movement_type: form.movement_type,
          reason: form.reason.trim() || undefined,
          items: [
            {
              raw_material_id: form.raw_material_id,
              input_unit: form.input_unit,
              quantity: Number(form.quantity),
              packaging_id: form.input_unit === "BAG" ? form.packaging_id || pkgs[0]?.id : undefined,
            },
          ],
        },
      });
      notify("success", "Raw material issued to batch & deducted from warehouse inventory.");
      setForm((prev) => ({ ...prev, quantity: "", reason: "" }));
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Material issue failed.");
    } finally {
      setSaving(false);
    }
  }

  async function confirmReverse() {
    if (!reverseTarget) return;
    try {
      await apiRequest(
        `/api/v1/production/batches/${reverseTarget.batch_id}/material-issues/${reverseTarget.id}/reverse`,
        { method: "POST", body: { reason: "Reversed incorrect material issue" } }
      );
      notify("success", "Material issue reversed via compensating stock ledger transaction.");
      setReverseTarget(null);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Reversal failed.");
      setReverseTarget(null);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <ArrowUpFromLine className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Material Issue to Production
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Issue raw materials from branch warehouses into active production batches using Phase 2 transactional stock ledger services.
        </p>
      </div>

      {canIssue && (
        <form onSubmit={handleSubmit} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label htmlFor="mi-batch" className="mb-1 block text-sm font-medium text-slate-700">Production Batch *</label>
            <select id="mi-batch" required value={form.batch_id} onChange={(e) => setForm({ ...form, batch_id: e.target.value, warehouse_id: "" })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select batch...</option>
              {batches.map((b) => <option key={b.id} value={b.id}>{b.batch_number} — {b.finished_product_name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mi-wh" className="mb-1 block text-sm font-medium text-slate-700">Source Warehouse *</label>
            <select id="mi-wh" required value={form.warehouse_id} onChange={(e) => setForm({ ...form, warehouse_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select warehouse...</option>
              {branchWhs.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.code})</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mi-rm" className="mb-1 block text-sm font-medium text-slate-700">Raw Material *</label>
            <select id="mi-rm" required value={form.raw_material_id} onChange={(e) => setForm({ ...form, raw_material_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select material...</option>
              {rawMaterials.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.sku})</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mi-type" className="mb-1 block text-sm font-medium text-slate-700">Issue Type</label>
            <select id="mi-type" value={form.movement_type} onChange={(e) => setForm({ ...form, movement_type: e.target.value as "issue" | "additional_issue" })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="issue">Standard Batch Issue</option>
              <option value="additional_issue">Authorized Additional Issue</option>
            </select>
          </div>
          <div>
            <label htmlFor="mi-unit" className="mb-1 block text-sm font-medium text-slate-700">Unit &amp; Quantity *</label>
            <div className="flex gap-2">
              <select id="mi-unit" value={form.input_unit} onChange={(e) => setForm({ ...form, input_unit: e.target.value as InputUnit })} className="min-h-11 w-1/3 rounded-lg border border-slate-300 bg-white px-2">
                <option value="KG">KG</option>
                <option value="BAG" disabled={pkgs.length === 0}>BAG</option>
              </select>
              <input id="mi-qty" type="text" inputMode="decimal" required placeholder="Qty" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} className="min-h-11 w-2/3 rounded-lg border border-slate-300 px-3" />
            </div>
          </div>
          <div className="flex items-end">
            <button type="submit" disabled={saving} className="min-h-11 w-full rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900">
              {saving ? "Issuing..." : "Issue Raw Material"}
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Material Issue History</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : issues.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No material issues recorded yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Material issue history">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Ref / Batch</th>
                  <th className="px-4 py-3">Warehouse</th>
                  <th className="px-4 py-3">Items</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {issues.map((iss) => (
                  <tr key={iss.id}>
                    <td data-label="Ref" className="px-4 py-3 font-mono text-xs">
                      <div className="font-bold text-slate-900">{iss.reference_number}</div>
                      <div className="text-slate-500">{iss.batch_number}</div>
                    </td>
                    <td data-label="Warehouse" className="px-4 py-3 text-slate-600">{iss.warehouse_name}</td>
                    <td data-label="Items" className="px-4 py-3 text-xs">
                      {(iss.items || []).map((it) => (
                        <div key={it.id}>{it.raw_material_name}: <strong>{it.quantity_kg} KG</strong></div>
                      ))}
                    </td>
                    <td data-label="Status" className="px-4 py-3 capitalize text-xs font-semibold">{iss.status}</td>
                    <td data-label="Action" className="px-4 py-3 text-right">
                      {canIssue && !iss.is_reversed && (
                        <button type="button" onClick={() => setReverseTarget(iss)} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700">
                          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" /> Reverse
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={Boolean(reverseTarget)}
        title="Reverse posted material issue?"
        description={`This creates an immutable compensating return transaction for ${reverseTarget?.reference_number} and restores warehouse stock.`}
        confirmLabel="Post Reversal"
        destructive={true}
        onConfirm={() => void confirmReverse()}
        onCancel={() => setReverseTarget(null)}
      />
    </div>
  );
}
