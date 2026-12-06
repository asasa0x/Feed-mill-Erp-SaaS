"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, CreditCard, Crown, Plus, ShieldAlert } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";

interface SuperAdminDashboard {
  metrics: {
    total_organizations: number;
    active_subscriptions: number;
    trial_subscriptions: number;
    past_due_subscriptions: number;
    expired_subscriptions: number;
    suspended_subscriptions: number;
    mrr: string;
    arr: string;
    payment_succeeded_count: number;
    payment_failed_count: number;
    payment_total_collected: string;
    rate_limiter_backend: string;
  };
  plan_distribution: Array<{ plan_code: string; count: number }>;
  recent_registrations: Array<{ id: string; name: string; slug: string; contact_email: string; status: string; created_at: string }>;
  recent_activity: Array<{ id: string; action: string; resource_type: string; reason: string | null; created_at: string }>;
}

interface OrgRow {
  id: string;
  name: string;
  slug: string;
  contact_email: string;
  status: string;
  subscription?: { plan_code: string; status: string; max_users: number; max_branches: number } | null;
}

interface PlanRow {
  id: string;
  code: string;
  name: string;
  currency: string;
  monthly_price: string;
  yearly_price: string;
  max_users: number;
  max_branches: number;
  is_active: boolean;
}

interface AuditRow {
  id: string;
  action: string;
  resource_type: string;
  reason: string | null;
  ip_address: string | null;
  created_at: string | null;
}

