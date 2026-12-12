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
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create/Edit plan form
  const [editingPlanId, setEditingPlanId] = useState<string | null>(null);
  const [pCode, setPCode] = useState("");
  const [pName, setPName] = useState("");
  const [pMo, setPMo] = useState("");
  const [pYr, setPYr] = useState("");
  const [pUsers, setPUsers] = useState("");
  const [pBranches, setPBranches] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (mode === "dashboard") {
        setDash(await apiRequest<SuperAdminDashboard>("/api/v1/super-admin/dashboard"));
      } else if (mode === "organizations") {
        const params = new URLSearchParams();
        if (search.trim()) params.set("q", search.trim());
        if (statusFilter) params.set("status", statusFilter);
        const qs = params.toString() ? `?${params.toString()}` : "";
        const [res, pRes] = await Promise.all([
          apiRequest<{ organizations: OrgRow[] }>(`/api/v1/super-admin/organizations${qs}`),
          apiRequest<{ plans: PlanRow[] }>("/api/v1/super-admin/plans"),
        ]);
        setOrgs(res.organizations);
        setPlans(pRes.plans);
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
  }, [mode, search, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const toggleOrgStatus = async (org: OrgRow, nextStatus: "active" | "suspended") => {
    const reason = window.prompt(`Enter audited reason to mark '${org.name}' as ${nextStatus} (min 3 characters):`);
    if (reason === null) return;
    if (reason.trim().length < 3) {
      setError("Audit reason must be at least 3 characters.");
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/super-admin/organizations/${org.id}/status`, {
        method: "POST",
        body: { status: nextStatus, reason: reason.trim() },
      });
      setNotice(`Organization '${org.name}' status updated to ${nextStatus}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Status update failed.");
    }
  };

  const assignOrgPlan = async (org: OrgRow) => {
    const planCode = window.prompt(`Plan code to assign to '${org.name}' (${plans.map((p) => p.code).join(", ")}):`, org.subscription?.plan_code || "professional");
    if (!planCode) return;
    const reason = window.prompt("Audit reason for manual plan assignment (min 3 chars):", "Platform Super Admin plan assignment");
    if (!reason || reason.trim().length < 3) return;
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/super-admin/organizations/${org.id}/assign-plan`, {
        method: "POST",
        body: { plan_code: planCode.trim(), status: "active", reason: reason.trim() },
      });
      setNotice(`Assigned plan '${planCode.trim()}' to '${org.name}'.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Plan assignment failed.");
    }
  };

  const togglePlanActive = async (plan: PlanRow) => {
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/super-admin/plans/${plan.id}`, {
        method: "PATCH",
        body: { is_active: !plan.is_active },
      });
      setNotice(`Plan '${plan.name}' ${plan.is_active ? "deactivated" : "activated"}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to update plan status.");
    }
  };

  const createPlan = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      if (editingPlanId) {
        await apiRequest(`/api/v1/super-admin/plans/${editingPlanId}`, {
          method: "PATCH",
          body: {
            name: pName.trim(),
            monthly_price: pMo,
            yearly_price: pYr,
            max_users: Number(pUsers),
            max_branches: Number(pBranches),
          },
        });
        setEditingPlanId(null);
        setNotice("SaaS plan updated.");
      } else {
        await apiRequest("/api/v1/super-admin/plans", {
          method: "POST",
          body: {
            code: pCode.trim(),
            name: pName.trim(),
            monthly_price: pMo,
            yearly_price: pYr,
            max_users: Number(pUsers),
            max_branches: Number(pBranches),
            features: { inventory: true, production: true, purchases: true, sales: true, accounting: true, payroll: true },
          },
        });
        setNotice("New SaaS plan created.");
      }
      setPCode("");
      setPName("");
      setPMo("");
      setPYr("");
      setPUsers("");
      setPBranches("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to save plan.");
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
          Manage organizations, subscription plans, billing activity, and platform audit logs.
        </p>
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">{notice}</div>}

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">Loading platform dashboard...</div>
      ) : mode === "dashboard" && dash ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: "Total Organizations", val: dash.metrics.total_organizations },
              { label: "Active / Trial Subscriptions", val: `${dash.metrics.active_subscriptions} / ${dash.metrics.trial_subscriptions}` },
              { label: "Monthly Recurring Revenue", val: `PKR ${Number(dash.metrics.mrr).toLocaleString()}` },
              { label: "Annual Recurring Revenue", val: `PKR ${Number(dash.metrics.arr).toLocaleString()}` },
              { label: "Suspended / Expired", val: `${dash.metrics.suspended_subscriptions} / ${dash.metrics.expired_subscriptions}` },
              { label: "Payments Succeeded / Failed", val: `${dash.metrics.payment_succeeded_count} / ${dash.metrics.payment_failed_count}` },
              { label: "Total Collected", val: `PKR ${Number(dash.metrics.payment_total_collected).toLocaleString()}` },
              { label: "Active Rate Protection", val: dash.metrics.rate_limiter_backend === "redis" ? "Distributed" : "Standard" },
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
          <div className="flex flex-wrap gap-3 rounded-xl border border-slate-200 bg-white p-4">
            <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search organizations by name, slug, or email..." className="min-w-60 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="Filter organization status" className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
              <option value="">All Statuses</option>
              <option value="active">Active</option>
              <option value="suspended">Suspended</option>
              <option value="inactive">Inactive</option>
            </select>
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
                        <div className="flex flex-wrap gap-3">
                          {o.status === "active" ? (
                            <button type="button" onClick={() => void toggleOrgStatus(o, "suspended")} className="text-xs font-semibold text-red-700 hover:underline">Suspend</button>
                          ) : (
                            <button type="button" onClick={() => void toggleOrgStatus(o, "active")} className="text-xs font-semibold text-emerald-700 hover:underline">Activate</button>
                          )}
                          <button type="button" onClick={() => void assignOrgPlan(o)} className="text-xs font-semibold text-blue-700 hover:underline">Assign Plan</button>
                        </div>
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
            <input required disabled={Boolean(editingPlanId)} value={pCode} onChange={(e) => setPCode(e.target.value)} placeholder="Plan Code *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100" />
            <input required value={pName} onChange={(e) => setPName(e.target.value)} placeholder="Plan Name *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" min="0" required value={pMo} onChange={(e) => setPMo(e.target.value)} placeholder="Monthly Price" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" min="0" required value={pYr} onChange={(e) => setPYr(e.target.value)} placeholder="Yearly Price" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" min="1" required value={pUsers} onChange={(e) => setPUsers(e.target.value)} placeholder="Max Users" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <input type="number" min="1" required value={pBranches} onChange={(e) => setPBranches(e.target.value)} placeholder="Max Branches" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <div className="flex gap-2 sm:col-span-2 lg:col-span-6">
              <button type="submit" className="inline-flex min-h-11 flex-1 items-center justify-center gap-1 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white">
                <Plus className="h-4 w-4" /> {editingPlanId ? "Save Plan Updates" : "Create Configurable Plan"}
              </button>
              {editingPlanId && (
                <button type="button" onClick={() => { setEditingPlanId(null); setPCode(""); setPName(""); setPMo(""); setPYr(""); setPUsers(""); setPBranches(""); }} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
              )}
            </div>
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
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Actions</th>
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
                      <td data-label="Status" className="px-4 py-3 text-xs font-semibold uppercase">{p.is_active ? "ACTIVE" : "INACTIVE"}</td>
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex gap-3 text-xs">
                          <button type="button" onClick={() => { setEditingPlanId(p.id); setPCode(p.code); setPName(p.name); setPMo(String(Number(p.monthly_price))); setPYr(String(Number(p.yearly_price))); setPUsers(String(p.max_users)); setPBranches(String(p.max_branches)); }} className="font-semibold text-blue-700 hover:underline">Edit</button>
                          <button type="button" onClick={() => void togglePlanActive(p)} className={`font-semibold hover:underline ${p.is_active ? "text-red-700" : "text-emerald-700"}`}>{p.is_active ? "Deactivate" : "Activate"}</button>
                        </div>
                      </td>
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
