"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, Download } from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import { useToast } from "@/components/ToastProvider";

const REPORT_TABS = [
  { key: "daily", label: "Daily Production" },
  { key: "monthly", label: "Monthly Production" },
  { key: "by-product", label: "By Product" },
  { key: "by-branch", label: "By Branch" },
  { key: "batch-history", label: "Batch History" },
  { key: "raw-material-consumption", label: "Material Consumption" },
  { key: "variance", label: "Production Variance" },
  { key: "wastage", label: "Wastage Report" },
  { key: "yield-efficiency", label: "Yield & Efficiency" },
  { key: "quality-control", label: "QC Inspections" },
  { key: "costs", label: "Verified Costs" },
] as const;

export default function ProductionReportsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canExport = hasPermission("production.export_reports");
  const canViewCosts = hasPermission("production.view_costs");

  const [activeTab, setActiveTab] = useState<string>("daily");
  const [branches, setBranches] = useState<Branch[]>([]);
  const [branchId, setBranchId] = useState("");
  const [status, setStatus] = useState("");
  const [rows, setRows] = useState<Array<Record<string, unknown>>>([]);
  const [loading, setLoading] = useState(true);

  const loadBranches = useCallback(async () => {
    try {
      const res = await apiRequest<{ branches: Branch[] }>("/api/v1/branches");
      setBranches(res.branches);
    } catch {
      // ignore
    }
  }, []);

  const loadReport = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (branchId) qs.set("branch_id", branchId);
      if (status) qs.set("status", status);
      const qStr = qs.toString() ? `?${qs.toString()}` : "";
      const res = await apiRequest<{ rows: Array<Record<string, unknown>> }>(
        `/api/v1/production/reports/${activeTab}${qStr}`
      );
      setRows(res.rows);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load report.");
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [activeTab, branchId, status, notify]);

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
      if (status) qs.set("status", status);
      const token = getStoredToken();
      const resp = await fetch(`${API_BASE}/api/v1/production/reports/${activeTab}?${qs.toString()}`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!resp.ok) throw new Error("Export failed.");
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `production-${activeTab}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      notify("error", "Unable to export production report CSV.");
    }
  }

  const columns =
    rows.length > 0
      ? Object.keys(rows[0]).filter((k) => !k.endsWith("_id") && k !== "id")
      : [];
  const visibleTabs = REPORT_TABS.filter((t) => t.key !== "costs" || canViewCosts);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <BarChart3 className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Production Reports
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Analyze daily/monthly output, raw material consumption, variance, wastage, yield efficiency, QC results, and verified batch costs.
          </p>
        </div>
        {canExport && (
          <button
            type="button"
            onClick={() => void handleExportCsv()}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            Export CSV
          </button>
        )}
      </div>

      {/* Report Tabs */}
      <div className="flex flex-wrap gap-2">
        {visibleTabs.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setActiveTab(t.key)}
            className={`min-h-10 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
              activeTab === t.key
                ? "bg-emerald-800 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <select aria-label="Filter by branch" value={branchId} onChange={(e) => setBranchId(e.target.value)} className="min-h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm">
          <option value="">All Authorized Branches</option>
          {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </select>
        <select aria-label="Filter by batch status" value={status} onChange={(e) => setStatus(e.target.value)} className="min-h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm">
          <option value="">All Statuses</option>
          <option value="in_progress">In Progress</option>
          <option value="completed">Completed</option>
          <option value="cancelled">Cancelled</option>
        </select>
      </div>

      {/* Results Table */}
      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Generating report...</div>
        ) : rows.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No production records match the selected filters.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Production report data">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  {columns.map((col) => (
                    <th key={col} className="px-4 py-3 whitespace-nowrap">{col.replace(/_/g, " ")}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((r, idx) => (
                  <tr key={idx}>
                    {columns.map((col) => (
                      <td key={col} data-label={col} className="px-4 py-3 font-mono text-xs text-slate-800">
                        {r[col] === null || r[col] === undefined ? "—" : String(r[col])}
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
