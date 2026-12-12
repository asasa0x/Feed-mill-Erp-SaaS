"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Eye, Pencil, Plus, Power, Search, Truck } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { PaginationMeta, Supplier } from "@/lib/commercial-types";
import { ModalDialog } from "@/components/ModalDialog";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/ToastProvider";

export default function SuppliersPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canManage = hasPermission("suppliers.manage");

  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [pagination, setPagination] = useState<PaginationMeta | null>(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    company_name: "",
    supplier_code: "",
    contact_person: "",
    phone: "",
    email: "",
    city: "",
    ntn_number: "",
    registration_number: "",
    category: "raw_materials",
    payment_terms_days: "0",
    address: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "25" });
      if (search.trim()) qs.set("search", search.trim());
      if (category) qs.set("category", category);
      const res = await apiRequest<{ suppliers: Supplier[]; pagination: PaginationMeta }>(
        `/api/v1/suppliers?${qs.toString()}`
      );
      setSuppliers(res.suppliers);
      setPagination(res.pagination);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load suppliers.");
    } finally {
      setLoading(false);
    }
  }, [page, search, category, notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  function openEdit(s: Supplier) {
    setEditingId(s.id);
    setForm({
      company_name: s.company_name || "",
      supplier_code: s.supplier_code || "",
      contact_person: s.contact_person || "",
      phone: s.phone || "",
      email: s.email || "",
      city: s.city || "",
      ntn_number: s.ntn_number || "",
      registration_number: s.registration_number || "",
      category: s.category || "raw_materials",
      payment_terms_days: String(s.payment_terms_days ?? 0),
      address: s.address || "",
    });
    setModalOpen(true);
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        company_name: form.company_name.trim(),
        supplier_code: form.supplier_code.trim() || undefined,
        contact_person: form.contact_person.trim() || undefined,
        phone: form.phone.trim() || undefined,
        email: form.email.trim() || undefined,
        city: form.city.trim() || undefined,
        ntn_number: form.ntn_number.trim() || undefined,
        registration_number: form.registration_number.trim() || undefined,
        category: form.category,
        payment_terms_days: Number(form.payment_terms_days || 0),
        address: form.address.trim() || undefined,
      };
      if (editingId) {
        await apiRequest(`/api/v1/suppliers/${editingId}`, { method: "PATCH", body: payload });
        notify("success", `Supplier "${form.company_name}" updated.`);
      } else {
        await apiRequest("/api/v1/suppliers", { method: "POST", body: payload });
        notify("success", `Supplier "${form.company_name}" registered.`);
      }
      setEditingId(null);
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to save supplier.");
    } finally {
      setSaving(false);
    }
  }

  async function toggleStatus(sup: Supplier) {
    try {
      await apiRequest(`/api/v1/suppliers/${sup.id}`, {
        method: "PATCH",
        body: { is_active: !sup.is_active },
      });
      notify("success", "Supplier status updated.");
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
            <Truck className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Supplier Management
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage raw material, packaging, and premix vendors with NTN/registration details and purchase history.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            onClick={() => {
              setForm({
                company_name: "",
                supplier_code: "",
                contact_person: "",
                phone: "",
                email: "",
                city: "",
                ntn_number: "",
                registration_number: "",
                category: "raw_materials",
                payment_terms_days: "0",
                address: "",
              });
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add Supplier
          </button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="relative min-w-56 flex-1">
          <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" aria-hidden="true" />
          <input
            type="search"
            aria-label="Search suppliers"
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }}
            placeholder="Search by company, code, contact, or NTN..."
            className="min-h-10 w-full rounded-lg border border-slate-300 pl-9 pr-3 text-sm"
          />
        </div>
        <select aria-label="Filter by category" value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }} className="min-h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm">
          <option value="">All Categories</option>
          <option value="raw_materials">Raw Materials</option>
          <option value="packaging">Packaging</option>
          <option value="premix_additives">Premix &amp; Additives</option>
          <option value="logistics">Logistics</option>
          <option value="general">General</option>
        </select>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading suppliers...</div>
        ) : suppliers.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No suppliers registered yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Suppliers directory">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Company / Code</th>
                  <th className="px-4 py-3">Contact</th>
                  <th className="px-4 py-3">Category / NTN</th>
                  <th className="px-4 py-3">POs</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {suppliers.map((s) => (
                  <tr key={s.id}>
                    <td data-label="Company" className="px-4 py-3">
                      <div className="font-semibold text-slate-900">{s.company_name}</div>
                      <div className="font-mono text-xs text-slate-500">{s.supplier_code}</div>
                    </td>
                    <td data-label="Contact" className="px-4 py-3 text-xs text-slate-600">
                      <div>{s.contact_person || "—"}</div>
                      <div>{s.phone || s.email || ""}</div>
                    </td>
                    <td data-label="Category" className="px-4 py-3 text-xs">
                      <div className="capitalize text-slate-800">{s.category.replace("_", " ")}</div>
                      <div className="font-mono text-slate-500">{s.ntn_number || "No NTN"}</div>
                    </td>
                    <td data-label="POs" className="px-4 py-3 font-mono text-xs">{s.order_count ?? 0}</td>
                    <td data-label="Status" className="px-4 py-3"><StatusBadge active={s.is_active} /></td>
                    <td data-label="Actions" className="px-4 py-3">
                      <div className="flex justify-end gap-2">
                        <Link href={`/admin/purchases/suppliers/${s.id}`} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700">
                          <Eye className="h-3.5 w-3.5" aria-hidden="true" /> Details
                        </Link>
                        {canManage && (
                          <>
                            <button type="button" onClick={() => openEdit(s)} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700">
                              <Pencil className="h-3.5 w-3.5" aria-hidden="true" /> Edit
                            </button>
                            <button type="button" onClick={() => void toggleStatus(s)} className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700">
                              <Power className="h-3.5 w-3.5" aria-hidden="true" /> {s.is_active ? "Deactivate" : "Activate"}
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
            <span>Page {pagination.page} of {pagination.total_pages} ({pagination.total} total)</span>
            <div className="flex gap-2">
              <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)} className="rounded border px-3 py-1 disabled:opacity-40">Previous</button>
              <button type="button" disabled={page >= pagination.total_pages} onClick={() => setPage(page + 1)} className="rounded border px-3 py-1 disabled:opacity-40">Next</button>
            </div>
          </div>
        )}
      </div>

      <ModalDialog open={modalOpen} title={editingId ? "Edit Supplier" : "Register Supplier"} onClose={() => { setEditingId(null); setModalOpen(false); }}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label htmlFor="sup-name" className="mb-1 block text-sm font-medium text-slate-700">Company Name *</label>
              <input id="sup-name" required value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} placeholder="Punjab Grain Traders" className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="sup-contact" className="mb-1 block text-sm font-medium text-slate-700">Contact Person</label>
              <input id="sup-contact" value={form.contact_person} onChange={(e) => setForm({ ...form, contact_person: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="sup-phone" className="mb-1 block text-sm font-medium text-slate-700">Phone</label>
              <input id="sup-phone" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="sup-ntn" className="mb-1 block text-sm font-medium text-slate-700">NTN / Reg #</label>
              <input id="sup-ntn" value={form.ntn_number} onChange={(e) => setForm({ ...form, ntn_number: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono" />
            </div>
            <div>
              <label htmlFor="sup-cat" className="mb-1 block text-sm font-medium text-slate-700">Category</label>
              <select id="sup-cat" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                <option value="raw_materials">Raw Materials</option>
                <option value="packaging">Packaging</option>
                <option value="premix_additives">Premix &amp; Additives</option>
                <option value="logistics">Logistics</option>
                <option value="equipment">Equipment</option>
                <option value="general">General</option>
              </select>
            </div>
            <div>
              <label htmlFor="sup-email" className="mb-1 block text-sm font-medium text-slate-700">Email</label>
              <input id="sup-email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="sup-city" className="mb-1 block text-sm font-medium text-slate-700">City</label>
              <input id="sup-city" value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="sup-addr" className="mb-1 block text-sm font-medium text-slate-700">Address</label>
              <input id="sup-addr" value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setModalOpen(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700">Cancel</button>
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">{saving ? "Saving..." : "Save Supplier"}</button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
