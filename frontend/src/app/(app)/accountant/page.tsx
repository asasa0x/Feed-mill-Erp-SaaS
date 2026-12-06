"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  Banknote,
  Building2,
  Calculator,
  Clock,
  CreditCard,
  Factory,
  Landmark,
  TrendingUp,
} from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type { Branch } from "@/lib/types";
import type { JournalEntry } from "@/lib/accounting-types";
import { StatusBadge } from "@/components/StatusBadge";

interface BranchFinanceOverview {
  branch_id: string;
  branch_name: string;
  branch_code: string;
  monthly_revenue: string;
  monthly_expenses: string;
  monthly_net: string;
  receivables: string;
  payables: string;
}

interface AccountantDashboardData {
  module: string;
  role: { code: string; name: string };
  organization: {
    id: string;
    name: string;
    legal_name: string | null;
    registration_number: string | null;
    tax_id: string | null;
    contact_email: string;
    contact_phone: string | null;
    country: string;
    currency: string;
    timezone: string;
    status: string;
  };
  authorized_branches: Branch[];
  metrics: {
    authorized_branch_count: number;
    active_authorized_branches: number;
    total_receivables: string;
    total_payables: string;
    outstanding_invoices: number;
    overdue_invoices: number;
    cash_balance: string;
    bank_balance: string;
    monthly_revenue: string;
    monthly_cogs: string;
    monthly_expenses: string;
    monthly_net_profit: string;
    pending_approvals: number;
    pending_journals: number;
    pending_expenses: number;
    pending_payrolls: number;
  };
  recent_journals: JournalEntry[];
  branch_financial_overview: BranchFinanceOverview[];
  phase_notice: string;
}

