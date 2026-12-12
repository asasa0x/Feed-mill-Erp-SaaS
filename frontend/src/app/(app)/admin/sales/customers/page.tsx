"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Eye, Pencil, Plus, Power, Search, UserCheck } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Customer, PaginationMeta } from "@/lib/commercial-types";
import { ModalDialog } from "@/components/ModalDialog";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/ToastProvider";

export default function CustomersPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canManage = hasPermission("customers.manage");

  const [customers, setCustomers] = useState<Customer[]>([]);
  const [pagination, setPagination] = useState<PaginationMeta | null>(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    business_name: "",
    contact_person: "",
    phone: "",
    email: "",
    city: "",
    delivery_address: "",
    category: "poultry_farm",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "25" });
      if (search.trim()) qs.set("search", search.trim());
      if (category) qs.set("category", category);
      const res = await apiRequest<{ customers: Customer[]; pagination: PaginationMeta }>(
        `/api/v1/customers?${qs.toString()}`
      );
      setCustomers(res.customers);
      setPagination(res.pagination);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load customers.");
    } finally {
      setLoading(false);
    }
  }, [page, search, category, notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  function openEdit(c: Customer) {
    setEditingId(c.id);
    setForm({
      business_name: c.business_name || "",
      contact_person: c.contact_person || "",
      phone: c.phone || "",
      email: c.email || "",
      city: c.city || "",
      delivery_address: c.delivery_address || "",
      category: c.category || "poultry_farm",
    });
    setModalOpen(true);
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        business_name: form.business_name.trim(),
        contact_person: form.contact_person.trim() || undefined,
        phone: form.phone.trim() || undefined,
        email: form.email.trim() || undefined,
        city: form.city.trim() || undefined,
        delivery_address: form.delivery_address.trim() || undefined,
        category: form.category,
      };
      if (editingId) {
        await apiRequest(`/api/v1/customers/${editingId}`, { method: "PATCH", body: payload });
        notify("success", `Customer "${form.business_name}" updated.`);
      } else {
        await apiRequest("/api/v1/customers", { method: "POST", body: payload });
        notify("success", `Customer "${form.business_name}" registered.`);
      }
      setEditingId(null);
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to save customer.");
    } finally {
      setSaving(false);
    }
  }

  async function toggleStatus(c: Customer) {
    try {
      await apiRequest(`/api/v1/customers/${c.id}`, {
        method: "PATCH",
        body: { is_active: !c.is_active },
      });
      notify("success", "Customer status updated.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Update failed.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <UserCheck className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Customer Management
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage poultry farms, dairy farms, dealers, and distributors with delivery details and order history.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            onClick={() => {
              setEditingId(null);
              setForm({ business_name: "", contact_person: "", phone: "", email: "", city: "", delivery_address: "", category: "poultry_farm" });
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
          >
            <Plus className="h-4 w-4" aria-hidden="true" /> Add Customer
          </button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="relative min-w-56 flex-1">
          <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" aria-hidden="true" />
          <input type="search" aria-label="Search customers" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search by business name, code, city..." className="min-h-10 w-full rounded-lg border border-slate-300 pl-9 pr-3 text-sm" />
        </div>
        <select aria-label="Filter by category" value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }} className="min-h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm">
          <option value="">All Categories</option>
          <option value="poultry_farm">Poultry Farm</option>
          <option value="dairy_farm">Dairy Farm</option>
          <option value="distributor">Distributor</option>
          <option value="dealer">Dealer</option>
          <option value="direct_farmer">Direct Farmer</option>
        </select>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading customers...</div>
        ) : customers.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No customers registered yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Customers directory">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Business / Code</th>
                  <th className="px-4 py-3">Contact &amp; City</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Orders</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {customers.map((c) => (
                  <tr key={c.id}>
                    <td data-label="Business" className="px-4 py-3">
                      <div className="font-semibold text-slate-900">{c.business_name}</div>
                      <div className="font-mono text-xs text-slate-500">{c.customer_code}</div>
                    </td>
                    <td data-label="Contact" className="px-4 py-3 text-xs text-slate-600">
                      <div>{c.contact_person || "—"} {c.phone ? `· ${c.phone}` : ""}</div>
                      <div>{c.city || ""}</div>
                    </td>
                    <td data-label="Category" className="px-4 py-3 capitalize text-xs">{c.category.replace("_", " ")}</td>
                    <td data-label="Orders" className="px-4 py-3 font-mono text-xs">{c.order_count ?? 0}</td>
                    <td data-label="Status" className="px-4 py-3"><StatusBadge active={c.is_active} /></td>
                    <td data-label="Actions" className="px-4 py-3">
                      <div className="flex justify-end gap-2">
                        <Link href={`/admin/sales/customers/${c.id}`} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700">
                          <Eye className="h-3.5 w-3.5" aria-hidden="true" /> Details
                        </Link>
                        {canManage && (
                          <>
                            <button type="button" onClick={() => openEdit(c)} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700">
                              <Pencil className="h-3.5 w-3.5" aria-hidden="true" /> Edit
                            </button>
                            <button type="button" onClick={() => void toggleStatus(c)} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700">
                              <Power className="h-3.5 w-3.5" aria-hidden="true" /> {c.is_active ? "Deactivate" : "Activate"}
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pagination && pagination.total_pages > 1 && (
          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-xs">
            <span>Page {pagination.page} of {pagination.total_pages}</span>
            <div className="flex gap-2">
              <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)} className="rounded border px-3 py-1 disabled:opacity-40">Previous</button>
              <button type="button" disabled={page >= pagination.total_pages} onClick={() => setPage(page + 1)} className="rounded border px-3 py-1 disabled:opacity-40">Next</button>
            </div>
          </div>
        )}
      </div>

      <ModalDialog open={modalOpen} title={editingId ? "Edit Customer" : "Register Customer"} onClose={() => { setEditingId(null); setModalOpen(false); }}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label htmlFor="cust-name" className="mb-1 block text-sm font-medium text-slate-700">Business / Farm Name *</label>
              <input id="cust-name" required value={form.business_name} onChange={(e) => setForm({ ...form, business_name: e.target.value })} placeholder="Al-Noor Poultry Farm" className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="cust-contact" className="mb-1 block text-sm font-medium text-slate-700">Contact Person</label>
              <input id="cust-contact" value={form.contact_person} onChange={(e) => setForm({ ...form, contact_person: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="cust-phone" className="mb-1 block text-sm font-medium text-slate-700">Phone</label>
              <input id="cust-phone" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="cust-city" className="mb-1 block text-sm font-medium text-slate-700">City</label>
              <input id="cust-city" value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="cust-cat" className="mb-1 block text-sm font-medium text-slate-700">Category</label>
              <select id="cust-cat" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                <option value="poultry_farm">Poultry Farm</option>
                <option value="dairy_farm">Dairy Farm</option>
                <option value="distributor">Distributor</option>
                <option value="dealer">Dealer</option>
                <option value="direct_farmer">Direct Farmer</option>
                <option value="retailer">Retailer</option>
                <option value="other">Other</option>
              </select>
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="cust-email" className="mb-1 block text-sm font-medium text-slate-700">Email</label>
              <input id="cust-email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="cust-addr" className="mb-1 block text-sm font-medium text-slate-700">Delivery Address</label>
              <input id="cust-addr" value={form.delivery_address} onChange={(e) => setForm({ ...form, delivery_address: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setModalOpen(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700">Cancel</button>
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">{saving ? "Saving..." : "Save Customer"}</button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
