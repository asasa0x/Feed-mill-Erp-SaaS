"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Edit2, Package, Plus, Power, Scale, Search } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  InventoryProduct,
  ProductCategory,
  ProductType,
} from "@/lib/inventory-types";
import { StatusBadge } from "@/components/StatusBadge";
import { ModalDialog } from "@/components/ModalDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

interface ProductCatalogViewProps {
  productType: ProductType;
  title: string;
  subtitle: string;
}

export function ProductCatalogView({
  productType,
  title,
  subtitle,
}: ProductCatalogViewProps) {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canManage = hasPermission("inventory.manage_products");

  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [categories, setCategories] = useState<ProductCategory[]>([]);
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<InventoryProduct | null>(null);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    category_id: "",
    sku: "",
    name: "",
    feed_type: "",
    description: "",
    default_unit_code: "KG" as "KG" | "BAG",
    default_bag_weight_kg: "50",
    min_stock_kg: "0",
    max_stock_kg: "",
    reorder_level_kg: "500",
    allow_loose_kg: true,
    extra_bag_weights: "25, 40, 50",
  });

  const [pkgProduct, setPkgProduct] = useState<InventoryProduct | null>(null);
  const [newPkgLabel, setNewPkgLabel] = useState("");
  const [newPkgKg, setNewPkgKg] = useState("");
  const [pkgSaving, setPkgSaving] = useState(false);

  const [confirmTarget, setConfirmTarget] = useState<InventoryProduct | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ product_type: productType });
      if (categoryFilter) qs.set("category_id", categoryFilter);
      if (search.trim()) qs.set("search", search.trim());

      const [pRes, cRes] = await Promise.all([
        apiRequest<{ products: InventoryProduct[] }>(
          `/api/v1/inventory/products?${qs.toString()}`
        ),
        apiRequest<{ categories: ProductCategory[] }>(
          `/api/v1/inventory/categories?product_type=${productType}`
        ),
      ]);
      setProducts(pRes.products);
      setCategories(cRes.categories);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load products.");
    } finally {
      setLoading(false);
    }
  }, [productType, categoryFilter, search]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  function openCreate() {
    const firstActiveCat = categories.find((c) => c.is_active);
    setEditing(null);
    setForm({
      category_id: firstActiveCat?.id || "",
      sku: "",
      name: "",
      feed_type: productType === "finished_product" ? "Broiler Starter" : "",
      description: "",
      default_unit_code: productType === "finished_product" ? "BAG" : "KG",
      default_bag_weight_kg: "50",
      min_stock_kg: "0",
      max_stock_kg: "",
      reorder_level_kg: "500",
      allow_loose_kg: true,
      extra_bag_weights: productType === "finished_product" ? "25, 40, 50" : "50",
    });
    setModalOpen(true);
  }

  function openEdit(p: InventoryProduct) {
    setEditing(p);
    setForm({
      category_id: p.category_id,
      sku: p.sku,
      name: p.name,
      feed_type: p.feed_type || "",
      description: p.description || "",
      default_unit_code: p.default_unit_code,
      default_bag_weight_kg: p.default_bag_weight_kg || "",
      min_stock_kg: p.min_stock_kg || "0",
      max_stock_kg: p.max_stock_kg || "",
      reorder_level_kg: p.reorder_level_kg || "0",
      allow_loose_kg: p.allow_loose_kg,
      extra_bag_weights: "",
    });
    setModalOpen(true);
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      if (editing) {
        await apiRequest(`/api/v1/inventory/products/${editing.id}`, {
          method: "PATCH",
          body: {
            category_id: form.category_id,
            sku: form.sku.trim() || undefined,
            name: form.name.trim(),
            feed_type:
              productType === "finished_product"
                ? form.feed_type.trim() || undefined
                : undefined,
            description: form.description.trim() || undefined,
            default_unit_code: form.default_unit_code,
            default_bag_weight_kg: form.default_bag_weight_kg
              ? Number(form.default_bag_weight_kg)
              : undefined,
            min_stock_kg: Number(form.min_stock_kg || 0),
            max_stock_kg: form.max_stock_kg
              ? Number(form.max_stock_kg)
              : undefined,
            reorder_level_kg: Number(form.reorder_level_kg || 0),
            allow_loose_kg: form.allow_loose_kg,
          },
        });
        notify("success", `Product "${form.name}" updated.`);
      } else {
        const parsedWeights = form.extra_bag_weights
          .split(",")
          .map((s) => Number(s.trim()))
          .filter((n) => Number.isFinite(n) && n > 0);
        const defaultW = Number(form.default_bag_weight_kg || 0);
        const packagings = parsedWeights.map((w, idx) => ({
          label: `${w} KG Bag`,
          kg_per_bag: w,
          is_default: defaultW > 0 ? w === defaultW : idx === 0,
        }));

        await apiRequest("/api/v1/inventory/products", {
          method: "POST",
          body: {
            category_id: form.category_id,
            product_type: productType,
            sku: form.sku.trim() || undefined,
            name: form.name.trim(),
            feed_type:
              productType === "finished_product"
                ? form.feed_type.trim() || undefined
                : undefined,
            description: form.description.trim() || undefined,
            default_unit_code: form.default_unit_code,
            default_bag_weight_kg: defaultW > 0 ? defaultW : undefined,
            min_stock_kg: Number(form.min_stock_kg || 0),
            max_stock_kg: form.max_stock_kg
              ? Number(form.max_stock_kg)
              : undefined,
            reorder_level_kg: Number(form.reorder_level_kg || 0),
            allow_loose_kg: form.allow_loose_kg,
            packagings,
          },
        });
        notify("success", `Product "${form.name}" created.`);
      }
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify(
        "error",
        err instanceof ApiError ? err.message : "Failed to save product."
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleAddPackaging(e: React.FormEvent) {
    e.preventDefault();
    if (!pkgProduct) return;
    setPkgSaving(true);
    try {
      await apiRequest(`/api/v1/inventory/products/${pkgProduct.id}/packagings`, {
        method: "POST",
        body: {
          label: newPkgLabel.trim() || `${newPkgKg} KG Bag`,
          kg_per_bag: Number(newPkgKg),
          is_default: (pkgProduct.packagings || []).length === 0,
        },
      });
      notify("success", "Packaging configuration added.");
      setNewPkgLabel("");
      setNewPkgKg("");
      await loadData();
      setPkgProduct(null);
    } catch (err) {
      notify(
        "error",
        err instanceof ApiError ? err.message : "Failed to add packaging."
      );
    } finally {
      setPkgSaving(false);
    }
  }

  async function handleToggleActive() {
    if (!confirmTarget) return;
    setConfirmBusy(true);
    try {
      const action = confirmTarget.is_active ? "deactivate" : "activate";
      await apiRequest(
        `/api/v1/inventory/products/${confirmTarget.id}/${action}`,
        { method: "POST" }
      );
      notify(
        "success",
        `Product "${confirmTarget.name}" ${
          confirmTarget.is_active ? "deactivated" : "activated"
        }.`
      );
      setConfirmTarget(null);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Action failed.");
    } finally {
      setConfirmBusy(false);
    }
  }

  const activeCategories = categories.filter((c) => c.is_active);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            {title}
          </h1>
          <p className="mt-1 text-sm text-slate-600">{subtitle}</p>
        </div>
        {canManage && (
          <button
            type="button"
            onClick={openCreate}
            disabled={activeCategories.length === 0}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add {productType === "raw_material" ? "Raw Material" : "Finished Product"}
          </button>
        )}
      </div>

      {activeCategories.length === 0 && !loading && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
          Create at least one active{" "}
          <strong>
            {productType === "raw_material" ? "Raw Material" : "Finished Product"}
          </strong>{" "}
          category in <strong>Product Categories</strong> before adding products.
        </div>
      )}

      {/* Search & Filter */}
      <search className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="relative min-w-56 flex-1">
          <Search
            className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-400"
            aria-hidden="true"
          />
          <input
            type="search"
            aria-label="Search products"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name, SKU, or feed type..."
            className="min-h-11 w-full rounded-lg border border-slate-300 pl-9 pr-3 text-sm"
          />
        </div>
        <select
          aria-label="Filter by category"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
        >
          <option value="">All Categories</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </search>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading products...</div>
        ) : products.length === 0 ? (
          <div className="p-10 text-center">
            <Package className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
            <p className="mt-2 text-sm text-slate-500">
              No {productType === "raw_material" ? "raw materials" : "finished feed products"} match your filters.
            </p>
          </div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label={title}>
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Product / SKU</th>
                  <th className="px-4 py-3">Category</th>
                  {productType === "finished_product" && (
                    <th className="px-4 py-3">Feed Type</th>
                  )}
                  <th className="px-4 py-3">Bag Packaging</th>
                  <th className="px-4 py-3">Reorder (KG)</th>
                  <th className="px-4 py-3">Status</th>
                  {canManage && <th className="px-4 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {products.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50/70">
                    <td data-label="Product" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{p.name}</div>
                      <div className="font-mono text-xs text-slate-500">
                        {p.sku} · Default: {p.default_unit_code}
                      </div>
                    </td>
                    <td data-label="Category" className="px-4 py-3 text-slate-600">
                      {p.category_name || "—"}
                    </td>
                    {productType === "finished_product" && (
                      <td data-label="Feed Type" className="px-4 py-3 text-slate-600">
                        {p.feed_type || "—"}
                      </td>
                    )}
                    <td data-label="Packaging" className="px-4 py-3">
                      {(p.packagings || []).length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {p.packagings?.map((pk) => (
                            <span
                              key={pk.id}
                              className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-slate-700"
                            >
                              {pk.kg_per_bag} KG
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="text-xs text-slate-400">Loose KG only</span>
                      )}
                    </td>
                    <td data-label="Reorder (KG)" className="px-4 py-3 font-mono text-xs text-slate-700">
                      {p.reorder_level_kg} KG
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <StatusBadge active={p.is_active} />
                    </td>
                    {canManage && (
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => setPkgProduct(p)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                          >
                            <Scale className="h-3.5 w-3.5" aria-hidden="true" />
                            Bags
                          </button>
                          <button
                            type="button"
                            onClick={() => openEdit(p)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                          >
                            <Edit2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmTarget(p)}
                            className={`inline-flex min-h-9 items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-semibold ${
                              p.is_active
                                ? "border-red-200 bg-red-50 text-red-700"
                                : "border-emerald-200 bg-emerald-50 text-emerald-800"
                            }`}
                          >
                            <Power className="h-3.5 w-3.5" aria-hidden="true" />
                            {p.is_active ? "Deactivate" : "Activate"}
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

      {/* Add/Edit Product Modal */}
      <ModalDialog
        open={modalOpen}
        title={
          editing
            ? `Edit ${editing.name}`
            : `New ${productType === "raw_material" ? "Raw Material" : "Finished Feed Product"}`
        }
        onClose={() => setModalOpen(false)}
      >
        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="prod-cat" className="mb-1 block text-sm font-medium text-slate-700">
                Category <span className="text-red-600">*</span>
              </label>
              <select
                id="prod-cat"
                required
                value={form.category_id}
                onChange={(e) => setForm({ ...form, category_id: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select category...</option>
                {activeCategories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.code})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="prod-sku" className="mb-1 block text-sm font-medium text-slate-700">
                SKU / Code (auto if blank)
              </label>
              <input
                id="prod-sku"
                value={form.sku}
                onChange={(e) => setForm({ ...form, sku: e.target.value })}
                placeholder={productType === "raw_material" ? "RM-0001" : "FP-0001"}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono uppercase"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="prod-name" className="mb-1 block text-sm font-medium text-slate-700">
                Product Name <span className="text-red-600">*</span>
              </label>
              <input
                id="prod-name"
                required
                minLength={2}
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder={
                  productType === "raw_material"
                    ? "Yellow Maize (Grade A)"
                    : "Broiler Starter Crumbs"
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            {productType === "finished_product" && (
              <div className="sm:col-span-2">
                <label htmlFor="prod-feed-type" className="mb-1 block text-sm font-medium text-slate-700">
                  Feed Type
                </label>
                <input
                  id="prod-feed-type"
                  value={form.feed_type}
                  onChange={(e) => setForm({ ...form, feed_type: e.target.value })}
                  placeholder="Broiler Starter, Layer Mash, Dairy Concentrate..."
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
                />
              </div>
            )}
            <div>
              <label htmlFor="prod-unit" className="mb-1 block text-sm font-medium text-slate-700">
                Default Unit
              </label>
              <select
                id="prod-unit"
                value={form.default_unit_code}
                onChange={(e) =>
                  setForm({ ...form, default_unit_code: e.target.value as "KG" | "BAG" })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="KG">KG (Kilograms)</option>
                <option value="BAG">BAG (Configured Packaging)</option>
              </select>
            </div>
            <div>
              <label htmlFor="prod-bag-w" className="mb-1 block text-sm font-medium text-slate-700">
                Default Bag Weight (KG)
              </label>
              <input
                id="prod-bag-w"
                type="text"
                inputMode="decimal"
                value={form.default_bag_weight_kg}
                onChange={(e) =>
                  setForm({ ...form, default_bag_weight_kg: e.target.value })
                }
                placeholder="50"
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            {!editing && (
              <div className="sm:col-span-2">
                <label htmlFor="prod-pkgs" className="mb-1 block text-sm font-medium text-slate-700">
                  Bag Packaging Weights (comma-separated KG, e.g. 25, 40, 50)
                </label>
                <input
                  id="prod-pkgs"
                  value={form.extra_bag_weights}
                  onChange={(e) =>
                    setForm({ ...form, extra_bag_weights: e.target.value })
                  }
                  placeholder="25, 40, 50"
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
                />
              </div>
            )}
            <div>
              <label htmlFor="prod-min" className="mb-1 block text-sm font-medium text-slate-700">
                Min Stock (KG)
              </label>
              <input
                id="prod-min"
                type="text"
                inputMode="decimal"
                value={form.min_stock_kg}
                onChange={(e) => setForm({ ...form, min_stock_kg: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label htmlFor="prod-reorder" className="mb-1 block text-sm font-medium text-slate-700">
                Reorder Alert Level (KG)
              </label>
              <input
                id="prod-reorder"
                type="text"
                inputMode="decimal"
                value={form.reorder_level_kg}
                onChange={(e) => setForm({ ...form, reorder_level_kg: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label htmlFor="prod-max" className="mb-1 block text-sm font-medium text-slate-700">
                Max Stock (KG, optional)
              </label>
              <input
                id="prod-max"
                type="text"
                inputMode="decimal"
                value={form.max_stock_kg}
                onChange={(e) => setForm({ ...form, max_stock_kg: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div className="flex items-center gap-2 pt-6">
              <input
                id="prod-loose"
                type="checkbox"
                checked={form.allow_loose_kg}
                onChange={(e) => setForm({ ...form, allow_loose_kg: e.target.checked })}
                className="h-4 w-4 accent-emerald-800"
              />
              <label htmlFor="prod-loose" className="text-sm font-medium text-slate-700">
                Allow loose KG transactions
              </label>
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-2">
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
              className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
            >
              {saving ? "Saving..." : editing ? "Save Changes" : "Create Product"}
            </button>
          </div>
        </form>
      </ModalDialog>

      {/* Packaging Config Modal */}
      <ModalDialog
        open={Boolean(pkgProduct)}
        title={`Bag Packaging — ${pkgProduct?.name || ""}`}
        onClose={() => setPkgProduct(null)}
      >
        <div className="space-y-4">
          <div className="space-y-2">
            {(pkgProduct?.packagings || []).length === 0 ? (
              <p className="text-sm text-slate-500">No bag packaging configured yet.</p>
            ) : (
              pkgProduct?.packagings?.map((pk) => (
                <div
                  key={pk.id}
                  className="flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-sm"
                >
                  <span className="font-medium text-slate-900">{pk.label}</span>
                  <span className="font-mono text-xs text-emerald-800">
                    {pk.kg_per_bag} KG / bag {pk.is_default ? "· Default" : ""}
                  </span>
                </div>
              ))
            )}
          </div>
          <form onSubmit={handleAddPackaging} className="space-y-3 border-t border-slate-200 pt-4">
            <p className="text-xs font-semibold uppercase text-slate-500">
              Add New Bag Size
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <input
                type="text"
                required
                inputMode="decimal"
                placeholder="KG per bag (e.g. 25)"
                value={newPkgKg}
                onChange={(e) => setNewPkgKg(e.target.value)}
                className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm"
              />
              <input
                type="text"
                placeholder="Label (e.g. 25 KG PP Bag)"
                value={newPkgLabel}
                onChange={(e) => setNewPkgLabel(e.target.value)}
                className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm"
              />
            </div>
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={pkgSaving}
                className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
              >
                {pkgSaving ? "Adding..." : "Add Packaging"}
              </button>
            </div>
          </form>
        </div>
      </ModalDialog>

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        title={confirmTarget?.is_active ? "Deactivate product?" : "Reactivate product?"}
        description={`Confirm status change for "${confirmTarget?.name}". Historical ledger transactions remain preserved.`}
        confirmLabel={confirmTarget?.is_active ? "Deactivate" : "Reactivate"}
        destructive={Boolean(confirmTarget?.is_active)}
        busy={confirmBusy}
        onConfirm={() => void handleToggleActive()}
        onCancel={() => setConfirmTarget(null)}
      />
    </div>
  );
}
