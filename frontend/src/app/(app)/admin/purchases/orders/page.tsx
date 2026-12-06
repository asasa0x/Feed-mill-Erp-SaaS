"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FileDown, Plus, ShoppingBag, XCircle } from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type { InputUnit, InventoryProduct } from "@/lib/inventory-types";
import type { PurchaseOrder, Supplier } from "@/lib/commercial-types";
import { ModalDialog } from "@/components/ModalDialog";
import { useToast } from "@/components/ToastProvider";

export default function PurchaseOrdersPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canCreate = hasPermission("purchases.create");
  const canApprove = hasPermission("purchases.approve");
  const canCancel = hasPermission("purchases.cancel");

  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [rawMaterials, setRawMaterials] = useState<InventoryProduct[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    branch_id: "",
    supplier_id: "",
    product_id: "",
    input_unit: "KG" as InputUnit,
    quantity: "",
    unit_price_per_kg: "",
    discount_pct: "0",
    tax_pct: "0",
    expected_delivery_date: "",
    notes: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [oRes, bRes, sRes, pRes] = await Promise.all([
        apiRequest<{ purchase_orders: PurchaseOrder[] }>("/api/v1/purchases/orders"),
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ suppliers: Supplier[] }>("/api/v1/suppliers?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=raw_material&include_inactive=false"
        ),
      ]);
      setOrders(oRes.purchase_orders);
      setBranches(bRes.branches.filter((b) => b.is_active));
      setSuppliers(sRes.suppliers);
      setRawMaterials(pRes.products);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load purchase orders.");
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
      const prod = rawMaterials.find((p) => p.id === form.product_id);
      const defPkg = prod?.packagings?.find((pk) => pk.is_active)?.id;
      await apiRequest("/api/v1/purchases/orders", {
        method: "POST",
        body: {
          branch_id: form.branch_id,
          supplier_id: form.supplier_id,
          expected_delivery_date: form.expected_delivery_date || undefined,
          submit_for_approval: true,
          notes: form.notes.trim() || undefined,
          items: [
            {
              product_id: form.product_id,
              input_unit: form.input_unit,
              quantity: Number(form.quantity),
              packaging_id: form.input_unit === "BAG" ? defPkg : undefined,
              unit_price_per_kg: Number(form.unit_price_per_kg),
              discount_pct: Number(form.discount_pct || 0),
              tax_pct: Number(form.tax_pct || 0),
            },
          ],
        },
      });
      notify("success", "Purchase order created and submitted for approval.");
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to create PO.");
    } finally {
      setSaving(false);
    }
  }

  async function approvePo(id: string) {
    try {
      await apiRequest(`/api/v1/purchases/orders/${id}/approve`, { method: "POST" });
      notify("success", "Purchase order approved.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Approval failed.");
    }
  }

  async function cancelPo(id: string) {
    try {
      await apiRequest(`/api/v1/purchases/orders/${id}/cancel`, {
        method: "POST",
        body: { reason: "Cancelled by purchasing manager" },
      });
      notify("success", "Purchase order cancelled.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Cancel failed.");
    }
  }

  async function downloadPdf(po: PurchaseOrder) {
    try {
      const token = getStoredToken();
      const resp = await fetch(`${API_BASE}/api/v1/purchases/orders/${po.id}/document`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!resp.ok) throw new Error("PDF failed");
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${po.po_number}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      notify("error", "Unable to download PO PDF.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <ShoppingBag className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Purchase Orders
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Create, approve, track, and print supplier purchase orders for raw materials in KG or configured bag packaging.
          </p>
        </div>
        {canCreate && (
          <button
            type="button"
            disabled={branches.length === 0 || suppliers.length === 0 || rawMaterials.length === 0}
            onClick={() => {
              setForm({
                branch_id: branches[0]?.id || "",
                supplier_id: suppliers[0]?.id || "",
                product_id: rawMaterials[0]?.id || "",
                input_unit: "KG",
                quantity: "",
                unit_price_per_kg: "",
                discount_pct: "0",
                tax_pct: "0",
                expected_delivery_date: "",
                notes: "",
              });
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" /> New Purchase Order
          </button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading purchase orders...</div>
        ) : orders.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No purchase orders yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Purchase orders">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">PO # / Date</th>
                  <th className="px-4 py-3">Supplier &amp; Branch</th>
                  <th className="px-4 py-3">Items (Ordered / Recv)</th>
                  <th className="px-4 py-3">Total Amount</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {orders.map((po) => (
                  <tr key={po.id}>
                    <td data-label="PO #" className="px-4 py-3 font-mono text-xs">
                      <div className="font-bold text-slate-900">{po.po_number}</div>
                      <div className="text-slate-500">{po.order_date}</div>
                    </td>
                    <td data-label="Supplier" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{po.supplier_name}</div>
                      <div className="text-xs text-slate-500">{po.branch_name}</div>
                    </td>
                    <td data-label="Items" className="px-4 py-3 text-xs">
                      {(po.items || []).map((it) => (
                        <div key={it.id}>
                          {it.product_name}: <strong>{it.ordered_kg} KG</strong> (Rec: {it.received_kg} KG)
                        </div>
                      ))}
                    </td>
                    <td data-label="Total" className="px-4 py-3 font-mono text-xs font-bold text-emerald-900">
                      {po.total_amount}
                    </td>
                    <td data-label="Status" className="px-4 py-3 capitalize text-xs font-semibold">
                      {po.status.replace("_", " ")}
                    </td>
                    <td data-label="Actions" className="px-4 py-3">
                      <div className="flex justify-end gap-2">
                        <button type="button" onClick={() => void downloadPdf(po)} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700">
                          <FileDown className="h-3.5 w-3.5" aria-hidden="true" /> PDF
                        </button>
                        {canApprove && ["draft", "pending_approval"].includes(po.status) && (
                          <button type="button" onClick={() => void approvePo(po.id)} className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-2.5 py-1 text-xs font-semibold text-white">
                            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Approve
                          </button>
                        )}
                        {canCancel && ["draft", "pending_approval", "approved"].includes(po.status) && (
                          <button type="button" onClick={() => void cancelPo(po.id)} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700">
                            <XCircle className="h-3.5 w-3.5" aria-hidden="true" /> Cancel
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

      <ModalDialog open={modalOpen} title="Create Purchase Order" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="po-branch" className="mb-1 block text-sm font-medium text-slate-700">Branch *</label>
              <select id="po-branch" required value={form.branch_id} onChange={(e) => setForm({ ...form, branch_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="po-sup" className="mb-1 block text-sm font-medium text-slate-700">Supplier *</label>
              <select id="po-sup" required value={form.supplier_id} onChange={(e) => setForm({ ...form, supplier_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {suppliers.map((s) => <option key={s.id} value={s.id}>{s.company_name}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="po-prod" className="mb-1 block text-sm font-medium text-slate-700">Raw Material *</label>
              <select id="po-prod" required value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {rawMaterials.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.sku})</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="po-qty" className="mb-1 block text-sm font-medium text-slate-700">Unit &amp; Quantity *</label>
              <div className="flex gap-2">
                <select aria-label="Unit" value={form.input_unit} onChange={(e) => setForm({ ...form, input_unit: e.target.value as InputUnit })} className="min-h-11 w-1/3 rounded-lg border border-slate-300 bg-white px-2">
                  <option value="KG">KG</option>
                  <option value="BAG">BAG</option>
                </select>
                <input id="po-qty" type="text" inputMode="decimal" required placeholder="Qty" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} className="min-h-11 w-2/3 rounded-lg border border-slate-300 px-3" />
              </div>
            </div>
            <div>
              <label htmlFor="po-price" className="mb-1 block text-sm font-medium text-slate-700">Unit Price / KG *</label>
              <input id="po-price" type="text" inputMode="decimal" required value={form.unit_price_per_kg} onChange={(e) => setForm({ ...form, unit_price_per_kg: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="po-tax" className="mb-1 block text-sm font-medium text-slate-700">Discount % / Tax %</label>
              <div className="flex gap-2">
                <input aria-label="Discount percent" type="text" inputMode="decimal" value={form.discount_pct} onChange={(e) => setForm({ ...form, discount_pct: e.target.value })} className="min-h-11 w-1/2 rounded-lg border border-slate-300 px-3" />
                <input id="po-tax" aria-label="Tax percent" type="text" inputMode="decimal" value={form.tax_pct} onChange={(e) => setForm({ ...form, tax_pct: e.target.value })} className="min-h-11 w-1/2 rounded-lg border border-slate-300 px-3" />
              </div>
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setModalOpen(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700">Cancel</button>
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">{saving ? "Saving..." : "Create Purchase Order"}</button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
