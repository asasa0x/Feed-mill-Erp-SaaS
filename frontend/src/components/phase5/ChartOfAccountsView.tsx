"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BookOpen, Plus, Sparkles } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { GLAccount } from "@/lib/accounting-types";

const CATEGORIES = [
  { value: "assets", label: "Assets" },
  { value: "liabilities", label: "Liabilities" },
  { value: "equity", label: "Equity" },
  { value: "revenue", label: "Revenue" },
  { value: "cogs", label: "Cost of Goods Sold" },
  { value: "expenses", label: "Expenses" },
] as const;

export function ChartOfAccountsView() {
  const { hasPermission } = useAuth();
  const canManage =
    hasPermission("accounting.coa.manage") ||
    hasPermission("accountant.coa.manage");

  const [accounts, setAccounts] = useState<GLAccount[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState("");
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);

  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [category, setCategory] = useState<GLAccount["category"]>("assets");
  const [parentId, setParentId] = useState("");
  const [openingBalance, setOpeningBalance] = useState("0");
  const [description, setDescription] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams();
      if (categoryFilter) qs.set("category", categoryFilter);
      if (search.trim()) qs.set("q", search.trim());
      const res = await apiRequest<{ accounts: GLAccount[] }>(
        `/api/v1/accounting/accounts?${qs.toString()}`
      );
      setAccounts(res.accounts);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load accounts.");
    } finally {
      setLoading(false);
    }
  }, [categoryFilter, search]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleSeedTemplate = async () => {
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<{ created_accounts: number; created_mappings: number }>(
        "/api/v1/accounting/accounts/seed-template",
        { method: "POST" }
      );
      setNotice(
        `Default Feed Mill Chart of Accounts loaded: ${res.created_accounts} accounts and ${res.created_mappings} account mappings added.`
      );
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to seed template.");
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/accounting/accounts", {
        method: "POST",
        body: {
          code,
          name,
          category,
          parent_account_id: parentId || null,
          opening_balance: openingBalance || "0",
          description: description || null,
        },
      });
      setCode("");
      setName("");
      setParentId("");
      setOpeningBalance("0");
      setDescription("");
      setShowForm(false);
      setNotice("Account added to Chart of Accounts.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to create account.");
    }
  };

  const toggleActive = async (acc: GLAccount) => {
    try {
      await apiRequest(`/api/v1/accounting/accounts/${acc.id}`, {
        method: "PATCH",
        body: { is_active: !acc.is_active },
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update account.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <BookOpen className="h-6 w-6 text-emerald-700" />
            Chart of Accounts
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Configurable organization account hierarchy across Assets, Liabilities, Equity, Revenue, COGS, and Expenses.
          </p>
        </div>
        {canManage && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={handleSeedTemplate}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm font-semibold text-emerald-800 hover:bg-emerald-100"
            >
              <Sparkles className="h-4 w-4" />
              Load Default Accounts
            </button>
            <button
              type="button"
              onClick={() => setShowForm((s) => !s)}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              <Plus className="h-4 w-4" />
              New Account
            </button>
          </div>
        )}
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
          {notice}
        </div>
      )}

      {showForm && canManage && (
        <form
          onSubmit={handleCreate}
          className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-3"
        >
          <div>
            <label className="block text-xs font-semibold uppercase text-slate-600">Account Code *</label>
            <input
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="e.g. 1015"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold uppercase text-slate-600">Account Name *</label>
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Mill Petty Cash"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold uppercase text-slate-600">Category *</label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as GLAccount["category"])}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              {CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold uppercase text-slate-600">Parent Account</label>
            <select
              value={parentId}
              onChange={(e) => setParentId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">None (Top-level)</option>
              {accounts
                .filter((a) => a.category === category)
                .map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.code} — {a.name}
                  </option>
                ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold uppercase text-slate-600">Opening Balance</label>
            <input
              type="number"
              step="0.01"
              min="0"
              value={openingBalance}
              onChange={(e) => setOpeningBalance(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold uppercase text-slate-600">Description</label>
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional description"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-3">
            <button
              type="submit"
              className="min-h-11 rounded-lg bg-emerald-700 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              Create Account
            </button>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {/* Filters */}
      <div className="flex flex-wrap gap-3 rounded-xl border border-slate-200 bg-white p-4">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search account code or name..."
          className="min-w-56 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
        <select
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
        >
          <option value="">All Categories</option>
          {CATEGORIES.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
      </div>

      {/* Table */}
      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading chart of accounts...</div>
        ) : accounts.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No accounts added yet. Create a custom account or click <strong>Load Default Accounts</strong> above to set up standard feed mill accounts.
          </div>
        ) : (
          <div className="erp-table-wrapper">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Code</th>
                  <th className="px-4 py-3">Account Name</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Parent</th>
                  <th className="px-4 py-3">Opening</th>
                  <th className="px-4 py-3">Live Balance</th>
                  <th className="px-4 py-3">Status</th>
                  {canManage && <th className="px-4 py-3">Action</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {accounts.map((a) => (
                  <tr key={a.id}>
                    <td data-label="Code" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                      {a.code}
                    </td>
                    <td data-label="Account Name" className="px-4 py-3 font-medium text-slate-900">
                      {a.parent_account_id ? <span className="mr-1.5 text-slate-400">↳</span> : null}
                      {a.name}
                    </td>
                    <td data-label="Category" className="px-4 py-3 uppercase text-xs text-slate-600">
                      {a.category}
                    </td>
                    <td data-label="Parent" className="px-4 py-3 text-xs text-slate-600">
                      {a.parent_code ? `${a.parent_code} - ${a.parent_name}` : "—"}
                    </td>
                    <td data-label="Opening" className="px-4 py-3 font-mono text-xs text-slate-700">
                      {Number(a.opening_balance).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                    </td>
                    <td data-label="Live Balance" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                      {Number(a.current_balance ?? 0).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <span
                        className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                          a.is_active ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"
                        }`}
                      >
                        {a.is_active ? "Active" : "Inactive"}
                      </span>
                    </td>
                    {canManage && (
                      <td data-label="Action" className="px-4 py-3">
                        <button
                          type="button"
                          onClick={() => void toggleActive(a)}
                          className="text-xs font-semibold text-emerald-700 hover:underline"
                        >
                          {a.is_active ? "Deactivate" : "Activate"}
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
