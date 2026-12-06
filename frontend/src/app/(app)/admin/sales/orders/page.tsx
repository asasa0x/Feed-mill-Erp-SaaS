"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FileDown, Plus, ShoppingCart, XCircle } from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type { InputUnit, InventoryProduct } from "@/lib/inventory-types";
import type { Customer, SalesOrder } from "@/lib/commercial-types";
import { ModalDialog } from "@/components/ModalDialog";
import { useToast } from "@/components/ToastProvider";

export default function SalesOrdersPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canCreate = hasPermission("sales.create");
  const canApprove = hasPermission("sales.approve");
  const canCancel = hasPermission("sales.cancel");

  const [orders, setOrders] = useState<SalesOrder[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    branch_id: "",
    customer_id: "",
    product_id: "",
    input_unit: "BAG" as InputUnit,
    packaging_id: "",
    quantity: "",
    unit_price_per_kg: "",
    discount_pct: "0",
    tax_pct: "0",
    delivery_address: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [oRes, bRes, cRes, pRes] = await Promise.all([
        apiRequest<{ sales_orders: SalesOrder[] }>("/api/v1/sales/orders"),
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ customers: Customer[] }>("/api/v1/customers?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=finished_product&include_inactive=false"
        ),
      ]);
      setOrders(oRes.sales_orders);
      setBranches(bRes.branches.filter((b) => b.is_active));
      setCustomers(cRes.customers);
      setProducts(pRes.products);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load sales orders.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selProd = products.find((p) => p.id === form.product_id);
  const pkgs = (selProd?.packagings || []).filter((pk) => pk.is_active);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest("/api/v1/sales/orders", {
        method: "POST",
        body: {
          branch_id: form.branch_id,
          customer_id: form.customer_id,
          delivery_address: form.delivery_address.trim() || undefined,
          submit_for_approval: true,
          items: [
            {
              product_id: form.product_id,
              input_unit: form.input_unit,
              quantity: Number(form.quantity),
              packaging_id: form.input_unit === "BAG" ? form.packaging_id || pkgs[0]?.id : undefined,
              unit_price_per_kg: Number(form.unit_price_per_kg),
              discount_pct: Number(form.discount_pct || 0),
              tax_pct: Number(form.tax_pct || 0),
            },
          ],
        },
      });
      notify("success", "Sales order created.");
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to create sales order.");
    } finally {
      setSaving(false);
    }
  }

  async function confirmSo(id: string) {
    try {
      await apiRequest(`/api/v1/sales/orders/${id}/confirm`, { method: "POST" });
      notify("success", "Sales order confirmed for warehouse fulfillment.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Confirmation failed.");
    }
  }

  async function cancelSo(id: string) {
    try {
      await apiRequest(`/api/v1/sales/orders/${id}/cancel`, {
        method: "POST",
        body: { reason: "Cancelled by sales manager" },
      });
      notify("success", "Sales order cancelled.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Cancel failed.");
    }
  }

  async function downloadPdf(so: SalesOrder) {
    try {
      const token = getStoredToken();
      const resp = await fetch(`${API_BASE}/api/v1/sales/orders/${so.id}/document`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!resp.ok) throw new Error("PDF failed");
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${so.so_number}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      notify("error", "Unable to download SO PDF.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <ShoppingCart className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Sales Orders
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Create, confirm, track, and download PDF sales orders for finished feed products in KG or configured bag sizes.
          </p>
        </div>
        {canCreate && (
          <button
            type="button"
            disabled={branches.length === 0 || customers.length === 0 || products.length === 0}
            onClick={() => {
              const firstP = products[0];
              const firstPkg = firstP?.packagings?.find((pk) => pk.is_active)?.id || "";
              setForm({
                branch_id: branches[0]?.id || "",
                customer_id: customers[0]?.id || "",
                product_id: firstP?.id || "",
                input_unit: firstPkg ? "BAG" : "KG",
                packaging_id: firstPkg,
                quantity: "",
                unit_price_per_kg: "",
                discount_pct: "0",
                tax_pct: "0",
                delivery_address: "",
              });
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" /> New Sales Order
          </button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading sales orders...</div>
        ) : orders.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No sales orders yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Sales orders">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">SO # / Date</th>
                  <th className="px-4 py-3">Customer &amp; Branch</th>
                  <th className="px-4 py-3">Items (Ordered / Sent)</th>
                  <th className="px-4 py-3">Total Amount</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {orders.map((so) => (
                  <tr key={so.id}>
                    <td data-label="SO #" className="px-4 py-3 font-mono text-xs">
                      <div className="font-bold text-slate-900">{so.so_number}</div>
                      <div className="text-slate-500">{so.order_date}</div>
                    </td>
                    <td data-label="Customer" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{so.customer_name}</div>
                      <div className="text-xs text-slate-500">{so.branch_name}</div>
                    </td>
                    <td data-label="Items" className="px-4 py-3 text-xs">
                      {(so.items || []).map((it) => (
                        <div key={it.id}>
                          {it.product_name}: <strong>{it.ordered_kg} KG</strong> (Sent: {it.dispatched_kg} KG)
                        </div>
                      ))}
                    </td>
                    <td data-label="Total" className="px-4 py-3 font-mono text-xs font-bold text-emerald-900">{so.total_amount}</td>
                    <td data-label="Status" className="px-4 py-3 capitalize text-xs font-semibold">{so.status.replace("_", " ")}</td>
                    <td data-label="Actions" className="px-4 py-3">
                      <div className="flex justify-end gap-2">
                        <button type="button" onClick={() => void downloadPdf(so)} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700">
                          <FileDown className="h-3.5 w-3.5" aria-hidden="true" /> PDF
                        </button>
                        {canApprove && ["draft", "pending_approval"].includes(so.status) && (
                          <button type="button" onClick={() => void confirmSo(so.id)} className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-2.5 py-1 text-xs font-semibold text-white">
                            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Confirm
                          </button>
                        )}
                        {canCancel && ["draft", "pending_approval", "confirmed"].includes(so.status) && (
                          <button type="button" onClick={() => void cancelSo(so.id)} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700">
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

      <ModalDialog open={modalOpen} title="Create Sales Order" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="so-branch" className="mb-1 block text-sm font-medium text-slate-700">Branch *</label>
              <select id="so-branch" required value={form.branch_id} onChange={(e) => setForm({ ...form, branch_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="so-cust" className="mb-1 block text-sm font-medium text-slate-700">Customer *</label>
              <select id="so-cust" required value={form.customer_id} onChange={(e) => setForm({ ...form, customer_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {customers.map((c) => <option key={c.id} value={c.id}>{c.business_name}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="so-prod" className="mb-1 block text-sm font-medium text-slate-700">Finished Feed *</label>
              <select id="so-prod" required value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value, packaging_id: "" })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {products.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.sku})</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="so-qty" className="mb-1 block text-sm font-medium text-slate-700">Unit &amp; Quantity *</label>
              <div className="flex gap-2">
                <select aria-label="Unit" value={form.input_unit} onChange={(e) => setForm({ ...form, input_unit: e.target.value as InputUnit })} className="min-h-11 w-1/3 rounded-lg border border-slate-300 bg-white px-2">
                  <option value="BAG" disabled={pkgs.length === 0}>BAG</option>
                  <option value="KG">KG</option>
                </select>
                <input id="so-qty" type="text" inputMode="decimal" required placeholder="Qty" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} className="min-h-11 w-2/3 rounded-lg border border-slate-300 px-3" />
              </div>
            </div>
            <div>
              <label htmlFor="so-price" className="mb-1 block text-sm font-medium text-slate-700">Unit Price / KG *</label>
              <input id="so-price" type="text" inputMode="decimal" required value={form.unit_price_per_kg} onChange={(e) => setForm({ ...form, unit_price_per_kg: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="so-tax" className="mb-1 block text-sm font-medium text-slate-700">Discount % / Tax %</label>
              <div className="flex gap-2">
                <input aria-label="Discount percent" type="text" inputMode="decimal" value={form.discount_pct} onChange={(e) => setForm({ ...form, discount_pct: e.target.value })} className="min-h-11 w-1/2 rounded-lg border border-slate-300 px-3" />
                <input id="so-tax" aria-label="Tax percent" type="text" inputMode="decimal" value={form.tax_pct} onChange={(e) => setForm({ ...form, tax_pct: e.target.value })} className="min-h-11 w-1/2 rounded-lg border border-slate-300 px-3" />
              </div>
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setModalOpen(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700">Cancel</button>
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">{saving ? "Saving..." : "Create Sales Order"}</button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
