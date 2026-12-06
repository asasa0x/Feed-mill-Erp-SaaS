"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Edit2, MapPin, Plus, Power } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { District } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";
import { ModalDialog } from "@/components/ModalDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

export default function DistrictsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();

  const canCreate = hasPermission("district.create");
  const canUpdate = hasPermission("district.update");
  const canDeactivate = hasPermission("district.deactivate");

  const [districts, setDistricts] = useState<District[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<District | null>(null);
  const [form, setForm] = useState({
    name: "",
    code: "",
    region: "",
    description: "",
  });
  const [saving, setSaving] = useState(false);

  const [confirmTarget, setConfirmTarget] = useState<District | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);

  const loadDistricts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<{ districts: District[] }>("/api/v1/districts");
      setDistricts(res.districts);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to load districts."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDistricts();
  }, [loadDistricts]);

  function openCreate() {
    setEditing(null);
    setForm({ name: "", code: "", region: "", description: "" });
    setModalOpen(true);
  }

  function openEdit(d: District) {
    setEditing(d);
    setForm({
      name: d.name,
      code: d.code,
      region: d.region || "",
      description: d.description || "",
    });
    setModalOpen(true);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      if (editing) {
        await apiRequest(`/api/v1/districts/${editing.id}`, {
          method: "PATCH",
          body: {
            name: form.name.trim(),
            code: form.code.trim(),
            region: form.region.trim() || undefined,
            description: form.description.trim() || undefined,
          },
        });
        notify("success", `District "${form.name}" updated.`);
      } else {
        await apiRequest("/api/v1/districts", {
          method: "POST",
          body: {
            name: form.name.trim(),
            code: form.code.trim(),
            region: form.region.trim() || undefined,
            description: form.description.trim() || undefined,
          },
        });
        notify("success", `District "${form.name}" created.`);
      }
      setModalOpen(false);
      await loadDistricts();
    } catch (err) {
      notify(
        "error",
        err instanceof ApiError ? err.message : "Failed to save district."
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
      await apiRequest(`/api/v1/districts/${confirmTarget.id}/${action}`, {
        method: "POST",
      });
      notify(
        "success",
        `District "${confirmTarget.name}" ${
          confirmTarget.is_active ? "deactivated" : "activated"
        }.`
      );
      setConfirmTarget(null);
      await loadDistricts();
    } catch (err) {
      notify(
        "error",
        err instanceof ApiError ? err.message : "Action failed."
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
            District Management
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Organize regional districts to structure multi-branch mill oversight.
          </p>
        </div>
        {canCreate && (
          <button
            type="button"
            onClick={openCreate}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New District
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
            Loading districts...
          </div>
        ) : districts.length === 0 ? (
          <div className="p-10 text-center">
            <MapPin className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
            <h2 className="mt-3 text-base font-semibold text-slate-900">
              No districts created yet
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Create your first operational district before adding feed mill
              branches.
            </p>
            {canCreate && (
              <button
                type="button"
                onClick={openCreate}
                className="mt-4 inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                Create First District
              </button>
            )}
          </div>
        ) : (
          <div
            className="erp-table-wrapper"
            tabIndex={0}
            role="region"
            aria-label="Districts directory"
          >
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">District Name</th>
                  <th className="px-4 py-3">Code</th>
                  <th className="px-4 py-3">Region</th>
                  <th className="px-4 py-3">Branches</th>
                  <th className="px-4 py-3">Status</th>
                  {(canUpdate || canDeactivate) && (
                    <th className="px-4 py-3 text-right">Actions</th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {districts.map((d) => (
                  <tr key={d.id} className="hover:bg-slate-50/70">
                    <td data-label="District" className="px-4 py-3 font-medium text-slate-900">
                      <div>{d.name}</div>
                      {d.description && (
                        <p className="text-xs text-slate-500">{d.description}</p>
                      )}
                    </td>
                    <td data-label="Code" className="px-4 py-3 font-mono text-xs text-slate-700">
                      {d.code}
                    </td>
                    <td data-label="Region" className="px-4 py-3 text-slate-600">
                      {d.region || "—"}
                    </td>
                    <td data-label="Branches" className="px-4 py-3 text-slate-700">
                      {d.branch_count ?? 0}
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <StatusBadge active={d.is_active} />
                    </td>
                    {(canUpdate || canDeactivate) && (
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex justify-end gap-2">
                          {canUpdate && (
                            <button
                              type="button"
                              onClick={() => openEdit(d)}
                              className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                            >
                              <Edit2 className="h-3.5 w-3.5" aria-hidden="true" />
                              Edit
                            </button>
                          )}
                          {canDeactivate && (
                            <button
                              type="button"
                              onClick={() => setConfirmTarget(d)}
                              className={`inline-flex min-h-9 items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-semibold ${
                                d.is_active
                                  ? "border-red-200 bg-red-50 text-red-700 hover:bg-red-100"
                                  : "border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100"
                              }`}
                            >
                              <Power className="h-3.5 w-3.5" aria-hidden="true" />
                              {d.is_active ? "Deactivate" : "Activate"}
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
        title={editing ? "Edit District" : "Create District"}
        onClose={() => setModalOpen(false)}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="dist-name"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              District Name <span className="text-red-600">*</span>
            </label>
            <input
              id="dist-name"
              required
              minLength={2}
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder="Central Punjab District"
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
            />
          </div>
          <div>
            <label
              htmlFor="dist-code"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              District Code <span className="text-red-600">*</span>
            </label>
            <input
              id="dist-code"
              required
              minLength={2}
              autoCorrect="off"
              autoCapitalize="characters"
              spellCheck={false}
              value={form.code}
              onChange={(e) => setForm({ ...form, code: e.target.value })}
              placeholder="CP-01"
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono uppercase"
            />
          </div>
          <div>
            <label
              htmlFor="dist-region"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Region / Province
            </label>
            <input
              id="dist-region"
              value={form.region}
              onChange={(e) => setForm({ ...form, region: e.target.value })}
              placeholder="Punjab"
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
            />
          </div>
          <div>
            <label
              htmlFor="dist-desc"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Description
            </label>
            <textarea
              id="dist-desc"
              rows={3}
              value={form.description}
              onChange={(e) =>
                setForm({ ...form, description: e.target.value })
              }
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
              {saving ? "Saving..." : editing ? "Save Changes" : "Create District"}
            </button>
          </div>
        </form>
      </ModalDialog>

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        title={
          confirmTarget?.is_active
            ? "Deactivate this district?"
            : "Reactivate this district?"
        }
        description={
          confirmTarget?.is_active
            ? `Deactivating "${confirmTarget.name}" prevents assigning new branches to it while preserving historical records.`
            : `Reactivating "${confirmTarget?.name}" restores it for branch management.`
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
