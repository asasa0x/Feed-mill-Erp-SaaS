"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Edit2, Factory, Plus, Power } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch, District } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";
import { ModalDialog } from "@/components/ModalDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

export default function BranchesPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();

  const canCreate = hasPermission("branch.create");
  const canUpdate = hasPermission("branch.update");
  const canDeactivate = hasPermission("branch.deactivate");

  const [branches, setBranches] = useState<Branch[]>([]);
  const [districts, setDistricts] = useState<District[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Branch | null>(null);
  const [form, setForm] = useState({
    district_id: "",
    name: "",
    code: "",
    branch_type: "mill_branch" as Branch["branch_type"],
    phone: "",
    email: "",
    address: "",
  });
  const [saving, setSaving] = useState(false);

  const [confirmTarget, setConfirmTarget] = useState<Branch | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [bRes, dRes] = await Promise.all([
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
        hasPermission("district.read")
          ? apiRequest<{ districts: District[] }>("/api/v1/districts")
          : Promise.resolve({ districts: [] }),
      ]);
      setBranches(bRes.branches);
      setDistricts(dRes.districts);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to load branches."
      );
    } finally {
      setLoading(false);
    }
  }, [hasPermission]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  function openCreate() {
    const activeDists = districts.filter((d) => d.is_active);
    setEditing(null);
    setForm({
      district_id: activeDists[0]?.id || "",
      name: "",
      code: "",
      branch_type: "mill_branch",
      phone: "",
      email: "",
      address: "",
    });
    setModalOpen(true);
  }

  function openEdit(b: Branch) {
    setEditing(b);
    setForm({
      district_id: b.district_id,
      name: b.name,
      code: b.code,
      branch_type: b.branch_type,
      phone: b.phone || "",
      email: b.email || "",
      address: b.address || "",
    });
    setModalOpen(true);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      if (editing) {
        await apiRequest(`/api/v1/branches/${editing.id}`, {
          method: "PATCH",
          body: {
            district_id: form.district_id || undefined,
            name: form.name.trim(),
            code: form.code.trim(),
            branch_type: form.branch_type,
            phone: form.phone.trim() || undefined,
            email: form.email.trim() || undefined,
            address: form.address.trim() || undefined,
          },
        });
        notify("success", `Branch "${form.name}" updated.`);
      } else {
        await apiRequest("/api/v1/branches", {
          method: "POST",
          body: {
            district_id: form.district_id,
            name: form.name.trim(),
            code: form.code.trim(),
            branch_type: form.branch_type,
            phone: form.phone.trim() || undefined,
            email: form.email.trim() || undefined,
            address: form.address.trim() || undefined,
          },
        });
        notify("success", `Branch "${form.name}" created.`);
      }
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify(
        "error",
        err instanceof ApiError ? err.message : "Failed to save branch."
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleActive() {
    if (!confirmTarget) return;
    setConfirmBusy(true);
    try {
      const action = confirmTarget.is_active ? "deactivate" : "activate";
      await apiRequest(`/api/v1/branches/${confirmTarget.id}/${action}`, {
        method: "POST",
      });
      notify(
        "success",
        `Branch "${confirmTarget.name}" ${
          confirmTarget.is_active ? "deactivated" : "activated"
        }.`
      );
      setConfirmTarget(null);
      await loadData();
    } catch (err) {
      notify(
        "error",
        err instanceof ApiError ? err.message : "Unable to update branch."
      );
    } finally {
      setConfirmBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Branch Management
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage feed mill plants, warehouses, and distribution branches per
            district.
          </p>
        </div>
        {canCreate && (
          <button
            type="button"
            onClick={openCreate}
            disabled={districts.filter((d) => d.is_active).length === 0}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New Branch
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
            Loading branches...
          </div>
        ) : branches.length === 0 ? (
          <div className="p-10 text-center">
            <Factory className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
            <h2 className="mt-3 text-base font-semibold text-slate-900">
              No branches found in your authorized scope
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              {districts.length === 0
                ? "Create an active district first, then add branches."
                : "Add your first feed mill branch and assign it to a district."}
            </p>
          </div>
        ) : (
          <div
            className="erp-table-wrapper"
            tabIndex={0}
            role="region"
            aria-label="Branches directory"
          >
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Branch</th>
                  <th className="px-4 py-3">Code</th>
                  <th className="px-4 py-3">District</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Status</th>
                  {(canUpdate || canDeactivate) && (
                    <th className="px-4 py-3 text-right">Actions</th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {branches.map((b) => (
                  <tr key={b.id} className="hover:bg-slate-50/70">
                    <td data-label="Branch" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{b.name}</div>
                      {b.address && (
                        <div className="text-xs text-slate-500">{b.address}</div>
                      )}
                    </td>
                    <td data-label="Code" className="px-4 py-3 font-mono text-xs text-slate-700">
                      {b.code}
                    </td>
                    <td data-label="District" className="px-4 py-3 text-slate-700">
                      {b.district_name || "—"}
                    </td>
                    <td data-label="Type" className="px-4 py-3 capitalize text-slate-600">
                      {b.branch_type.replace("_", " ")}
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <StatusBadge active={b.is_active} />
                    </td>
                    {(canUpdate || canDeactivate) && (
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex justify-end gap-2">
                          {canUpdate && (
                            <button
                              type="button"
                              onClick={() => openEdit(b)}
                              className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                            >
                              <Edit2 className="h-3.5 w-3.5" aria-hidden="true" />
                              Edit
                            </button>
                          )}
                          {canDeactivate && (
                            <button
                              type="button"
                              onClick={() => setConfirmTarget(b)}
                              className={`inline-flex min-h-9 items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-semibold ${
                                b.is_active
                                  ? "border-red-200 bg-red-50 text-red-700 hover:bg-red-100"
                                  : "border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100"
                              }`}
                            >
                              <Power className="h-3.5 w-3.5" aria-hidden="true" />
                              {b.is_active ? "Deactivate" : "Activate"}
                            </button>
                          )}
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

      <ModalDialog
        open={modalOpen}
        title={editing ? "Edit Branch" : "Create Branch"}
        onClose={() => setModalOpen(false)}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="br-district"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Assigned District <span className="text-red-600">*</span>
            </label>
            <select
              id="br-district"
              required
              value={form.district_id}
              onChange={(e) => setForm({ ...form, district_id: e.target.value })}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
            >
              <option value="">Select district...</option>
              {districts.map((d) => (
                <option key={d.id} value={d.id} disabled={!d.is_active}>
                  {d.name} ({d.code}){!d.is_active ? " — Inactive" : ""}
                </option>
              ))}
            </select>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="br-name"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Branch Name <span className="text-red-600">*</span>
              </label>
              <input
                id="br-name"
                required
                minLength={2}
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="Lahore Mill Plant 1"
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label
                htmlFor="br-code"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Branch Code <span className="text-red-600">*</span>
              </label>
              <input
                id="br-code"
                required
                minLength={2}
                value={form.code}
                onChange={(e) => setForm({ ...form, code: e.target.value })}
                placeholder="LHR-01"
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono uppercase"
              />
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="br-type"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Facility Type
              </label>
              <select
                id="br-type"
                value={form.branch_type}
                onChange={(e) =>
                  setForm({
                    ...form,
                    branch_type: e.target.value as Branch["branch_type"],
                  })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="mill_branch">Mill Branch</option>
                <option value="warehouse">Warehouse</option>
                <option value="distribution_depot">Distribution Depot</option>
                <option value="head_office">Head Office</option>
              </select>
            </div>
            <div>
              <label
                htmlFor="br-phone"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Phone
              </label>
              <input
                id="br-phone"
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
          </div>
          <div>
            <label
              htmlFor="br-address"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Address
            </label>
            <textarea
              id="br-address"
              rows={2}
              value={form.address}
              onChange={(e) => setForm({ ...form, address: e.target.value })}
              className="w-full rounded-lg border border-slate-300 p-3"
            />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
            >
              {saving ? "Saving..." : editing ? "Save Changes" : "Create Branch"}
            </button>
          </div>
        </form>
      </ModalDialog>

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        title={
          confirmTarget?.is_active
            ? "Deactivate this branch?"
            : "Reactivate this branch?"
        }
        description={
          confirmTarget?.is_active
            ? `Deactivating "${confirmTarget.name}" prevents new staff assignments to this branch.`
            : `Reactivating "${confirmTarget?.name}" makes it available for operations again.`
        }
        confirmLabel={confirmTarget?.is_active ? "Deactivate" : "Reactivate"}
        destructive={Boolean(confirmTarget?.is_active)}
        busy={confirmBusy}
        onConfirm={() => void handleToggleActive()}
        onCancel={() => setConfirmTarget(null)}
      />
    </div>
  );
}
