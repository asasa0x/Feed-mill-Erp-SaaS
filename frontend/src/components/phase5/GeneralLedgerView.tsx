"use client";

import React, { useEffect, useState } from "react";
import { BookMarked } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type { GLAccount } from "@/lib/accounting-types";

interface LedgerResponse {
  account: GLAccount;
  opening_balance: string;
  total_debit: string;
  total_credit: string;
  closing_balance: string;
  entries: Array<{
    journal_id: string;
    journal_number: string;
    entry_date: string;
    reference_number: string | null;
    source_type: string;
    description: string;
    debit_amount: string;
    credit_amount: string;
    running_balance: string;
  }>;
}

export function GeneralLedgerView() {
  const [accounts, setAccounts] = useState<GLAccount[]>([]);
  const [accountId, setAccountId] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [ledger, setLedger] = useState<LedgerResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const res = await apiRequest<{ accounts: GLAccount[] }>("/api/v1/accounting/accounts");
        setAccounts(res.accounts);
        if (res.accounts.length > 0) setAccountId(res.accounts[0].id);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Failed to load accounts.");
      }
    })();
  }, []);

  useEffect(() => {
    if (!accountId) return;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const qs = new URLSearchParams({ account_id: accountId });
        if (dateFrom) qs.set("date_from", dateFrom);
        if (dateTo) qs.set("date_to", dateTo);
        const res = await apiRequest<LedgerResponse>(`/api/v1/accounting/ledger?${qs.toString()}`);
        setLedger(res);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Unable to load general ledger.");
      } finally {
        setLoading(false);
      }
    })();
  }, [accountId, dateFrom, dateTo]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <BookMarked className="h-6 w-6 text-emerald-700" />
          General Ledger
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Account-wise posted double-entry transaction ledger with opening, running, and closing balances.
        </p>
      </div>

      <div className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-3">
        <div>
          <label className="block text-xs font-semibold uppercase text-slate-500">GL Account</label>
          <select
            value={accountId}
            onChange={(e) => setAccountId(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.code} — {a.name} ({a.category})
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs font-semibold uppercase text-slate-500">From Date</label>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="block text-xs font-semibold uppercase text-slate-500">To Date</label>
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}

      {ledger && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: "Opening Balance", value: ledger.opening_balance },
              { label: "Total Debits", value: ledger.total_debit },
              { label: "Total Credits", value: ledger.total_credit },
              { label: "Closing Balance", value: ledger.closing_balance },
            ].map((k) => (
              <div key={k.label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-semibold uppercase text-slate-500">{k.label}</p>
                <p className="mt-1 font-mono text-xl font-bold text-slate-900">
                  {Number(k.value).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                </p>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            {loading ? (
              <div className="p-8 text-center text-sm text-slate-500">Loading ledger lines...</div>
            ) : ledger.entries.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">
                No posted ledger entries for this account in the selected range.
              </div>
            ) : (
              <div className="erp-table-wrapper">
                <table className="erp-table text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                      <th className="px-4 py-3">Date</th>
                      <th className="px-4 py-3">Journal #</th>
                      <th className="px-4 py-3">Source</th>
                      <th className="px-4 py-3">Description</th>
                      <th className="px-4 py-3">Debit</th>
                      <th className="px-4 py-3">Credit</th>
                      <th className="px-4 py-3">Running Balance</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {ledger.entries.map((e, i) => (
                      <tr key={`${e.journal_id}-${i}`}>
                        <td data-label="Date" className="px-4 py-3 text-xs text-slate-600">{e.entry_date}</td>
                        <td data-label="Journal #" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">{e.journal_number}</td>
                        <td data-label="Source" className="px-4 py-3 text-xs uppercase text-slate-500">{e.source_type.replace("_", " ")}</td>
                        <td data-label="Description" className="px-4 py-3 text-slate-800">{e.description}</td>
                        <td data-label="Debit" className="px-4 py-3 font-mono text-xs text-slate-800">{Number(e.debit_amount).toFixed(2)}</td>
                        <td data-label="Credit" className="px-4 py-3 font-mono text-xs text-slate-800">{Number(e.credit_amount).toFixed(2)}</td>
                        <td data-label="Running Balance" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">{Number(e.running_balance).toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
