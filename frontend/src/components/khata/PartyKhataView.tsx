"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRightLeft,
  BookMarked,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  Download,
  Eye,
  Filter,
  Landmark,
  Printer,
  RefreshCw,
  Scale,
  Search,
  Wallet,
} from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  CashBankAccount,
  CustomerInvoice,
  CustomerKhataDirectorySummary,
  CustomerKhataRow,
  KhataPagination,
  KhataStatementResponse,
  PaymentRecord,
  SupplierInvoice,
  SupplierKhataDirectorySummary,
  SupplierKhataRow,
} from "@/lib/accounting-types";
import type { Branch } from "@/lib/types";
import { ModalDialog } from "@/components/ModalDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";
import {
  StyledInvoiceDocument,
  type InvoiceBranchInfo,
  type InvoiceOrganizationInfo,
} from "@/components/phase5/StyledInvoiceDocument";

interface PartyKhataViewProps {
  partyType: "supplier" | "customer";
  portal: "admin" | "accountant";
  initialPartyId?: string | null;
}

interface InvoiceDetailModalPayload {
  invoice: SupplierInvoice | CustomerInvoice;
  organization: InvoiceOrganizationInfo;
  branch?: InvoiceBranchInfo | null;
  bank_account?: CashBankAccount | null;
  supplier?: {
    company_name: string;
    contact_person?: string | null;
    phone?: string | null;
    email?: string | null;
    address?: string | null;
    city?: string | null;
    ntn_number?: string | null;
  } | null;
  customer?: {
    business_name: string;
    contact_person?: string | null;
    phone?: string | null;
    email?: string | null;
    address?: string | null;
    city?: string | null;
    ntn_number?: string | null;
  } | null;
  payments: PaymentRecord[];
}

type PendingAction =
  | { kind: "payment" }
  | { kind: "allocate" }
  | { kind: "opening_balance" }
  | null;

