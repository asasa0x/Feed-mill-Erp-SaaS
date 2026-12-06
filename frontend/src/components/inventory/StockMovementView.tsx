"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Plus } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type {
  InputUnit,
  InventoryBalance,
  InventoryProduct,
  StockTransaction,
  Warehouse,
} from "@/lib/inventory-types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

interface StockMovementViewProps {
  mode: "stock_in" | "stock_out";
  title: string;
  subtitle: string;
}

export function StockMovementView({ mode, title, subtitle }: StockMovementViewProps) {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canSubmit = hasPermission(
    mode === "stock_in" ? "inventory.stock_in" : "inventory.stock_out"
  );

  const [branches, setBranches] = useState<Branch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [transactions, setTransactions] = useState<StockTransaction[]>([]);
  const [availableBalance, setAvailableBalance] = useState<InventoryBalance | null>(null);
  const [loading, setLoading] = useState(true);

  const [form, setForm] = useState({
    branch_id: "",
    warehouse_id: "",
    product_id: "",
    input_unit: "BAG" as InputUnit,
    packaging_id: "",
    quantity: "",
    reference_number: `${mode === "stock_in" ? "GRN" : "ISS"}-${Date.now().toString().slice(-6)}`,
    supplier_reference: "",
    reason: "",
    unit_cost_per_kg: "",
    notes: "",
    status: "posted" as "draft" | "posted",
  });

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const apiPath = mode === "stock_in" ? "/api/v1/inventory/stock-in" : "/api/v1/inventory/stock-out";

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bRes, wRes, pRes, tRes] = await Promise.all([
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ products: InventoryProduct[] }>("/api/v1/inventory/products?include_inactive=false"),
        apiRequest<{ transactions: StockTransaction[] }>(apiPath),
      ]);
      setBranches(bRes.branches.filter((b) => b.is_active));
      setWarehouses(wRes.warehouses);
      setProducts(pRes.products);
      setTransactions(tRes.transactions);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load inventory data.");
    } finally {
      setLoading(false);
    }
  }, [apiPath, notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Fetch live stock availability for selected warehouse + product (crucial for Stock Out)
  useEffect(() => {
    if (!form.warehouse_id || !form.product_id) {
      setAvailableBalance(null);
      return;
    }
    (async () => {
      try {
        const res = await apiRequest<{ balances: InventoryBalance[] }>(
          `/api/v1/inventory/balances?warehouse_id=${form.warehouse_id}&product_id=${form.product_id}`
        );
        setAvailableBalance(res.balances[0] || null);
      } catch {
        setAvailableBalance(null);
      }
    })();
  }, [form.warehouse_id, form.product_id]);

  const branchWarehouses = warehouses.filter((w) => w.branch_id === form.branch_id);
  const selectedProduct = products.find((p) => p.id === form.product_id) || null;
  const activePackagings = (selectedProduct?.packagings || []).filter((pk) => pk.is_active);
  const selectedPkg =
    activePackagings.find((pk) => pk.id === form.packaging_id) || activePackagings[0] || null;

  const qtyNum = Number(form.quantity || 0);
  const computedKg =
    qtyNum > 0
      ? form.input_unit === "BAG" && selectedPkg
        ? (qtyNum * Number(selectedPkg.kg_per_bag)).toFixed(2)
        : qtyNum.toFixed(2)
      : "0.00";

  async function submitTransaction() {
    setSubmitting(true);
    try {
      await apiRequest(apiPath, {
        method: "POST",
        body: {
          branch_id: form.branch_id,
          warehouse_id: form.warehouse_id,
          reference_number: form.reference_number.trim(),
          status: form.status,
          idempotency_key: `${mode}-${form.reference_number.trim()}`,
          supplier_reference: mode === "stock_in" ? form.supplier_reference.trim() || undefined : undefined,
          reason: mode === "stock_out" ? form.reason.trim() || undefined : undefined,
          notes: form.notes.trim() || undefined,
          items: [
            {
              product_id: form.product_id,
              input_unit: form.input_unit,
              quantity: form.quantity,
              packaging_id:
                form.input_unit === "BAG" ? selectedPkg?.id || undefined : undefined,
              unit_cost_per_kg:
                mode === "stock_in" && form.unit_cost_per_kg
                  ? form.unit_cost_per_kg
                  : undefined,
            },
          ],
        },
      });
      notify(
        "success",
        `${mode === "stock_in" ? "Stock In" : "Stock Out"} ${form.reference_number} ${
          form.status === "posted" ? "posted" : "saved as draft"
        }.`
      );
      setConfirmOpen(false);
      setForm((prev) => ({
        ...prev,
        quantity: "",
        reference_number: `${mode === "stock_in" ? "GRN" : "ISS"}-${Date.now().toString().slice(-6)}`,
      }));
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Transaction failed.");
      setConfirmOpen(false);
    } finally {
      setSubmitting(false);
    }
  }

  async function postDraft(txId: string) {
    try {
      await apiRequest(`${apiPath}/${txId}/post`, { method: "POST" });
      notify("success", "Draft transaction posted to stock balance.");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Unable to post draft.");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
        <p className="mt-1 text-sm text-slate-600">{subtitle}</p>
      </div>

      {canSubmit && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setConfirmOpen(true);
          }}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
        >
          <h2 className="text-base font-semibold text-slate-900">
            New {mode === "stock_in" ? "Stock Receipt" : "Stock Issue"} Entry
          </h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="sm-branch" className="mb-1 block text-sm font-medium text-slate-700">
                Branch *
              </label>
              <select
                id="sm-branch"
                required
                value={form.branch_id}
                onChange={(e) =>
                  setForm({ ...form, branch_id: e.target.value, warehouse_id: "" })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select branch...</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} ({b.code})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="sm-wh" className="mb-1 block text-sm font-medium text-slate-700">
                Warehouse *
              </label>
              <select
                id="sm-wh"
                required
                value={form.warehouse_id}
                onChange={(e) => setForm({ ...form, warehouse_id: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select warehouse...</option>
                {branchWarehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} ({w.code})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="sm-prod" className="mb-1 block text-sm font-medium text-slate-700">
                Product *
              </label>
              <select
                id="sm-prod"
                required
                value={form.product_id}
                onChange={(e) => {
                  const p = products.find((x) => x.id === e.target.value);
                  const defPkg = p?.packagings?.find((pk) => pk.is_default) || p?.packagings?.[0];
                  setForm({
                    ...form,
                    product_id: e.target.value,
                    input_unit: p?.default_unit_code || "KG",
                    packaging_id: defPkg?.id || "",
                  });
                }}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select product...</option>
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.sku})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="sm-unit" className="mb-1 block text-sm font-medium text-slate-700">
                Unit *
              </label>
              <select
                id="sm-unit"
                value={form.input_unit}
                onChange={(e) =>
                  setForm({ ...form, input_unit: e.target.value as InputUnit })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="KG">KG (Loose Kilograms)</option>
                <option value="BAG" disabled={activePackagings.length === 0}>
                  BAG (Configured Packaging)
                </option>
              </select>
            </div>

            {form.input_unit === "BAG" && (
              <div>
                <label htmlFor="sm-pkg" className="mb-1 block text-sm font-medium text-slate-700">
                  Bag Packaging *
                </label>
                <select
                  id="sm-pkg"
                  required
                  value={selectedPkg?.id || ""}
                  onChange={(e) => setForm({ ...form, packaging_id: e.target.value })}
                  className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
                >
                  {activePackagings.map((pk) => (
                    <option key={pk.id} value={pk.id}>
                      {pk.label} ({pk.kg_per_bag} KG)
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div>
              <label htmlFor="sm-qty" className="mb-1 block text-sm font-medium text-slate-700">
                Quantity ({form.input_unit}) *
              </label>
              <input
                id="sm-qty"
                type="text"
                inputMode="decimal"
                required
                value={form.quantity}
                onChange={(e) => setForm({ ...form, quantity: e.target.value })}
                placeholder="e.g. 20"
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>

            <div>
              <label htmlFor="sm-ref" className="mb-1 block text-sm font-medium text-slate-700">
                Reference Number *
              </label>
              <input
                id="sm-ref"
                required
                value={form.reference_number}
                onChange={(e) => setForm({ ...form, reference_number: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono"
              />
            </div>

            {mode === "stock_in" ? (
              <>
                <div>
                  <label htmlFor="sm-sup" className="mb-1 block text-sm font-medium text-slate-700">
                    Supplier Reference (optional)
                  </label>
                  <input
                    id="sm-sup"
                    value={form.supplier_reference}
                    onChange={(e) => setForm({ ...form, supplier_reference: e.target.value })}
                    className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
                  />
                </div>
                <div>
                  <label htmlFor="sm-cost" className="mb-1 block text-sm font-medium text-slate-700">
                    Unit Purchase Cost / KG (optional)
                  </label>
                  <input
                    id="sm-cost"
                    type="text"
                    inputMode="decimal"
                    value={form.unit_cost_per_kg}
                    onChange={(e) => setForm({ ...form, unit_cost_per_kg: e.target.value })}
                    placeholder="Leave blank if unverified"
                    className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
                  />
                </div>
              </>
            ) : (
              <div>
                <label htmlFor="sm-reason" className="mb-1 block text-sm font-medium text-slate-700">
                  Issue Purpose / Reason
                </label>
                <input
                  id="sm-reason"
                  value={form.reason}
                  onChange={(e) => setForm({ ...form, reason: e.target.value })}
                  placeholder="Production batch, customer dispatch..."
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
                />
              </div>
            )}

            <div>
              <label htmlFor="sm-status" className="mb-1 block text-sm font-medium text-slate-700">
                Action Mode
              </label>
              <select
                id="sm-status"
                value={form.status}
                onChange={(e) =>
                  setForm({ ...form, status: e.target.value as "draft" | "posted" })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="posted">Post Immediately</option>
                <option value="draft">Save as Draft</option>
              </select>
            </div>
          </div>

          {/* Live KG Conversion & Stock Availability Banner */}
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-emerald-200 bg-emerald-50/70 px-4 py-3 text-sm">
            <div>
              <span className="font-semibold text-emerald-950">
                Authoritative KG Impact:{" "}
              </span>
              <span className="font-mono font-bold text-emerald-900">
                {mode === "stock_out" ? "-" : "+"}
                {computedKg} KG
              </span>
              {form.input_unit === "BAG" && selectedPkg && qtyNum > 0 && (
                <span className="ml-2 text-xs text-emerald-800">
                  ({qtyNum} × {selectedPkg.kg_per_bag} KG)
                </span>
              )}
            </div>
            {availableBalance && (
              <div className="text-xs font-medium text-slate-700">
                Warehouse Available: <strong>{availableBalance.available_kg} KG</strong> ·{" "}
                Physical Bags: <strong>{availableBalance.physical_bag_count}</strong> · Loose:{" "}
                <strong>{availableBalance.loose_kg} KG</strong>
              </div>
            )}
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              {form.status === "posted"
                ? `Review & Post ${mode === "stock_in" ? "Stock In" : "Stock Out"}`
                : "Save Draft"}
            </button>
          </div>
        </form>
      )}

      {/* Recent Transactions Table */}
      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">
            Recent {mode === "stock_in" ? "Stock Receipts" : "Stock Issues"}
          </h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading transactions...</div>
        ) : transactions.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No transactions recorded yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label={title}>
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Reference</th>
                  <th className="px-4 py-3">Branch / Warehouse</th>
                  <th className="px-4 py-3">Product &amp; Qty</th>
                  <th className="px-4 py-3">Total KG</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {transactions.map((tx) => {
                  const item = tx.items?.[0];
                  return (
                    <tr key={tx.id}>
                      <td data-label="Reference" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                        {tx.reference_number}
                      </td>
                      <td data-label="Location" className="px-4 py-3 text-slate-600">
                        {tx.branch_name} · {tx.warehouse_name}
                      </td>
                      <td data-label="Product" className="px-4 py-3">
                        <div className="font-medium text-slate-900">{item?.product_name}</div>
                        <div className="text-xs text-slate-500">
                          {item?.input_unit === "BAG"
                            ? `${item.bag_quantity} bags (${item.packaging_label_snapshot || `${item.kg_per_bag_snapshot} KG`})`
                            : "Loose KG"}
                        </div>
                      </td>
                      <td data-label="Total KG" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                        {item?.signed_quantity_kg} KG
                      </td>
                      <td data-label="Status" className="px-4 py-3">
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${
                            tx.status === "posted"
                              ? "bg-emerald-100 text-emerald-900"
                              : "bg-amber-100 text-amber-900"
                          }`}
                        >
                          {tx.status}
                        </span>
                      </td>
                      <td data-label="Action" className="px-4 py-3 text-right">
                        {tx.status === "draft" && canSubmit && (
                          <button
                            type="button"
                            onClick={() => void postDraft(tx.id)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md bg-emerald-800 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-900"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Post Now
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title={
          form.status === "posted"
            ? `Confirm ${mode === "stock_in" ? "Stock In" : "Stock Out"} Posting`
            : "Save Draft Transaction?"
        }
        description={`Reference ${form.reference_number}: ${
          mode === "stock_out" ? "Issue" : "Receive"
        } ${computedKg} KG of ${selectedProduct?.name || "selected product"}. Posted transactions are immutable.`}
        confirmLabel={form.status === "posted" ? "Post Transaction" : "Save Draft"}
        destructive={mode === "stock_out"}
        busy={submitting}
        onConfirm={() => void submitTransaction()}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
}
