"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Bell,
  Check,
  CreditCard,
  Download,
  Gauge,
  Printer,
  ReceiptText,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface PlanItem {
  id: string;
  code: string;
  name: string;
  description: string | null;
  currency: string;
  monthly_price: string;
  yearly_price: string;
  trial_days: number;
  grace_period_days: number;
  max_users: number;
  max_branches: number;
  max_districts: number;
  max_storage_mb: number;
  max_monthly_transactions: number;
  features: Record<string, boolean>;
}

interface UsageMetric {
  used: number;
  limit: number;
  remaining: number;
  utilization_pct: number;
  at_limit: boolean;
}

interface UsageData {
  period_month: string;
  users: UsageMetric;
  branches: UsageMetric;
  districts: UsageMetric;
  monthly_transactions: UsageMetric;
  storage_mb: UsageMetric;
  reports: UsageMetric;
  effective_status: string;
  upgrade_recommended: boolean;
  features: Record<string, boolean>;
}

interface SubscriptionData {
  id: string;
  plan_code: string;
  billing_cycle: "monthly" | "yearly";
  status: string;
  max_users: number;
  max_branches: number;
  max_districts: number;
  trial_ends_at: string | null;
  grace_period_ends_at: string | null;
  next_billing_date: string | null;
  auto_renew: boolean;
  billing_email: string | null;
  billing_company_name: string | null;
  billing_tax_id: string | null;
  billing_address: string | null;
  plan?: PlanItem;
}

interface InvoiceItem {
  id: string;
  invoice_number: string;
  invoice_date: string;
  due_date: string;
  plan_name_snapshot: string;
  billing_cycle: string;
  currency: string;
  total_amount: string;
  paid_amount: string;
  balance_due: string;
  status: string;
}

interface PaymentItem {
  id: string;
  provider: string;
  provider_mode: string;
  checkout_session_id: string | null;
  receipt_number: string | null;
  amount: string;
  currency: string;
  status: string;
  payment_method_summary: string | null;
  failure_reason: string | null;
  created_at: string | null;
}

interface HistoryItem {
  id: string;
  event_type: string;
  old_plan_code: string | null;
  new_plan_code: string | null;
  old_status: string | null;
  new_status: string | null;
  reason: string | null;
  created_at: string | null;
}

interface NotifItem {
  id: string;
  event_type: string;
  channel: string;
  title: string;
  message: string;
  delivery_status: string;
  retry_count: number;
  last_error: string | null;
  created_at: string | null;
}

type BillingMode = "dashboard" | "plans" | "subscription" | "invoices" | "usage" | "notifications" | "accountant";

