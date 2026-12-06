"use client";

import React, { useCallback, useEffect, useState } from "react";
import { History } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { SalesDispatch } from "@/lib/commercial-types";
import { useToast } from "@/components/ToastProvider";

export default function DispatchHistoryPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canUpdate = hasPermission("sales.dispatch");
  const [dispatches, setDispatches] = useState<SalesDispatch[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiRequest<{ dispatches: SalesDispatch[] }>("/api/v1/sales/dispatches");
      setDispatches(res.dispatches);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load dispatch history.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void load();
  }, [load]);

  async function updateStatus(id: string, delivery_status: SalesDispatch["delivery_status"]) {
    try {
      await apiRequest(`/api/v1/sales/dispatches/${id}/status`, {
        method: "PATCH",
        body: { delivery_status },
      });
      notify("success", "Delivery status updated.");
      await load();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Update failed.");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <History className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Dispatch History
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Track all customer shipments, stock ledger references, and delivery statuses.
        </p>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : dispatches.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No dispatches recorded yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Dispatch history">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Dispatch # / SO #</th>
                  <th className="px-4 py-3">Customer &amp; Warehouse</th>
                  <th className="px-4 py-3">Items</th>
                  <th className="px-4 py-3">Total KG</th>
                  <th className="px-4 py-3">Delivery Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {dispatches.map((d) => (
                  <tr key={d.id}>
                    <td data-label="Dispatch" className="px-4 py-3 font-mono text-xs">
                      <div className="font-bold text-slate-900">{d.dispatch_number}</div>
                      <div className="text-slate-500">{d.so_number}</div>
                    </td>
                    <td data-label="Customer" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{d.customer_name}</div>
                      <div className="text-xs text-slate-500">{d.warehouse_name}</div>
                    </td>
                    <td data-label="Items" className="px-4 py-3 text-xs">
                      {(d.items || []).map((it) => (
                        <div key={it.id}>{it.product_name}: <strong>{it.dispatched_kg} KG</strong></div>
                      ))}
                    </td>
                    <td data-label="Total" className="px-4 py-3 font-mono text-xs font-bold">{d.total_dispatched_kg} KG</td>
                    <td data-label="Status" className="px-4 py-3">
                      {canUpdate ? (
                        <select
                          aria-label={`Delivery status for ${d.dispatch_number}`}
                          value={d.delivery_status}
                          onChange={(e) => void updateStatus(d.id, e.target.value as SalesDispatch["delivery_status"])}
                          className="min-h-9 rounded-md border border-slate-300 bg-white px-2 text-xs"
                        >
                          <option value="dispatched">Dispatched</option>
                          <option value="in_transit">In Transit</option>
                          <option value="delivered">Delivered</option>
                        </select>
                      ) : (
                        <span className="capitalize text-xs font-semibold">{d.delivery_status.replace("_", " ")}</span>
                      )}
                    </td>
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
