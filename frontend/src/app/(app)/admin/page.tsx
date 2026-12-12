"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  Building2,
  Factory,
  MapPin,
  ShieldCheck,
  Users,
} from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  AuditLogItem,
  Branch,
  Organization,
  SubscriptionInfo,
} from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

interface AdminDashboardPayload {
  module: string;
  scope_level: string;
  role: { code: string; name: string };
  organization: Organization;
  subscription: SubscriptionInfo | null;
  metrics: {
    active_districts: number;
    active_branches: number;
    total_branches: number;
    active_users: number;
  };
  recent_branches: Branch[];
  recent_audit_logs: AuditLogItem[];
}

export default function AdminDashboardPage() {
  const { hasPermission } = useAuth();
  const [data, setData] = useState<AdminDashboardPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await apiRequest<AdminDashboardPayload>(
          "/api/v1/dashboard/admin"
        );
        if (active) setData(res);
      } catch (err) {
        if (active) {
          setError(
            err instanceof ApiError
              ? err.message
              : "Unable to load admin dashboard."
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-64 animate-pulse rounded bg-slate-200" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((n) => (
            <div
              key={n}
              className="h-28 animate-pulse rounded-xl border border-slate-200 bg-white"
            />
          ))}
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm font-medium text-red-800"
      >
        {error || "Dashboard data unavailable."}
      </div>
    );
  }

  const formatScopeLabel = (scope?: string | null) => {
    if (!scope) return "Organization";
    return scope.charAt(0).toUpperCase() + scope.slice(1).toLowerCase();
  };

  const formatAuditAction = (action: string) =>
    action
      .replace(/[._]/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());

  const kpis = [
    {
      label: "Active Districts",
      value: data.metrics.active_districts,
      icon: MapPin,
      href: hasPermission("district.read") ? "/admin/districts" : null,
    },
    {
      label: "Active Branches",
      value: `${data.metrics.active_branches} / ${data.metrics.total_branches}`,
      icon: Factory,
      href: hasPermission("branch.read") ? "/admin/branches" : null,
    },
    {
      label: "Active Staff Users",
      value: data.metrics.active_users,
      icon: Users,
      href: hasPermission("user.read") ? "/admin/users" : null,
    },
    {
      label: "Access Scope",
      value: formatScopeLabel(data.scope_level),
      icon: ShieldCheck,
      href: hasPermission("org.read") ? "/admin/organization" : null,
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Admin Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Overview of branches, team activity, and account status for{" "}
            <strong>{data.organization.name}</strong>.
          </p>
        </div>
        <StatusBadge
          active={data.organization.status === "active"}
          label={
            data.organization.status.charAt(0).toUpperCase() +
            data.organization.status.slice(1)
          }
        />
      </div>

      {/* KPI cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((card) => {
          const Icon = card.icon;
          const inner = (
            <div className="flex items-start justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-xs transition hover:border-emerald-300">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  {card.label}
                </p>
                <p className="mt-2 text-2xl font-bold capitalize text-slate-900">
                  {card.value}
                </p>
              </div>
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-emerald-50 text-emerald-800">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
            </div>
          );
          return card.href ? (
            <Link key={card.label} href={card.href} className="block">
              {inner}
            </Link>
          ) : (
            <div key={card.label}>{inner}</div>
          );
        })}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Authorized Branches */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <Building2 className="h-4 w-4 text-emerald-800" aria-hidden="true" />
              Authorized Feed Mill Branches
            </h2>
            {hasPermission("branch.read") && (
              <Link
                href="/admin/branches"
                className="text-xs font-semibold text-emerald-800 hover:underline"
              >
                Manage branches
              </Link>
            )}
          </div>
          {data.recent_branches.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
              <p>No branches added yet.</p>
              {hasPermission("branch.create") && (
                <Link
                  href="/admin/branches"
                  className="mt-2 inline-block font-semibold text-emerald-800 hover:underline"
                >
                  Create your first branch →
                </Link>
              )}
            </div>
          ) : (
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Authorized branches list">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-3 py-2.5">Branch</th>
                    <th className="px-3 py-2.5">Code</th>
                    <th className="px-3 py-2.5">District</th>
                    <th className="px-3 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.recent_branches.map((b) => (
                    <tr key={b.id}>
                      <td data-label="Branch" className="px-3 py-2.5 font-medium text-slate-900">
                        {b.name}
                      </td>
                      <td data-label="Code" className="px-3 py-2.5 font-mono text-xs text-slate-600">
                        {b.code}
                      </td>
                      <td data-label="District" className="px-3 py-2.5 text-slate-600">
                        {b.district_name || "—"}
                      </td>
                      <td data-label="Status" className="px-3 py-2.5">
                        <StatusBadge active={b.is_active} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Security & Audit Feed */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <Activity className="h-4 w-4 text-emerald-800" aria-hidden="true" />
              Recent Security &amp; Audit Events
            </h2>
          </div>
          {!hasPermission("audit.read") ? (
            <p className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
              Audit log visibility is restricted to organization administrators.
            </p>
          ) : data.recent_audit_logs.length === 0 ? (
            <p className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
              No audit events recorded yet.
            </p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.recent_audit_logs.map((log) => (
                <li
                  key={log.id}
                  className="flex items-center justify-between gap-3 py-2.5 text-sm"
                >
                  <div className="min-w-0">
                    <p className="truncate text-xs font-semibold text-slate-800">
                      {formatAuditAction(log.action)}
                    </p>
                    <p className="truncate text-xs text-slate-500">
                      {log.resource_type.replace(/_/g, " ")}
                      {log.ip_address ? ` · ${log.ip_address}` : ""}
                    </p>
                  </div>
                  <time className="shrink-0 text-xs text-slate-400">
                    {log.created_at
                      ? new Date(log.created_at).toLocaleString()
                      : ""}
                  </time>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
