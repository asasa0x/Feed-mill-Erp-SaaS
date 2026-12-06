"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CreditCard, Plus, ReceiptText } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { CashBankAccount, PaymentRecord, SupplierInvoice, TaxRate } from "@/lib/accounting-types";
import type { Branch } from "@/lib/types";

interface SimpleSupplier {
  id: string;
  company_name: string;
}

export function PayablesView({ mode = "overview" }: { mode?: "overview" | "invoices" | "payments" }) {
  const { hasPermission, session } = useAuth();
  const canManageInv = hasPermission("finance.ap.manage") || hasPermission("accountant.invoices.manage");
  const canPay = hasPermission("finance.ap.manage") || hasPermission("accountant.payments.record");

  const [invoices, setInvoices] = useState<SupplierInvoice[]>([]);
  const [payments, setPayments] = useState<PaymentRecord[]>([]);
  const [suppliers, setSuppliers] = useState<SimpleSupplier[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [accounts, setAccounts] = useState<CashBankAccount[]>([]);
  const [taxes, setTaxes] = useState<TaxRate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Invoice form
  const [showInvForm, setShowInvForm] = useState(false);
  const [branchId, setBranchId] = useState("");
  const [supplierId, setSupplierId] = useState("");
  const [billNo, setBillNo] = useState("");
  const [invDate, setInvDate] = useState(new Date().toISOString().slice(0, 10));
  const [dueDate, setDueDate] = useState(new Date().toISOString().slice(0, 10));
  const [lineDesc, setLineDesc] = useState("");
  const [lineQty, setLineQty] = useState("100");
  const [linePrice, setLinePrice] = useState("80");
  const [taxRateId, setTaxRateId] = useState("");

  // Payment form
  const [showPayForm, setShowPayForm] = useState(false);
  const [payInvId, setPayInvId] = useState("");
  const [payAccountId, setPayAccountId] = useState("");
  const [payAmount, setPayAmount] = useState("");
  const [payMethod, setPayMethod] = useState<"bank_transfer" | "cash" | "cheque" | "other">("bank_transfer");
  const [payRef, setPayRef] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const supEndpoint = session?.module === "accountant" ? "/api/v1/accountant/suppliers" : "/api/v1/suppliers";
      const brEndpoint = session?.module === "accountant" ? "/api/v1/accountant/branches" : "/api/v1/branches";
      const [invRes, payRes, supRes, brRes, cbaRes, taxRes] = await Promise.all([
        apiRequest<{ invoices: SupplierInvoice[] }>("/api/v1/finance/ap/invoices"),
        apiRequest<{ payments: PaymentRecord[] }>("/api/v1/finance/ap/payments"),
        apiRequest<{ suppliers: SimpleSupplier[] }>(supEndpoint).catch(() => ({ suppliers: [] })),
        apiRequest<{ branches: Branch[] }>(brEndpoint).catch(() => ({ branches: [] })),
        apiRequest<{ accounts: CashBankAccount[] }>("/api/v1/finance/cash-bank/accounts").catch(() => ({ accounts: [] })),
        apiRequest<{ tax_rates: TaxRate[] }>("/api/v1/accounting/tax-rates").catch(() => ({ tax_rates: [] })),
      ]);
      setInvoices(invRes.invoices);
      setPayments(payRes.payments);
      setSuppliers(supRes.suppliers);
      setBranches(brRes.branches);
      setAccounts(cbaRes.accounts);
      setTaxes(taxRes.tax_rates);
      if (!branchId && brRes.branches.length > 0) setBranchId(brRes.branches[0].id);
      if (!payAccountId && cbaRes.accounts.length > 0) setPayAccountId(cbaRes.accounts[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load Accounts Payable.");
    } finally {
      setLoading(false);
    }
  }, [session?.module, branchId, payAccountId]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreateInvoice = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await apiRequest("/api/v1/finance/ap/invoices", {
        method: "POST",
        body: {
          branch_id: branchId,
          supplier_id: supplierId,
          supplier_bill_number: billNo || null,
          invoice_date: invDate,
          due_date: dueDate,
          post_immediately: true,
          items: [
            {
              description: lineDesc,
              quantity: lineQty,
              unit: "KG",
              unit_price: linePrice,
              tax_rate_id: taxRateId || null,
            },
          ],
        },
      });
      setShowInvForm(false);
      setLineDesc("");
      setBillNo("");
      setNotice("Supplier invoice registered and posted to Accounts Payable.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to register supplier invoice.");
    }
  };

  const handleRecordPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const inv = invoices.find((i) => i.id === payInvId);
    if (!inv) {
      setError("Select an unpaid or partially paid invoice.");
      return;
    }
    try {
      await apiRequest("/api/v1/finance/ap/payments", {
        method: "POST",
        body: {
          branch_id: inv.branch_id,
          supplier_id: inv.supplier_id,
          supplier_invoice_id: inv.id,
          cash_bank_account_id: payAccountId,
          payment_date: new Date().toISOString().slice(0, 10),
          amount: payAmount,
          payment_method: payMethod,
          reference_number: payRef || null,
        },
      });
      setShowPayForm(false);
      setPayAmount("");
      setPayRef("");
      setNotice("Supplier payment recorded and posted to General Ledger.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to record supplier payment.");
    }
  };

  const totalPayable = invoices.reduce((s, i) => s + Number(i.balance_due), 0);
  const overdueCount = invoices.filter((i) => i.status === "overdue").length;
  const heading = mode === "invoices" ? "Supplier Invoices" : mode === "payments" ? "Supplier Payments" : "Accounts Payable";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            {mode === "payments" ? <CreditCard className="h-6 w-6 text-emerald-700" /> : <ReceiptText className="h-6 w-6 text-emerald-700" />}
            {heading}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Supplier bills, partial & multiple payments, overdue tracking, and General Ledger AP integration.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canManageInv && mode !== "payments" && (
            <button type="button" onClick={() => setShowInvForm((s) => !s)} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800">
              <Plus className="h-4 w-4" /> Register Supplier Invoice
            </button>
          )}
          {canPay && mode !== "invoices" && (
            <button type="button" onClick={() => setShowPayForm((s) => !s)} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-emerald-700 bg-white px-4 py-2 text-sm font-semibold text-emerald-800 hover:bg-emerald-50">
              <Plus className="h-4 w-4" /> Record Supplier Payment
            </button>
          )}
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <p className="text-xs font-semibold uppercase text-slate-500">Total Payables</p>
          <p className="mt-1 font-mono text-xl font-bold text-slate-900">{totalPayable.toLocaleString(undefined, { minimumFractionDigits: 2 })}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <p className="text-xs font-semibold uppercase text-slate-500">Supplier Invoices</p>
          <p className="mt-1 text-xl font-bold text-slate-900">{invoices.length}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <p className="text-xs font-semibold uppercase text-slate-500">Overdue Bills</p>
          <p className="mt-1 text-xl font-bold text-red-700">{overdueCount}</p>
        </div>
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">{notice}</div>}

      {showInvForm && (
        <form onSubmit={handleCreateInvoice} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-2 lg:grid-cols-4">
          <select required value={branchId} onChange={(e) => setBranchId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Select Branch *</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
          <select required value={supplierId} onChange={(e) => setSupplierId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Select Supplier *</option>
            {suppliers.map((s) => <option key={s.id} value={s.id}>{s.company_name}</option>)}
          </select>
          <input value={billNo} onChange={(e) => setBillNo(e.target.value)} placeholder="Supplier Bill #" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <select value={taxRateId} onChange={(e) => setTaxRateId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">No Tax</option>
            {taxes.map((t) => <option key={t.id} value={t.id}>{t.code} ({t.rate_percent}%)</option>)}
          </select>
          <input type="date" required value={invDate} onChange={(e) => setInvDate(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <input type="date" required value={dueDate} onChange={(e) => setDueDate(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <input required value={lineDesc} onChange={(e) => setLineDesc(e.target.value)} placeholder="Item Description *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <div className="grid grid-cols-2 gap-2">
            <input type="number" step="0.01" min="0.01" required value={lineQty} onChange={(e) => setLineQty(e.target.value)} placeholder="Qty" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" step="0.01" min="0" required value={linePrice} onChange={(e) => setLinePrice(e.target.value)} placeholder="Unit Price" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </div>
          <div className="flex gap-2 sm:col-span-2 lg:col-span-4">
            <button type="submit" className="min-h-11 rounded-lg bg-emerald-700 px-5 py-2 text-sm font-semibold text-white">Post Supplier Invoice</button>
            <button type="button" onClick={() => setShowInvForm(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
          </div>
        </form>
      )}

      {showPayForm && (
        <form onSubmit={handleRecordPayment} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-2 lg:grid-cols-5">
          <select required value={payInvId} onChange={(e) => { setPayInvId(e.target.value); const f = invoices.find((x) => x.id === e.target.value); if (f) setPayAmount(f.balance_due); }} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Select Open Invoice *</option>
            {invoices.filter((i) => Number(i.balance_due) > 0).map((i) => (
              <option key={i.id} value={i.id}>{i.invoice_number} — {i.supplier_name} (Due: {i.balance_due})</option>
            ))}
          </select>
          <select required value={payAccountId} onChange={(e) => setPayAccountId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Cash / Bank Account *</option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.current_balance})</option>)}
          </select>
          <input type="number" step="0.01" min="0.01" required value={payAmount} onChange={(e) => setPayAmount(e.target.value)} placeholder="Payment Amount *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <select value={payMethod} onChange={(e) => setPayMethod(e.target.value as typeof payMethod)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="bank_transfer">Bank Transfer</option>
            <option value="cash">Cash</option>
            <option value="cheque">Cheque</option>
            <option value="other">Other</option>
          </select>
          <input value={payRef} onChange={(e) => setPayRef(e.target.value)} placeholder="Ref / Cheque #" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <div className="flex gap-2 sm:col-span-2 lg:col-span-5">
            <button type="submit" className="min-h-11 rounded-lg bg-emerald-700 px-5 py-2 text-sm font-semibold text-white">Record Payment</button>
            <button type="button" onClick={() => setShowPayForm(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
          </div>
        </form>
      )}

      {mode !== "payments" && (
        <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
          <div className="border-b border-slate-200 px-4 py-3 text-sm font-semibold text-slate-800">Supplier Invoices</div>
          {loading ? <div className="p-8 text-center text-sm text-slate-500">Loading...</div> : invoices.length === 0 ? <div className="p-8 text-center text-sm text-slate-500">No supplier invoices recorded yet.</div> : (
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Invoice #</th>
                    <th className="px-4 py-3">Supplier</th>
                    <th className="px-4 py-3">Due Date</th>
                    <th className="px-4 py-3">Total</th>
                    <th className="px-4 py-3">Paid</th>
                    <th className="px-4 py-3">Balance Due</th>
                    <th className="px-4 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {invoices.map((i) => (
                    <tr key={i.id}>
                      <td data-label="Invoice #" className="px-4 py-3 font-mono text-xs font-semibold">{i.invoice_number}</td>
                      <td data-label="Supplier" className="px-4 py-3 font-medium">{i.supplier_name || "—"}</td>
                      <td data-label="Due Date" className="px-4 py-3 text-xs text-slate-600">{i.due_date}</td>
                      <td data-label="Total" className="px-4 py-3 font-mono text-xs">{Number(i.total_amount).toFixed(2)}</td>
                      <td data-label="Paid" className="px-4 py-3 font-mono text-xs text-emerald-700">{Number(i.paid_amount).toFixed(2)}</td>
                      <td data-label="Balance Due" className="px-4 py-3 font-mono text-xs font-semibold">{Number(i.balance_due).toFixed(2)}</td>
                      <td data-label="Status" className="px-4 py-3"><span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-semibold uppercase ${i.status === "paid" ? "bg-emerald-100 text-emerald-800" : i.status === "overdue" ? "bg-red-100 text-red-800" : "bg-amber-100 text-amber-800"}`}>{i.status.replace("_", " ")}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {mode !== "invoices" && (
        <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
          <div className="border-b border-slate-200 px-4 py-3 text-sm font-semibold text-slate-800">Supplier Payment History</div>
          {payments.length === 0 ? <div className="p-8 text-center text-sm text-slate-500">No supplier payments recorded yet.</div> : (
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Payment #</th>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Supplier</th>
                    <th className="px-4 py-3">Invoice</th>
                    <th className="px-4 py-3">Account</th>
                    <th className="px-4 py-3">Method</th>
                    <th className="px-4 py-3">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {payments.map((p) => (
                    <tr key={p.id}>
                      <td data-label="Payment #" className="px-4 py-3 font-mono text-xs font-semibold">{p.payment_number}</td>
                      <td data-label="Date" className="px-4 py-3 text-xs text-slate-600">{p.payment_date}</td>
                      <td data-label="Supplier" className="px-4 py-3 font-medium">{p.supplier_name || "—"}</td>
                      <td data-label="Invoice" className="px-4 py-3 font-mono text-xs">{p.invoice_number || "On Account"}</td>
                      <td data-label="Account" className="px-4 py-3 text-xs">{p.account_name || "—"}</td>
                      <td data-label="Method" className="px-4 py-3 text-xs uppercase">{p.payment_method.replace("_", " ")}</td>
                      <td data-label="Amount" className="px-4 py-3 font-mono text-xs font-semibold">{Number(p.amount).toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
