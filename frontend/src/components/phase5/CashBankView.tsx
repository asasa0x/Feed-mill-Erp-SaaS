"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCheck, Landmark, Plus } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { CashBankAccount, CashBankTransaction, GLAccount } from "@/lib/accounting-types";
import type { Branch } from "@/lib/types";

export function CashBankView({ mode = "accounts" }: { mode?: "accounts" | "reconciliation" }) {
  const { hasPermission, session } = useAuth();
  const canManage = hasPermission("finance.cash_bank.manage") || hasPermission("accountant.payments.record");

  const [accounts, setAccounts] = useState<CashBankAccount[]>([]);
  const [txs, setTxs] = useState<CashBankTransaction[]>([]);
  const [glAccounts, setGlAccounts] = useState<GLAccount[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [showAccForm, setShowAccForm] = useState(false);
  const [accCode, setAccCode] = useState("");
  const [accName, setAccName] = useState("");
  const [accType, setAccType] = useState<"cash" | "bank">("bank");
  const [glId, setGlId] = useState("");
  const [accBranchId, setAccBranchId] = useState("");
  const [bankName, setBankName] = useState("");
  const [openBal, setOpenBal] = useState("0");

  const [showTxForm, setShowTxForm] = useState(false);
  const [txBranchId, setTxBranchId] = useState("");
  const [txAccId, setTxAccId] = useState("");
  const [txType, setTxType] = useState<"cash_receipt" | "cash_payment" | "bank_receipt" | "bank_payment" | "internal_transfer">("bank_receipt");
  const [counterCbaId, setCounterCbaId] = useState("");
  const [counterGlId, setCounterGlId] = useState("");
  const [txAmount, setTxAmount] = useState("");
  const [txDesc, setTxDesc] = useState("");
  const [txMethod, setTxMethod] = useState<"cash" | "bank_transfer" | "cheque" | "other">("bank_transfer");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const brEndpoint = session?.module === "accountant" ? "/api/v1/accountant/branches" : "/api/v1/branches";
      const [aRes, tRes, gRes, bRes] = await Promise.all([
        apiRequest<{ accounts: CashBankAccount[] }>("/api/v1/finance/cash-bank/accounts"),
        apiRequest<{ transactions: CashBankTransaction[] }>("/api/v1/finance/cash-bank/transactions"),
        apiRequest<{ accounts: GLAccount[] }>("/api/v1/accounting/accounts?is_active=true").catch(() => ({ accounts: [] })),
        apiRequest<{ branches: Branch[] }>(brEndpoint).catch(() => ({ branches: [] })),
      ]);
      setAccounts(aRes.accounts);
      setTxs(tRes.transactions);
      setGlAccounts(gRes.accounts);
      setBranches(bRes.branches);
      if (!txBranchId && bRes.branches.length > 0) setTxBranchId(bRes.branches[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load cash & bank data.");
    } finally {
      setLoading(false);
    }
  }, [session?.module, txBranchId]);

  useEffect(() => {
    void load();
  }, [load]);

  const createAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/finance/cash-bank/accounts", {
        method: "POST",
        body: {
          code: accCode,
          name: accName,
          account_type: accType,
          gl_account_id: glId,
          branch_id: accBranchId || null,
          bank_name: bankName || null,
          opening_balance: openBal || "0",
        },
      });
      setShowAccForm(false);
      setAccCode("");
      setAccName("");
      setNotice("Cash/bank account created.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create account.");
    }
  };

  const recordTx = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/finance/cash-bank/transactions", {
        method: "POST",
        body: {
          branch_id: txBranchId,
          cash_bank_account_id: txAccId,
          counter_cash_bank_account_id: txType === "internal_transfer" ? counterCbaId : null,
          counter_gl_account_id: txType !== "internal_transfer" ? counterGlId : null,
          transaction_type: txType,
          transaction_date: new Date().toISOString().slice(0, 10),
          amount: txAmount,
          payment_method: txMethod,
          description: txDesc,
        },
      });
      setShowTxForm(false);
      setTxAmount("");
      setTxDesc("");
      setNotice("Cash/bank transaction recorded and posted to General Ledger.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to record transaction.");
    }
  };

  const reconcile = async (tx: CashBankTransaction) => {
    const ref = window.prompt(`Enter bank statement reference for ${tx.transaction_number}:`);
    if (!ref) return;
    try {
      await apiRequest(`/api/v1/finance/cash-bank/transactions/${tx.id}/reconcile`, {
        method: "POST",
        body: { statement_reference: ref },
      });
      setNotice(`Transaction ${tx.transaction_number} reconciled.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reconciliation failed.");
    }
  };

  const bankAccountIds = new Set(accounts.filter((a) => a.account_type === "bank").map((a) => a.id));
  const visibleTxs =
    mode === "reconciliation"
      ? txs.filter((t) => bankAccountIds.size === 0 || bankAccountIds.has(t.cash_bank_account_id))
      : txs;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Landmark className="h-6 w-6 text-emerald-700" />
            {mode === "reconciliation" ? "Bank Reconciliation" : "Cash & Bank Management"}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            {mode === "reconciliation"
              ? "Match cash/bank transactions against bank statements with audited statement references."
              : "Manage branch cash boxes, bank accounts, receipts, payments, and internal fund transfers."}
          </p>
        </div>
        {canManage && mode === "accounts" && (
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => setShowAccForm((s) => !s)} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white">
              <Plus className="h-4 w-4" /> New Cash/Bank Account
            </button>
            <button type="button" onClick={() => setShowTxForm((s) => !s)} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-emerald-700 bg-white px-4 py-2 text-sm font-semibold text-emerald-800">
              <Plus className="h-4 w-4" /> Record Transaction / Transfer
            </button>
          </div>
        )}
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">{notice}</div>}

      {showAccForm && (
        <form onSubmit={createAccount} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-2 lg:grid-cols-4">
          <input required value={accCode} onChange={(e) => setAccCode(e.target.value)} placeholder="Code (e.g. BANK-01) *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <input required value={accName} onChange={(e) => setAccName(e.target.value)} placeholder="Account Name *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <select value={accType} onChange={(e) => setAccType(e.target.value as "cash" | "bank")} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="bank">Bank Account</option>
            <option value="cash">Cash Account</option>
          </select>
          <select required value={glId} onChange={(e) => setGlId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Linked GL Account *</option>
            {glAccounts.filter((g) => g.category === "assets").map((g) => <option key={g.id} value={g.id}>{g.code} — {g.name}</option>)}
          </select>
          <select value={accBranchId} onChange={(e) => setAccBranchId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Organization-Wide</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
          <input value={bankName} onChange={(e) => setBankName(e.target.value)} placeholder="Bank Name (optional)" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <input type="number" step="0.01" value={openBal} onChange={(e) => setOpenBal(e.target.value)} placeholder="Opening Balance" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <div className="flex gap-2">
            <button type="submit" className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white">Save</button>
            <button type="button" onClick={() => setShowAccForm(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
          </div>
        </form>
      )}

      {showTxForm && (
        <form onSubmit={recordTx} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-2 lg:grid-cols-4">
          <select required value={txBranchId} onChange={(e) => setTxBranchId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Select Branch *</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
          <select value={txType} onChange={(e) => setTxType(e.target.value as typeof txType)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="bank_receipt">Bank Receipt</option>
            <option value="bank_payment">Bank Payment</option>
            <option value="cash_receipt">Cash Receipt</option>
            <option value="cash_payment">Cash Payment</option>
            <option value="internal_transfer">Internal Fund Transfer</option>
          </select>
          <select required value={txAccId} onChange={(e) => setTxAccId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Source / Primary Account *</option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.current_balance})</option>)}
          </select>
          {txType === "internal_transfer" ? (
            <select required value={counterCbaId} onChange={(e) => setCounterCbaId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
              <option value="">Destination Account *</option>
              {accounts.filter((a) => a.id !== txAccId).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
          ) : (
            <select required value={counterGlId} onChange={(e) => setCounterGlId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
              <option value="">Counter GL Account *</option>
              {glAccounts.map((g) => <option key={g.id} value={g.id}>{g.code} — {g.name}</option>)}
            </select>
          )}
          <input type="number" step="0.01" min="0.01" required value={txAmount} onChange={(e) => setTxAmount(e.target.value)} placeholder="Amount *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <select value={txMethod} onChange={(e) => setTxMethod(e.target.value as typeof txMethod)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="bank_transfer">Bank Transfer</option>
            <option value="cash">Cash</option>
            <option value="cheque">Cheque</option>
            <option value="other">Other</option>
          </select>
          <input required value={txDesc} onChange={(e) => setTxDesc(e.target.value)} placeholder="Description *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2" />
          <div className="flex gap-2 sm:col-span-2 lg:col-span-4">
            <button type="submit" className="min-h-11 rounded-lg bg-emerald-700 px-5 py-2 text-sm font-semibold text-white">Post Transaction</button>
            <button type="button" onClick={() => setShowTxForm(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
          </div>
        </form>
      )}

      {mode === "accounts" && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {accounts.map((a) => (
            <div key={a.id} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-semibold text-slate-500">{a.code}</span>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold uppercase text-slate-700">{a.account_type}</span>
              </div>
              <h3 className="mt-2 text-base font-bold text-slate-900">{a.name}</h3>
              <p className="text-xs text-slate-500">{a.bank_name || a.gl_account_name || "Cash Book"}</p>
              <p className="mt-3 font-mono text-2xl font-bold text-emerald-800">
                {a.currency} {Number(a.current_balance).toLocaleString(undefined, { minimumFractionDigits: 2 })}
              </p>
            </div>
          ))}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-4 py-3 text-sm font-semibold text-slate-800">
          {mode === "reconciliation" ? "Transactions for Reconciliation" : "Cash & Bank Book Transactions"}
        </div>
        {loading ? <div className="p-8 text-center text-sm text-slate-500">Loading...</div> : visibleTxs.length === 0 ? <div className="p-8 text-center text-sm text-slate-500">No cash or bank transactions yet.</div> : (
          <div className="erp-table-wrapper">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Tx #</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Account</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">Amount</th>
                  <th className="px-4 py-3">Reconciliation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {visibleTxs.map((t) => (
                  <tr key={t.id}>
                    <td data-label="Tx #" className="px-4 py-3 font-mono text-xs font-semibold">{t.transaction_number}</td>
                    <td data-label="Date" className="px-4 py-3 text-xs text-slate-600">{t.transaction_date}</td>
                    <td data-label="Account" className="px-4 py-3 font-medium">{t.account_name}</td>
                    <td data-label="Type" className="px-4 py-3 text-xs uppercase text-slate-600">{t.transaction_type.replace("_", " ")}</td>
                    <td data-label="Description" className="px-4 py-3 text-slate-800">{t.description}</td>
                    <td data-label="Amount" className="px-4 py-3 font-mono text-xs font-semibold">{Number(t.amount).toFixed(2)}</td>
                    <td data-label="Reconciliation" className="px-4 py-3">
                      {t.is_reconciled ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
                          <CheckCheck className="h-3.5 w-3.5" /> {t.statement_reference}
                        </span>
                      ) : canManage ? (
                        <button type="button" onClick={() => void reconcile(t)} className="text-xs font-semibold text-emerald-700 hover:underline">
                          Reconcile
                        </button>
                      ) : (
                        <span className="text-xs text-slate-400">Pending</span>
                      )}
                    </td>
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
