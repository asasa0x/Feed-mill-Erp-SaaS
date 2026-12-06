"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, CheckCircle2, Download } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { useToast } from "@/components/ToastProvider";

const REPORT_TABS = [
  { id: "current_stock", label: "Current Stock" },
  { id: "raw_materials", label: "Raw Materials" },
  { id: "finished_products", label: "Finished Products" },
  { id: "branch_wise", label: "Branch-Wise" },
  { id: "warehouse_wise", label: "Warehouse-Wise" },
  { id: "low_stock", label: "Low Stock" },
  { id: "stock_movement", label: "Stock Movement" },
  { id: "stock_adjustments", label: "Adjustments" },
  { id: "stock_transfers", label: "Transfers" },
  { id: "stock_valuation", label: "Verified Cost Valuation" },
];

export default function InventoryReportsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canExport = hasPermission("inventory.export");

  const [reportType, setReportType] = useState("current_stock");
  const [reportData, setReportData] = useState<{
    summary?: Record<string, unknown>;
    rows: Array<Record<string, unknown>>;
    costing_method?: string;
  } | null>(null);
  const [reconciled, setReconciled] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);

  const loadReport = useCallback(async () => {
    setLoading(true);
    try {
      const [rep, rec] = await Promise.all([
        apiRequest<{
          summary?: Record<string, unknown>;
          rows: Array<Record<string, unknown>>;
          costing_method?: string;
        }>(`/api/v1/inventory/reports/${reportType}`),
        apiRequest<{ reconciled: boolean }>("/api/v1/inventory/reconcile"),
      ]);
      setReportData(rep);
      setReconciled(rec.reconciled);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load report.");
    } finally {
      setLoading(false);
    }
  }, [reportType, notify]);

  useEffect(() => {
    void loadReport();
  }, [loadReport]);

  function exportCsv() {
    if (!reportData || reportData.rows.length === 0) return;
    const cols = Object.keys(reportData.rows[0]).filter((k) => k !== "items");
    const lines = [
      cols.join(","),
      ...reportData.rows.map((r) =>
        cols
          .map((c) => {
            const v = r[c] ?? "";
            return `"${String(v).replaceAll('"', '""')}"`;
          })
          .join(",")
      ),
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `feedmill-${reportType}-report.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const columns =
    reportData && reportData.rows.length > 0
      ? Object.keys(reportData.rows[0])
          .filter((k) => !k.endsWith("_id") && k !== "id" && k !== "items" && k !== "organization_id")
          .slice(0, 8)
      : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <BarChart3 className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Inventory Reports
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Scoped operational reports reconciled directly against posted stock transactions.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {reconciled !== null && (
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
                reconciled
                  ? "bg-emerald-100 text-emerald-900"
                  : "bg-red-100 text-red-900"
              }`}
            >
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              {reconciled ? "Ledger Reconciled" : "Reconciliation Mismatch"}
            </span>
          )}
          {canExport && (
            <button
              type="button"
              onClick={exportCsv}
              disabled={!reportData || reportData.rows.length === 0}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              Export CSV
            </button>
          )}
        </div>
      </div>

      {/* Report Tabs */}
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Report types">
        {REPORT_TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={reportType === t.id}
            onClick={() => setReportType(t.id)}
            className={`min-h-10 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
              reportType === t.id
                ? "bg-emerald-800 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Summary Cards */}
      {reportData?.summary && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries(reportData.summary).map(([k, v]) => (
            <div
              key={k}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
            >
              <p className="text-[11px] font-semibold uppercase text-slate-500">
                {k.replaceAll("_", " ")}
              </p>
              <p className="mt-1 font-mono text-lg font-bold text-slate-900">
                {String(v ?? "—")}
              </p>
            </div>
          ))}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Generating report...</div>
        ) : !reportData || reportData.rows.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No data available for this report.
          </div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Inventory report table">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  {columns.map((col) => (
                    <th key={col} className="px-4 py-3">
                      {col.replaceAll("_", " ")}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {reportData.rows.map((row, idx) => (
                  <tr key={idx}>
                    {columns.map((col) => (
                      <td
                        key={col}
                        data-label={col.replaceAll("_", " ")}
                        className="px-4 py-3 text-xs text-slate-700"
                      >
                        {row[col] === null || row[col] === undefined
                          ? "—"
                          : String(row[col])}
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
