"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, Download } from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import type { Branch } from "@/lib/types";
import { useAuth } from "@/lib/auth-context";
import { useToast } from "@/components/ToastProvider";

interface ReportTab {
  key: string;
  label: string;
}

interface CommercialReportViewProps {
  title: string;
  subtitle: string;
  apiBasePath: string;
  tabs: ReportTab[];
}

export function CommercialReportView({
  title,
  subtitle,
  apiBasePath,
  tabs,
}: CommercialReportViewProps) {
  const { session } = useAuth();
  const { notify } = useToast();
  const [activeTab, setActiveTab] = useState(tabs[0]?.key || "");
  const [branches, setBranches] = useState<Branch[]>([]);
  const [branchId, setBranchId] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [search, setSearch] = useState("");
  const [rows, setRows] = useState<Array<Record<string, unknown>>>([]);
  const [loading, setLoading] = useState(true);

  const loadBranches = useCallback(async () => {
    try {
      const endpoint = session?.module === "accountant" ? "/api/v1/accountant/branches" : "/api/v1/branches";
      const res = await apiRequest<{ branches: Branch[] }>(endpoint);
      setBranches(res.branches);
    } catch {
      // Restricted scope may not list branches
    }
  }, [session?.module]);

  const loadReport = useCallback(async () => {
    if (!activeTab) return;
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (branchId) qs.set("branch_id", branchId);
      if (dateFrom) qs.set("date_from", dateFrom);
      if (dateTo) qs.set("date_to", dateTo);
      if (search.trim()) qs.set("search", search.trim());
      const qStr = qs.toString() ? `?${qs.toString()}` : "";
      const res = await apiRequest<{ rows: Array<Record<string, unknown>> }>(
        `${apiBasePath}/${activeTab}${qStr}`
      );
      setRows(res.rows);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load report.");
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [activeTab, apiBasePath, branchId, dateFrom, dateTo, search, notify]);

  useEffect(() => {
    void loadBranches();
  }, [loadBranches]);

  useEffect(() => {
    void loadReport();
  }, [loadReport]);

  async function handleExportCsv() {
    try {
      const qs = new URLSearchParams({ format: "csv" });
      if (branchId) qs.set("branch_id", branchId);
      if (dateFrom) qs.set("date_from", dateFrom);
      if (dateTo) qs.set("date_to", dateTo);
      if (search.trim()) qs.set("search", search.trim());
      const token = getStoredToken();
      const resp = await fetch(`${API_BASE}${apiBasePath}/${activeTab}?${qs.toString()}`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!resp.ok) throw new Error("Export failed");
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${activeTab}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      notify("error", "Unable to export report CSV.");
    }
  }

  const columns = rows.length > 0 ? Object.keys(rows[0]) : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <BarChart3 className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            {title}
          </h1>
          <p className="mt-1 text-sm text-slate-600">{subtitle}</p>
        </div>
        <button
          type="button"
          onClick={() => void handleExportCsv()}
          className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
        >
          <Download className="h-4 w-4" aria-hidden="true" />
          Export CSV
        </button>
      </div>

      <div className="flex flex-wrap gap-2">
        {tabs.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setActiveTab(t.key)}
            className={`min-h-10 rounded-lg px-3.5 py-2 text-xs font-semibold ${
              activeTab === t.key
                ? "bg-emerald-800 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:grid-cols-2 lg:grid-cols-4">
        {branches.length > 0 && (
          <select aria-label="Filter by branch" value={branchId} onChange={(e) => setBranchId(e.target.value)} className="min-h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm">
            <option value="">All Authorized Branches</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        )}
        <input aria-label="Date from" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="min-h-10 rounded-lg border border-slate-300 px-3 text-sm" />
        <input aria-label="Date to" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="min-h-10 rounded-lg border border-slate-300 px-3 text-sm" />
        <input aria-label="Search rows" type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search..." className="min-h-10 rounded-lg border border-slate-300 px-3 text-sm" />
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Generating report...</div>
        ) : rows.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No records match the current filters.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label={title}>
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  {columns.map((c) => (
                    <th key={c} className="whitespace-nowrap px-4 py-3">{c.replace(/_/g, " ")}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((r, i) => (
                  <tr key={i}>
                    {columns.map((c) => (
                      <td key={c} data-label={c} className="px-4 py-3 font-mono text-xs text-slate-800">
                        {r[c] === null || r[c] === undefined || r[c] === "" ? "—" : String(r[c])}
                      </td>
                    ))}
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
