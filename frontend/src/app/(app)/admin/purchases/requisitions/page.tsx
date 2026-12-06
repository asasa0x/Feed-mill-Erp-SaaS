"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FileText, Plus } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type { InventoryProduct } from "@/lib/inventory-types";
import type { PurchaseRequisition } from "@/lib/commercial-types";
import { ModalDialog } from "@/components/ModalDialog";
import { useToast } from "@/components/ToastProvider";

export default function PurchaseRequisitionsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canCreate = hasPermission("purchases.create");
  const canApprove = hasPermission("purchases.approve");

  const [reqs, setReqs] = useState<PurchaseRequisition[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [rawMaterials, setRawMaterials] = useState<InventoryProduct[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    branch_id: "",
    required_date: new Date().toISOString().slice(0, 10),
    priority: "normal",
    product_id: "",
    quantity: "",
    notes: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [rRes, bRes, pRes] = await Promise.all([
        apiRequest<{ requisitions: PurchaseRequisition[] }>("/api/v1/purchases/requisitions"),
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=raw_material&include_inactive=false"
        ),
      ]);
      setReqs(rRes.requisitions);
      setBranches(bRes.branches.filter((b) => b.is_active));
      setRawMaterials(pRes.products);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load requisitions.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest("/api/v1/purchases/requisitions", {
        method: "POST",
        body: {
          branch_id: form.branch_id,
          required_date: form.required_date,
          priority: form.priority,
          notes: form.notes.trim() || undefined,
          items: [{ product_id: form.product_id, input_unit: "KG", quantity: Number(form.quantity) }],
        },
      });
      notify("success", "Purchase requisition submitted.");
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to create requisition.");
    } finally {
      setSaving(false);
    }
  }

  async function approve(id: string) {
    try {
      await apiRequest(`/api/v1/purchases/requisitions/${id}/approve`, { method: "POST" });
      notify("success", "Requisition approved.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Approval failed.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <FileText className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Purchase Requisitions
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Request raw material replenishment for branch mills prior to issuing supplier purchase orders.
          </p>
        </div>
        {canCreate && (
          <button
            type="button"
            disabled={branches.length === 0 || rawMaterials.length === 0}
            onClick={() => {
              setForm({
                branch_id: branches[0]?.id || "",
                required_date: new Date().toISOString().slice(0, 10),
                priority: "normal",
                product_id: rawMaterials[0]?.id || "",
                quantity: "",
                notes: "",
              });
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" /> New Requisition
          </button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : reqs.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No purchase requisitions yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Purchase requisitions">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Requisition #</th>
                  <th className="px-4 py-3">Branch</th>
                  <th className="px-4 py-3">Required Date</th>
                  <th className="px-4 py-3">Items</th>
                  <th className="px-4 py-3">Status</th>
                  {canApprove && <th className="px-4 py-3 text-right">Action</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {reqs.map((r) => (
                  <tr key={r.id}>
                    <td data-label="Req #" className="px-4 py-3 font-mono text-xs font-bold">{r.requisition_number}</td>
                    <td data-label="Branch" className="px-4 py-3">{r.branch_name}</td>
                    <td data-label="Date" className="px-4 py-3 font-mono text-xs">{r.required_date}</td>
                    <td data-label="Items" className="px-4 py-3 text-xs">
                      {(r.items || []).map((it) => (
                        <div key={it.id}>{it.product_name}: <strong>{it.quantity_kg} KG</strong></div>
                      ))}
                    </td>
                    <td data-label="Status" className="px-4 py-3 capitalize text-xs font-semibold">{r.status}</td>
                    {canApprove && (
                      <td data-label="Action" className="px-4 py-3 text-right">
                        {r.status === "submitted" && (
                          <button type="button" onClick={() => void approve(r.id)} className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-2.5 py-1 text-xs font-semibold text-white">
                            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Approve
                          </button>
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

      <ModalDialog open={modalOpen} title="New Purchase Requisition" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="prq-branch" className="mb-1 block text-sm font-medium text-slate-700">Branch *</label>
              <select id="prq-branch" required value={form.branch_id} onChange={(e) => setForm({ ...form, branch_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="prq-date" className="mb-1 block text-sm font-medium text-slate-700">Required Date *</label>
              <input id="prq-date" type="date" required value={form.required_date} onChange={(e) => setForm({ ...form, required_date: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="prq-prod" className="mb-1 block text-sm font-medium text-slate-700">Raw Material *</label>
              <select id="prq-prod" required value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {rawMaterials.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.sku})</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="prq-qty" className="mb-1 block text-sm font-medium text-slate-700">Quantity (KG) *</label>
              <input id="prq-qty" type="text" inputMode="decimal" required value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setModalOpen(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700">Cancel</button>
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">{saving ? "Saving..." : "Submit Requisition"}</button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
