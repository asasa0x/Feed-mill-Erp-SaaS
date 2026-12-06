"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Edit2, Plus, Power, Warehouse as WarehouseIcon } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Branch } from "@/lib/types";
import type { Warehouse } from "@/lib/inventory-types";
import { StatusBadge } from "@/components/StatusBadge";
import { ModalDialog } from "@/components/ModalDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";

export default function WarehousesPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canManage = hasPermission("inventory.manage_warehouses");

  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Warehouse | null>(null);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    branch_id: "",
    code: "",
    name: "",
    warehouse_type: "raw_material" as Warehouse["warehouse_type"],
    capacity_kg: "",
    address: "",
  });
  const [confirmTarget, setConfirmTarget] = useState<Warehouse | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [wRes, bRes] = await Promise.all([
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses"),
        apiRequest<{ branches: Branch[] }>("/api/v1/branches"),
      ]);
      setWarehouses(wRes.warehouses);
      setBranches(bRes.branches.filter((b) => b.is_active));
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load warehouses.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const body = {
        branch_id: form.branch_id,
        code: form.code.trim(),
        name: form.name.trim(),
        warehouse_type: form.warehouse_type,
        capacity_kg: form.capacity_kg ? Number(form.capacity_kg) : undefined,
        address: form.address.trim() || undefined,
      };
      if (editing) {
        await apiRequest(`/api/v1/inventory/warehouses/${editing.id}`, {
          method: "PATCH",
          body,
        });
        notify("success", `Warehouse "${form.name}" updated.`);
      } else {
        await apiRequest("/api/v1/inventory/warehouses", {
          method: "POST",
          body,
        });
        notify("success", `Warehouse "${form.name}" created.`);
      }
      setModalOpen(false);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to save warehouse.");
    } finally {
      setSaving(false);
    }
  }

  async function handleToggle() {
    if (!confirmTarget) return;
    try {
      const action = confirmTarget.is_active ? "deactivate" : "activate";
      await apiRequest(`/api/v1/inventory/warehouses/${confirmTarget.id}/${action}`, {
        method: "POST",
      });
      notify("success", "Warehouse status updated.");
      setConfirmTarget(null);
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Status update failed.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Warehouse Management
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Assign raw material, finished feed, and packaging warehouses to authorized branches.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            onClick={() => {
              setEditing(null);
              setForm({
                branch_id: branches[0]?.id || "",
                code: "",
                name: "",
                warehouse_type: "raw_material",
                capacity_kg: "",
                address: "",
              });
              setModalOpen(true);
            }}
            disabled={branches.length === 0}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New Warehouse
          </button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading warehouses...</div>
        ) : warehouses.length === 0 ? (
          <div className="p-10 text-center">
            <WarehouseIcon className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
            <p className="mt-2 text-sm text-slate-500">No warehouses created yet.</p>
          </div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Warehouses directory">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Warehouse</th>
                  <th className="px-4 py-3">Code</th>
                  <th className="px-4 py-3">Branch</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Capacity (KG)</th>
                  <th className="px-4 py-3">Status</th>
                  {canManage && <th className="px-4 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {warehouses.map((w) => (
                  <tr key={w.id}>
                    <td data-label="Warehouse" className="px-4 py-3 font-medium text-slate-900">
                      {w.name}
                    </td>
                    <td data-label="Code" className="px-4 py-3 font-mono text-xs text-slate-700">
                      {w.code}
                    </td>
                    <td data-label="Branch" className="px-4 py-3 text-slate-600">
                      {w.branch_name || "—"}
                    </td>
                    <td data-label="Type" className="px-4 py-3 capitalize text-slate-600">
                      {w.warehouse_type.replace("_", " ")}
                    </td>
                    <td data-label="Capacity" className="px-4 py-3 font-mono text-xs text-slate-700">
                      {w.capacity_kg ? `${w.capacity_kg} KG` : "—"}
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <StatusBadge active={w.is_active} />
                    </td>
                    {canManage && (
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              setEditing(w);
                              setForm({
                                branch_id: w.branch_id,
                                code: w.code,
                                name: w.name,
                                warehouse_type: w.warehouse_type,
                                capacity_kg: w.capacity_kg || "",
                                address: w.address || "",
                              });
                              setModalOpen(true);
                            }}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700"
                          >
                            <Edit2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmTarget(w)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700"
                          >
                            <Power className="h-3.5 w-3.5" aria-hidden="true" />
                            {w.is_active ? "Deactivate" : "Activate"}
                          </button>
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
        title={editing ? "Edit Warehouse" : "Create Warehouse"}
        onClose={() => setModalOpen(false)}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="wh-branch" className="mb-1 block text-sm font-medium text-slate-700">
              Assigned Branch *
            </label>
            <select
              id="wh-branch"
              required
              value={form.branch_id}
              onChange={(e) => setForm({ ...form, branch_id: e.target.value })}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
            >
              <option value="">Select branch...</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.code})
                </option>
              ))}
            </select>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="wh-name" className="mb-1 block text-sm font-medium text-slate-700">
                Warehouse Name *
              </label>
              <input
                id="wh-name"
                required
                minLength={2}
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="Raw Material Godown A"
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label htmlFor="wh-code" className="mb-1 block text-sm font-medium text-slate-700">
                Warehouse Code *
              </label>
              <input
                id="wh-code"
                required
                minLength={2}
                value={form.code}
                onChange={(e) => setForm({ ...form, code: e.target.value })}
                placeholder="WH-RM-01"
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 font-mono uppercase"
              />
            </div>
            <div>
              <label htmlFor="wh-type" className="mb-1 block text-sm font-medium text-slate-700">
                Warehouse Type
              </label>
              <select
                id="wh-type"
                value={form.warehouse_type}
                onChange={(e) =>
                  setForm({
                    ...form,
                    warehouse_type: e.target.value as Warehouse["warehouse_type"],
                  })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
              >
                <option value="raw_material">Raw Material Warehouse</option>
                <option value="finished_feed">Finished Feed Warehouse</option>
                <option value="packaging">Packaging Warehouse</option>
                <option value="general">General Store</option>
                <option value="quarantine">Quarantine / Hold</option>
              </select>
            </div>
            <div>
              <label htmlFor="wh-cap" className="mb-1 block text-sm font-medium text-slate-700">
                Capacity (KG, optional)
              </label>
              <input
                id="wh-cap"
                type="text"
                inputMode="decimal"
                value={form.capacity_kg}
                onChange={(e) => setForm({ ...form, capacity_kg: e.target.value })}
                placeholder="250000"
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
            >
              {saving ? "Saving..." : "Save Warehouse"}
            </button>
          </div>
        </form>
      </ModalDialog>

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        title={confirmTarget?.is_active ? "Deactivate warehouse?" : "Activate warehouse?"}
        description={`Confirm status change for "${confirmTarget?.name}".`}
        confirmLabel={confirmTarget?.is_active ? "Deactivate" : "Activate"}
        destructive={Boolean(confirmTarget?.is_active)}
        onConfirm={() => void handleToggle()}
        onCancel={() => setConfirmTarget(null)}
      />
    </div>
  );
}
