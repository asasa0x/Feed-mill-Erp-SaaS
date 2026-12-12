"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Lock, Percent, Plus, Receipt, Unlock } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  AccountingMapping,
  CashBankAccount,
  ExpenseCategory,
  ExpenseRecord,
  FiscalYear,
  GLAccount,
  TaxRate,
} from "@/lib/accounting-types";
import type { Branch } from "@/lib/types";

export function ExpensesAndTaxesView({ mode }: { mode: "expenses" | "taxes" }) {
  const { hasPermission, session } = useAuth();
  const canExpManage = hasPermission("finance.expenses.manage") || hasPermission("accountant.payments.record");
  const canExpApprove = hasPermission("finance.expenses.approve") || hasPermission("accountant.payments.record");
  const canTaxManage = hasPermission("finance.taxes.manage") || hasPermission("accountant.taxes.manage");
  const canPeriodManage = hasPermission("accounting.periods.manage") || hasPermission("accountant.periods.manage");

  const [categories, setCategories] = useState<ExpenseCategory[]>([]);
  const [expenses, setExpenses] = useState<ExpenseRecord[]>([]);
  const [taxes, setTaxes] = useState<TaxRate[]>([]);
  const [mappings, setMappings] = useState<AccountingMapping[]>([]);
  const [fiscalYears, setFiscalYears] = useState<FiscalYear[]>([]);
  const [glAccounts, setGlAccounts] = useState<GLAccount[]>([]);
  const [cbAccounts, setCbAccounts] = useState<CashBankAccount[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Expense form
  const [catCode, setCatCode] = useState("");
  const [catName, setCatName] = useState("");
  const [catGlId, setCatGlId] = useState("");
  const [expBranchId, setExpBranchId] = useState("");
  const [expCatId, setExpCatId] = useState("");
  const [expCbaId, setExpCbaId] = useState("");
  const [expAmt, setExpAmt] = useState("");
  const [expDesc, setExpDesc] = useState("");

  // Tax form
  const [taxCode, setTaxCode] = useState("");
  const [taxName, setTaxName] = useState("");
  const [taxType, setTaxType] = useState<"gst" | "sales_tax" | "purchase_tax" | "withholding" | "vat" | "other">("gst");
  const [taxPct, setTaxPct] = useState("");

  // Fiscal year form
  const [fyName, setFyName] = useState("");
  const [fyCode, setFyCode] = useState("");
  const [fyStart, setFyStart] = useState("");
  const [fyEnd, setFyEnd] = useState("");

  const load = useCallback(async () => {
    setError(null);
    try {
      const brEndpoint = session?.module === "accountant" ? "/api/v1/accountant/branches" : "/api/v1/branches";
      const [gRes, bRes] = await Promise.all([
        apiRequest<{ accounts: GLAccount[] }>("/api/v1/accounting/accounts?is_active=true").catch(() => ({ accounts: [] })),
        apiRequest<{ branches: Branch[] }>(brEndpoint).catch(() => ({ branches: [] })),
      ]);
      setGlAccounts(gRes.accounts);
      setBranches(bRes.branches);
      if (!expBranchId && bRes.branches.length > 0) setExpBranchId(bRes.branches[0].id);

      if (mode === "expenses") {
        const [cRes, eRes, cbRes] = await Promise.all([
          apiRequest<{ categories: ExpenseCategory[] }>("/api/v1/finance/expense-categories"),
          apiRequest<{ expenses: ExpenseRecord[] }>("/api/v1/finance/expenses"),
          apiRequest<{ accounts: CashBankAccount[] }>("/api/v1/finance/cash-bank/accounts").catch(() => ({ accounts: [] })),
        ]);
        setCategories(cRes.categories);
        setExpenses(eRes.expenses);
        setCbAccounts(cbRes.accounts);
      } else {
        const [tRes, mRes, fRes] = await Promise.all([
          apiRequest<{ tax_rates: TaxRate[] }>("/api/v1/accounting/tax-rates"),
          apiRequest<{ mappings: AccountingMapping[] }>("/api/v1/accounting/mappings").catch(() => ({ mappings: [] })),
          apiRequest<{ fiscal_years: FiscalYear[] }>("/api/v1/accounting/fiscal-years").catch(() => ({ fiscal_years: [] })),
        ]);
        setTaxes(tRes.tax_rates);
        setMappings(mRes.mappings);
        setFiscalYears(fRes.fiscal_years);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load data.");
    }
  }, [mode, session?.module, expBranchId]);

  useEffect(() => {
    void load();
  }, [load]);

  const addCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/finance/expense-categories", {
        method: "POST",
        body: { code: catCode, name: catName, default_gl_account_id: catGlId || null },
      });
      setCatCode("");
      setCatName("");
      setNotice("Expense category added.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create category.");
    }
  };

  const addExpense = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/finance/expenses", {
        method: "POST",
        body: {
          branch_id: expBranchId,
          expense_category_id: expCatId,
          cash_bank_account_id: expCbaId || null,
          expense_date: new Date().toISOString().slice(0, 10),
          amount: expAmt,
          payment_method: "cash",
          description: expDesc,
        },
      });
      setExpAmt("");
      setExpDesc("");
      setNotice("Expense registered.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to register expense.");
    }
  };

  const expenseAction = async (id: string, action: "approve" | "post") => {
    setError(null);
    setNotice(null);
    try {
      const body: Record<string, string> = {};
      if (action === "post") {
        const exp = expenses.find((x) => x.id === id);
        if (!exp?.cash_bank_account_id) {
          const fallbackCba = expCbaId || cbAccounts[0]?.id;
          if (fallbackCba) body.cash_bank_account_id = fallbackCba;
        }
      }
      await apiRequest(`/api/v1/finance/expenses/${id}/${action}`, { method: "POST", body });
      setNotice(`Expense ${action} succeeded.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Failed to ${action} expense.`);
    }
  };

  const toggleTaxActive = async (t: TaxRate) => {
    setError(null);
    try {
      await apiRequest(`/api/v1/accounting/tax-rates/${t.id}`, {
        method: "PATCH",
        body: { is_active: !t.is_active },
      });
      setNotice(`Tax rate ${t.code} ${t.is_active ? "deactivated" : "activated"}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update tax rate.");
    }
  };

  const closeFiscalYear = async (fyId: string, fyNameLabel: string) => {
    if (!window.confirm(`Close fiscal year "${fyNameLabel}" and transfer net profit/loss to Retained Earnings?`)) return;
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/accounting/fiscal-years/${fyId}/close`, { method: "POST", body: {} });
      setNotice(`Fiscal year "${fyNameLabel}" closed.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to close fiscal year.");
    }
  };

  const addTaxRate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/accounting/tax-rates", {
        method: "POST",
        body: { code: taxCode, name: taxName, tax_type: taxType, rate_percent: taxPct },
      });
      setTaxCode("");
      setTaxName("");
      setNotice("Tax rate configured.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create tax rate.");
    }
  };

  const addFiscalYear = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/accounting/fiscal-years", {
        method: "POST",
        body: { name: fyName, code: fyCode, start_date: fyStart, end_date: fyEnd },
      });
      setNotice("Fiscal year created with monthly accounting periods.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create fiscal year.");
    }
  };

  const periodAction = async (pid: string, action: "lock" | "reopen") => {
    const reason = action === "reopen" ? window.prompt("Audited reason for reopening period:") : "";
    if (action === "reopen" && !reason) return;
    try {
      await apiRequest(`/api/v1/accounting/periods/${pid}/${action}`, {
        method: "POST",
        body: { reason },
      });
      setNotice(`Period ${action} completed.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Period action failed.");
    }
  };

  if (mode === "expenses") {
    return (
      <div className="space-y-6">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Receipt className="h-6 w-6 text-emerald-700" />
            Expense Management
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Register branch operating expenses, approve claims, and post directly to the General Ledger.
          </p>
        </div>

        {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
        {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">{notice}</div>}

        {canExpManage && (
          <div className="grid gap-4 lg:grid-cols-2">
            <form onSubmit={addCategory} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
              <h2 className="text-sm font-semibold text-slate-900">Add Expense Category</h2>
              <div className="grid gap-2 sm:grid-cols-3">
                <input required value={catCode} onChange={(e) => setCatCode(e.target.value)} placeholder="Code *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                <input required value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="Category Name *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                <select required value={catGlId} onChange={(e) => setCatGlId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="">Default Expense GL *</option>
                  {glAccounts.filter((a) => a.category === "expenses").map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
                </select>
              </div>
              <button type="submit" className="inline-flex min-h-10 items-center gap-1 rounded-lg bg-slate-800 px-4 py-2 text-xs font-semibold text-white">
                <Plus className="h-3.5 w-3.5" /> Save Category
              </button>
            </form>

            <form onSubmit={addExpense} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
              <h2 className="text-sm font-semibold text-slate-900">Register Operating Expense</h2>
              <div className="grid gap-2 sm:grid-cols-2">
                <select required value={expBranchId} onChange={(e) => setExpBranchId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="">Branch *</option>
                  {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
                </select>
                <select required value={expCatId} onChange={(e) => setExpCatId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="">Expense Category *</option>
                  {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
                <select value={expCbaId} onChange={(e) => setExpCbaId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="">Payment Cash/Bank Account</option>
                  {cbAccounts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
                <input type="number" step="0.01" min="0.01" required value={expAmt} onChange={(e) => setExpAmt(e.target.value)} placeholder="Amount *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                <input required value={expDesc} onChange={(e) => setExpDesc(e.target.value)} placeholder="Description *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2" />
              </div>
              <button type="submit" className="inline-flex min-h-10 items-center gap-1 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white">
                <Plus className="h-3.5 w-3.5" /> Register Expense
              </button>
            </form>
          </div>
        )}

        <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
          {expenses.length === 0 ? <div className="p-8 text-center text-sm text-slate-500">No expenses recorded yet.</div> : (
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Expense #</th>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Branch</th>
                    <th className="px-4 py-3">Category</th>
                    <th className="px-4 py-3">Description</th>
                    <th className="px-4 py-3">Total</th>
                    <th className="px-4 py-3">Status</th>
                    {canExpApprove && <th className="px-4 py-3">Action</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {expenses.map((ex) => (
                    <tr key={ex.id}>
                      <td data-label="Expense #" className="px-4 py-3 font-mono text-xs font-semibold">{ex.expense_number}</td>
                      <td data-label="Date" className="px-4 py-3 text-xs text-slate-600">{ex.expense_date}</td>
                      <td data-label="Branch" className="px-4 py-3 text-xs">{ex.branch_name}</td>
                      <td data-label="Category" className="px-4 py-3 text-xs font-medium">{ex.category_name}</td>
                      <td data-label="Description" className="px-4 py-3 text-slate-800">{ex.description}</td>
                      <td data-label="Total" className="px-4 py-3 font-mono text-xs font-semibold">{Number(ex.total_amount).toFixed(2)}</td>
                      <td data-label="Status" className="px-4 py-3 text-xs font-semibold uppercase">{ex.status}</td>
                      {canExpApprove && (
                        <td data-label="Action" className="px-4 py-3">
                          <div className="flex gap-2">
                            {ex.status === "draft" && <button type="button" onClick={() => void expenseAction(ex.id, "approve")} className="text-xs font-semibold text-blue-700 hover:underline">Approve</button>}
                            {(ex.status === "draft" || ex.status === "approved") && <button type="button" onClick={() => void expenseAction(ex.id, "post")} className="text-xs font-semibold text-emerald-700 hover:underline">Post GL</button>}
                          </div>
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

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <Percent className="h-6 w-6 text-emerald-700" />
          Taxes, Fiscal Periods &amp; Account Mappings
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Configure tax rates, fiscal years, accounting period locks, and default ledger account mappings.
        </p>
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">{notice}</div>}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Tax Rates */}
        <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="text-base font-bold text-slate-900">Configurable Tax Rates</h2>
          {canTaxManage && (
            <form onSubmit={addTaxRate} className="grid gap-2 sm:grid-cols-2">
              <input required value={taxCode} onChange={(e) => setTaxCode(e.target.value)} placeholder="Code (e.g. GST18) *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <input required value={taxName} onChange={(e) => setTaxName(e.target.value)} placeholder="Tax Name *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <select value={taxType} onChange={(e) => setTaxType(e.target.value as typeof taxType)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="gst">GST</option>
                <option value="sales_tax">Sales Tax</option>
                <option value="purchase_tax">Purchase Tax</option>
                <option value="withholding">Withholding Tax</option>
                <option value="vat">VAT</option>
                <option value="other">Other</option>
              </select>
              <input type="number" step="0.01" min="0" max="100" required value={taxPct} onChange={(e) => setTaxPct(e.target.value)} placeholder="Rate % *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <button type="submit" className="min-h-10 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white sm:col-span-2">Add Tax Rate</button>
            </form>
          )}
          <div className="divide-y divide-slate-100 text-sm">
            {taxes.length === 0 ? <p className="text-xs text-slate-500">No tax rates configured.</p> : taxes.map((t) => (
              <div key={t.id} className="flex items-center justify-between py-2">
                <div>
                  <span className="font-mono text-xs font-bold">{t.code}</span> — {t.name}
                  <span className="ml-2 text-xs uppercase text-slate-500">({t.tax_type})</span>
                </div>
                <div className="flex items-center gap-3">
                  <span className="font-mono font-bold text-emerald-800">{Number(t.rate_percent).toFixed(2)}%</span>
                  {canTaxManage && (
                    <button type="button" onClick={() => void toggleTaxActive(t)} className={`text-xs font-semibold hover:underline ${t.is_active ? "text-red-700" : "text-emerald-700"}`}>
                      {t.is_active ? "Disable" : "Enable"}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Fiscal Years & Period Locks */}
        <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="text-base font-bold text-slate-900">Fiscal Years & Accounting Periods</h2>
          {canPeriodManage && (
            <form onSubmit={addFiscalYear} className="grid gap-2 sm:grid-cols-2">
              <input required value={fyCode} onChange={(e) => setFyCode(e.target.value)} placeholder="FY Code *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <input required value={fyName} onChange={(e) => setFyName(e.target.value)} placeholder="FY Name *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <input type="date" required value={fyStart} onChange={(e) => setFyStart(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <input type="date" required value={fyEnd} onChange={(e) => setFyEnd(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <button type="submit" className="min-h-10 rounded-lg bg-slate-800 px-4 py-2 text-xs font-semibold text-white sm:col-span-2">Create Fiscal Year (12 Monthly Periods)</button>
            </form>
          )}
          {fiscalYears.map((fy) => (
            <div key={fy.id} className="rounded-lg border border-slate-200 p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-900">{fy.name} ({fy.start_date} → {fy.end_date})</span>
                <div className="flex items-center gap-2">
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold uppercase">{fy.status}</span>
                  {canPeriodManage && fy.status === "open" && (
                    <button type="button" onClick={() => void closeFiscalYear(fy.id, fy.name)} className="text-xs font-semibold text-red-700 hover:underline">Close Year</button>
                  )}
                </div>
              </div>
              <div className="mt-2 grid grid-cols-2 gap-1.5 sm:grid-cols-3">
                {(fy.periods || []).map((p) => (
                  <div key={p.id} className="flex items-center justify-between rounded bg-slate-50 px-2 py-1 text-xs">
                    <span>{p.name}</span>
                    {canPeriodManage && (
                      p.status === "open" ? (
                        <button type="button" onClick={() => void periodAction(p.id, "lock")} title="Lock period" className="text-amber-700 hover:underline"><Lock className="h-3.5 w-3.5" /></button>
                      ) : (
                        <button type="button" onClick={() => void periodAction(p.id, "reopen")} title="Reopen period" className="text-emerald-700 hover:underline"><Unlock className="h-3.5 w-3.5" /></button>
                      )
                    )}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </section>
      </div>

      {/* Configured Accounting Mappings */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <h2 className="mb-3 text-base font-bold text-slate-900">Default Ledger Account Mappings ({mappings.length})</h2>
        {mappings.length === 0 ? <p className="text-sm text-slate-500">No account mappings configured yet. Load the default accounts in Accounting → Chart of Accounts to populate standard ledger mappings.</p> : (
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {mappings.map((m) => (
              <div key={m.id} className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs">
                <span className="font-mono font-semibold text-slate-700">{m.mapping_key}</span>
                <span className="text-emerald-800">{m.account_code} {m.account_name}</span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
