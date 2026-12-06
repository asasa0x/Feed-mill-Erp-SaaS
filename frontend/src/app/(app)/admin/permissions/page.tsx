"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Save, ShieldCheck } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { PermissionItem, RoleSummary } from "@/lib/types";
import { useToast } from "@/components/ToastProvider";

export default function PermissionsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canManage = hasPermission("permission.manage");

  const [roles, setRoles] = useState<RoleSummary[]>([]);
  const [catalog, setCatalog] = useState<PermissionItem[]>([]);
  const [selectedRoleId, setSelectedRoleId] = useState<string>("");
  const [checkedCodes, setCheckedCodes] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rRes, pRes] = await Promise.all([
        apiRequest<{ roles: RoleSummary[] }>("/api/v1/roles"),
        apiRequest<{ permissions: PermissionItem[] }>("/api/v1/permissions"),
      ]);
      setRoles(rRes.roles);
      setCatalog(pRes.permissions);
      if (rRes.roles.length > 0) {
        const current =
          rRes.roles.find((r) => r.id === selectedRoleId) || rRes.roles[0];
        setSelectedRoleId(current.id);
        setCheckedCodes(new Set(current.permissions || []));
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Unable to load permissions matrix."
      );
    } finally {
      setLoading(false);
    }
  }, [selectedRoleId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selectedRole = roles.find((r) => r.id === selectedRoleId) || null;

  function selectRole(role: RoleSummary) {
    setSelectedRoleId(role.id);
    setCheckedCodes(new Set(role.permissions || []));
  }

  function togglePermission(code: string) {
    setCheckedCodes((prev) => {
      const next = new Set(prev);
      if (next.has(code)) next.delete(code);
      else next.add(code);
      return next;
    });
  }

  async function handleSave() {
    if (!selectedRole || !canManage) return;
    setSaving(true);
    try {
      const res = await apiRequest<{ role: RoleSummary }>(
        `/api/v1/roles/${selectedRole.id}/permissions`,
        {
          method: "PUT",
          body: { permission_codes: Array.from(checkedCodes) },
        }
      );
      setRoles((prev) =>
        prev.map((r) => (r.id === res.role.id ? res.role : r))
      );
      setCheckedCodes(new Set(res.role.permissions || []));
      notify(
        "success",
        `Updated permissions for role "${selectedRole.name}".`
      );
    } catch (err) {
      notify(
        "error",
        err instanceof ApiError
          ? err.message
          : "Failed to save role permissions."
      );
    } finally {
      setSaving(false);
    }
  }

  const modulePermissions = selectedRole
    ? catalog.filter((p) => p.module === selectedRole.module)
    : [];

  const grouped = modulePermissions.reduce<Record<string, PermissionItem[]>>(
    (acc, item) => {
      acc[item.category] = acc[item.category] || [];
      acc[item.category].push(item);
      return acc;
    },
    {}
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Permission Management
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Configure organization-scoped RBAC permissions across Admin and
          Accountant module roles. Module boundaries are strictly enforced by
          the backend.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="h-64 animate-pulse rounded-xl border border-slate-200 bg-white" />
      ) : (
        <div className="grid gap-6 lg:grid-cols-4">
          {/* Role selector list */}
          <div className="space-y-2 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <h2 className="px-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Organization Roles
            </h2>
            {roles.map((r) => {
              const active = r.id === selectedRoleId;
              return (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => selectRole(r)}
                  className={`flex w-full flex-col rounded-lg border px-3 py-2.5 text-left transition ${
                    active
                      ? "border-emerald-600 bg-emerald-50 text-emerald-950"
                      : "border-transparent hover:bg-slate-50"
                  }`}
                >
                  <span className="text-sm font-semibold">{r.name}</span>
                  <span className="mt-0.5 text-xs text-slate-500">
                    Module:{" "}
                    <strong className="uppercase">{r.module}</strong> · Scope:{" "}
                    <span className="capitalize">{r.scope_level}</span>
                  </span>
                </button>
              );
            })}
          </div>

          {/* Permissions checkboxes */}
          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs lg:col-span-3">
            {selectedRole ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4">
                  <div>
                    <h2 className="flex items-center gap-2 text-lg font-semibold text-slate-900">
                      <ShieldCheck
                        className="h-5 w-5 text-emerald-800"
                        aria-hidden="true"
                      />
                      {selectedRole.name}
                    </h2>
                    <p className="mt-0.5 text-sm text-slate-600">
                      {selectedRole.description}
                    </p>
                  </div>
                  {canManage && (
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void handleSave()}
                      className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
                    >
                      <Save className="h-4 w-4" aria-hidden="true" />
                      {saving ? "Saving..." : "Save Permissions"}
                    </button>
                  )}
                </div>

                <div className="mt-5 space-y-6">
                  {Object.entries(grouped).map(([category, items]) => (
                    <fieldset key={category} className="space-y-2.5">
                      <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                        {category}
                      </legend>
                      <div className="grid gap-2.5 sm:grid-cols-2">
                        {items.map((perm) => {
                          const checked = checkedCodes.has(perm.code);
                          return (
                            <label
                              key={perm.id}
                              className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition ${
                                checked
                                  ? "border-emerald-300 bg-emerald-50/50"
                                  : "border-slate-200 hover:bg-slate-50"
                              }`}
                            >
                              <input
                                type="checkbox"
                                disabled={!canManage}
                                checked={checked}
                                onChange={() => togglePermission(perm.code)}
                                className="mt-1 h-4 w-4 accent-emerald-800"
                              />
                              <div className="min-w-0">
                                <p className="text-sm font-medium text-slate-900">
                                  {perm.name}
                                </p>
                                <p className="font-mono text-[11px] text-slate-500">
                                  {perm.code}
                                </p>
                                {perm.description && (
                                  <p className="mt-0.5 text-xs text-slate-600">
                                    {perm.description}
                                  </p>
                                )}
                              </div>
                            </label>
                          );
                        })}
                      </div>
                    </fieldset>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-sm text-slate-500">Select a role to view permissions.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
