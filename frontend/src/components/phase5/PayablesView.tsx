"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CreditCard, Download, Eye, Pencil, Plus, Printer, ReceiptText, Trash2, XCircle } from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { CashBankAccount, PaymentRecord, SupplierInvoice, TaxRate } from "@/lib/accounting-types";
import type { Branch } from "@/lib/types";
import { ModalDialog } from "@/components/ModalDialog";
import {
  StyledInvoiceDocument,
  type InvoiceBranchInfo,
  type InvoiceOrganizationInfo,
} from "@/components/phase5/StyledInvoiceDocument";

interface SimpleSupplier {
  id: string;
  company_name: string;
}

interface LineDraft {
  description: string;
  quantity: string;
  unit: string;
  unit_price: string;
  tax_rate_id: string;
}

interface InvoiceDetailPayload {
  invoice: SupplierInvoice;
  organization: InvoiceOrganizationInfo;
  branch?: InvoiceBranchInfo | null;
  bank_account?: CashBankAccount | null;
  supplier: {
    company_name: string;
    contact_person?: string | null;
    phone?: string | null;
    email?: string | null;
    address?: string | null;
    city?: string | null;
    ntn_number?: string | null;
  } | null;
  payments: PaymentRecord[];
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
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Filters
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");

  // Invoice create/edit form
  const [showInvForm, setShowInvForm] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [branchId, setBranchId] = useState("");
  const [supplierId, setSupplierId] = useState("");
  const [billNo, setBillNo] = useState("");
  const [invDate, setInvDate] = useState(new Date().toISOString().slice(0, 10));
  const [dueDate, setDueDate] = useState(new Date().toISOString().slice(0, 10));
  const [discountAmt, setDiscountAmt] = useState("0");
  const [invNotes, setInvNotes] = useState("");
  const [postImmediately, setPostImmediately] = useState(true);
  const [lines, setLines] = useState<LineDraft[]>([{ description: "", quantity: "", unit: "KG", unit_price: "", tax_rate_id: "" }]);

  // Payment form
  const [showPayForm, setShowPayForm] = useState(false);
  const [payInvId, setPayInvId] = useState("");
  const [payAccountId, setPayAccountId] = useState("");
  const [payDate, setPayDate] = useState(new Date().toISOString().slice(0, 10));
  const [payAmount, setPayAmount] = useState("");
  const [payMethod, setPayMethod] = useState<"bank_transfer" | "cash" | "cheque" | "other">("bank_transfer");
  const [payRef, setPayRef] = useState("");

