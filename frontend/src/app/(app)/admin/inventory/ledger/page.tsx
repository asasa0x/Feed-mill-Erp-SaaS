"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BookOpen, Search } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type { Branch } from "@/lib/types";
import type { InventoryProduct, LedgerEntry, Warehouse } from "@/lib/inventory-types";
import { useToast } from "@/components/ToastProvider";

export default function StockLedgerPage() {
  const { notify } = useToast();
  const [entries, setEntries] = useState<LedgerEntry[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);

  const [filters, setFilters] = useState({
    date_from: "",
    date_to: "",
    branch_id: "",
    warehouse_id: "",
    product_id: "",
    transaction_type: "",
    search: "",
  });

  useEffect(() => {
    (async () => {
      try {
        const [bRes, wRes, pRes] = await Promise.all([
          apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
          apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses"),
          apiRequest<{ products: InventoryProduct[] }>("/api/v1/inventory/products"),
        ]);
        setBranches(bRes.branches);
        setWarehouses(wRes.warehouses);
        setProducts(pRes.products);
      } catch {
        // handled on ledger fetch
      }
    })();
  }, []);

  const loadLedger = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ page: String(page), per_page: "25" });
      Object.entries(filters).forEach(([k, v]) => {
        if (v.trim()) qs.set(k, v.trim());
      });
      const res = await apiRequest<{
        entries: LedgerEntry[];
        pagination: { total: number };
      }>(`/api/v1/inventory/ledger?${qs.toString()}`);
      setEntries(res.entries);
      setTotal(res.pagination.total);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load ledger.");
    } finally {
      setLoading(false);
    }
  }, [filters, page, notify]);

  useEffect(() => {
    void loadLedger();
  }, [loadLedger]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <BookOpen className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Stock Ledger
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Complete stock movement history with running balances, packaging details, and user activity.
        </p>
      </div>

      <search className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-400" aria-hidden="true" />
          <input
            type="search"
            aria-label="Search ledger"
            placeholder="Ref, SKU, product..."
            value={filters.search}
            onChange={(e) => {
              setPage(1);
              setFilters({ ...filters, search: e.target.value });
            }}
            className="min-h-11 w-full rounded-lg border border-slate-300 pl-9 pr-3 text-sm"
          />
        </div>
        <select
          aria-label="Branch filter"
          value={filters.branch_id}
          onChange={(e) => {
            setPage(1);
            setFilters({ ...filters, branch_id: e.target.value, warehouse_id: "" });
          }}
          className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
        >
          <option value="">All Branches</option>
          {branches.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Warehouse filter"
          value={filters.warehouse_id}
          onChange={(e) => {
            setPage(1);
            setFilters({ ...filters, warehouse_id: e.target.value });
          }}
          className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
        >
          <option value="">All Warehouses</option>
          {(filters.branch_id ? warehouses.filter((w) => w.branch_id === filters.branch_id) : warehouses).map((w) => (
            <option key={w.id} value={w.id}>
              {w.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Product filter"
          value={filters.product_id}
          onChange={(e) => {
            setPage(1);
            setFilters({ ...filters, product_id: e.target.value });
          }}
          className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
        >
          <option value="">All Products</option>
          {products.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Transaction type"
          value={filters.transaction_type}
          onChange={(e) => {
            setPage(1);
            setFilters({ ...filters, transaction_type: e.target.value });
          }}
          className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
        >
          <option value="">All Types</option>
          <option value="opening_stock">Opening Stock</option>
          <option value="stock_in">Stock In</option>
          <option value="stock_out">Stock Out</option>
          <option value="adjustment_in">Adjustment In</option>
          <option value="adjustment_out">Adjustment Out</option>
          <option value="adjustment_reversal">Adjustment Reversal</option>
          <option value="transfer_out">Transfer Out</option>
          <option value="transfer_in">Transfer In</option>
          <option value="production_issue">Production Issue</option>
          <option value="production_return">Production Return</option>
          <option value="production_output">Production Output</option>
          <option value="production_reversal">Production Reversal</option>
          <option value="purchase_receipt">Purchase Receipt</option>
          <option value="sales_dispatch">Sales Dispatch</option>
        </select>
        <input
          type="date"
          aria-label="From date"
          value={filters.date_from}
          onChange={(e) => {
            setPage(1);
            setFilters({ ...filters, date_from: e.target.value });
          }}
          className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm"
        />
        <input
          type="date"
          aria-label="To date"
          value={filters.date_to}
          onChange={(e) => {
            setPage(1);
            setFilters({ ...filters, date_to: e.target.value });
          }}
          className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm"
        />
      </search>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading ledger...</div>
        ) : entries.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No posted ledger movements found.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Stock ledger">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Date / Ref</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Product</th>
                  <th className="px-4 py-3">Location</th>
                  <th className="px-4 py-3">In (KG)</th>
                  <th className="px-4 py-3">Out (KG)</th>
                  <th className="px-4 py-3">Balance (KG)</th>
                  <th className="px-4 py-3">User</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {entries.map((e) => (
                  <tr key={e.id}>
                    <td data-label="Ref" className="px-4 py-3">
                      <div className="font-mono text-xs font-semibold text-slate-900">
                        {e.reference_number}
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {e.transaction_date ? new Date(e.transaction_date).toLocaleString() : ""}
                      </div>
                    </td>
                    <td data-label="Type" className="px-4 py-3 text-xs capitalize text-slate-700">
                      {e.transaction_type.replaceAll("_", " ")}
                    </td>
                    <td data-label="Product" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{e.product_name}</div>
                      {e.bag_quantity && (
                        <div className="text-xs text-slate-500">
                          {e.bag_quantity} bags ({e.packaging_label || `${e.kg_per_bag} KG`})
                        </div>
                      )}
                    </td>
                    <td data-label="Location" className="px-4 py-3 text-xs text-slate-600">
                      {e.branch_name} · {e.warehouse_name}
                    </td>
                    <td data-label="In (KG)" className="px-4 py-3 font-mono text-xs text-emerald-800">
                      {e.incoming_kg !== "0" ? `+${e.incoming_kg}` : "—"}
                    </td>
                    <td data-label="Out (KG)" className="px-4 py-3 font-mono text-xs text-red-700">
                      {e.outgoing_kg !== "0" ? `-${e.outgoing_kg}` : "—"}
                    </td>
                    <td data-label="Balance" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                      {e.running_balance_kg ?? "—"} KG
                    </td>
                    <td data-label="User" className="px-4 py-3 text-xs text-slate-600">
                      {e.responsible_user}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {total > 25 && (
          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-xs text-slate-600">
            <span>
              Page {page} · {total} total entries
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="rounded border border-slate-300 px-3 py-1 disabled:opacity-50"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page * 25 >= total}
                onClick={() => setPage((p) => p + 1)}
                className="rounded border border-slate-300 px-3 py-1 disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