export function SuperAdminView({ mode }: { mode: "dashboard" | "organizations" | "subscriptions" | "audit_logs" }) {
  const [dash, setDash] = useState<SuperAdminDashboard | null>(null);
  const [orgs, setOrgs] = useState<OrgRow[]>([]);
  const [plans, setPlans] = useState<PlanRow[]>([]);
  const [subs, setSubs] = useState<Array<{ id: string; organization_name: string; plan_code: string; status: string; billing_cycle: string; max_users: number; max_branches: number }>>([]);
  const [logs, setLogs] = useState<AuditRow[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create plan form
  const [pCode, setPCode] = useState("");
  const [pName, setPName] = useState("");
  const [pMo, setPMo] = useState("25000");
  const [pYr, setPYr] = useState("250000");
  const [pUsers, setPUsers] = useState("50");
  const [pBranches, setPBranches] = useState("15");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (mode === "dashboard") {
        setDash(await apiRequest<SuperAdminDashboard>("/api/v1/super-admin/dashboard"));
      } else if (mode === "organizations") {
        const qs = search.trim() ? `?q=${encodeURIComponent(search.trim())}` : "";
        const res = await apiRequest<{ organizations: OrgRow[] }>(`/api/v1/super-admin/organizations${qs}`);
        setOrgs(res.organizations);
      } else if (mode === "subscriptions") {
        const [pRes, sRes] = await Promise.all([
          apiRequest<{ plans: PlanRow[] }>("/api/v1/super-admin/plans"),
          apiRequest<{ subscriptions: typeof subs }>("/api/v1/super-admin/subscriptions"),
        ]);
        setPlans(pRes.plans);
        setSubs(sRes.subscriptions);
      } else {
        const res = await apiRequest<{ audit_logs: AuditRow[] }>("/api/v1/super-admin/audit-logs");
        setLogs(res.audit_logs);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Super Admin access denied or failed to load.");
    } finally {
      setLoading(false);
    }
  }, [mode, search]);

  useEffect(() => {
    void load();
  }, [load]);

  const toggleOrgStatus = async (org: OrgRow, nextStatus: "active" | "suspended") => {
    const reason = window.prompt(`Enter audited reason to mark '${org.name}' as ${nextStatus}:`);
    if (!reason) return;
    try {
      await apiRequest(`/api/v1/super-admin/organizations/${org.id}/status`, {
        method: "POST",
        body: { status: nextStatus, reason },
      });
      setNotice(`Organization '${org.name}' status updated to ${nextStatus}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Status update failed.");
    }
  };

  const createPlan = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/super-admin/plans", {
        method: "POST",
        body: {
          code: pCode,
          name: pName,
          monthly_price: pMo,
          yearly_price: pYr,
          max_users: Number(pUsers),
          max_branches: Number(pBranches),
          features: { inventory: true, production: true, purchases: true, sales: true, accounting: true, payroll: true },
        },
      });
      setPCode("");
      setPName("");
      setNotice("New SaaS plan created.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to create plan.");
    }
  };

  const titles = {
    dashboard: "Platform Super Admin Dashboard",
    organizations: "Platform Organization Management",
    subscriptions: "Platform Plans & Subscription Control",
    audit_logs: "Platform Governance Audit Logs",
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          {mode === "organizations" ? <Building2 className="h-6 w-6 text-emerald-700" /> : mode === "subscriptions" ? <CreditCard className="h-6 w-6 text-emerald-700" /> : mode === "audit_logs" ? <ShieldAlert className="h-6 w-6 text-emerald-700" /> : <Crown className="h-6 w-6 text-emerald-700" />}
          {titles[mode]}
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Backend-verified platform governance across all multi-tenant feed mill organizations.
        </p>
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">{notice}</div>}

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">Loading platform governance view...</div>
      ) : mode === "dashboard" && dash ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: "Total Organizations", val: dash.metrics.total_organizations },
              { label: "Active / Trial Subs", val: `${dash.metrics.active_subscriptions} / ${dash.metrics.trial_subscriptions}` },
              { label: "Monthly Recurring Rev (MRR)", val: `PKR ${Number(dash.metrics.mrr).toLocaleString()}` },
              { label: "Annual Recurring Rev (ARR)", val: `PKR ${Number(dash.metrics.arr).toLocaleString()}` },
              { label: "Suspended / Expired", val: `${dash.metrics.suspended_subscriptions} / ${dash.metrics.expired_subscriptions}` },
              { label: "Payments Succeeded / Failed", val: `${dash.metrics.payment_succeeded_count} / ${dash.metrics.payment_failed_count}` },
              { label: "Total Collected", val: `PKR ${Number(dash.metrics.payment_total_collected).toLocaleString()}` },
              { label: "Rate Limiter Backend", val: dash.metrics.rate_limiter_backend.toUpperCase() },
            ].map((k) => (
              <div key={k.label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-semibold uppercase text-slate-500">{k.label}</p>
                <p className="mt-1 font-mono text-lg font-bold text-slate-900">{k.val}</p>
              </div>
            ))}
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <h2 className="mb-3 text-sm font-bold text-slate-900">Plan Distribution</h2>
              <div className="space-y-2 text-sm">
                {dash.plan_distribution.map((p) => (
                  <div key={p.plan_code} className="flex items-center justify-between rounded bg-slate-50 px-3 py-2">
                    <span className="font-mono text-xs font-semibold">{p.plan_code}</span>
                    <span className="font-bold text-emerald-800">{p.count} org(s)</span>
                  </div>
                ))}
              </div>
            </section>
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <h2 className="mb-3 text-sm font-bold text-slate-900">Recent Registrations</h2>
              <div className="space-y-2 text-xs">
                {dash.recent_registrations.map((o) => (
                  <div key={o.id} className="flex items-center justify-between rounded bg-slate-50 px-3 py-2">
                    <div>
                      <p className="font-semibold text-slate-900">{o.name}</p>
                      <p className="text-slate-500">{o.contact_email}</p>
                    </div>
                    <span className="uppercase font-semibold text-emerald-700">{o.status}</span>
                  </div>
                ))}
              </div>
            </section>
          </div>
        </>
      ) : mode === "organizations" ? (
        <div className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search organizations by name, slug, or email..." className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </div>
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Organization</th>
                    <th className="px-4 py-3">Email</th>
                    <th className="px-4 py-3">Plan</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Governance Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {orgs.map((o) => (
                    <tr key={o.id}>
                      <td data-label="Organization" className="px-4 py-3 font-medium">{o.name}</td>
                      <td data-label="Email" className="px-4 py-3 text-xs text-slate-600">{o.contact_email}</td>
                      <td data-label="Plan" className="px-4 py-3 font-mono text-xs">{o.subscription?.plan_code || "—"} ({o.subscription?.status || "—"})</td>
                      <td data-label="Status" className="px-4 py-3 text-xs font-semibold uppercase">{o.status}</td>
                      <td data-label="Governance Action" className="px-4 py-3">
                        {o.status === "active" ? (
                          <button type="button" onClick={() => void toggleOrgStatus(o, "suspended")} className="text-xs font-semibold text-red-700 hover:underline">Suspend</button>
                        ) : (
                          <button type="button" onClick={() => void toggleOrgStatus(o, "active")} className="text-xs font-semibold text-emerald-700 hover:underline">Activate</button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : mode === "subscriptions" ? (
        <div className="space-y-6">
          <form onSubmit={createPlan} className="grid gap-3 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-2 lg:grid-cols-6">
            <input required value={pCode} onChange={(e) => setPCode(e.target.value)} placeholder="Plan Code *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input required value={pName} onChange={(e) => setPName(e.target.value)} placeholder="Plan Name *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" required value={pMo} onChange={(e) => setPMo(e.target.value)} placeholder="Monthly Price" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" required value={pYr} onChange={(e) => setPYr(e.target.value)} placeholder="Yearly Price" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" required value={pUsers} onChange={(e) => setPUsers(e.target.value)} placeholder="Max Users" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" required value={pBranches} onChange={(e) => setPBranches(e.target.value)} placeholder="Max Branches" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <button type="submit" className="inline-flex min-h-11 items-center justify-center gap-1 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white sm:col-span-2 lg:col-span-6">
              <Plus className="h-4 w-4" /> Create Configurable Plan
            </button>
          </form>

          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-4 py-3 text-sm font-bold">Configured Plans ({plans.length})</div>
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Code</th>
                    <th className="px-4 py-3">Name</th>
                    <th className="px-4 py-3">Monthly</th>
                    <th className="px-4 py-3">Yearly</th>
                    <th className="px-4 py-3">Limits</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {plans.map((p) => (
                    <tr key={p.id}>
                      <td data-label="Code" className="px-4 py-3 font-mono text-xs font-semibold">{p.code}</td>
                      <td data-label="Name" className="px-4 py-3 font-medium">{p.name}</td>
                      <td data-label="Monthly" className="px-4 py-3 font-mono text-xs">{p.currency} {Number(p.monthly_price).toLocaleString()}</td>
                      <td data-label="Yearly" className="px-4 py-3 font-mono text-xs">{p.currency} {Number(p.yearly_price).toLocaleString()}</td>
                      <td data-label="Limits" className="px-4 py-3 text-xs">{p.max_users} users / {p.max_branches} branches</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-4 py-3 text-sm font-bold">Active Tenant Subscriptions ({subs.length})</div>
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Organization</th>
                    <th className="px-4 py-3">Plan</th>
                    <th className="px-4 py-3">Cycle</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Quotas</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {subs.map((s) => (
                    <tr key={s.id}>
                      <td data-label="Organization" className="px-4 py-3 font-medium">{s.organization_name}</td>
                      <td data-label="Plan" className="px-4 py-3 font-mono text-xs">{s.plan_code}</td>
                      <td data-label="Cycle" className="px-4 py-3 text-xs uppercase">{s.billing_cycle}</td>
                      <td data-label="Status" className="px-4 py-3 text-xs font-semibold uppercase">{s.status}</td>
                      <td data-label="Quotas" className="px-4 py-3 text-xs">{s.max_users}u / {s.max_branches}b</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
          <div className="erp-table-wrapper">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Time</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Resource</th>
                  <th className="px-4 py-3">Reason</th>
                  <th className="px-4 py-3">IP</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {logs.map((l) => (
                  <tr key={l.id}>
                    <td data-label="Time" className="px-4 py-3 font-mono text-xs">{(l.created_at || "").slice(0, 19).replace("T", " ")}</td>
                    <td data-label="Action" className="px-4 py-3 font-mono text-xs font-semibold">{l.action}</td>
                    <td data-label="Resource" className="px-4 py-3 text-xs">{l.resource_type}</td>
                    <td data-label="Reason" className="px-4 py-3 text-xs text-slate-700">{l.reason || "—"}</td>
                    <td data-label="IP" className="px-4 py-3 font-mono text-xs text-slate-500">{l.ip_address || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