  // View detail modal
  const [detail, setDetail] = useState<InvoiceDetailPayload | null>(null);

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
      setBranchId((prev) => prev || brRes.branches[0]?.id || "");
      setPayAccountId((prev) => prev || cbaRes.accounts[0]?.id || "");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load Accounts Payable.");
    } finally {
      setLoading(false);
    }
  }, [session?.module]);

  useEffect(() => {
    void load();
  }, [load]);

  const resetInvoiceForm = () => {
    setEditingId(null);
    setBillNo("");
    setDiscountAmt("0");
    setInvNotes("");
    setPostImmediately(true);
    setLines([{ description: "", quantity: "", unit: "KG", unit_price: "", tax_rate_id: "" }]);
  };

  const openEditDraft = (inv: SupplierInvoice) => {
    setEditingId(inv.id);
    setBranchId(inv.branch_id);
    setSupplierId(inv.supplier_id);
    setBillNo(inv.supplier_bill_number || "");
    setInvDate(inv.invoice_date);
    setDueDate(inv.due_date);
    setDiscountAmt(String(Number(inv.discount_amount || 0)));
    setInvNotes(inv.notes || "");
    setPostImmediately(false);
    setLines(
      (inv.items && inv.items.length > 0
        ? inv.items.map((it) => ({
            description: it.description,
            quantity: String(Number(it.quantity)),
            unit: it.unit || "KG",
            unit_price: String(Number(it.unit_price)),
            tax_rate_id: "",
          }))
        : [{ description: "", quantity: "", unit: "KG", unit_price: "", tax_rate_id: "" }])
    );
    setShowInvForm(true);
  };

  const handleSaveInvoice = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const itemsPayload = lines.map((ln) => ({
        description: ln.description.trim(),
        quantity: ln.quantity,
        unit: ln.unit || "KG",
        unit_price: ln.unit_price,
        tax_rate_id: ln.tax_rate_id || null,
      }));
      if (editingId) {
        await apiRequest(`/api/v1/finance/ap/invoices/${editingId}`, {
          method: "PATCH",
          body: {
            supplier_bill_number: billNo || null,
            invoice_date: invDate,
            due_date: dueDate,
            discount_amount: discountAmt || "0",
            notes: invNotes || null,
            items: itemsPayload,
          },
        });
        setNotice("Draft supplier invoice updated.");
      } else {
        await apiRequest("/api/v1/finance/ap/invoices", {
          method: "POST",
          body: {
            branch_id: branchId,
            supplier_id: supplierId,
            supplier_bill_number: billNo || null,
            invoice_date: invDate,
            due_date: dueDate,
            discount_amount: discountAmt || "0",
            notes: invNotes || null,
            post_immediately: postImmediately,
            items: itemsPayload,
          },
        });
        setNotice(postImmediately ? "Supplier invoice registered and posted to Accounts Payable." : "Draft supplier invoice saved.");
      }
      setShowInvForm(false);
      resetInvoiceForm();
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save supplier invoice.");
    } finally {
      setSaving(false);
    }
  };

  const handlePostDraft = async (inv: SupplierInvoice) => {
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/finance/ap/invoices/${inv.id}/post`, { method: "POST" });
      setNotice(`Supplier invoice ${inv.invoice_number} posted to General Ledger.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to post supplier invoice.");
    }
  };

  const handleCancelInvoice = async (inv: SupplierInvoice) => {
    const reason = window.prompt(`Cancel supplier invoice ${inv.invoice_number}? Enter reason:`);
    if (reason === null) return;
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/finance/ap/invoices/${inv.id}/cancel`, {
        method: "POST",
        body: { reason: reason.trim() || "Cancelled by authorized user" },
      });
      setNotice(`Supplier invoice ${inv.invoice_number} cancelled.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to cancel supplier invoice.");
    }
  };

  const openDetail = async (id: string) => {
    setError(null);
    try {
      const res = await apiRequest<InvoiceDetailPayload>(`/api/v1/finance/ap/invoices/${id}`);
      setDetail(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load invoice details.");
    }
  };

  const downloadPdf = async (path: string, filename: string, printMode = false) => {
    setError(null);
    try {
      const token = getStoredToken();
      const res = await fetch(`${API_BASE}${path}`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error("Document generation failed");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      if (printMode) {
        const win = window.open(url, "_blank");
        if (win) win.addEventListener("load", () => win.print());
      } else {
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        a.click();
        URL.revokeObjectURL(url);
      }
    } catch {
      setError("Unable to download or print PDF document.");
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
    if (Number(payAmount) <= 0 || Number(payAmount) > Number(inv.balance_due) + 0.0001) {
      setError(`Payment amount must be greater than 0 and cannot exceed remaining balance (${Number(inv.balance_due).toFixed(2)}).`);
      return;
    }
    setSaving(true);
    try {
      await apiRequest("/api/v1/finance/ap/payments", {
        method: "POST",
        body: {
          branch_id: inv.branch_id,
          supplier_id: inv.supplier_id,
          supplier_invoice_id: inv.id,
          cash_bank_account_id: payAccountId,
          payment_date: payDate,
          amount: payAmount,
          payment_method: payMethod,
          reference_number: payRef || null,
        },
      });
      setShowPayForm(false);
      setPayInvId("");
      setPayAmount("");
      setPayRef("");
      setNotice("Supplier payment recorded and posted to General Ledger.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to record supplier payment.");
    } finally {
      setSaving(false);
    }
  };

  const startPayForInvoice = (inv: SupplierInvoice) => {
    setPayInvId(inv.id);
    setPayAmount(Number(inv.balance_due).toFixed(2));
    setShowPayForm(true);
  };

  const filteredInvoices = invoices.filter((i) => {
    if (statusFilter && i.status !== statusFilter) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      if (!i.invoice_number.toLowerCase().includes(q) && !(i.supplier_name || "").toLowerCase().includes(q)) return false;
    }
    return true;
  });

  const totalPayable = invoices.reduce((s, i) => s + (i.status === "cancelled" ? 0 : Number(i.balance_due)), 0);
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
            Manage supplier invoices, record payments, track overdue bills, and download PDF vouchers.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canManageInv && mode !== "payments" && (
            <button type="button" onClick={() => { resetInvoiceForm(); setShowInvForm((s) => !s); }} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800">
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
        <form onSubmit={handleSaveInvoice} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-base font-bold text-slate-900">{editingId ? "Edit Draft Supplier Invoice" : "New Supplier Invoice"}</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <select required disabled={Boolean(editingId)} value={branchId} onChange={(e) => setBranchId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100">
              <option value="">Select Branch *</option>
              {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
            <select required disabled={Boolean(editingId)} value={supplierId} onChange={(e) => setSupplierId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100">
              <option value="">Select Supplier *</option>
              {suppliers.map((s) => <option key={s.id} value={s.id}>{s.company_name}</option>)}
            </select>
            <input value={billNo} onChange={(e) => setBillNo(e.target.value)} placeholder="Supplier Bill #" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" step="0.01" min="0" value={discountAmt} onChange={(e) => setDiscountAmt(e.target.value)} placeholder="Invoice Discount" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="date" required value={invDate} onChange={(e) => setInvDate(e.target.value)} aria-label="Invoice Date" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="date" required value={dueDate} onChange={(e) => setDueDate(e.target.value)} aria-label="Due Date" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input value={invNotes} onChange={(e) => setInvNotes(e.target.value)} placeholder="Notes (optional)" className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2" />
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase text-slate-600">Invoice Line Items</span>
              <button type="button" onClick={() => setLines([...lines, { description: "", quantity: "", unit: "KG", unit_price: "", tax_rate_id: "" }])} className="text-xs font-semibold text-emerald-700 hover:underline">+ Add Line</button>
            </div>
            {lines.map((ln, idx) => (
              <div key={idx} className="grid gap-2 sm:grid-cols-12">
                <input required value={ln.description} onChange={(e) => { const n = [...lines]; n[idx].description = e.target.value; setLines(n); }} placeholder="Item Description *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-4" />
                <input type="number" step="0.01" min="0.01" required value={ln.quantity} onChange={(e) => { const n = [...lines]; n[idx].quantity = e.target.value; setLines(n); }} placeholder="Qty *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2" />
                <input type="number" step="0.01" min="0" required value={ln.unit_price} onChange={(e) => { const n = [...lines]; n[idx].unit_price = e.target.value; setLines(n); }} placeholder="Unit Price *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2" />
                <select value={ln.tax_rate_id} onChange={(e) => { const n = [...lines]; n[idx].tax_rate_id = e.target.value; setLines(n); }} className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-3">
                  <option value="">No Tax</option>
                  {taxes.map((t) => <option key={t.id} value={t.id}>{t.code} ({t.rate_percent}%)</option>)}
                </select>
                <div className="flex items-center justify-end sm:col-span-1">
                  {lines.length > 1 && (
                    <button type="button" onClick={() => setLines(lines.filter((_, i) => i !== idx))} aria-label="Remove line" className="rounded p-2 text-red-600 hover:bg-red-50"><Trash2 className="h-4 w-4" /></button>
                  )}
                </div>
              </div>
            ))}
          </div>

          {!editingId && (
            <label className="inline-flex items-center gap-2 text-sm text-slate-700">
              <input type="checkbox" checked={postImmediately} onChange={(e) => setPostImmediately(e.target.checked)} className="h-4 w-4 accent-emerald-700" />
              Post immediately to General Ledger (uncheck to save as editable Draft)
            </label>
          )}

          <div className="flex gap-2">
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-700 px-5 py-2 text-sm font-semibold text-white disabled:opacity-60">
              {saving ? "Saving..." : editingId ? "Save Draft Changes" : postImmediately ? "Post Supplier Invoice" : "Save Draft Invoice"}
            </button>
            <button type="button" onClick={() => { setShowInvForm(false); resetInvoiceForm(); }} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
          </div>
        </form>
      )}

      {showPayForm && (
        <form onSubmit={handleRecordPayment} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-2 lg:grid-cols-6">
          <select required value={payInvId} onChange={(e) => { setPayInvId(e.target.value); const f = invoices.find((x) => x.id === e.target.value); if (f) setPayAmount(Number(f.balance_due).toFixed(2)); }} className="rounded-lg border border-slate-300 px-3 py-2 text-sm lg:col-span-2">
            <option value="">Select Open Invoice *</option>
            {invoices.filter((i) => i.status !== "draft" && i.status !== "cancelled" && Number(i.balance_due) > 0).map((i) => (
              <option key={i.id} value={i.id}>{i.invoice_number} — {i.supplier_name} (Due: {Number(i.balance_due).toFixed(2)})</option>
            ))}
          </select>
          <select required value={payAccountId} onChange={(e) => setPayAccountId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Cash / Bank Account *</option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name} ({Number(a.current_balance).toFixed(2)})</option>)}
          </select>
          <input type="date" required value={payDate} onChange={(e) => setPayDate(e.target.value)} aria-label="Payment Date" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <input type="number" step="0.01" min="0.01" required value={payAmount} onChange={(e) => setPayAmount(e.target.value)} placeholder="Payment Amount *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <select value={payMethod} onChange={(e) => setPayMethod(e.target.value as typeof payMethod)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="bank_transfer">Bank Transfer</option>
            <option value="cash">Cash</option>
            <option value="cheque">Cheque</option>
            <option value="other">Other</option>
          </select>
          <input value={payRef} onChange={(e) => setPayRef(e.target.value)} placeholder="Ref / Cheque #" className="rounded-lg border border-slate-300 px-3 py-2 text-sm lg:col-span-2" />
          <div className="flex gap-2 lg:col-span-4">
            <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-700 px-5 py-2 text-sm font-semibold text-white disabled:opacity-60">{saving ? "Recording..." : "Record Payment"}</button>
            <button type="button" onClick={() => setShowPayForm(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
          </div>
        </form>
      )}

      {mode !== "payments" && (
        <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
            <span className="text-sm font-semibold text-slate-800">Supplier Invoices ({filteredInvoices.length})</span>
            <div className="flex flex-wrap gap-2">
              <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search invoice or supplier..." className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs" />
              <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="Filter status" className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs">
                <option value="">All Statuses</option>
                <option value="draft">Draft</option>
                <option value="unpaid">Unpaid</option>
                <option value="partially_paid">Partially Paid</option>
                <option value="paid">Paid</option>
                <option value="overdue">Overdue</option>
                <option value="cancelled">Cancelled</option>
              </select>
            </div>
          </div>
          {loading ? <div className="p-8 text-center text-sm text-slate-500">Loading...</div> : filteredInvoices.length === 0 ? <div className="p-8 text-center text-sm text-slate-500">No supplier invoices match the current filter.</div> : (
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Invoice #</th>
                    <th className="px-4 py-3">Supplier</th>
                    <th className="px-4 py-3">Issue / Due</th>
                    <th className="px-4 py-3">Total</th>
                    <th className="px-4 py-3">Paid</th>
                    <th className="px-4 py-3">Balance Due</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredInvoices.map((i) => (
                    <tr key={i.id}>
                      <td data-label="Invoice #" className="px-4 py-3 font-mono text-xs font-semibold">{i.invoice_number}</td>
                      <td data-label="Supplier" className="px-4 py-3 font-medium">{i.supplier_name || "—"}</td>
                      <td data-label="Dates" className="px-4 py-3 text-xs text-slate-600">{i.invoice_date} → {i.due_date}</td>
                      <td data-label="Total" className="px-4 py-3 font-mono text-xs">{Number(i.total_amount).toFixed(2)}</td>
                      <td data-label="Paid" className="px-4 py-3 font-mono text-xs text-emerald-700">{Number(i.paid_amount).toFixed(2)}</td>
                      <td data-label="Balance Due" className="px-4 py-3 font-mono text-xs font-semibold">{Number(i.balance_due).toFixed(2)}</td>
                      <td data-label="Status" className="px-4 py-3"><span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-semibold uppercase ${i.status === "paid" ? "bg-emerald-100 text-emerald-800" : i.status === "overdue" ? "bg-red-100 text-red-800" : i.status === "cancelled" ? "bg-slate-200 text-slate-700" : "bg-amber-100 text-amber-800"}`}>{i.status.replace("_", " ")}</span></td>
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-2 text-xs">
                          <button type="button" onClick={() => void openDetail(i.id)} className="inline-flex items-center gap-1 font-semibold text-slate-700 hover:underline"><Eye className="h-3.5 w-3.5" /> View</button>
                          <button type="button" onClick={() => void downloadPdf(`/api/v1/finance/ap/invoices/${i.id}/pdf`, `${i.invoice_number}.pdf`)} className="inline-flex items-center gap-1 font-semibold text-emerald-700 hover:underline"><Download className="h-3.5 w-3.5" /> PDF</button>
                          <button type="button" onClick={() => void downloadPdf(`/api/v1/finance/ap/invoices/${i.id}/pdf`, `${i.invoice_number}.pdf`, true)} className="inline-flex items-center gap-1 font-semibold text-slate-600 hover:underline"><Printer className="h-3.5 w-3.5" /> Print</button>
                          {canManageInv && i.status === "draft" && (
                            <>
                              <button type="button" onClick={() => openEditDraft(i)} className="inline-flex items-center gap-1 font-semibold text-blue-700 hover:underline"><Pencil className="h-3.5 w-3.5" /> Edit</button>
                              <button type="button" onClick={() => void handlePostDraft(i)} className="font-semibold text-emerald-700 hover:underline">Post</button>
                            </>
                          )}
                          {canPay && i.status !== "draft" && i.status !== "cancelled" && Number(i.balance_due) > 0 && (
                            <button type="button" onClick={() => startPayForInvoice(i)} className="font-semibold text-emerald-800 hover:underline">Pay</button>
                          )}
                          {canManageInv && i.status !== "cancelled" && Number(i.paid_amount) === 0 && (
                            <button type="button" onClick={() => void handleCancelInvoice(i)} className="inline-flex items-center gap-1 font-semibold text-red-700 hover:underline"><XCircle className="h-3.5 w-3.5" /> Cancel</button>
                          )}
                        </div>
                      </td>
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
          <div className="border-b border-slate-200 px-4 py-3 text-sm font-semibold text-slate-800">Supplier Payment History ({payments.length})</div>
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
                    <th className="px-4 py-3">Receipt</th>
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
                      <td data-label="Receipt" className="px-4 py-3">
                        <div className="flex gap-2 text-xs">
                          <button type="button" onClick={() => void downloadPdf(`/api/v1/finance/ap/payments/${p.id}/receipt.pdf`, `voucher-${p.payment_number}.pdf`)} className="inline-flex items-center gap-1 font-semibold text-emerald-700 hover:underline"><Download className="h-3.5 w-3.5" /> PDF</button>
                          <button type="button" onClick={() => void downloadPdf(`/api/v1/finance/ap/payments/${p.id}/receipt.pdf`, `voucher-${p.payment_number}.pdf`, true)} className="inline-flex items-center gap-1 font-semibold text-slate-600 hover:underline"><Printer className="h-3.5 w-3.5" /> Print</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <ModalDialog open={Boolean(detail)} size="wide" title={`Supplier Invoice — ${detail?.invoice.invoice_number || ""}`} onClose={() => setDetail(null)}>
        {detail && (
          <div className="space-y-4">
            <StyledInvoiceDocument
              documentTitle={`${detail.organization.name} — Supplier Invoice`}
              brandName={detail.organization.name}
              billedByLines={[
                detail.supplier?.company_name || detail.invoice.supplier_name || "Supplier",
                detail.supplier?.contact_person ? `Attn: ${detail.supplier.contact_person}` : "",
                detail.supplier?.address || "",
                detail.supplier?.city || "",
                detail.supplier?.ntn_number ? `NTN: ${detail.supplier.ntn_number}` : "",
                detail.supplier?.phone || "",
                detail.supplier?.email || "",
              ]}
              billedToLines={[
                detail.organization.name,
                detail.organization.legal_name && detail.organization.legal_name !== detail.organization.name
                  ? detail.organization.legal_name
                  : "",
                detail.branch ? `Branch: ${detail.branch.name} (${detail.branch.code})` : "",
                detail.organization.address || "",
                detail.organization.registration_number
                  ? `Reg No: ${detail.organization.registration_number}`
                  : "",
                detail.organization.tax_id ? `Tax / NTN: ${detail.organization.tax_id}` : "",
                detail.organization.contact_email || "",
                detail.organization.contact_phone || "",
              ]}
              metaRows={[
                { label: "Invoice No", value: detail.invoice.invoice_number },
                { label: "Date", value: detail.invoice.invoice_date },
                { label: "Due Date", value: detail.invoice.due_date },
                { label: "Status", value: detail.invoice.status.replace("_", " ").toUpperCase() },
                ...(detail.invoice.supplier_bill_number
                  ? [{ label: "Bill Ref", value: detail.invoice.supplier_bill_number }]
                  : []),
              ]}
              items={detail.invoice.items || []}
              currency={detail.organization.currency}
              subtotal={detail.invoice.subtotal}
              discountAmount={detail.invoice.discount_amount}
              taxAmount={detail.invoice.tax_amount}
              totalAmount={detail.invoice.total_amount}
              paidAmount={detail.invoice.paid_amount}
              balanceDue={detail.invoice.balance_due}
              status={detail.invoice.status}
              bankAccount={detail.bank_account}
              branch={detail.branch}
              payments={detail.payments}
            />
            <div className="flex justify-end gap-2 pt-1">
              <button type="button" onClick={() => void downloadPdf(`/api/v1/finance/ap/invoices/${detail.invoice.id}/pdf`, `${detail.invoice.invoice_number}.pdf`, true)} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold"><Printer className="h-4 w-4" /> Print</button>
              <button type="button" onClick={() => void downloadPdf(`/api/v1/finance/ap/invoices/${detail.invoice.id}/pdf`, `${detail.invoice.invoice_number}.pdf`)} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-emerald-700 px-4 py-1.5 text-xs font-semibold text-white"><Download className="h-4 w-4" /> Download PDF</button>
            </div>
          </div>
        )}
      </ModalDialog>
    </div>
  );
}
