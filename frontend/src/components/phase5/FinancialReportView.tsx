"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, Download, FileText } from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";

export const ALL_18_REPORTS = [
  { key: "trial-balance", label: "Trial Balance" },
  { key: "general-ledger", label: "General Ledger Report" },
  { key: "balance-sheet", label: "Balance Sheet" },
  { key: "profit-and-loss", label: "Profit & Loss Statement" },
  { key: "cash-flow", label: "Cash Flow Statement" },
  { key: "cash-book", label: "Cash Book" },
  { key: "bank-book", label: "Bank Book" },
  { key: "accounts-payable", label: "Accounts Payable Report" },
  { key: "accounts-receivable", label: "Accounts Receivable Report" },
  { key: "supplier-ledger", label: "Supplier Ledger" },
  { key: "customer-ledger", label: "Customer Ledger" },
  { key: "journal-register", label: "Journal Register" },
  { key: "expense-summary", label: "Expense Summary" },
  { key: "revenue-summary", label: "Revenue Summary" },
  { key: "branch-financial-summary", label: "Branch Financial Summary" },
  { key: "account-transactions", label: "Account Transactions" },
  { key: "tax-summary", label: "Tax Summary" },
  { key: "outstanding-overdue", label: "Outstanding & Overdue" },
] as const;

interface ReportResp {
  report_type: string;
  count: number;
  summary: Record<string, string | number | boolean>;
  rows: Array<Record<string, unknown>>;
}

export function FinancialReportView({
  fixedReport,
  title,
  subtitle,
}: {
  fixedReport?: string;
  title?: string;
  subtitle?: string;
}) {
  const [selected, setSelected] = useState(fixedReport || "trial-balance");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState<ReportResp | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reportKey = fixedReport || selected;

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams();
      if (dateFrom) qs.set("date_from", dateFrom);
      if (dateTo) qs.set("date_to", dateTo);
      if (q.trim()) qs.set("q", q.trim());
      const res = await apiRequest<ReportResp>(`/api/v1/finance/reports/${reportKey}?${qs.toString()}`);
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load financial report.");
    } finally {
      setLoading(false);
    }
  }, [reportKey, dateFrom, dateTo, q]);

  useEffect(() => {
    void load();
  }, [load]);

  const exportFile = async (format: "csv" | "pdf") => {
    try {
      const qs = new URLSearchParams({ format });
      if (dateFrom) qs.set("date_from", dateFrom);
      if (dateTo) qs.set("date_to", dateTo);
      if (q.trim()) qs.set("q", q.trim());
      const token = getStoredToken();
      const res = await fetch(`${API_BASE}/api/v1/finance/reports/${reportKey}?${qs.toString()}`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error("Export failed");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${reportKey}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setError(`Unable to export ${format.toUpperCase()} file.`);
    }
  };

  const columns =
    data && data.rows.length > 0
      ? Object.keys(data.rows[0]).filter((k) => !k.endsWith("_id") && k !== "id")
      : [];
  const label = ALL_18_REPORTS.find((r) => r.key === reportKey)?.label || reportKey;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <BarChart3 className="h-6 w-6 text-emerald-700" />
            {title || label}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            {subtitle || "Generated from posted journal entries and financial ledgers."}
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => void exportFile("csv")}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-4 w-4" />
            Export CSV
          </button>
          <button
            type="button"
            onClick={() => void exportFile("pdf")}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
          >
            <FileText className="h-4 w-4" />
            Export PDF
          </button>
        </div>
      </div>

      {!fixedReport && (
        <div className="flex flex-wrap gap-1.5 rounded-xl border border-slate-200 bg-white p-3">
          {ALL_18_REPORTS.map((r) => (
            <button
              key={r.key}
              type="button"
              onClick={() => setSelected(r.key)}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                selected === r.key
                  ? "bg-emerald-700 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {r.label}
            </button>
          ))}
        </div>
      )}

      <div className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-3">
        <div>
          <label className="block text-xs font-semibold uppercase text-slate-500">From Date</label>
          <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        </div>
        <div>
          <label className="block text-xs font-semibold uppercase text-slate-500">To Date</label>
          <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        </div>
        <div>
          <label className="block text-xs font-semibold uppercase text-slate-500">Search</label>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter rows..." className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        </div>
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}

      {data && Object.keys(data.summary || {}).length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries(data.summary).map(([k, v]) => (
            <div key={k} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">{k.replace(/_/g, " ")}</p>
              <p className="mt-1 font-mono text-lg font-bold text-slate-900">
                {typeof v === "boolean" ? (v ? "Balanced ✓" : "Unbalanced") : String(v)}
              </p>
            </div>
          ))}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading report...</div>
        ) : !data || data.rows.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No posted financial records found for this report and filter range.</div>
        ) : (
          <div className="erp-table-wrapper">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                  {columns.map((col) => (
                    <th key={col} className="px-4 py-3">{col.replace(/_/g, " ")}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.rows.map((row, idx) => (
                  <tr key={idx}>
                    {columns.map((col) => (
                      <td key={col} data-label={col.replace(/_/g, " ")} className="px-4 py-3 text-xs text-slate-800">
                        {String(row[col] ?? "—")}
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
