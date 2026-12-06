"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, Receipt } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type { InventoryProduct } from "@/lib/inventory-types";
import type { Customer, SalesQuotation } from "@/lib/commercial-types";
import { ModalDialog } from "@/components/ModalDialog";
import { useToast } from "@/components/ToastProvider";

export default function SalesQuotationsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canCreate = hasPermission("sales.create");

  const [quotations, setQuotations] = useState<SalesQuotation[]>([]);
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
    quantity: "",
    unit_price_per_kg: "",
    valid_until: "",
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [qRes, bRes, cRes, pRes] = await Promise.all([
        apiRequest<{ quotations: SalesQuotation[] }>("/api/v1/sales/quotations"),
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ customers: Customer[] }>("/api/v1/customers?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>(
          "/api/v1/inventory/products?product_type=finished_product&include_inactive=false"
        ),
      ]);
      setQuotations(qRes.quotations);
      setBranches(bRes.branches.filter((b) => b.is_active));
      setCustomers(cRes.customers);
      setProducts(pRes.products);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load quotations.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest("/api/v1/sales/quotations", {
        method: "POST",
        body: {
          branch_id: form.branch_id,
          customer_id: form.customer_id,
          valid_until: form.valid_until || undefined,
          items: [
            {
              product_id: form.product_id,
              input_unit: "KG",
              quantity: Number(form.quantity),
              unit_price_per_kg: Number(form.unit_price_per_kg),
            },
          ],
        },
      });
      notify("success", "Sales quotation issued.");
      setModalOpen(false);
      await load();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to create quotation.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Receipt className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Sales Quotations
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Prepare price quotes for feed customers before confirming formal sales orders.
          </p>
        </div>
        {canCreate && (
          <button
            type="button"
            disabled={branches.length === 0 || customers.length === 0 || products.length === 0}
            onClick={() => {
              setForm({
                branch_id: branches[0]?.id || "",
                customer_id: customers[0]?.id || "",
                product_id: products[0]?.id || "",
                quantity: "",
                unit_price_per_kg: "",
                valid_until: "",
              });
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" /> New Quotation
          </button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : quotations.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No sales quotations yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Sales quotations">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Quotation #</th>
                  <th className="px-4 py-3">Customer &amp; Branch</th>
                  <th className="px-4 py-3">Items</th>
                  <th className="px-4 py-3">Total</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {quotations.map((q) => (
                  <tr key={q.id}>
                    <td data-label="QTN #" className="px-4 py-3 font-mono text-xs font-bold">{q.quotation_number}</td>
                    <td data-label="Customer" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{q.customer_name}</div>
                      <div className="text-xs text-slate-500">{q.branch_name}</div>
                    </td>
                    <td data-label="Items" className="px-4 py-3 text-xs">
                      {(q.items || []).map((it) => (
                        <div key={it.id}>{it.product_name}: <strong>{it.quantity_kg} KG</strong></div>
                      ))}
                    </td>
                    <td data-label="Total" className="px-4 py-3 font-mono text-xs font-bold text-emerald-900">{q.total_amount}</td>
                    <td data-label="Status" className="px-4 py-3 capitalize text-xs font-semibold">{q.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ModalDialog open={modalOpen} title="Create Sales Quotation" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="q-branch" className="mb-1 block text-sm font-medium text-slate-700">Branch *</label>
              <select id="q-branch" required value={form.branch_id} onChange={(e) => setForm({ ...form, branch_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="q-cust" className="mb-1 block text-sm font-medium text-slate-700">Customer *</label>
              <select id="q-cust" required value={form.customer_id} onChange={(e) => setForm({ ...form, customer_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {customers.map((c) => <option key={c.id} value={c.id}>{c.business_name}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="q-prod" className="mb-1 block text-sm font-medium text-slate-700">Finished Feed *</label>
              <select id="q-prod" required value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                {products.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.sku})</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="q-qty" className="mb-1 block text-sm font-medium text-slate-700">Quantity (KG) *</label>
              <input id="q-qty" type="text" inputMode="decimal" required value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="q-price" className="mb-1 block text-sm font-medium text-slate-700">Unit Price / KG *</label>
              <input id="q-price" type="text" inputMode="decimal" required value={form.unit_price_per_kg} onChange={(e) => setForm({ ...form, unit_price_per_kg: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="q-valid" className="mb-1 block text-sm font-medium text-slate-700">Valid Until</label>
              <input id="q-valid" type="date" value={form.valid_until} onChange={(e) => setForm({ ...form, valid_until: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setModalOpen(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700">Cancel</button>
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">{saving ? "Saving..." : "Create Quotation"}</button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