const fmtMoney = (currency: string, val: string | number) =>
  `${currency} ${Number(val || 0).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export default function AccountantDashboardPage() {
  const [data, setData] = useState<AccountantDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const res = await apiRequest<AccountantDashboardData>(
          "/api/v1/accountant/dashboard"
        );
        setData(res);
      } catch (err) {
        setError(
          err instanceof ApiError
            ? err.message
            : "Unable to load accountant dashboard."
        );
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-64 animate-pulse rounded bg-slate-200" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-xl border border-slate-200 bg-white" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-800"
      >
        {error || "Accountant dashboard unavailable."}
      </div>
    );
  }

  const ccy = data.organization.currency || "PKR";
  const m = data.metrics;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Calculator className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Accountant Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Live Accounting, Finance, Cash/Bank & Branch Financial Overview for {data.organization.name}.
          </p>
        </div>
        <StatusBadge active={data.organization.status === "active"} />
      </div>

      {/* Live Financial KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
            <span>Total Receivables</span>
            <Banknote className="h-4 w-4 text-emerald-700" />
          </div>
          <p className="mt-2 font-mono text-xl font-bold text-slate-900">{fmtMoney(ccy, m.total_receivables)}</p>
          <p className="mt-1 text-xs text-slate-500">Open customer invoices</p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
            <span>Total Payables</span>
            <CreditCard className="h-4 w-4 text-amber-700" />
          </div>
          <p className="mt-2 font-mono text-xl font-bold text-slate-900">{fmtMoney(ccy, m.total_payables)}</p>
          <p className="mt-1 text-xs text-slate-500">Open supplier bills</p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
            <span>Cash & Bank Balances</span>
            <Landmark className="h-4 w-4 text-emerald-700" />
          </div>
          <p className="mt-2 font-mono text-lg font-bold text-emerald-800">Cash: {fmtMoney(ccy, m.cash_balance)}</p>
          <p className="mt-0.5 font-mono text-sm font-semibold text-slate-700">Bank: {fmtMoney(ccy, m.bank_balance)}</p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
            <span>Invoices & Approvals</span>
            <AlertCircle className="h-4 w-4 text-red-600" />
          </div>
          <p className="mt-2 text-lg font-bold text-slate-900">
            {m.outstanding_invoices} Open · <span className="text-red-700">{m.overdue_invoices} Overdue</span>
          </p>
          <p className="mt-1 flex items-center gap-1 text-xs text-slate-600">
            <Clock className="h-3.5 w-3.5" /> {m.pending_approvals} pending approval(s)
          </p>
        </div>
      </div>

      {/* Monthly Profit & Loss Summary */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <TrendingUp className="h-4 w-4 text-emerald-800" />
            Current Month Profit & Loss Summary (Posted Ledger)
          </h2>
          <Link href="/accountant/accounting/profit-and-loss" className="text-xs font-semibold text-emerald-700 hover:underline">
            Open Full P&L →
          </Link>
        </div>
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-lg bg-slate-50 p-4">
            <p className="text-xs font-semibold uppercase text-slate-500">Monthly Revenue</p>
            <p className="mt-1 font-mono text-lg font-bold text-emerald-800">{fmtMoney(ccy, m.monthly_revenue)}</p>
          </div>
          <div className="rounded-lg bg-slate-50 p-4">
            <p className="text-xs font-semibold uppercase text-slate-500">Cost of Goods Sold</p>
            <p className="mt-1 font-mono text-lg font-bold text-slate-900">{fmtMoney(ccy, m.monthly_cogs)}</p>
          </div>
          <div className="rounded-lg bg-slate-50 p-4">
            <p className="text-xs font-semibold uppercase text-slate-500">Monthly Expenses</p>
            <p className="mt-1 font-mono text-lg font-bold text-amber-800">{fmtMoney(ccy, m.monthly_expenses)}</p>
          </div>
          <div className="rounded-lg bg-emerald-50 p-4">
            <p className="text-xs font-semibold uppercase text-emerald-800">Net Profit / (Loss)</p>
            <p className="mt-1 font-mono text-lg font-bold text-emerald-950">{fmtMoney(ccy, m.monthly_net_profit)}</p>
          </div>
        </div>
      </section>

      {/* Branch-Wise Financial Overview */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="mb-4 flex items-center gap-2 text-base font-semibold text-slate-900">
          <Factory className="h-4 w-4 text-emerald-800" aria-hidden="true" />
          Branch-Wise Financial Overview ({data.metrics.authorized_branch_count})
        </h2>
        {data.branch_financial_overview.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">
            No branches assigned to your accountant profile yet.
          </p>
        ) : (
          <div className="erp-table-wrapper">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Branch</th>
                  <th className="px-4 py-3">Code</th>
                  <th className="px-4 py-3">Month Revenue</th>
                  <th className="px-4 py-3">Month Expenses</th>
                  <th className="px-4 py-3">Receivables</th>
                  <th className="px-4 py-3">Payables</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.branch_financial_overview.map((b) => (
                  <tr key={b.branch_id}>
                    <td data-label="Branch" className="px-4 py-3 font-medium text-slate-900">{b.branch_name}</td>
                    <td data-label="Code" className="px-4 py-3 font-mono text-xs text-slate-600">{b.branch_code}</td>
                    <td data-label="Month Revenue" className="px-4 py-3 font-mono text-xs">{fmtMoney(ccy, b.monthly_revenue)}</td>
                    <td data-label="Month Expenses" className="px-4 py-3 font-mono text-xs">{fmtMoney(ccy, b.monthly_expenses)}</td>
                    <td data-label="Receivables" className="px-4 py-3 font-mono text-xs text-emerald-800">{fmtMoney(ccy, b.receivables)}</td>
                    <td data-label="Payables" className="px-4 py-3 font-mono text-xs text-amber-800">{fmtMoney(ccy, b.payables)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Recent Journal Entries */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <Building2 className="h-4 w-4 text-emerald-800" />
            Recent Journal Entries
          </h2>
          <Link href="/accountant/accounting/journals" className="text-xs font-semibold text-emerald-700 hover:underline">
            View All Journals →
          </Link>
        </div>
        {data.recent_journals.length === 0 ? (
          <p className="text-sm text-slate-500">No journal entries recorded yet.</p>
        ) : (
          <div className="erp-table-wrapper">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Journal #</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">Amount</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.recent_journals.map((j) => (
                  <tr key={j.id}>
                    <td data-label="Journal #" className="px-4 py-3 font-mono text-xs font-semibold">{j.journal_number}</td>
                    <td data-label="Date" className="px-4 py-3 text-xs text-slate-600">{j.entry_date}</td>
                    <td data-label="Description" className="px-4 py-3 text-slate-800">{j.description}</td>
                    <td data-label="Amount" className="px-4 py-3 font-mono text-xs font-semibold">{fmtMoney(ccy, j.total_debit)}</td>
                    <td data-label="Status" className="px-4 py-3 text-xs font-semibold uppercase">{j.status.replace("_", " ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