function fmtMoney(val: string | number | null | undefined, currency = "PKR"): string {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return `${currency} 0.00`;
  return `${currency} ${n.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function fmtAmount(val: string | number | null | undefined): string {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return "0.00";
  return n.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function generateIdempotencyKey(prefix: string): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function balanceSideBadge(
  side: "payable" | "receivable" | "advance" | "settled",
  partyType: "supplier" | "customer"
) {
  if (side === "settled") {
    return (
      <span className="inline-flex items-center rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 ring-1 ring-inset ring-emerald-200">
        Settled
      </span>
    );
  }
  if (side === "advance") {
    return (
      <span className="inline-flex items-center rounded-full bg-sky-50 px-2.5 py-0.5 text-xs font-semibold text-sky-800 ring-1 ring-inset ring-sky-200">
        {partyType === "supplier" ? "Advance Paid" : "Advance Received"}
      </span>
    );
  }
  if (side === "payable") {
    return (
      <span className="inline-flex items-center rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 ring-1 ring-inset ring-amber-200">
        Payable
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-800 ring-1 ring-inset ring-rose-200">
      Receivable
    </span>
  );
}

export function PartyKhataView({ partyType, portal, initialPartyId }: PartyKhataViewProps) {
  const { session, hasPermission } = useAuth();
  const { notify } = useToast();
  const isSupplier = partyType === "supplier";
  const currency = session?.organization?.currency || "PKR";

  // Permission checks matching backend @require_any_permission decorators
  const canView = isSupplier
    ? hasPermission("finance.ap.view") ||
      hasPermission("finance.ap.manage") ||
      hasPermission("accountant.invoices.manage") ||
      hasPermission("accountant.reports.view") ||
      hasPermission("accountant.parties.view")
    : hasPermission("finance.ar.view") ||
      hasPermission("finance.ar.manage") ||
      hasPermission("accountant.invoices.manage") ||
      hasPermission("accountant.reports.view") ||
      hasPermission("accountant.parties.view");

  const canRecordPayment = isSupplier
    ? hasPermission("finance.ap.manage") || hasPermission("accountant.payments.record")
    : hasPermission("finance.ar.manage") || hasPermission("accountant.payments.record");

  const canSetOpeningBalance = isSupplier
    ? hasPermission("finance.ap.manage") || hasPermission("accounting.coa.manage")
    : hasPermission("finance.ar.manage") || hasPermission("accounting.coa.manage");

  const basePath = isSupplier ? "/api/v1/finance/khata/suppliers" : "/api/v1/finance/khata/customers";
  const partyLabel = isSupplier ? "Supplier" : "Customer";
  const partyPlural = isSupplier ? "Suppliers" : "Customers";

  // Shared lookup data
  const [branches, setBranches] = useState<Branch[]>([]);
  const [accounts, setAccounts] = useState<CashBankAccount[]>([]);

  // Directory state
  const [dirLoading, setDirLoading] = useState(true);
  const [dirError, setDirError] = useState<string | null>(null);
  const [supplierSummary, setSupplierSummary] = useState<SupplierKhataDirectorySummary | null>(null);
  const [customerSummary, setCustomerSummary] = useState<CustomerKhataDirectorySummary | null>(null);
  const [supplierRows, setSupplierRows] = useState<SupplierKhataRow[]>([]);
  const [customerRows, setCustomerRows] = useState<CustomerKhataRow[]>([]);
  const [pagination, setPagination] = useState<KhataPagination>({
    page: 1,
    per_page: 25,
    total: 0,
    total_pages: 0,
  });

  // Directory filters
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [branchFilter, setBranchFilter] = useState<string>("");
  const [page, setPage] = useState<number>(1);

  // Selected party ledger state
  const [selectedPartyId, setSelectedPartyId] = useState<string | null>(initialPartyId || null);
  const [statement, setStatement] = useState<KhataStatementResponse | null>(null);
  const [stmtLoading, setStmtLoading] = useState(false);
  const [stmtError, setStmtError] = useState<string | null>(null);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [appliedDateFrom, setAppliedDateFrom] = useState("");
  const [appliedDateTo, setAppliedDateTo] = useState("");

  // Action modals & busy state
  const [saving, setSaving] = useState(false);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pendingAction, setPendingAction] = useState<PendingAction>(null);

  // Record Payment / Advance modal state
  const [showPayModal, setShowPayModal] = useState(false);
  const [payMode, setPayMode] = useState<"invoice" | "advance">("invoice");
  const [payBranchId, setPayBranchId] = useState("");
  const [payAccountId, setPayAccountId] = useState("");
  const [payInvoiceId, setPayInvoiceId] = useState("");
  const [payAmount, setPayAmount] = useState("");
  const [payDate, setPayDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [payMethod, setPayMethod] = useState<"bank_transfer" | "cash" | "cheque" | "other">("bank_transfer");
  const [payRef, setPayRef] = useState("");
  const [payChequeNo, setPayChequeNo] = useState("");
  const [payChequeDate, setPayChequeDate] = useState("");
  const [payNotes, setPayNotes] = useState("");
  const [payFormError, setPayFormError] = useState<string | null>(null);
  const [payIdempotencyKey, setPayIdempotencyKey] = useState("");

  // Allocate Advance modal state
  const [showAllocModal, setShowAllocModal] = useState(false);
  const [allocPaymentId, setAllocPaymentId] = useState("");
  const [allocInvoiceId, setAllocInvoiceId] = useState("");
  const [allocAmount, setAllocAmount] = useState("");
  const [allocDate, setAllocDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [allocNotes, setAllocNotes] = useState("");
  const [allocFormError, setAllocFormError] = useState<string | null>(null);

  // Opening Balance modal state
  const [showObModal, setShowObModal] = useState(false);
  const [obAmount, setObAmount] = useState("");
  const [obType, setObType] = useState<"payable" | "receivable" | "advance">(
    isSupplier ? "payable" : "receivable"
  );
  const [obDate, setObDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [obBranchId, setObBranchId] = useState("");
  const [obFormError, setObFormError] = useState<string | null>(null);

  // Invoice detail modal
  const [invoiceDetail, setInvoiceDetail] = useState<InvoiceDetailModalPayload | null>(null);
  const [invoiceDetailLoading, setInvoiceDetailLoading] = useState(false);

  // Load branches & cash/bank accounts once session is ready
  useEffect(() => {
    if (!session) return;
    let active = true;
    const brEndpoint = portal === "accountant" ? "/api/v1/accountant/branches" : "/api/v1/branches";
    Promise.all([
      apiRequest<{ branches: Branch[] }>(brEndpoint).catch(() => ({ branches: [] })),
      apiRequest<{ accounts: CashBankAccount[] }>("/api/v1/finance/cash-bank/accounts").catch(() => ({
        accounts: [],
      })),
    ]).then(([brRes, accRes]) => {
      if (!active) return;
      if (brRes.branches?.length) {
        setBranches(brRes.branches);
        setPayBranchId((prev) => prev || brRes.branches[0].id);
        setObBranchId((prev) => prev || brRes.branches[0].id);
      }
      const activeAccs = (accRes.accounts || []).filter((a) => a.is_active !== false);
      if (activeAccs.length) {
        setAccounts(activeAccs);
        setPayAccountId((prev) => prev || activeAccs[0].id);
      }
    });
    return () => {
      active = false;
    };
  }, [portal, session]);

  // Load directory
  const loadDirectory = useCallback(async () => {
    if (!canView) return;
    setDirLoading(true);
    setDirError(null);
    try {
      const qs = new URLSearchParams();
      qs.set("page", String(page));
      qs.set("per_page", "25");
      if (appliedSearch.trim()) qs.set("q", appliedSearch.trim());
      if (statusFilter && statusFilter !== "all") qs.set("status", statusFilter);
      if (branchFilter) qs.set("branch_id", branchFilter);

      if (isSupplier) {
        const res = await apiRequest<{
          summary: SupplierKhataDirectorySummary;
          suppliers: SupplierKhataRow[];
          pagination: KhataPagination;
        }>(`${basePath}?${qs.toString()}`);
        setSupplierSummary(res.summary);
        setSupplierRows(res.suppliers);
        setPagination(res.pagination);
      } else {
        const res = await apiRequest<{
          summary: CustomerKhataDirectorySummary;
          customers: CustomerKhataRow[];
          pagination: KhataPagination;
        }>(`${basePath}?${qs.toString()}`);
        setCustomerSummary(res.summary);
        setCustomerRows(res.customers);
        setPagination(res.pagination);
      }
    } catch (err) {
      setDirError(
        err instanceof ApiError ? err.message : `Unable to load ${partyLabel} Khata directory.`
      );
    } finally {
      setDirLoading(false);
    }
  }, [canView, page, appliedSearch, statusFilter, branchFilter, isSupplier, basePath, partyLabel]);

  useEffect(() => {
    void loadDirectory();
  }, [loadDirectory]);

  // Load selected party statement
  const loadStatement = useCallback(
    async (partyId: string) => {
      if (!canView) return;
      setStmtLoading(true);
      setStmtError(null);
      try {
        const qs = new URLSearchParams();
        qs.set("include_reconciliation", "true");
        if (appliedDateFrom) qs.set("date_from", appliedDateFrom);
        if (appliedDateTo) qs.set("date_to", appliedDateTo);
        if (branchFilter) qs.set("branch_id", branchFilter);
        const res = await apiRequest<KhataStatementResponse>(`${basePath}/${partyId}?${qs.toString()}`);
        setStatement(res);
      } catch (err) {
        setStmtError(
          err instanceof ApiError ? err.message : `Unable to load ${partyLabel} Khata statement.`
        );
      } finally {
        setStmtLoading(false);
      }
    },
    [canView, basePath, appliedDateFrom, appliedDateTo, branchFilter, partyLabel]
  );

  useEffect(() => {
    if (selectedPartyId) {
      void loadStatement(selectedPartyId);
    } else {
      setStatement(null);
      setStmtError(null);
    }
  }, [selectedPartyId, loadStatement]);

  const activeParty = statement ? (isSupplier ? statement.supplier : statement.customer) : null;
  const activePartyName = activeParty
    ? isSupplier
      ? activeParty.company_name || "Supplier"
      : activeParty.business_name || "Customer"
    : "";
  const activePartyCode = activeParty
    ? isSupplier
      ? activeParty.supplier_code || ""
      : activeParty.customer_code || ""
    : "";

  const openInvoices = useMemo(() => statement?.open_invoices || [], [statement]);
  const unallocatedAdvances = useMemo(() => statement?.unallocated_advances || [], [statement]);

  // Open Payment / Advance modal
  const openPaymentModal = (mode: "invoice" | "advance", preselectInvoiceId?: string) => {
    setPayFormError(null);
    setPayMode(mode);
    setPayDate(new Date().toISOString().slice(0, 10));
    setPayMethod("bank_transfer");
    setPayRef("");
    setPayChequeNo("");
    setPayChequeDate("");
    setPayNotes("");
    setPayIdempotencyKey(generateIdempotencyKey(isSupplier ? "sup-pay" : "cust-rcpt"));
    if (mode === "invoice") {
      const targetInv =
        openInvoices.find((i) => i.id === preselectInvoiceId) || openInvoices[0] || null;
      setPayInvoiceId(targetInv?.id || "");
      setPayAmount(targetInv ? String(Number(targetInv.balance_due).toFixed(2)) : "");
      setPayBranchId(targetInv?.branch_id || branchFilter || branches[0]?.id || "");
    } else {
      setPayInvoiceId("");
      setPayAmount("");
      setPayBranchId(
        activeParty?.branch_id || branchFilter || branches[0]?.id || openInvoices[0]?.branch_id || ""
      );
    }
    setPayAccountId((prev) => prev || accounts[0]?.id || "");
    setShowPayModal(true);
  };

  const handleInvoiceSelectionChange = (invId: string) => {
    setPayInvoiceId(invId);
    const inv = openInvoices.find((i) => i.id === invId);
    if (inv) {
      setPayAmount(String(Number(inv.balance_due).toFixed(2)));
      setPayBranchId(inv.branch_id);
    }
  };

  // Validate Payment form before asking for confirmation
  const handlePaymentFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPayFormError(null);
    if (!payBranchId) {
      setPayFormError("Please select a branch.");
      return;
    }
    if (!payAccountId) {
      setPayFormError("Please select a Cash/Bank account.");
      return;
    }
    const amt = Number(payAmount);
    if (!Number.isFinite(amt) || amt <= 0) {
      setPayFormError("Amount must be greater than zero.");
      return;
    }
    if (payMode === "invoice") {
      const inv = openInvoices.find((i) => i.id === payInvoiceId);
      if (!inv) {
        setPayFormError("Select an open invoice, or switch to Advance Payment.");
        return;
      }
      if (amt > Number(inv.balance_due) + 0.0001) {
        setPayFormError(
          `Payment cannot exceed invoice remaining balance (${fmtAmount(inv.balance_due)}).`
        );
        return;
      }
    }
    if (!payDate) {
      setPayFormError("Payment date is required.");
      return;
    }
    if (payMethod === "cheque" && !payChequeNo.trim()) {
      setPayFormError("Cheque number is required when payment method is Cheque.");
      return;
    }
    setPendingAction({ kind: "payment" });
  };

  // Open Allocate Advance modal
  const openAllocateModal = () => {
    setAllocFormError(null);
    const firstAdv = unallocatedAdvances[0] || null;
    const firstInv = openInvoices[0] || null;
    setAllocPaymentId(firstAdv?.id || "");
    setAllocInvoiceId(firstInv?.id || "");
    if (firstAdv && firstInv) {
      const maxAmt = Math.min(
        Number(firstAdv.unallocated_amount ?? firstAdv.amount),
        Number(firstInv.balance_due)
      );
      setAllocAmount(maxAmt > 0 ? maxAmt.toFixed(2) : "");
    } else {
      setAllocAmount("");
    }
    setAllocDate(new Date().toISOString().slice(0, 10));
    setAllocNotes("");
    setShowAllocModal(true);
  };

  const recomputeSuggestedAllocation = (advId: string, invId: string) => {
    const adv = unallocatedAdvances.find((a) => a.id === advId);
    const inv = openInvoices.find((i) => i.id === invId);
    if (adv && inv) {
      const maxAmt = Math.min(
        Number(adv.unallocated_amount ?? adv.amount),
        Number(inv.balance_due)
      );
      if (maxAmt > 0) setAllocAmount(maxAmt.toFixed(2));
    }
  };

  const handleAllocateFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setAllocFormError(null);
    const adv = unallocatedAdvances.find((a) => a.id === allocPaymentId);
    const inv = openInvoices.find((i) => i.id === allocInvoiceId);
    if (!adv) {
      setAllocFormError("Select an unallocated advance.");
      return;
    }
    if (!inv) {
      setAllocFormError("Select an open invoice.");
      return;
    }
    const amt = Number(allocAmount);
    const maxAllowed = Math.min(
      Number(adv.unallocated_amount ?? adv.amount),
      Number(inv.balance_due)
    );
    if (!Number.isFinite(amt) || amt <= 0) {
      setAllocFormError("Allocation amount must be greater than zero.");
      return;
    }
    if (amt > maxAllowed + 0.0001) {
      setAllocFormError(`Amount cannot exceed ${fmtAmount(maxAllowed)}.`);
      return;
    }
    setPendingAction({ kind: "allocate" });
  };

  // Open Opening Balance modal
  const openOpeningBalanceModal = () => {
    setObFormError(null);
    setObAmount("");
    setObType(isSupplier ? "payable" : "receivable");
    setObDate(new Date().toISOString().slice(0, 10));
    setObBranchId(activeParty?.branch_id || branchFilter || branches[0]?.id || "");
    setShowObModal(true);
  };

  const handleOpeningBalanceFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setObFormError(null);
    const amt = Number(obAmount);
    if (!Number.isFinite(amt) || amt <= 0) {
      setObFormError("Opening balance amount must be greater than zero.");
      return;
    }
    setPendingAction({ kind: "opening_balance" });
  };

  // Execute confirmed financial action
  const executeConfirmedAction = async () => {
    if (!selectedPartyId || !pendingAction || saving) return;
    setSaving(true);
    try {
      if (pendingAction.kind === "payment") {
        await apiRequest(`${basePath}/${selectedPartyId}/payments`, {
          method: "POST",
          body: {
            branch_id: payBranchId,
            invoice_id: payMode === "invoice" ? payInvoiceId : null,
            cash_bank_account_id: payAccountId,
            payment_date: payDate,
            amount: payAmount,
            payment_method: payMethod,
            reference_number: payRef.trim() || null,
            cheque_number: payMethod === "cheque" ? payChequeNo.trim() || null : null,
            cheque_date: payMethod === "cheque" && payChequeDate ? payChequeDate : null,
            notes: payNotes.trim() || null,
            idempotency_key: payIdempotencyKey || generateIdempotencyKey("khata-pay"),
          },
        });
        setShowPayModal(false);
        notify(
          "success",
          payMode === "advance"
            ? `${partyLabel} advance recorded and posted to ledger.`
            : `${partyLabel} payment recorded and posted to ledger.`
        );
      } else if (pendingAction.kind === "allocate") {
        await apiRequest(`${basePath}/${selectedPartyId}/allocate-advance`, {
          method: "POST",
          body: {
            payment_id: allocPaymentId,
            invoice_id: allocInvoiceId,
            amount: allocAmount,
            allocation_date: allocDate || null,
            notes: allocNotes.trim() || null,
          },
        });
        setShowAllocModal(false);
        notify("success", "Advance allocated against invoice successfully.");
      } else if (pendingAction.kind === "opening_balance") {
        await apiRequest(`${basePath}/${selectedPartyId}/opening-balance`, {
          method: "POST",
          body: {
            amount: obAmount,
            balance_type: obType,
            as_of_date: obDate || null,
            branch_id: obBranchId || null,
          },
        });
        setShowObModal(false);
        notify("success", "Opening balance recorded and reconciled with General Ledger.");
      }
      setPendingAction(null);
      await Promise.all([loadStatement(selectedPartyId), loadDirectory()]);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Financial operation failed.";
      if (pendingAction.kind === "payment") setPayFormError(msg);
      else if (pendingAction.kind === "allocate") setAllocFormError(msg);
      else if (pendingAction.kind === "opening_balance") setObFormError(msg);
      notify("error", msg);
      setPendingAction(null);
    } finally {
      setSaving(false);
    }
  };

  // Download or Print Khata Statement PDF
  const handleDownloadStatementPdf = async (printMode = false) => {
    if (!selectedPartyId || pdfBusy) return;
    setPdfBusy(true);
    try {
      const qs = new URLSearchParams();
      if (appliedDateFrom) qs.set("date_from", appliedDateFrom);
      if (appliedDateTo) qs.set("date_to", appliedDateTo);
      if (branchFilter) qs.set("branch_id", branchFilter);
      const queryStr = qs.toString();
      const urlPath = `${basePath}/${selectedPartyId}/pdf${queryStr ? `?${queryStr}` : ""}`;
      const token = getStoredToken();
      const res = await fetch(`${API_BASE}${urlPath}`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) {
        let msg = "Unable to generate Khata statement PDF.";
        try {
          const errJson = (await res.json()) as { error?: { message?: string } };
          if (errJson?.error?.message) msg = errJson.error.message;
        } catch {
          // ignore non-JSON error
        }
        throw new Error(msg);
      }
      const blob = await res.blob();
      const blobUrl = URL.createObjectURL(blob);
      const safeCode = activePartyCode || selectedPartyId.slice(0, 8);
      const filename = `${partyType}-khata-${safeCode}.pdf`;
      if (printMode) {
        const win = window.open(blobUrl, "_blank");
        if (win) {
          win.addEventListener("load", () => win.print());
        } else {
          notify("info", "Pop-up blocked. Please allow pop-ups or use Download PDF.");
        }
      } else {
        const a = document.createElement("a");
        a.href = blobUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.setTimeout(() => URL.revokeObjectURL(blobUrl), 2000);
      }
    } catch (err) {
      notify("error", err instanceof Error ? err.message : "Failed to export Khata PDF.");
    } finally {
      setPdfBusy(false);
    }
  };

  // Open Invoice Detail preview modal
  const handleViewInvoice = async (invoiceId: string) => {
    setInvoiceDetailLoading(true);
    try {
      const endpoint = isSupplier
        ? `/api/v1/finance/ap/invoices/${invoiceId}`
        : `/api/v1/finance/ar/invoices/${invoiceId}`;
      const res = await apiRequest<InvoiceDetailModalPayload>(endpoint);
      setInvoiceDetail(res);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Unable to load invoice details.");
    } finally {
      setInvoiceDetailLoading(false);
    }
  };

  const handleDownloadInvoicePdf = async (invoiceId: string, invoiceNumber: string, printMode = false) => {
    try {
      const endpoint = isSupplier
        ? `/api/v1/finance/ap/invoices/${invoiceId}/pdf`
        : `/api/v1/finance/ar/invoices/${invoiceId}/pdf`;
      const token = getStoredToken();
      const res = await fetch(`${API_BASE}${endpoint}`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error("Unable to generate invoice PDF.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      if (printMode) {
        const win = window.open(url, "_blank");
        if (win) win.addEventListener("load", () => win.print());
      } else {
        const a = document.createElement("a");
        a.href = url;
        a.download = `${invoiceNumber}.pdf`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 2000);
      }
    } catch (err) {
      notify("error", err instanceof Error ? err.message : "Unable to export invoice PDF.");
    }
  };

  // Confirm dialog copy
  const confirmCopy = useMemo(() => {
    if (!pendingAction) return { title: "", description: "", confirmLabel: "Confirm" };
    if (pendingAction.kind === "payment") {
      const actionText =
        payMode === "advance"
          ? isSupplier
            ? "Supplier Advance Payment"
            : "Customer Advance Receipt"
          : isSupplier
          ? "Supplier Payment"
          : "Customer Receipt";
      return {
        title: `Confirm ${actionText}`,
        description: `Post ${fmtMoney(payAmount, currency)} (${payMethod.replace("_", " ")}) for ${activePartyName} on ${payDate}? This will update Cash/Bank and General Ledger balances.`,
        confirmLabel: "Post Entry",
      };
    }
    if (pendingAction.kind === "allocate") {
      return {
        title: "Confirm Advance Allocation",
        description: `Allocate ${fmtMoney(allocAmount, currency)} from the selected unallocated advance against the selected invoice for ${activePartyName}? No duplicate Cash/Bank transaction will be created.`,
        confirmLabel: "Allocate Advance",
      };
    }
    return {
      title: "Confirm Opening Balance",
      description: `Post opening balance of ${fmtMoney(obAmount, currency)} (${obType}) as of ${obDate} for ${activePartyName}? This creates a balanced General Ledger entry and cannot be duplicated.`,
      confirmLabel: "Set Opening Balance",
    };
  }, [
    pendingAction,
    payMode,
    isSupplier,
    payAmount,
    currency,
    payMethod,
    activePartyName,
    payDate,
    allocAmount,
    obAmount,
    obType,
    obDate,
  ]);

  if (!canView) {
    return (
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
        <div className="flex items-center gap-2 font-semibold">
          <AlertCircle className="h-5 w-5" aria-hidden="true" />
          Access Restricted
        </div>
        <p className="mt-1">
          Your role does not have permission to view {partyLabel} Khata ledgers.
        </p>
      </div>
    );
  }

  // ============================================================================
  // INDIVIDUAL PARTY LEDGER VIEW
  // ============================================================================
  if (selectedPartyId) {
    const hasOpeningJournal = Boolean(activeParty?.opening_balance_journal_id);
    const canAllocateNow = unallocatedAdvances.length > 0 && openInvoices.length > 0;

    return (
      <div className="space-y-6">
        {/* Top bar */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <button
              type="button"
              onClick={() => {
                setSelectedPartyId(null);
                setDateFrom("");
                setDateTo("");
                setAppliedDateFrom("");
                setAppliedDateTo("");
              }}
              className="mb-1.5 inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-800 hover:underline"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to {partyLabel} Khata Directory
            </button>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
                <BookMarked className="h-6 w-6 text-emerald-800" aria-hidden="true" />
                {activePartyName || `${partyLabel} Khata Ledger`}
              </h1>
              {activePartyCode && (
                <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs font-semibold text-slate-700">
                  {activePartyCode}
                </span>
              )}
              {statement && balanceSideBadge(statement.balance_side, partyType)}
              {statement?.gl_reconciliation && (
                <span
                  title={`Control Account: ${statement.gl_reconciliation.control_account} | GL: ${fmtMoney(statement.gl_reconciliation.gl_balance, currency)}`}
                  className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                    statement.gl_reconciliation.is_reconciled
                      ? "bg-emerald-50 text-emerald-800 ring-1 ring-inset ring-emerald-200"
                      : "bg-red-50 text-red-800 ring-1 ring-inset ring-red-200"
                  }`}
                >
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  {statement.gl_reconciliation.is_reconciled
                    ? "GL Reconciled"
                    : `GL Diff: ${fmtAmount(statement.gl_reconciliation.difference)}`}
                </span>
              )}
            </div>
            {activeParty && (
              <p className="mt-1 text-xs text-slate-500">
                {[activeParty.phone, activeParty.city, activeParty.ntn_number ? `NTN: ${activeParty.ntn_number}` : null]
                  .filter(Boolean)
                  .join(" • ") || `${partyLabel} Party Ledger`}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={pdfBusy || stmtLoading}
              onClick={() => void handleDownloadStatementPdf(true)}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Printer className="h-4 w-4" aria-hidden="true" />
              Print Statement
            </button>
            <button
              type="button"
              disabled={pdfBusy || stmtLoading}
              onClick={() => void handleDownloadStatementPdf(false)}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-emerald-800 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              {pdfBusy ? "Exporting..." : "Download PDF"}
            </button>
          </div>
        </div>

        {/* Action Bar (Permission-gated) */}
        {(canRecordPayment || canSetOpeningBalance) && (
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs">
            {canRecordPayment && (
              <>
                <button
                  type="button"
                  onClick={() => openPaymentModal(openInvoices.length > 0 ? "invoice" : "advance")}
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
                >
                  <CreditCard className="h-4 w-4" aria-hidden="true" />
                  {isSupplier ? "Record Payment" : "Record Payment Received"}
                </button>
                <button
                  type="button"
                  onClick={() => openPaymentModal("advance")}
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-sky-300 bg-sky-50 px-3.5 py-2 text-xs font-semibold text-sky-900 hover:bg-sky-100"
                >
                  <Wallet className="h-4 w-4" aria-hidden="true" />
                  {isSupplier ? "Record Advance Paid" : "Record Advance Received"}
                </button>
                <button
                  type="button"
                  disabled={!canAllocateNow}
                  title={
                    canAllocateNow
                      ? "Allocate an unallocated advance against an open invoice"
                      : "Requires both an unallocated advance and an open invoice"
                  }
                  onClick={openAllocateModal}
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <ArrowRightLeft className="h-4 w-4" aria-hidden="true" />
                  Allocate Advance
                  {unallocatedAdvances.length > 0 && (
                    <span className="rounded-full bg-sky-100 px-1.5 py-0.5 text-[10px] font-bold text-sky-800">
                      {unallocatedAdvances.length}
                    </span>
                  )}
                </button>
              </>
            )}

            {canSetOpeningBalance && (
              <button
                type="button"
                disabled={hasOpeningJournal}
                title={
                  hasOpeningJournal
                    ? "Opening balance is already posted to General Ledger"
                    : "Post initial opening balance for this party"
                }
                onClick={openOpeningBalanceModal}
                className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Scale className="h-4 w-4" aria-hidden="true" />
                {hasOpeningJournal ? "Opening Balance Posted" : "Set Opening Balance"}
              </button>
            )}
          </div>
        )}

        {/* Date Range & Branch Filter */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (dateFrom && dateTo && dateFrom > dateTo) {
              notify("error", "From Date cannot be later than To Date.");
              return;
            }
            setAppliedDateFrom(dateFrom);
            setAppliedDateTo(dateTo);
          }}
          className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:grid-cols-2 lg:grid-cols-5"
        >
          <div>
            <label htmlFor="khata-date-from" className="block text-xs font-semibold text-slate-600">
              From Date
            </label>
            <input
              id="khata-date-from"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label htmlFor="khata-date-to" className="block text-xs font-semibold text-slate-600">
              To Date
            </label>
            <input
              id="khata-date-to"
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label htmlFor="khata-stmt-branch" className="block text-xs font-semibold text-slate-600">
              Branch Scope
            </label>
            <select
              id="khata-stmt-branch"
              value={branchFilter}
              onChange={(e) => setBranchFilter(e.target.value)}
              className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All Authorized Branches</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.code})
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-end gap-2 sm:col-span-2">
            <button
              type="submit"
              className="inline-flex min-h-10 flex-1 items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              <Filter className="h-3.5 w-3.5" aria-hidden="true" />
              Apply Filter
            </button>
            <button
              type="button"
              onClick={() => {
                setDateFrom("");
                setDateTo("");
                setAppliedDateFrom("");
                setAppliedDateTo("");
                setBranchFilter("");
              }}
              className="inline-flex min-h-10 items-center justify-center rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Reset
            </button>
            <button
              type="button"
              onClick={() => void loadStatement(selectedPartyId)}
              aria-label="Refresh statement"
              className="inline-flex min-h-10 items-center justify-center rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className={`h-4 w-4 ${stmtLoading ? "animate-spin" : ""}`} aria-hidden="true" />
            </button>
          </div>
        </form>

        {/* Error state */}
        {stmtError && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
            <span className="flex items-center gap-2 font-medium">
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              {stmtError}
            </span>
            <button
              type="button"
              onClick={() => void loadStatement(selectedPartyId)}
              className="rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-50"
            >
              Retry
            </button>
          </div>
        )}

        {/* Loading skeleton */}
        {stmtLoading && !statement ? (
          <div className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              {Array.from({ length: 5 }).map((_, idx) => (
                <div key={idx} className="h-24 animate-pulse rounded-xl border border-slate-200 bg-slate-100" />
              ))}
            </div>
            <div className="h-64 animate-pulse rounded-xl border border-slate-200 bg-slate-100" />
          </div>
        ) : statement ? (
          <>
            {/* Financial Summary KPI Cards (Authoritative Backend Values) */}
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  {appliedDateFrom ? "Brought Forward" : "Opening Balance"}
                </p>
                <p className="mt-1.5 font-mono text-lg font-bold text-slate-900">
                  {fmtMoney(appliedDateFrom ? statement.brought_forward : statement.opening_balance, currency)}
                </p>
                {activeParty?.opening_balance_date && !appliedDateFrom && (
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    As of {activeParty.opening_balance_date}
                  </p>
                )}
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  {isSupplier ? "Total Purchases" : "Total Sales"}
                </p>
                <p className="mt-1.5 font-mono text-lg font-bold text-slate-900">
                  {fmtMoney(statement.total_invoiced, currency)}
                </p>
                {Number(statement.total_credit_notes) > 0 && (
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    Credit Notes: {fmtMoney(statement.total_credit_notes, currency)}
                  </p>
                )}
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  {isSupplier ? "Total Paid" : "Total Received"}
                </p>
                <p className="mt-1.5 font-mono text-lg font-bold text-emerald-800">
                  {fmtMoney(isSupplier ? statement.total_paid : statement.total_received, currency)}
                </p>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Unallocated Advance
                </p>
                <p className="mt-1.5 font-mono text-lg font-bold text-sky-800">
                  {fmtMoney(statement.advance_balance, currency)}
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  {unallocatedAdvances.length} open advance(s)
                </p>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  {appliedDateFrom || appliedDateTo ? "Period Closing" : isSupplier ? "Net Payable" : "Net Receivable"}
                </p>
                <p
                  className={`mt-1.5 font-mono text-lg font-bold ${
                    Number(appliedDateFrom || appliedDateTo ? statement.closing_balance : statement.outstanding_balance) > 0
                      ? isSupplier
                        ? "text-amber-800"
                        : "text-rose-800"
                      : Number(appliedDateFrom || appliedDateTo ? statement.closing_balance : statement.outstanding_balance) < 0
                      ? "text-sky-800"
                      : "text-emerald-800"
                  }`}
                >
                  {fmtMoney(
                    appliedDateFrom || appliedDateTo ? statement.closing_balance : statement.outstanding_balance,
                    currency
                  )}
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  Period Dr: {fmtAmount(statement.period_debits)} | Cr: {fmtAmount(statement.period_credits)}
                </p>
              </div>
            </div>

            {/* Chronological Ledger Table */}
            <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3.5">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">
                    {partyLabel} Ledger Statement
                  </h2>
                  <p className="text-xs text-slate-500">
                    {isSupplier
                      ? "Credit increases payable balance; Debit reduces payable balance."
                      : "Debit increases receivable balance; Credit reduces receivable balance."}
                  </p>
                </div>
                <span className="text-xs font-medium text-slate-500">
                  {statement.statement_lines.length} entries
                </span>
              </div>

              {statement.statement_lines.length === 0 ? (
                <div className="p-8 text-center">
                  <BookMarked className="mx-auto h-8 w-8 text-slate-300" aria-hidden="true" />
                  <p className="mt-2 text-sm font-medium text-slate-700">
                    No Khata transactions found for the selected period.
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    Posted invoices, payments, credit notes, and opening balances will appear here chronologically.
                  </p>
                </div>
              ) : (
                <div
                  className="erp-table-wrapper"
                  tabIndex={0}
                  role="region"
                  aria-label={`${partyLabel} khata statement lines`}
                >
                  <table className="erp-table text-left text-sm">
                    <thead>
                      <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-600">
                        <th className="px-4 py-3">Date</th>
                        <th className="px-4 py-3">Ref #</th>
                        <th className="px-4 py-3">Particulars</th>
                        <th className="px-4 py-3">Method</th>
                        <th className="px-4 py-3 text-right">Debit ({currency})</th>
                        <th className="px-4 py-3 text-right">Credit ({currency})</th>
                        <th className="px-4 py-3 text-right">Running Balance</th>
                        <th className="px-4 py-3 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {statement.statement_lines.map((line, idx) => {
                        const isOpening =
                          line.type === "opening_balance" || line.type === "brought_forward";
                        const debitNum = Number(line.debit);
                        const creditNum = Number(line.credit);
                        const balNum = Number(line.balance);
                        return (
                          <tr
                            key={`${line.date}-${line.number}-${idx}`}
                            className={isOpening ? "bg-slate-50/80 font-medium" : "hover:bg-slate-50/60"}
                          >
                            <td data-label="Date" className="px-4 py-3 font-mono text-xs text-slate-700">
                              {line.date}
                            </td>
                            <td data-label="Ref #" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                              {line.number}
                            </td>
                            <td data-label="Particulars" className="px-4 py-3 text-xs text-slate-800">
                              <div>{line.particulars}</div>
                              {line.reference && line.reference !== line.number && (
                                <div className="text-[11px] text-slate-500">Ref: {line.reference}</div>
                              )}
                            </td>
                            <td data-label="Method" className="px-4 py-3 text-xs capitalize text-slate-600">
                              {line.payment_method ? line.payment_method.replace("_", " ") : "—"}
                            </td>
                            <td
                              data-label="Debit"
                              className={`px-4 py-3 text-right font-mono text-xs font-semibold ${
                                debitNum > 0
                                  ? isSupplier
                                    ? "text-emerald-700"
                                    : "text-rose-700"
                                  : "text-slate-400"
                              }`}
                            >
                              {debitNum > 0 ? fmtAmount(debitNum) : "—"}
                            </td>
                            <td
                              data-label="Credit"
                              className={`px-4 py-3 text-right font-mono text-xs font-semibold ${
                                creditNum > 0
                                  ? isSupplier
                                    ? "text-amber-800"
                                    : "text-emerald-700"
                                  : "text-slate-400"
                              }`}
                            >
                              {creditNum > 0 ? fmtAmount(creditNum) : "—"}
                            </td>
                            <td
                              data-label="Balance"
                              className="px-4 py-3 text-right font-mono text-xs font-bold text-slate-900"
                            >
                              {fmtAmount(balNum)}
                            </td>
                            <td data-label="Action" className="px-4 py-3 text-right">
                              {line.invoice_id ? (
                                <button
                                  type="button"
                                  disabled={invoiceDetailLoading}
                                  onClick={() => void handleViewInvoice(line.invoice_id!)}
                                  className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                                >
                                  <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                                  Invoice
                                </button>
                              ) : (
                                <span className="text-xs text-slate-400">—</span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Open Invoices & Advance Allocations (2-column grid on large screens) */}
            {(openInvoices.length > 0 || statement.advance_allocations.length > 0) && (
              <div className="grid gap-6 lg:grid-cols-2">
                {openInvoices.length > 0 && (
                  <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
                    <div className="border-b border-slate-200 px-5 py-3.5">
                      <h2 className="text-sm font-semibold text-slate-900">
                        Open Invoices ({openInvoices.length})
                      </h2>
                    </div>
                    <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Open invoices">
                      <table className="erp-table text-left text-xs">
                        <thead>
                          <tr className="border-b border-slate-200 bg-slate-50 font-semibold uppercase text-slate-500">
                            <th className="px-4 py-2.5">Invoice #</th>
                            <th className="px-4 py-2.5">Due</th>
                            <th className="px-4 py-2.5 text-right">Balance Due</th>
                            <th className="px-4 py-2.5 text-right">Action</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {openInvoices.map((inv) => (
                            <tr key={inv.id}>
                              <td data-label="Invoice #" className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                                {inv.invoice_number}
                              </td>
                              <td data-label="Due" className="px-4 py-2.5 font-mono text-slate-600">
                                {inv.due_date}
                              </td>
                              <td data-label="Balance Due" className="px-4 py-2.5 text-right font-mono font-bold text-amber-800">
                                {fmtMoney(inv.balance_due, currency)}
                              </td>
                              <td data-label="Action" className="px-4 py-2.5 text-right">
                                <div className="inline-flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => void handleViewInvoice(inv.id)}
                                    className="rounded-md border border-slate-300 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                                  >
                                    View
                                  </button>
                                  {canRecordPayment && (
                                    <button
                                      type="button"
                                      onClick={() => openPaymentModal("invoice", inv.id)}
                                      className="rounded-md bg-emerald-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-800"
                                    >
                                      {isSupplier ? "Pay" : "Receive"}
                                    </button>
                                  )}
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {statement.advance_allocations.length > 0 && (
                  <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
                    <div className="border-b border-slate-200 px-5 py-3.5">
                      <h2 className="text-sm font-semibold text-slate-900">
                        Advance Allocations ({statement.advance_allocations.length})
                      </h2>
                    </div>
                    <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Advance allocations">
                      <table className="erp-table text-left text-xs">
                        <thead>
                          <tr className="border-b border-slate-200 bg-slate-50 font-semibold uppercase text-slate-500">
                            <th className="px-4 py-2.5">Date</th>
                            <th className="px-4 py-2.5">Notes</th>
                            <th className="px-4 py-2.5 text-right">Allocated Amount</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {statement.advance_allocations.map((al) => (
                            <tr key={al.id}>
                              <td data-label="Date" className="px-4 py-2.5 font-mono text-slate-700">
                                {al.allocation_date}
                              </td>
                              <td data-label="Notes" className="px-4 py-2.5 text-slate-600">
                                {al.notes || "Advance adjusted against invoice"}
                              </td>
                              <td data-label="Amount" className="px-4 py-2.5 text-right font-mono font-bold text-sky-800">
                                {fmtMoney(al.amount, currency)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            )}
          </>
        ) : null}

        {/* Record Payment / Advance Modal */}
        <ModalDialog
          open={showPayModal}
          title={
            payMode === "advance"
              ? isSupplier
                ? `Record Advance Paid — ${activePartyName}`
                : `Record Advance Received — ${activePartyName}`
              : isSupplier
              ? `Record Supplier Payment — ${activePartyName}`
              : `Record Customer Receipt — ${activePartyName}`
          }
          onClose={() => !saving && setShowPayModal(false)}
        >
          <form onSubmit={handlePaymentFormSubmit} className="space-y-4">
            {payFormError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
                {payFormError}
              </div>
            )}

            <div className="flex gap-2 rounded-lg bg-slate-100 p-1">
              <button
                type="button"
                onClick={() => {
                  setPayMode("invoice");
                  const first = openInvoices[0];
                  if (first) {
                    setPayInvoiceId(first.id);
                    setPayAmount(String(Number(first.balance_due).toFixed(2)));
                    setPayBranchId(first.branch_id);
                  }
                }}
                className={`flex-1 rounded-md px-3 py-1.5 text-xs font-semibold ${
                  payMode === "invoice" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
                }`}
              >
                Against Invoice ({openInvoices.length})
              </button>
              <button
                type="button"
                onClick={() => {
                  setPayMode("advance");
                  setPayInvoiceId("");
                }}
                className={`flex-1 rounded-md px-3 py-1.5 text-xs font-semibold ${
                  payMode === "advance" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
                }`}
              >
                Advance Payment
              </button>
            </div>

            {payMode === "invoice" && (
              <div>
                <label htmlFor="khata-pay-inv" className="block text-xs font-semibold text-slate-700">
                  Open Invoice *
                </label>
                <select
                  id="khata-pay-inv"
                  value={payInvoiceId}
                  onChange={(e) => handleInvoiceSelectionChange(e.target.value)}
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  required
                >
                  <option value="">Select open invoice...</option>
                  {openInvoices.map((inv) => (
                    <option key={inv.id} value={inv.id}>
                      {inv.invoice_number} — Balance: {fmtMoney(inv.balance_due, currency)}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="khata-pay-branch" className="block text-xs font-semibold text-slate-700">
                  Branch *
                </label>
                <select
                  id="khata-pay-branch"
                  value={payBranchId}
                  onChange={(e) => setPayBranchId(e.target.value)}
                  disabled={payMode === "invoice" && Boolean(payInvoiceId)}
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-100"
                  required
                >
                  <option value="">Select branch...</option>
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.code})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="khata-pay-account" className="block text-xs font-semibold text-slate-700">
                  Cash / Bank Account *
                </label>
                <select
                  id="khata-pay-account"
                  value={payAccountId}
                  onChange={(e) => setPayAccountId(e.target.value)}
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  required
                >
                  <option value="">Select account...</option>
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} ({a.account_type.toUpperCase()})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="khata-pay-amount" className="block text-xs font-semibold text-slate-700">
                  Amount ({currency}) *
                </label>
                <input
                  id="khata-pay-amount"
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={payAmount}
                  onChange={(e) => setPayAmount(e.target.value)}
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm"
                  required
                />
              </div>
              <div>
                <label htmlFor="khata-pay-date" className="block text-xs font-semibold text-slate-700">
                  Payment Date *
                </label>
                <input
                  id="khata-pay-date"
                  type="date"
                  value={payDate}
                  onChange={(e) => setPayDate(e.target.value)}
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  required
                />
              </div>
              <div>
                <label htmlFor="khata-pay-method" className="block text-xs font-semibold text-slate-700">
                  Method *
                </label>
                <select
                  id="khata-pay-method"
                  value={payMethod}
                  onChange={(e) =>
                    setPayMethod(e.target.value as "bank_transfer" | "cash" | "cheque" | "other")
                  }
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="bank_transfer">Bank Transfer</option>
                  <option value="cash">Cash</option>
                  <option value="cheque">Cheque</option>
                  <option value="other">Other</option>
                </select>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="khata-pay-ref" className="block text-xs font-semibold text-slate-700">
                  Reference Number
                </label>
                <input
                  id="khata-pay-ref"
                  type="text"
                  value={payRef}
                  onChange={(e) => setPayRef(e.target.value)}
                  placeholder="Slip / UTR / Ref #"
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              {payMethod === "cheque" && (
                <div>
                  <label htmlFor="khata-pay-cheque" className="block text-xs font-semibold text-slate-700">
                    Cheque Number *
                  </label>
                  <input
                    id="khata-pay-cheque"
                    type="text"
                    value={payChequeNo}
                    onChange={(e) => setPayChequeNo(e.target.value)}
                    className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    required
                  />
                </div>
              )}
            </div>

            {payMethod === "cheque" && (
              <div>
                <label htmlFor="khata-pay-cheque-date" className="block text-xs font-semibold text-slate-700">
                  Cheque Date
                </label>
                <input
                  id="khata-pay-cheque-date"
                  type="date"
                  value={payChequeDate}
                  onChange={(e) => setPayChequeDate(e.target.value)}
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            )}

            <div>
              <label htmlFor="khata-pay-notes" className="block text-xs font-semibold text-slate-700">
                Notes
              </label>
              <textarea
                id="khata-pay-notes"
                rows={2}
                value={payNotes}
                onChange={(e) => setPayNotes(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={saving}
                onClick={() => setShowPayModal(false)}
                className="min-h-10 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="min-h-10 rounded-lg bg-emerald-800 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
              >
                {saving ? "Processing..." : "Review & Post"}
              </button>
            </div>
          </form>
        </ModalDialog>

        {/* Allocate Advance Modal */}
        <ModalDialog
          open={showAllocModal}
          title={`Allocate Advance — ${activePartyName}`}
          onClose={() => !saving && setShowAllocModal(false)}
        >
          <form onSubmit={handleAllocateFormSubmit} className="space-y-4">
            {allocFormError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
                {allocFormError}
              </div>
            )}
            <p className="text-xs text-slate-600">
              Adjust an existing unallocated advance against an open invoice. This reduces invoice balance due without creating a duplicate Cash/Bank transaction.
            </p>
            <div>
              <label htmlFor="khata-alloc-pay" className="block text-xs font-semibold text-slate-700">
                Unallocated Advance *
              </label>
              <select
                id="khata-alloc-pay"
                value={allocPaymentId}
                onChange={(e) => {
                  setAllocPaymentId(e.target.value);
                  recomputeSuggestedAllocation(e.target.value, allocInvoiceId);
                }}
                className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                required
              >
                <option value="">Select advance...</option>
                {unallocatedAdvances.map((adv) => (
                  <option key={adv.id} value={adv.id}>
                    {adv.payment_number || adv.receipt_number} ({adv.payment_date}) — Available:{" "}
                    {fmtMoney(adv.unallocated_amount ?? adv.amount, currency)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="khata-alloc-inv" className="block text-xs font-semibold text-slate-700">
                Target Open Invoice *
              </label>
              <select
                id="khata-alloc-inv"
                value={allocInvoiceId}
                onChange={(e) => {
                  setAllocInvoiceId(e.target.value);
                  recomputeSuggestedAllocation(allocPaymentId, e.target.value);
                }}
                className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                required
              >
                <option value="">Select invoice...</option>
                {openInvoices.map((inv) => (
                  <option key={inv.id} value={inv.id}>
                    {inv.invoice_number} — Balance Due: {fmtMoney(inv.balance_due, currency)}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="khata-alloc-amt" className="block text-xs font-semibold text-slate-700">
                  Allocation Amount ({currency}) *
                </label>
                <input
                  id="khata-alloc-amt"
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={allocAmount}
                  onChange={(e) => setAllocAmount(e.target.value)}
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm"
                  required
                />
              </div>
              <div>
                <label htmlFor="khata-alloc-date" className="block text-xs font-semibold text-slate-700">
                  Allocation Date
                </label>
                <input
                  id="khata-alloc-date"
                  type="date"
                  value={allocDate}
                  onChange={(e) => setAllocDate(e.target.value)}
                  className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div>
              <label htmlFor="khata-alloc-notes" className="block text-xs font-semibold text-slate-700">
                Notes
              </label>
              <input
                id="khata-alloc-notes"
                type="text"
                value={allocNotes}
                onChange={(e) => setAllocNotes(e.target.value)}
                placeholder="Optional allocation remarks"
                className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={saving}
                onClick={() => setShowAllocModal(false)}
                className="min-h-10 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="min-h-10 rounded-lg bg-emerald-800 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
              >
                {saving ? "Processing..." : "Review & Allocate"}
              </button>
            </div>
          </form>
        </ModalDialog>

        {/* Set Opening Balance Modal (Authorized roles only) */}
        {canSetOpeningBalance && (
          <ModalDialog
            open={showObModal}
            title={`Set Opening Balance — ${activePartyName}`}
            onClose={() => !saving && setShowObModal(false)}
          >
            <form onSubmit={handleOpeningBalanceFormSubmit} className="space-y-4">
              {obFormError && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
                  {obFormError}
                </div>
              )}
              <p className="text-xs text-slate-600">
                Creates an accounting-backed opening balance journal entry against Opening Balance Equity so Party Khata remains reconciled with the General Ledger.
              </p>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="khata-ob-amount" className="block text-xs font-semibold text-slate-700">
                    Opening Amount ({currency}) *
                  </label>
                  <input
                    id="khata-ob-amount"
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={obAmount}
                    onChange={(e) => setObAmount(e.target.value)}
                    className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm"
                    required
                  />
                </div>
                <div>
                  <label htmlFor="khata-ob-type" className="block text-xs font-semibold text-slate-700">
                    Balance Direction *
                  </label>
                  <select
                    id="khata-ob-type"
                    value={obType}
                    onChange={(e) => setObType(e.target.value as "payable" | "receivable" | "advance")}
                    className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    {isSupplier ? (
                      <>
                        <option value="payable">Payable to Supplier (Cr)</option>
                        <option value="advance">Advance Paid to Supplier (Dr)</option>
                      </>
                    ) : (
                      <>
                        <option value="receivable">Receivable from Customer (Dr)</option>
                        <option value="advance">Advance Received from Customer (Cr)</option>
                      </>
                    )}
                  </select>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="khata-ob-date" className="block text-xs font-semibold text-slate-700">
                    As Of Date
                  </label>
                  <input
                    id="khata-ob-date"
                    type="date"
                    value={obDate}
                    onChange={(e) => setObDate(e.target.value)}
                    className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="khata-ob-branch" className="block text-xs font-semibold text-slate-700">
                    Branch
                  </label>
                  <select
                    id="khata-ob-branch"
                    value={obBranchId}
                    onChange={(e) => setObBranchId(e.target.value)}
                    className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="">Default / Organization</option>
                    {branches.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name} ({b.code})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => setShowObModal(false)}
                  className="min-h-10 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="min-h-10 rounded-lg bg-amber-700 px-4 py-2 text-xs font-semibold text-white hover:bg-amber-800 disabled:opacity-60"
                >
                  {saving ? "Processing..." : "Review & Set Opening Balance"}
                </button>
              </div>
            </form>
          </ModalDialog>
        )}

        {/* Invoice Detail Modal */}
        <ModalDialog
          open={Boolean(invoiceDetail)}
          title={invoiceDetail ? `Invoice ${invoiceDetail.invoice.invoice_number}` : "Invoice Details"}
          onClose={() => setInvoiceDetail(null)}
          size="wide"
        >
          {invoiceDetail && (
            <div className="space-y-4">
              <StyledInvoiceDocument
                documentTitle={isSupplier ? "Supplier Purchase Invoice" : "Customer Sales Invoice"}
                brandName={invoiceDetail.organization.name}
                billedByLines={
                  isSupplier
                    ? [
                        invoiceDetail.supplier?.company_name || "Supplier",
                        invoiceDetail.supplier?.address || "",
                        invoiceDetail.supplier?.city || "",
                        invoiceDetail.supplier?.phone || "",
                        invoiceDetail.supplier?.email || "",
                      ]
                    : [
                        invoiceDetail.organization.name,
                        invoiceDetail.branch
                          ? `Branch: ${invoiceDetail.branch.name} (${invoiceDetail.branch.code})`
                          : "",
                        invoiceDetail.organization.address || "",
                        invoiceDetail.organization.tax_id
                          ? `Tax / NTN: ${invoiceDetail.organization.tax_id}`
                          : "",
                        invoiceDetail.organization.contact_phone || "",
                      ]
                }
                billedToLines={
                  isSupplier
                    ? [
                        invoiceDetail.organization.name,
                        invoiceDetail.branch
                          ? `Branch: ${invoiceDetail.branch.name} (${invoiceDetail.branch.code})`
                          : "",
                        invoiceDetail.organization.address || "",
                        invoiceDetail.organization.contact_phone || "",
                      ]
                    : [
                        invoiceDetail.customer?.business_name || "Customer",
                        invoiceDetail.customer?.address || "",
                        invoiceDetail.customer?.city || "",
                        invoiceDetail.customer?.phone || "",
                        invoiceDetail.customer?.email || "",
                      ]
                }
                metaRows={[
                  { label: "Invoice No", value: invoiceDetail.invoice.invoice_number },
                  { label: "Date", value: invoiceDetail.invoice.invoice_date },
                  { label: "Due Date", value: invoiceDetail.invoice.due_date },
                  { label: "Status", value: invoiceDetail.invoice.status.replace("_", " ").toUpperCase() },
                ]}
                items={invoiceDetail.invoice.items || []}
                currency={invoiceDetail.organization.currency}
                subtotal={invoiceDetail.invoice.subtotal}
                discountAmount={invoiceDetail.invoice.discount_amount}
                taxAmount={invoiceDetail.invoice.tax_amount}
                totalAmount={invoiceDetail.invoice.total_amount}
                paidAmount={invoiceDetail.invoice.paid_amount}
                balanceDue={invoiceDetail.invoice.balance_due}
                status={invoiceDetail.invoice.status}
                bankAccount={invoiceDetail.bank_account}
                branch={invoiceDetail.branch}
                payments={invoiceDetail.payments}
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() =>
                    void handleDownloadInvoicePdf(
                      invoiceDetail.invoice.id,
                      invoiceDetail.invoice.invoice_number,
                      true
                    )
                  }
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <Printer className="h-4 w-4" aria-hidden="true" />
                  Print Invoice
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void handleDownloadInvoicePdf(
                      invoiceDetail.invoice.id,
                      invoiceDetail.invoice.invoice_number,
                      false
                    )
                  }
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-emerald-800 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-900"
                >
                  <Download className="h-4 w-4" aria-hidden="true" />
                  Download Invoice PDF
                </button>
              </div>
            </div>
          )}
        </ModalDialog>

        {/* Financial Confirmation Dialog */}
        <ConfirmDialog
          open={Boolean(pendingAction)}
          title={confirmCopy.title}
          description={confirmCopy.description}
          confirmLabel={confirmCopy.confirmLabel}
          destructive={false}
          busy={saving}
          onConfirm={() => void executeConfirmedAction()}
          onCancel={() => !saving && setPendingAction(null)}
        />
      </div>
    );
  }

  // ============================================================================
  // DIRECTORY VIEW
  // ============================================================================
  const rowsCount = isSupplier ? supplierRows.length : customerRows.length;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <BookMarked className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            {partyLabel} Khata
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            {isSupplier
              ? "Party-wise supplier payable ledger tracking raw material purchases, payments, advances, and GL-reconciled balances."
              : "Party-wise customer receivable ledger tracking finished feed sales, collections, advances, and GL-reconciled balances."}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadDirectory()}
          className="inline-flex min-h-10 items-center gap-1.5 self-start rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className={`h-4 w-4 ${dirLoading ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {/* Directory Summary Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Active {partyPlural}
            </p>
            <Landmark className="h-4 w-4 text-slate-400" aria-hidden="true" />
          </div>
          <p className="mt-1.5 font-mono text-2xl font-bold text-slate-900">
            {isSupplier
              ? supplierSummary?.supplier_count ?? 0
              : customerSummary?.customer_count ?? 0}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            {isSupplier ? "Total Payable" : "Total Receivable"}
          </p>
          <p
            className={`mt-1.5 font-mono text-xl font-bold ${
              isSupplier ? "text-amber-800" : "text-rose-800"
            }`}
          >
            {fmtMoney(
              isSupplier ? supplierSummary?.total_payable : customerSummary?.total_receivable,
              currency
            )}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Unallocated Advances
          </p>
          <p className="mt-1.5 font-mono text-xl font-bold text-sky-800">
            {fmtMoney(
              isSupplier
                ? supplierSummary?.total_unallocated_advance
                : customerSummary?.total_unallocated_advance,
              currency
            )}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            {isSupplier ? "Total Paid" : "Total Collected"}
          </p>
          <p className="mt-1.5 font-mono text-xl font-bold text-emerald-800">
            {fmtMoney(
              isSupplier ? supplierSummary?.total_paid : customerSummary?.total_received,
              currency
            )}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            Billed:{" "}
            {fmtMoney(
              isSupplier ? supplierSummary?.total_invoiced : customerSummary?.total_invoiced,
              currency
            )}
          </p>
        </div>
      </div>

      {/* Filters */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setPage(1);
          setAppliedSearch(searchInput);
        }}
        className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:grid-cols-2 lg:grid-cols-5"
      >
        <div className="sm:col-span-2">
          <label htmlFor="khata-search" className="block text-xs font-semibold text-slate-600">
            Search {partyLabel}
          </label>
          <div className="relative mt-1">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              id="khata-search"
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={`Name, code, or phone...`}
              className="min-h-10 w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm"
            />
          </div>
        </div>

        <div>
          <label htmlFor="khata-status" className="block text-xs font-semibold text-slate-600">
            Balance Status
          </label>
          <select
            id="khata-status"
            value={statusFilter}
            onChange={(e) => {
              setPage(1);
              setStatusFilter(e.target.value);
            }}
            className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="all">All Accounts</option>
            <option value={isSupplier ? "payable" : "receivable"}>
              {isSupplier ? "Payable" : "Receivable"}
            </option>
            <option value="advance">Advance</option>
            <option value="settled">Settled</option>
          </select>
        </div>

        <div>
          <label htmlFor="khata-branch" className="block text-xs font-semibold text-slate-600">
            Branch
          </label>
          <select
            id="khata-branch"
            value={branchFilter}
            onChange={(e) => {
              setPage(1);
              setBranchFilter(e.target.value);
            }}
            className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">All Authorized Branches</option>
            {branches.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name} ({b.code})
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-end gap-2">
          <button
            type="submit"
            className="min-h-10 flex-1 rounded-lg bg-emerald-800 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-900"
          >
            Search
          </button>
          {(appliedSearch || statusFilter !== "all" || branchFilter) && (
            <button
              type="button"
              onClick={() => {
                setSearchInput("");
                setAppliedSearch("");
                setStatusFilter("all");
                setBranchFilter("");
                setPage(1);
              }}
              className="min-h-10 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Clear
            </button>
          )}
        </div>
      </form>

      {/* Error */}
      {dirError && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <span className="flex items-center gap-2 font-medium">
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            {dirError}
          </span>
          <button
            type="button"
            onClick={() => void loadDirectory()}
            className="rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-50"
          >
            Retry
          </button>
        </div>
      )}

      {/* Directory Table */}
      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">
            {partyLabel} Accounts Directory
          </h2>
          <span className="text-xs text-slate-500">
            Showing {rowsCount} of {pagination.total}
          </span>
        </div>

        {dirLoading && rowsCount === 0 ? (
          <div className="space-y-3 p-5">
            {Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="h-12 animate-pulse rounded-lg bg-slate-100" />
            ))}
          </div>
        ) : rowsCount === 0 ? (
          <div className="p-10 text-center">
            <BookMarked className="mx-auto h-9 w-9 text-slate-300" aria-hidden="true" />
            <p className="mt-2 text-sm font-semibold text-slate-800">
              No {partyPlural.toLowerCase()} matched your filter.
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {appliedSearch || statusFilter !== "all" || branchFilter
                ? "Try clearing your search or status filter."
                : `Create ${partyPlural.toLowerCase()} in ${isSupplier ? "Purchases" : "Sales"} to track their Khata ledger here.`}
            </p>
          </div>
        ) : (
          <>
            <div
              className="erp-table-wrapper"
              tabIndex={0}
              role="region"
              aria-label={`${partyLabel} khata directory`}
            >
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-600">
                    <th className="px-4 py-3">{partyLabel}</th>
                    <th className="px-4 py-3">Contact</th>
                    <th className="px-4 py-3 text-right">Opening</th>
                    <th className="px-4 py-3 text-right">
                      {isSupplier ? "Purchases" : "Sales"}
                    </th>
                    <th className="px-4 py-3 text-right">
                      {isSupplier ? "Paid" : "Received"}
                    </th>
                    <th className="px-4 py-3 text-right">Advance</th>
                    <th className="px-4 py-3 text-right">Outstanding</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {isSupplier
                    ? supplierRows.map((row) => (
                        <tr key={row.id} className="hover:bg-slate-50/70">
                          <td data-label="Supplier" className="px-4 py-3">
                            <div className="font-semibold text-slate-900">{row.company_name}</div>
                            <div className="font-mono text-[11px] text-slate-500">
                              {row.supplier_code}
                            </div>
                          </td>
                          <td data-label="Contact" className="px-4 py-3 text-xs text-slate-600">
                            <div>{row.phone || "—"}</div>
                            <div className="text-[11px] text-slate-500">{row.city || ""}</div>
                          </td>
                          <td data-label="Opening" className="px-4 py-3 text-right font-mono text-xs text-slate-700">
                            {fmtAmount(row.opening_balance)}
                          </td>
                          <td data-label="Purchases" className="px-4 py-3 text-right font-mono text-xs text-slate-900">
                            {fmtAmount(row.total_invoiced)}
                          </td>
                          <td data-label="Paid" className="px-4 py-3 text-right font-mono text-xs text-emerald-700">
                            {fmtAmount(row.total_paid)}
                          </td>
                          <td data-label="Advance" className="px-4 py-3 text-right font-mono text-xs text-sky-700">
                            {fmtAmount(row.advance_balance)}
                          </td>
                          <td
                            data-label="Outstanding"
                            className="px-4 py-3 text-right font-mono text-xs font-bold text-slate-900"
                          >
                            {fmtMoney(row.outstanding_balance, currency)}
                          </td>
                          <td data-label="Status" className="px-4 py-3">
                            {balanceSideBadge(row.balance_side, "supplier")}
                          </td>
                          <td data-label="Action" className="px-4 py-3 text-right">
                            <button
                              type="button"
                              onClick={() => setSelectedPartyId(row.id)}
                              className="inline-flex min-h-9 items-center gap-1 rounded-lg bg-emerald-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-900"
                            >
                              View Khata
                            </button>
                          </td>
                        </tr>
                      ))
                    : customerRows.map((row) => (
                        <tr key={row.id} className="hover:bg-slate-50/70">
                          <td data-label="Customer" className="px-4 py-3">
                            <div className="font-semibold text-slate-900">{row.business_name}</div>
                            <div className="font-mono text-[11px] text-slate-500">
                              {row.customer_code}
                            </div>
                          </td>
                          <td data-label="Contact" className="px-4 py-3 text-xs text-slate-600">
                            <div>{row.phone || "—"}</div>
                            <div className="text-[11px] text-slate-500">{row.city || ""}</div>
                          </td>
                          <td data-label="Opening" className="px-4 py-3 text-right font-mono text-xs text-slate-700">
                            {fmtAmount(row.opening_balance)}
                          </td>
                          <td data-label="Sales" className="px-4 py-3 text-right font-mono text-xs text-slate-900">
                            {fmtAmount(row.total_invoiced)}
                          </td>
                          <td data-label="Received" className="px-4 py-3 text-right font-mono text-xs text-emerald-700">
                            {fmtAmount(row.total_received)}
                          </td>
                          <td data-label="Advance" className="px-4 py-3 text-right font-mono text-xs text-sky-700">
                            {fmtAmount(row.advance_balance)}
                          </td>
                          <td
                            data-label="Outstanding"
                            className="px-4 py-3 text-right font-mono text-xs font-bold text-slate-900"
                          >
                            {fmtMoney(row.outstanding_balance, currency)}
                          </td>
                          <td data-label="Status" className="px-4 py-3">
                            {balanceSideBadge(row.balance_side, "customer")}
                          </td>
                          <td data-label="Action" className="px-4 py-3 text-right">
                            <button
                              type="button"
                              onClick={() => setSelectedPartyId(row.id)}
                              className="inline-flex min-h-9 items-center gap-1 rounded-lg bg-emerald-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-900"
                            >
                              View Khata
                            </button>
                          </td>
                        </tr>
                      ))}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            {pagination.total_pages > 1 && (
              <div className="flex items-center justify-between border-t border-slate-200 px-5 py-3 text-xs text-slate-600">
                <span>
                  Page {pagination.page} of {pagination.total_pages}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={pagination.page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="inline-flex min-h-9 items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={pagination.page >= pagination.total_pages}
                    onClick={() => setPage((p) => p + 1)}
                    className="inline-flex min-h-9 items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    Next
                    <ChevronRight className="h-4 w-4" aria-hidden="true" />
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
