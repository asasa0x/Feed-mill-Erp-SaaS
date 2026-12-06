"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Edit2, Layers, Plus, Power } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { ProductCategory, ProductType } from "@/lib/inventory-types";
import { StatusBadge } from "@/components/StatusBadge";
import { ModalDialog } from "@/components/ModalDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

export default function ProductCategoriesPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canManage = hasPermission("inventory.manage_products");

  const [categories, setCategories] = useState<ProductCategory[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ProductCategory | null>(null);
  const [form, setForm] = useState({
    name: "",
    code: "",
    product_type: "raw_material" as ProductType,
    description: "",
  });
  const [saving, setSaving] = useState(false);
  const [confirmTarget, setConfirmTarget] = useState<ProductCategory | null>(null);

  const loadCategories = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiRequest<{ categories: ProductCategory[] }>(
        "/api/v1/inventory/categories"
      );
      setCategories(res.categories);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load categories.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadCategories();
  }, [loadCategories]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      if (editing) {
        await apiRequest(`/api/v1/inventory/categories/${editing.id}`, {
          method: "PATCH",
          body: {
            name: form.name.trim(),
            code: form.code.trim(),
            description: form.description.trim() || undefined,
          },
        });
        notify("success", "Category updated.");
      } else {
        await apiRequest("/api/v1/inventory/categories", {
          method: "POST",
          body: {
            name: form.name.trim(),
            code: form.code.trim(),
            product_type: form.product_type,
            description: form.description.trim() || undefined,
          },
        });
        notify("success", "Category created.");
      }
      setModalOpen(false);
      await loadCategories();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to save category.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDeactivate() {
    if (!confirmTarget) return;
    try {
      await apiRequest(`/api/v1/inventory/categories/${confirmTarget.id}`, {
        method: "PATCH",
        body: { is_active: !confirmTarget.is_active },
      });
      notify("success", "Category status updated.");
      setConfirmTarget(null);
      await loadCategories();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to update category.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Product Categories
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Configure organization-owned categories for Raw Materials and Finished Feed Products.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            onClick={() => {
              setEditing(null);
              setForm({ name: "", code: "", product_type: "raw_material", description: "" });
              setModalOpen(true);
            }}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New Category
          </button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading categories...</div>
        ) : categories.length === 0 ? (
          <div className="p-10 text-center">
            <Layers className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
            <p className="mt-2 text-sm text-slate-500">No product categories configured yet.</p>
          </div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Product categories">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Category Name</th>
                  <th className="px-4 py-3">Code</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Products</th>
                  <th className="px-4 py-3">Status</th>
                  {canManage && <th className="px-4 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {categories.map((c) => (
                  <tr key={c.id}>
                    <td data-label="Category" className="px-4 py-3 font-medium text-slate-900">
                      {c.name}
                    </td>
                    <td data-label="Code" className="px-4 py-3 font-mono text-xs text-slate-700">
                      {c.code}
                    </td>
                    <td data-label="Type" className="px-4 py-3 capitalize text-slate-600">
                      {c.product_type.replace("_", " ")}
                    </td>
                    <td data-label="Products" className="px-4 py-3 text-slate-700">
                      {c.product_count ?? 0}
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <StatusBadge active={c.is_active} />
                    </td>
                    {canManage && (
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              setEditing(c);
                              setForm({
                                name: c.name,
                                code: c.code,
                                product_type: c.product_type,
                                description: c.description || "",
                              });
                              setModalOpen(true);
                            }}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700"
                          >
                            <Edit2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmTarget(c)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700"
                          >
                            <Power className="h-3.5 w-3.5" aria-hidden="true" />
                            {c.is_active ? "Deactivate" : "Activate"}
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ModalDialog
        open={modalOpen}
        title={editing ? "Edit Category" : "Create Product Category"}
        onClose={() => setModalOpen(false)}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          {!editing && (
            <div>
              <label htmlFor="cat-type" className="mb-1 block text-sm font-medium text-slate-700">
                Catalog Section *
              </label>
              <select
                id="cat-type"
                value={form.product_type}
                onChange={(e) =>
                  setForm({ ...form, product_type: e.target.value as ProductType })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="raw_material">Raw Material</option>
                <option value="finished_product">Finished Feed Product</option>
              </select>
            </div>
          )}
          <div>
            <label htmlFor="cat-name" className="mb-1 block text-sm font-medium text-slate-700">
              Category Name *
            </label>
            <input
              id="cat-name"
              required
              minLength={2}
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder="Grains & Cereals"
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
            />
          </div>
          <div>
            <label htmlFor="cat-code" className="mb-1 block text-sm font-medium text-slate-700">
              Category Code *
            </label>
            <input
              id="cat-code"
              required
              minLength={2}
              value={form.code}
              onChange={(e) => setForm({ ...form, code: e.target.value })}
              placeholder="GRN"
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono uppercase"
            />
          </div>
          <div>
            <label htmlFor="cat-desc" className="mb-1 block text-sm font-medium text-slate-700">
              Description
            </label>
            <textarea
              id="cat-desc"
              rows={2}
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              className="w-full rounded-lg border border-slate-300 p-3"
            />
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
              {saving ? "Saving..." : "Save Category"}
            </button>
          </div>
        </form>
      </ModalDialog>

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        title="Change category status?"
        description={`Confirm status change for "${confirmTarget?.name}".`}
        confirmLabel={confirmTarget?.is_active ? "Deactivate" : "Activate"}
        destructive={Boolean(confirmTarget?.is_active)}
        onConfirm={() => void handleDeactivate()}
        onCancel={() => setConfirmTarget(null)}
      />
    </div>
  );
}
