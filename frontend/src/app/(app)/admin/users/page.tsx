"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, Eye, EyeOff, Pencil, Plus, Power, RotateCcw, UserCog, Users } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch, District, RoleSummary, UserProfile } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";
import { ModalDialog } from "@/components/ModalDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

export default function UsersPage() {
  const { session, hasPermission } = useAuth();
  const { notify } = useToast();

  const canCreate = hasPermission("user.create");
  const canUpdate = hasPermission("user.update");
  const canDeactivate = hasPermission("user.deactivate");
  const canAssignBranches = hasPermission("branch_assignment.manage");

  const [users, setUsers] = useState<UserProfile[]>([]);
  const [roles, setRoles] = useState<RoleSummary[]>([]);
  const [districts, setDistricts] = useState<District[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Create user modal state
  const [createOpen, setCreateOpen] = useState(false);
  const [createSaving, setCreateSaving] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [showCreatePassword, setShowCreatePassword] = useState(false);
  const [createForm, setCreateForm] = useState({
    full_name: "",
    email: "",
    password: "",
    phone: "",
    job_title: "",
    role_code: "data_entry_operator",
    district_id: "",
    branch_ids: [] as string[],
  });

  // Edit user modal state
  const [editTarget, setEditTarget] = useState<UserProfile | null>(null);
  const [editSaving, setEditSaving] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [editForm, setEditForm] = useState({
    full_name: "",
    phone: "",
    job_title: "",
    role_code: "",
    district_id: "",
  });

  // Branch assignment modal state
  const [assignTarget, setAssignTarget] = useState<UserProfile | null>(null);
  const [assignBranchIds, setAssignBranchIds] = useState<string[]>([]);
  const [assignSaving, setAssignSaving] = useState(false);

  // Deactivate confirm state
  const [deactivateTarget, setDeactivateTarget] = useState<UserProfile | null>(
    null
  );
  const [deactivateBusy, setDeactivateBusy] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [uRes, rRes, dRes, bRes] = await Promise.all([
        apiRequest<{ users: UserProfile[] }>("/api/v1/users"),
        apiRequest<{ roles: RoleSummary[] }>("/api/v1/roles"),
        hasPermission("district.read")
          ? apiRequest<{ districts: District[] }>("/api/v1/districts")
          : Promise.resolve({ districts: [] }),
        hasPermission("branch.read")
          ? apiRequest<{ branches: Branch[] }>("/api/v1/branches")
          : Promise.resolve({ branches: [] }),
      ]);
      setUsers(uRes.users);
      setRoles(rRes.roles);
      setDistricts(dRes.districts);
      setBranches(bRes.branches);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load users.");
    } finally {
      setLoading(false);
    }
  }, [hasPermission]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const assignableRoles = roles.filter((r) => {
    const actorCode = session?.user.role?.code;
    if (actorCode === "company_owner") return true;
    if (actorCode === "district_manager") {
      return ["branch_manager", "data_entry_operator", "accountant"].includes(
        r.code
      );
    }
    if (actorCode === "branch_manager") {
      return r.code === "data_entry_operator";
    }
    return false;
  });

  function openCreate() {
    setCreateError(null);
    setCreateForm({
      full_name: "",
      email: "",
      password: "",
      phone: "",
      job_title: "",
      role_code: assignableRoles[0]?.code || "data_entry_operator",
      district_id: districts.find((d) => d.is_active)?.id || "",
      branch_ids: [],
    });
    setShowCreatePassword(false);
    setCreateOpen(true);
  }

  function openEditUser(user: UserProfile) {
    setEditError(null);
    setEditTarget(user);
    setEditForm({
      full_name: user.full_name || "",
      phone: user.phone || "",
      job_title: user.job_title || "",
      role_code: user.role?.code || "",
      district_id: user.district_id || "",
    });
  }

  async function handleUpdateUser(e: React.FormEvent) {
    e.preventDefault();
    if (!editTarget) return;
    setEditError(null);
    setEditSaving(true);
    try {
      await apiRequest(`/api/v1/users/${editTarget.id}`, {
        method: "PATCH",
        body: {
          full_name: editForm.full_name.trim(),
          phone: editForm.phone.trim() || null,
          job_title: editForm.job_title.trim() || null,
          role_code: editTarget.role?.code === "company_owner" ? undefined : editForm.role_code || undefined,
          district_id: editForm.role_code === "district_manager" ? editForm.district_id || null : null,
        },
      });
      notify("success", `User "${editForm.full_name.trim()}" updated.`);
      setEditTarget(null);
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to update user.";
      setEditError(msg);
      notify("error", msg);
    } finally {
      setEditSaving(false);
    }
  }

  async function handleReactivateUser(user: UserProfile) {
    try {
      await apiRequest(`/api/v1/users/${user.id}`, {
        method: "PATCH",
        body: { is_active: true },
      });
      notify("success", `User "${user.full_name}" reactivated.`);
      await loadAll();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Unable to reactivate user.");
    }
  }

  function openAssignBranches(user: UserProfile) {
    setAssignTarget(user);
    setAssignBranchIds(
      (user.branch_assignments || [])
        .filter((a) => a.is_active)
        .map((a) => a.branch_id)
    );
  }

  async function handleCreateUser(e: React.FormEvent) {
    e.preventDefault();
    setCreateError(null);

    const trimmedName = createForm.full_name.trim();
    const trimmedEmail = createForm.email.trim();
    if (trimmedName.length < 2) {
      setCreateError("Full Name must be at least 2 characters.");
      return;
    }
    if (
      createForm.password.length < 8 ||
      !/[A-Za-z]/.test(createForm.password) ||
      !/\d/.test(createForm.password)
    ) {
      setCreateError(
        "Initial Password must be at least 8 characters and include at least one letter and one number."
      );
      return;
    }

    const isBranchScopedRole = [
      "branch_manager",
      "data_entry_operator",
      "accountant",
    ].includes(createForm.role_code);

    setCreateSaving(true);
    try {
      await apiRequest("/api/v1/users", {
        method: "POST",
        body: {
          full_name: trimmedName,
          email: trimmedEmail,
          password: createForm.password,
          phone: createForm.phone.trim() || null,
          job_title: createForm.job_title.trim() || null,
          role_code: createForm.role_code,
          district_id:
            createForm.role_code === "district_manager"
              ? createForm.district_id || null
              : null,
          branch_ids: isBranchScopedRole ? createForm.branch_ids : [],
        },
      });
      notify("success", `User "${trimmedName}" created.`);
      setCreateOpen(false);
      await loadAll();
    } catch (err) {
      const msg =
        err instanceof ApiError ? err.message : "Failed to create user.";
      setCreateError(msg);
      notify("error", msg);
    } finally {
      setCreateSaving(false);
    }
  }

  async function handleSaveBranchAssignments(e: React.FormEvent) {
    e.preventDefault();
    if (!assignTarget) return;
    setAssignSaving(true);
    try {
      await apiRequest(`/api/v1/users/${assignTarget.id}/branches`, {
        method: "PUT",
        body: {
          branch_ids: assignBranchIds,
          primary_branch_id: assignBranchIds[0] || null,
        },
      });
      notify(
        "success",
        `Updated branch assignments for ${assignTarget.full_name}.`
      );
      setAssignTarget(null);
      await loadAll();
    } catch (err) {
      notify(
        "error",
        err instanceof ApiError
          ? err.message
          : "Failed to update branch assignments."
      );
    } finally {
      setAssignSaving(false);
    }
  }

  async function handleDeactivateUser() {
    if (!deactivateTarget) return;
    setDeactivateBusy(true);
    try {
      await apiRequest(`/api/v1/users/${deactivateTarget.id}/deactivate`, {
        method: "POST",
      });
      notify("success", `User "${deactivateTarget.full_name}" deactivated.`);
      setDeactivateTarget(null);
      await loadAll();
    } catch (err) {
      notify(
        "error",
        err instanceof ApiError ? err.message : "Unable to deactivate user."
      );
    } finally {
      setDeactivateBusy(false);
    }
  }

  const activeBranches = branches.filter((b) => b.is_active);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            User Management &amp; Branch Assignments
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Create Admin and Accountant users and assign staff to authorized
            feed mill branches.
          </p>
        </div>
        {canCreate && assignableRoles.length > 0 && (
          <button
            type="button"
            onClick={openCreate}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add User
          </button>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          {error}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">
            Loading users...
          </div>
        ) : users.length === 0 ? (
          <div className="p-10 text-center">
            <Users className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
            <p className="mt-2 text-sm text-slate-500">
              No users found in your authorized scope.
            </p>
          </div>
        ) : (
          <div
            className="erp-table-wrapper"
            tabIndex={0}
            role="region"
            aria-label="Organization users"
          >
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">User</th>
                  <th className="px-4 py-3">Module / Role</th>
                  <th className="px-4 py-3">Scope / Branches</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {users.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50/70">
                    <td data-label="User" className="px-4 py-3">
                      <div className="font-medium text-slate-900">
                        {u.full_name}
                      </div>
                      <div className="text-xs text-slate-500">{u.email}</div>
                    </td>
                    <td data-label="Role" className="px-4 py-3">
                      <div className="font-medium text-slate-800">
                        {u.role?.name || "—"}
                      </div>
                      <span
                        className={`mt-0.5 inline-block rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${
                          u.role?.module === "accountant"
                            ? "bg-amber-100 text-amber-900"
                            : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {u.role?.module}
                      </span>
                    </td>
                    <td data-label="Branches" className="px-4 py-3 text-xs text-slate-600">
                      {u.role?.scope_level === "organization" ? (
                        <span className="font-medium text-emerald-800">
                          All Organization Branches
                        </span>
                      ) : u.role?.scope_level === "district" ? (
                        <span>District: {u.district_name || "Unassigned"}</span>
                      ) : (u.branch_assignments || []).length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {u.branch_assignments?.map((ba) => (
                            <span
                              key={ba.id}
                              className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-medium text-slate-700"
                            >
                              {ba.branch_name || ba.branch_code}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="text-slate-400">No branches assigned</span>
                      )}
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <StatusBadge active={u.is_active} />
                    </td>
                    <td data-label="Actions" className="px-4 py-3">
                      <div className="flex justify-end gap-2">
                        {canUpdate && (
                          <button
                            type="button"
                            onClick={() => openEditUser(u)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                          >
                            <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                            Edit
                          </button>
                        )}
                        {canAssignBranches &&
                          u.role?.scope_level === "branch" && (
                            <button
                              type="button"
                              onClick={() => openAssignBranches(u)}
                              className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                            >
                              <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
                              Branches
                            </button>
                          )}
                        {canUpdate && !u.is_active && (
                          <button
                            type="button"
                            onClick={() => void handleReactivateUser(u)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
                          >
                            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                            Activate
                          </button>
                        )}
                        {canDeactivate &&
                          u.is_active &&
                          u.id !== session?.user.id &&
                          u.role?.code !== "company_owner" && (
                            <button
                              type="button"
                              onClick={() => setDeactivateTarget(u)}
                              className="inline-flex min-h-9 items-center gap-1 rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700 hover:bg-red-100"
                            >
                              <Power className="h-3.5 w-3.5" aria-hidden="true" />
                              Deactivate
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
      </div>

      {/* Create User Modal */}
      <ModalDialog
        open={createOpen}
        title="Create Organization User"
        onClose={() => setCreateOpen(false)}
      >
        <form onSubmit={handleCreateUser} className="space-y-4">
          {createError && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-800"
            >
              {createError}
            </div>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="cu-name"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Full Name <span className="text-red-600">*</span>
              </label>
              <input
                id="cu-name"
                required
                minLength={2}
                value={createForm.full_name}
                onChange={(e) =>
                  setCreateForm({ ...createForm, full_name: e.target.value })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label
                htmlFor="cu-email"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Work Email <span className="text-red-600">*</span>
              </label>
              <input
                id="cu-email"
                type="email"
                required
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                value={createForm.email}
                onChange={(e) =>
                  setCreateForm({ ...createForm, email: e.target.value })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label
                htmlFor="cu-pwd"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Initial Password <span className="text-red-600">*</span>
              </label>
              <div className="relative">
                <input
                  id="cu-pwd"
                  type={showCreatePassword ? "text" : "password"}
                  required
                  minLength={8}
                  autoComplete="new-password"
                  value={createForm.password}
                  onChange={(e) =>
                    setCreateForm({ ...createForm, password: e.target.value })
                  }
                  className="min-h-11 w-full rounded-lg border border-slate-300 pl-3 pr-11"
                />
                <button
                  type="button"
                  aria-pressed={showCreatePassword}
                  aria-label={
                    showCreatePassword ? "Hide password" : "Show password"
                  }
                  onClick={() => setShowCreatePassword((v) => !v)}
                  className="absolute right-1.5 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                >
                  {showCreatePassword ? (
                    <EyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Eye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Minimum 8 characters with at least one letter and one number.
              </p>
            </div>
            <div>
              <label
                htmlFor="cu-role"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Role &amp; Module <span className="text-red-600">*</span>
              </label>
              <select
                id="cu-role"
                required
                value={createForm.role_code}
                onChange={(e) =>
                  setCreateForm({ ...createForm, role_code: e.target.value })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                {assignableRoles.map((r) => (
                  <option key={r.id} value={r.code}>
                    {r.name} ({r.module === "admin" ? "Admin" : "Accountant"})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="cu-phone" className="mb-1.5 block text-sm font-medium text-slate-700">Phone</label>
              <input id="cu-phone" value={createForm.phone} onChange={(e) => setCreateForm({ ...createForm, phone: e.target.value })} placeholder="Optional phone" className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="cu-title" className="mb-1.5 block text-sm font-medium text-slate-700">Job Title</label>
              <input id="cu-title" value={createForm.job_title} onChange={(e) => setCreateForm({ ...createForm, job_title: e.target.value })} placeholder="Optional job title" className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
          </div>

          {createForm.role_code === "district_manager" && (
            <div>
              <label
                htmlFor="cu-district"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Assigned District <span className="text-red-600">*</span>
              </label>
              <select
                id="cu-district"
                required
                value={createForm.district_id}
                onChange={(e) =>
                  setCreateForm({ ...createForm, district_id: e.target.value })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="">Select district...</option>
                {districts
                  .filter((d) => d.is_active)
                  .map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name} ({d.code})
                    </option>
                  ))}
              </select>
            </div>
          )}

          {["branch_manager", "data_entry_operator", "accountant"].includes(
            createForm.role_code
          ) && (
            <fieldset className="rounded-lg border border-slate-200 p-3">
              <legend className="px-1 text-xs font-semibold uppercase text-slate-600">
                Assign Authorized Branches
              </legend>
              {activeBranches.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No active branches available yet. You can assign branches later.
                </p>
              ) : (
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  {activeBranches.map((b) => {
                    const checked = createForm.branch_ids.includes(b.id);
                    return (
                      <label
                        key={b.id}
                        className="flex cursor-pointer items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-sm hover:bg-slate-50"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const next = e.target.checked
                              ? [...createForm.branch_ids, b.id]
                              : createForm.branch_ids.filter(
                                  (id) => id !== b.id
                                );
                            setCreateForm({ ...createForm, branch_ids: next });
                          }}
                          className="h-4 w-4 accent-emerald-800"
                        />
                        <span className="truncate font-medium text-slate-800">
                          {b.name}
                        </span>
                      </label>
                    );
                  })}
                </div>
              )}
            </fieldset>
          )}

          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={() => setCreateOpen(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={createSaving}
              className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
            >
              {createSaving ? "Creating..." : "Create User"}
            </button>
          </div>
        </form>
      </ModalDialog>

      {/* Edit User Modal */}
      <ModalDialog
        open={Boolean(editTarget)}
        title={`Edit User — ${editTarget?.full_name || ""}`}
        onClose={() => setEditTarget(null)}
      >
        <form onSubmit={handleUpdateUser} className="space-y-4">
          {editError && (
            <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-800">
              {editError}
            </div>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="eu-name" className="mb-1.5 block text-sm font-medium text-slate-700">Full Name *</label>
              <input id="eu-name" required minLength={2} value={editForm.full_name} onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="eu-phone" className="mb-1.5 block text-sm font-medium text-slate-700">Phone</label>
              <input id="eu-phone" value={editForm.phone} onChange={(e) => setEditForm({ ...editForm, phone: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            <div>
              <label htmlFor="eu-title" className="mb-1.5 block text-sm font-medium text-slate-700">Job Title</label>
              <input id="eu-title" value={editForm.job_title} onChange={(e) => setEditForm({ ...editForm, job_title: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
            </div>
            {editTarget?.role?.code !== "company_owner" && (
              <div>
                <label htmlFor="eu-role" className="mb-1.5 block text-sm font-medium text-slate-700">Role</label>
                <select id="eu-role" value={editForm.role_code} onChange={(e) => setEditForm({ ...editForm, role_code: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                  {assignableRoles.map((r) => (
                    <option key={r.id} value={r.code}>{r.name}</option>
                  ))}
                </select>
              </div>
            )}
          </div>
          {editForm.role_code === "district_manager" && (
            <div>
              <label htmlFor="eu-dist" className="mb-1.5 block text-sm font-medium text-slate-700">Assigned District *</label>
              <select id="eu-dist" required value={editForm.district_id} onChange={(e) => setEditForm({ ...editForm, district_id: e.target.value })} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
                <option value="">Select district...</option>
                {districts.filter((d) => d.is_active).map((d) => (
                  <option key={d.id} value={d.id}>{d.name} ({d.code})</option>
                ))}
              </select>
            </div>
          )}
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => setEditTarget(null)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">Cancel</button>
            <button type="submit" disabled={editSaving} className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60">{editSaving ? "Saving..." : "Save Changes"}</button>
          </div>
        </form>
      </ModalDialog>

      {/* Branch Assignment Modal */}
      <ModalDialog
        open={Boolean(assignTarget)}
        title={`Assign Branches — ${assignTarget?.full_name || ""}`}
        onClose={() => setAssignTarget(null)}
      >
        <form onSubmit={handleSaveBranchAssignments} className="space-y-4">
          <p className="text-sm text-slate-600">
            Select the branches this employee is authorized to access. The first
            selected branch will be marked as primary.
          </p>
          {activeBranches.length === 0 ? (
            <p className="rounded-lg border border-dashed border-slate-300 p-4 text-center text-sm text-slate-500">
              No active branches available in your scope.
            </p>
          ) : (
            <div className="space-y-2">
              {activeBranches.map((b) => {
                const checked = assignBranchIds.includes(b.id);
                return (
                  <label
                    key={b.id}
                    className="flex cursor-pointer items-center justify-between gap-3 rounded-lg border border-slate-200 px-4 py-3 hover:bg-slate-50"
                  >
                    <div className="flex items-center gap-3">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) => {
                          setAssignBranchIds((prev) =>
                            e.target.checked
                              ? [...prev, b.id]
                              : prev.filter((id) => id !== b.id)
                          );
                        }}
                        className="h-4 w-4 accent-emerald-800"
                      />
                      <div>
                        <p className="text-sm font-medium text-slate-900">
                          {b.name}
                        </p>
                        <p className="text-xs text-slate-500">
                          {b.code} · {b.district_name}
                        </p>
                      </div>
                    </div>
                  </label>
                );
              })}
            </div>
          )}
          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={() => setAssignTarget(null)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={assignSaving}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
            >
              <UserCog className="h-4 w-4" aria-hidden="true" />
              {assignSaving ? "Saving..." : "Save Assignments"}
            </button>
          </div>
        </form>
      </ModalDialog>

      <ConfirmDialog
        open={Boolean(deactivateTarget)}
        title="Deactivate user account?"
        description={`Deactivating "${deactivateTarget?.full_name}" immediately revokes their ability to access FeedMill ERP while preserving audit records.`}
        confirmLabel="Deactivate User"
        destructive
        busy={deactivateBusy}
        onConfirm={() => void handleDeactivateUser()}
        onCancel={() => setDeactivateTarget(null)}
      />
    </div>
  );
}
