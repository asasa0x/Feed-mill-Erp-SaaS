"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Check } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { InventoryAlertItem } from "@/lib/inventory-types";
import { useToast } from "@/components/ToastProvider";

export default function LowStockAlertsPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canAck = hasPermission("inventory.update");

  const [alerts, setAlerts] = useState<InventoryAlertItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("open");
  const [loading, setLoading] = useState(true);

  const loadAlerts = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiRequest<{ alerts: InventoryAlertItem[] }>(
        `/api/v1/inventory/alerts?status=${statusFilter}`
      );
      setAlerts(res.alerts);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load alerts.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, notify]);

  useEffect(() => {
    void loadAlerts();
  }, [loadAlerts]);

  async function acknowledge(id: string) {
    try {
      await apiRequest(`/api/v1/inventory/alerts/${id}/acknowledge`, { method: "POST" });
      notify("success", "Low stock alert acknowledged.");
      await loadAlerts();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Unable to acknowledge alert.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <AlertTriangle className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Low Stock Alerts
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Automatically triggered when warehouse stock falls below a product&apos;s configured reorder level, and auto-resolved upon replenishment.
          </p>
        </div>
        <select
          aria-label="Filter alert status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
        >
          <option value="open">Open Alerts (Active &amp; Acknowledged)</option>
          <option value="active">Active Only</option>
          <option value="acknowledged">Acknowledged</option>
          <option value="resolved">Resolved History</option>
        </select>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading alerts...</div>
        ) : alerts.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No low stock alerts matching this filter.
          </div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Low stock alerts">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Product</th>
                  <th className="px-4 py-3">Branch / Warehouse</th>
                  <th className="px-4 py-3">Current Stock</th>
                  <th className="px-4 py-3">Reorder Level</th>
                  <th className="px-4 py-3">Shortage</th>
                  <th className="px-4 py-3">Status</th>
                  {canAck && <th className="px-4 py-3 text-right">Action</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {alerts.map((a) => (
                  <tr key={a.id}>
                    <td data-label="Product" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{a.product_name}</div>
                      <div className="font-mono text-xs text-slate-500">{a.product_sku}</div>
                    </td>
                    <td data-label="Location" className="px-4 py-3 text-slate-600">
                      {a.branch_name} · {a.warehouse_name}
                    </td>
                    <td data-label="Current" className="px-4 py-3 font-mono text-xs font-semibold text-red-700">
                      {a.current_stock_kg} KG
                    </td>
                    <td data-label="Reorder" className="px-4 py-3 font-mono text-xs text-slate-700">
                      {a.reorder_level_kg} KG
                    </td>
                    <td data-label="Shortage" className="px-4 py-3 font-mono text-xs font-bold text-amber-800">
                      -{a.shortage_kg} KG
                    </td>
                    <td data-label="Status" className="px-4 py-3 text-xs font-semibold capitalize">
                      {a.status}
                    </td>
                    {canAck && (
                      <td data-label="Action" className="px-4 py-3 text-right">
                        {a.status === "active" && (
                          <button
                            type="button"
                            onClick={() => void acknowledge(a.id)}
                            className="inline-flex min-h-9 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                          >
                            <Check className="h-3.5 w-3.5" aria-hidden="true" />
                            Acknowledge
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