export function BillingPortalView({ mode }: { mode: BillingMode }) {
  const { hasPermission } = useAuth();
  const canManageSub = hasPermission("subscription.manage");
  const canPay = hasPermission("billing.pay");
  const canManageBill = hasPermission("billing.manage");

  const [sub, setSub] = useState<SubscriptionData | null>(null);
  const [usage, setUsage] = useState<UsageData | null>(null);
  const [providerInfo, setProviderInfo] = useState<{ active_provider: string; mode: string } | null>(null);
  const [plans, setPlans] = useState<PlanItem[]>([]);
  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [payments, setPayments] = useState<PaymentItem[]>([]);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [notifications, setNotifications] = useState<NotifItem[]>([]);
  const [billingCycle, setBillingCycle] = useState<"monthly" | "yearly">("monthly");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Billing profile fields
  const [bEmail, setBEmail] = useState("");
  const [bCompany, setBCompany] = useState("");
  const [bTax, setBTax] = useState("");
  const [bAddr, setBAddr] = useState("");
  const [bAutoRenew, setBAutoRenew] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [subRes, usageRes, plansRes, invRes, payRes, histRes, notifRes] = await Promise.all([
        apiRequest<{ subscription: SubscriptionData; usage: UsageData; payment_provider: { active_provider: string; mode: string } }>("/api/v1/saas/subscription").catch(() => null),
        apiRequest<{ usage: UsageData }>("/api/v1/saas/usage").catch(() => null),
        apiRequest<{ plans: PlanItem[] }>("/api/v1/saas/plans").catch(() => ({ plans: [] })),
        apiRequest<{ invoices: InvoiceItem[] }>("/api/v1/saas/invoices").catch(() => ({ invoices: [] })),
        apiRequest<{ payments: PaymentItem[] }>("/api/v1/saas/payments").catch(() => ({ payments: [] })),
        apiRequest<{ history: HistoryItem[] }>("/api/v1/saas/history").catch(() => ({ history: [] })),
        apiRequest<{ notifications: NotifItem[] }>("/api/v1/saas/notifications").catch(() => ({ notifications: [] })),
      ]);
      if (subRes) {
        setSub(subRes.subscription);
        setUsage(subRes.usage);
        setProviderInfo(subRes.payment_provider);
        setBEmail(subRes.subscription.billing_email || "");
        setBCompany(subRes.subscription.billing_company_name || "");
        setBTax(subRes.subscription.billing_tax_id || "");
        setBAddr(subRes.subscription.billing_address || "");
        setBAutoRenew(Boolean(subRes.subscription.auto_renew));
      } else if (usageRes) {
        setUsage(usageRes.usage);
      }
      setPlans(plansRes.plans);
      setInvoices(invRes.invoices);
      setPayments(payRes.payments);
      setHistory(histRes.history);
      setNotifications(notifRes.notifications);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load subscription & billing data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handlePlanChange = async (planCode: string) => {
    if (!window.confirm(`Switch organization subscription to '${planCode}' (${billingCycle})?`)) return;
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<{ event_type: string; invoice: InvoiceItem | null }>("/api/v1/saas/subscription/change-plan", {
        method: "POST",
        body: { plan_code: planCode, billing_cycle: billingCycle, generate_invoice: true },
      });
      setNotice(
        `Subscription ${res.event_type} to ${planCode} (${billingCycle}).${res.invoice ? ` Invoice ${res.invoice.invoice_number} generated.` : ""}`
      );
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Plan change failed.");
    }
  };

  const handleRenew = async () => {
    setError(null);
    try {
      const res = await apiRequest<{ invoice: InvoiceItem }>("/api/v1/saas/subscription/renew", { method: "POST" });
      setNotice(`Renewal invoice ${res.invoice.invoice_number} created.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Renewal failed.");
    }
  };

  const handleCancel = async () => {
    const reason = window.prompt("Optional cancellation reason (your historical ERP data will NEVER be deleted):");
    if (reason === null) return;
    try {
      await apiRequest("/api/v1/saas/subscription/cancel", {
        method: "POST",
        body: { immediate: false, reason: reason || "User requested cancellation" },
      });
      setNotice("Cancellation scheduled at end of current billing period. All historical data remains safely preserved.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Cancellation failed.");
    }
  };

  const saveBillingProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await apiRequest("/api/v1/saas/billing-profile", {
        method: "PATCH",
        body: {
          billing_email: bEmail || null,
          billing_company_name: bCompany || null,
          billing_tax_id: bTax || null,
          billing_address: bAddr || null,
          auto_renew: bAutoRenew,
        },
      });
      setNotice("Organization billing profile updated.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to update billing profile.");
    }
  };

  const startSandboxCheckoutAndVerify = async (inv: InvoiceItem) => {
    setError(null);
    setNotice(null);
    try {
      const provider = providerInfo?.active_provider || "sandbox";
      const co = await apiRequest<{ payment: PaymentItem; checkout_url?: string | null }>("/api/v1/saas/payments/checkout", {
        method: "POST",
        body: { subscription_invoice_id: inv.id, provider },
      });
      if (provider !== "sandbox" && co.checkout_url) {
        window.location.href = co.checkout_url;
        return;
      }
      if (co.payment.checkout_session_id) {
        const ver = await apiRequest<{ payment: PaymentItem }>("/api/v1/saas/payments/verify", {
          method: "POST",
          body: { checkout_session_id: co.payment.checkout_session_id, simulate_outcome: "succeeded" },
        });
        setNotice(`Payment confirmed (${ver.payment.receipt_number}). Invoice marked paid and subscription activated.`);
      }
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Payment checkout/verification failed.");
    }
  };

  const handleRefund = async (p: PaymentItem) => {
    const reason = window.prompt(`Refund payment ${p.receipt_number || p.id}? Enter audit reason:`);
    if (reason === null) return;
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/saas/payments/${p.id}/refund`, {
        method: "POST",
        body: { reason: reason.trim() || "Billing refund requested" },
      });
      setNotice("Payment refunded and recorded in billing history.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Refund failed.");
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
      if (!res.ok) throw new Error("Download failed");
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

  const markRead = async (id: string) => {
    setError(null);
    try {
      await apiRequest(`/api/v1/saas/notifications/${id}/read`, { method: "POST" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to mark notification as read.");
    }
  };

  const retryNotification = async (id: string) => {
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/saas/notifications/${id}/retry`, { method: "POST" });
      setNotice("Notification delivery retry executed.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to retry notification.");
    }
  };

  const titles: Record<BillingMode, string> = {
    dashboard: "Subscription & Billing Dashboard",
    plans: "Subscription Plans & Feature Comparison",
    subscription: "Organization Subscription Management",
    invoices: "Subscription Invoices & Payment History",
    usage: "Plan Usage & Resource Limits",
    notifications: "Platform Notifications",
    accountant: "Subscription & Billing",
  };

  const formatPlanName = (planCode?: string | null, planName?: string | null) => {
    if (planCode === "starter_trial") return "Standard";
    if (planName && planName.toLowerCase() !== "free / trial") return planName;
    if (!planCode) return "Standard";
    return planCode.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  };

  const formatSubStatus = (status?: string | null) => {
    const map: Record<string, string> = {
      trialing: "Active",
      active: "Active",
      past_due: "Past Due",
      cancelled: "Cancelled",
      suspended: "Suspended",
    };
    if (!status) return "Active";
    return map[status.toLowerCase()] || status.replace(/_/g, " ");
  };

  const formatFeatureLabel = (key: string) => {
    const map: Record<string, string> = {
      inventory: "Inventory Management",
      production: "Production & Formulas",
      purchases: "Purchasing & Suppliers",
      sales: "Sales & Dispatch",
      accounting: "Accounting & General Ledger",
      payroll: "HR & Payroll",
      advanced_reports: "Advanced Financial Reports",
      priority_support: "Priority Support",
    };
    return map[key] || key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  };

  const visiblePlans = plans.filter((p) => p.code !== "starter_trial");

  if (loading) {
    return <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">Loading subscription and billing details...</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            {mode === "plans" ? <Sparkles className="h-6 w-6 text-emerald-700" /> : mode === "usage" ? <Gauge className="h-6 w-6 text-emerald-700" /> : mode === "notifications" ? <Bell className="h-6 w-6 text-emerald-700" /> : <CreditCard className="h-6 w-6 text-emerald-700" />}
            {titles[mode]}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage your subscription plan, usage limits, billing history, and downloadable PDF invoices.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {mode === "dashboard" && canManageSub && (
            <>
              <Link
                href="/admin/billing/plans"
                className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-emerald-800 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-900"
              >
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                Plans &amp; Upgrades
              </Link>
              <Link
                href="/admin/billing/subscription"
                className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Manage Billing Profile
              </Link>
            </>
          )}
          {providerInfo && providerInfo.mode === "live" && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-800">
              Billing Active · {providerInfo.active_provider.charAt(0).toUpperCase() + providerInfo.active_provider.slice(1)}
            </span>
          )}
        </div>
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">{notice}</div>}

      {usage?.upgrade_recommended && mode !== "plans" && mode !== "accountant" && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-5 w-5 text-amber-700" />
            <span>One or more plan limits have been reached. Upgrade your plan to expand users, branches, or districts.</span>
          </div>
          <Link href="/admin/billing/plans" className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white">
            Compare Plans & Upgrade
          </Link>
        </div>
      )}

      {/* Summary KPIs on Dashboard / Subscription / Accountant */}
      {sub && usage && (mode === "dashboard" || mode === "subscription" || mode === "accountant") && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <p className="text-xs font-semibold uppercase text-slate-500">Current Plan</p>
            <p className="mt-1 text-xl font-bold text-slate-900">{formatPlanName(sub.plan_code, sub.plan?.name)}</p>
            <p className="mt-1 text-xs font-medium capitalize text-emerald-700">
              {formatSubStatus(sub.status)} · {sub.billing_cycle}
            </p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <p className="text-xs font-semibold uppercase text-slate-500">Users Capacity</p>
            <p className="mt-1 font-mono text-xl font-bold text-slate-900">{usage.users.used} / {usage.users.limit}</p>
            <p className="mt-1 text-xs text-slate-500">{usage.users.remaining} remaining</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <p className="text-xs font-semibold uppercase text-slate-500">Branches Capacity</p>
            <p className="mt-1 font-mono text-xl font-bold text-slate-900">{usage.branches.used} / {usage.branches.limit}</p>
            <p className="mt-1 text-xs text-slate-500">{usage.branches.remaining} remaining</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <p className="text-xs font-semibold uppercase text-slate-500">
              Next Billing Date
            </p>
            <p className="mt-1 font-mono text-sm font-bold text-slate-900">
              {(sub.next_billing_date || sub.trial_ends_at || "—").slice(0, 10)}
            </p>
            <p className="mt-1 text-xs text-slate-500">{sub.auto_renew ? "Auto-renew enabled" : "Auto-renew off"}</p>
          </div>
        </div>
      )}

      {/* Plans & Side-by-Side Comparison (Dedicated Plans Page Only) */}
      {mode === "plans" && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-base font-bold text-slate-900">Available Subscription Plans</h2>
            <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1 text-xs font-semibold">
              <button type="button" onClick={() => setBillingCycle("monthly")} className={`rounded-md px-3 py-1.5 ${billingCycle === "monthly" ? "bg-emerald-700 text-white" : "text-slate-600"}`}>
                Monthly
              </button>
              <button type="button" onClick={() => setBillingCycle("yearly")} className={`rounded-md px-3 py-1.5 ${billingCycle === "yearly" ? "bg-emerald-700 text-white" : "text-slate-600"}`}>
                Yearly
              </button>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            {visiblePlans.map((p) => {
              const isCurrent = sub?.plan_code === p.code;
              const price = billingCycle === "yearly" ? p.yearly_price : p.monthly_price;
              return (
                <div key={p.id} className={`flex flex-col justify-between rounded-xl border bg-white p-5 shadow-xs ${isCurrent ? "border-emerald-600 ring-2 ring-emerald-100" : "border-slate-200"}`}>
                  <div>
                    <div className="flex items-center justify-between">
                      <h3 className="text-lg font-bold text-slate-900">{p.name}</h3>
                      {isCurrent && <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">Current</span>}
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{p.description}</p>
                    <p className="mt-4 font-mono text-2xl font-bold text-slate-900">
                      {p.currency} {Number(price).toLocaleString()}
                      <span className="text-xs font-normal text-slate-500"> / {billingCycle === "yearly" ? "yr" : "mo"}</span>
                    </p>
                    <ul className="mt-4 space-y-1.5 text-xs text-slate-700">
                      <li className="flex items-center gap-1.5"><Check className="h-3.5 w-3.5 text-emerald-700" /> Up to {p.max_users} Users</li>
                      <li className="flex items-center gap-1.5"><Check className="h-3.5 w-3.5 text-emerald-700" /> Up to {p.max_branches} Branches & {p.max_districts} Districts</li>
                      <li className="flex items-center gap-1.5"><Check className="h-3.5 w-3.5 text-emerald-700" /> {p.max_monthly_transactions.toLocaleString()} Monthly Txns</li>
                      {Object.entries(p.features || {}).map(([fk, enabled]) => (
                        <li key={fk} className={`flex items-center gap-1.5 ${enabled ? "text-slate-800" : "text-slate-400 line-through"}`}>
                          <Check className={`h-3.5 w-3.5 ${enabled ? "text-emerald-700" : "text-slate-300"}`} />
                          {formatFeatureLabel(fk)}
                        </li>
                      ))}
                    </ul>
                  </div>
                  {canManageSub && (
                    <button
                      type="button"
                      onClick={() => void handlePlanChange(p.code)}
                      className={`mt-5 min-h-11 w-full rounded-lg px-4 py-2 text-sm font-semibold ${isCurrent ? "border border-emerald-700 bg-emerald-50 text-emerald-900" : "bg-emerald-700 text-white hover:bg-emerald-800"}`}
                    >
                      {isCurrent ? "Renew Current Plan" : `Switch to ${p.name}`}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Usage Meters */}
      {(mode === "usage" || mode === "dashboard") && usage && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="mb-4 text-base font-bold text-slate-900">Resource Usage & Plan Limits ({usage.period_month})</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[
              { label: "Active Users", m: usage.users },
              { label: "Active Branches", m: usage.branches },
              { label: "Active Districts", m: usage.districts },
              { label: "Monthly Transactions", m: usage.monthly_transactions },
              { label: "Storage (MB)", m: usage.storage_mb },
              { label: "Reports Quota", m: usage.reports },
            ].map(({ label, m }) => (
              <div key={label} className="rounded-lg border border-slate-100 bg-slate-50 p-4">
                <div className="flex items-center justify-between text-xs font-semibold">
                  <span className="text-slate-700">{label}</span>
                  <span className="font-mono text-slate-900">{m.used} / {m.limit}</span>
                </div>
                <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200">
                  <div className={`h-full rounded-full ${m.at_limit ? "bg-red-600" : "bg-emerald-700"}`} style={{ width: `${Math.min(100, m.utilization_pct)}%` }} />
                </div>
                <p className="mt-1.5 text-[11px] text-slate-500">{m.remaining} remaining ({m.utilization_pct}%)</p>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Subscription Management & Billing Profile */}
      {mode === "subscription" && sub && (
        <div className="grid gap-6 lg:grid-cols-2">
          <form onSubmit={saveBillingProfile} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="text-base font-bold text-slate-900">Organization Billing Profile</h2>
            <input value={bCompany} onChange={(e) => setBCompany(e.target.value)} placeholder="Billing Company Name" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="email" value={bEmail} onChange={(e) => setBEmail(e.target.value)} placeholder="Billing Email" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input value={bTax} onChange={(e) => setBTax(e.target.value)} placeholder="NTN / Tax Registration ID" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input value={bAddr} onChange={(e) => setBAddr(e.target.value)} placeholder="Billing Address" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700">
              <input type="checkbox" checked={bAutoRenew} onChange={(e) => setBAutoRenew(e.target.checked)} className="h-4 w-4 accent-emerald-700" />
              Auto-renew subscription at end of billing cycle
            </label>
            {(canManageBill || canManageSub) && (
              <div className="flex flex-wrap gap-2 pt-2">
                <button type="submit" className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white">Save Billing Profile</button>
                {canManageSub && (
                  <>
                    <button type="button" onClick={() => void handleRenew()} className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-emerald-700 px-4 py-2 text-sm font-semibold text-emerald-800">
                      <RefreshCw className="h-4 w-4" /> Generate Renewal Invoice
                    </button>
                    <button type="button" onClick={() => void handleCancel()} className="min-h-11 rounded-lg border border-red-300 px-4 py-2 text-sm font-semibold text-red-700">
                      Cancel Subscription
                    </button>
                  </>
                )}
              </div>
            )}
          </form>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="mb-3 flex items-center gap-2 text-base font-bold text-slate-900">
              <ShieldCheck className="h-4 w-4 text-emerald-700" /> Subscription Lifecycle History
            </h2>
            <div className="space-y-2 text-xs">
              {history.map((h) => (
                <div key={h.id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                  <div>
                    <span className="font-semibold uppercase text-slate-900">{h.event_type.replace("_", " ")}</span>
                    <span className="ml-2 text-slate-600">{h.old_plan_code || "—"} → {h.new_plan_code || "—"} ({h.new_status})</span>
                  </div>
                  <span className="font-mono text-slate-500">{(h.created_at || "").slice(0, 10)}</span>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* Invoices & Payments */}
      {(mode === "invoices" || mode === "dashboard" || mode === "accountant") && (
        <div className="space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-4 py-3 text-sm font-bold text-slate-900">
              <ReceiptText className="mr-1.5 inline h-4 w-4 text-emerald-700" />
              Subscription Invoices ({invoices.length})
            </div>
            {invoices.length === 0 ? <div className="p-8 text-center text-sm text-slate-500">No subscription invoices issued yet.</div> : (
              <div className="erp-table-wrapper">
                <table className="erp-table text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                      <th className="px-4 py-3">Invoice #</th>
                      <th className="px-4 py-3">Plan</th>
                      <th className="px-4 py-3">Due Date</th>
                      <th className="px-4 py-3">Total</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {invoices.map((inv) => (
                      <tr key={inv.id}>
                        <td data-label="Invoice #" className="px-4 py-3 font-mono text-xs font-semibold">{inv.invoice_number}</td>
                        <td data-label="Plan" className="px-4 py-3 font-medium">{inv.plan_name_snapshot} ({inv.billing_cycle})</td>
                        <td data-label="Due Date" className="px-4 py-3 text-xs">{inv.due_date}</td>
                        <td data-label="Total" className="px-4 py-3 font-mono text-xs font-semibold">{inv.currency} {Number(inv.total_amount).toFixed(2)}</td>
                        <td data-label="Status" className="px-4 py-3 text-xs font-semibold uppercase">{inv.status}</td>
                        <td data-label="Actions" className="px-4 py-3">
                          <div className="flex flex-wrap gap-2">
                            {canPay && mode !== "accountant" && inv.status !== "paid" && Number(inv.balance_due) > 0 && (
                              <button type="button" onClick={() => void startSandboxCheckoutAndVerify(inv)} className="text-xs font-semibold text-emerald-700 hover:underline">
                                Pay Invoice
                              </button>
                            )}
                            <button type="button" onClick={() => void downloadPdf(`/api/v1/saas/invoices/${inv.id}/pdf`, `${inv.invoice_number}.pdf`)} className="inline-flex items-center gap-1 text-xs font-semibold text-slate-700 hover:underline">
                              <Download className="h-3.5 w-3.5" /> PDF
                            </button>
                            <button type="button" onClick={() => void downloadPdf(`/api/v1/saas/invoices/${inv.id}/pdf`, `${inv.invoice_number}.pdf`, true)} className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:underline">
                              <Printer className="h-3.5 w-3.5" /> Print
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-4 py-3 text-sm font-bold text-slate-900">Payment Transactions & Receipts ({payments.length})</div>
            {payments.length === 0 ? <div className="p-8 text-center text-sm text-slate-500">No payment transactions recorded yet.</div> : (
              <div className="erp-table-wrapper">
                <table className="erp-table text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                      <th className="px-4 py-3">Receipt / Session</th>
                      <th className="px-4 py-3">Provider</th>
                      <th className="px-4 py-3">Amount</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3">Receipt</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {payments.map((p) => (
                      <tr key={p.id}>
                        <td data-label="Receipt / Session" className="px-4 py-3 font-mono text-xs font-semibold">{p.receipt_number || p.checkout_session_id}</td>
                        <td data-label="Provider" className="px-4 py-3 text-xs capitalize">
                          {p.provider === "sandbox" ? "Online Billing" : p.provider}
                        </td>
                        <td data-label="Amount" className="px-4 py-3 font-mono text-xs font-semibold">{p.currency} {Number(p.amount).toFixed(2)}</td>
                        <td data-label="Status" className="px-4 py-3 text-xs font-semibold uppercase">{p.status}</td>
                        <td data-label="Receipt" className="px-4 py-3">
                          <div className="flex flex-wrap gap-2">
                            <button type="button" onClick={() => void downloadPdf(`/api/v1/saas/payments/${p.id}/receipt.pdf`, `receipt-${p.receipt_number || p.id}.pdf`)} className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700 hover:underline">
                              <Download className="h-3.5 w-3.5" /> Receipt PDF
                            </button>
                            <button type="button" onClick={() => void downloadPdf(`/api/v1/saas/payments/${p.id}/receipt.pdf`, `receipt-${p.receipt_number || p.id}.pdf`, true)} className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:underline">
                              <Printer className="h-3.5 w-3.5" /> Print
                            </button>
                            {canManageBill && mode !== "accountant" && p.status === "succeeded" && (
                              <button type="button" onClick={() => void handleRefund(p)} className="inline-flex items-center gap-1 text-xs font-semibold text-red-700 hover:underline">
                                <RotateCcw className="h-3.5 w-3.5" /> Refund
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}

      {/* Platform Notifications */}
      {(mode === "notifications" || mode === "accountant") && (
        <section className="rounded-xl border border-slate-200 bg-white shadow-xs">
          <div className="border-b border-slate-200 px-4 py-3 text-sm font-bold text-slate-900">Platform Notifications ({notifications.length})</div>
          {notifications.length === 0 ? <div className="p-8 text-center text-sm text-slate-500">No platform notifications yet.</div> : (
            <div className="divide-y divide-slate-100">
              {notifications.map((n) => (
                <div key={n.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                  <div>
                    <p className="text-sm font-semibold text-slate-900">{n.title}</p>
                    <p className="text-xs text-slate-600">{n.message}</p>
                    <p className="mt-1 text-[11px] text-slate-400">
                      {n.channel === "in_app" ? "In-App" : n.channel === "email" ? "Email" : n.channel} ·{" "}
                      {n.delivery_status === "skipped_unconfigured"
                        ? "Email not configured"
                        : n.delivery_status.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
                      {n.last_error ? ` · ${n.last_error}` : ""}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    {mode !== "accountant" && n.delivery_status !== "read" && n.channel === "in_app" && (
                      <button type="button" onClick={() => void markRead(n.id)} className="text-xs font-semibold text-emerald-700 hover:underline">
                        Mark Read
                      </button>
                    )}
                    {mode !== "accountant" && (n.delivery_status === "failed" || n.delivery_status === "skipped_unconfigured") && (
                      <button type="button" onClick={() => void retryNotification(n.id)} className="text-xs font-semibold text-amber-700 hover:underline">
                        Retry
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
