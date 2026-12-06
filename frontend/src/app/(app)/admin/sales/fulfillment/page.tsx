"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Truck } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { InputUnit, Warehouse } from "@/lib/inventory-types";
import type { SalesDispatch, SalesOrder } from "@/lib/commercial-types";
import { useToast } from "@/components/ToastProvider";

export default function SalesFulfillmentPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canDispatch = hasPermission("sales.dispatch");

  const [orders, setOrders] = useState<SalesOrder[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [dispatches, setDispatches] = useState<SalesDispatch[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [soId, setSoId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [itemId, setItemId] = useState("");
  const [unit, setUnit] = useState<InputUnit>("BAG");
  const [qty, setQty] = useState("");
  const [vehicle, setVehicle] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [oRes, wRes, dRes] = await Promise.all([
        apiRequest<{ sales_orders: SalesOrder[] }>("/api/v1/sales/orders"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ dispatches: SalesDispatch[] }>("/api/v1/sales/dispatches"),
      ]);
      setOrders(oRes.sales_orders.filter((s) => ["confirmed", "partially_fulfilled"].includes(s.status)));
      setWarehouses(wRes.warehouses);
      setDispatches(dRes.dispatches);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load fulfillment data.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selSo = orders.find((o) => o.id === soId);
  const branchWhs = selSo ? warehouses.filter((w) => w.branch_id === selSo.branch_id) : warehouses;

  async function submitDispatch(e: React.FormEvent) {
    e.preventDefault();
    if (!selSo) return;
    setSaving(true);
    try {
      const selItem = selSo.items?.find((i) => i.id === itemId);
      await apiRequest(`/api/v1/sales/orders/${selSo.id}/dispatch`, {
        method: "POST",
        body: {
          warehouse_id: warehouseId,
          vehicle_number: vehicle.trim() || undefined,
          items: [
            {
              sales_order_item_id: itemId,
              input_unit: unit,
              quantity: Number(qty),
              packaging_id: unit === "BAG" ? selItem?.packaging_id || undefined : undefined,
            },
          ],
        },
      });
      notify("success", "Dispatch posted & stock deducted via Phase 2 inventory ledger.");
      setQty("");
      setVehicle("");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Dispatch failed.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <Truck className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Sales Fulfillment &amp; Dispatch
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Fulfill confirmed sales orders from authorized branch warehouses with strict negative-stock prevention.
        </p>
      </div>

      {canDispatch && (
        <form onSubmit={submitDispatch} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label htmlFor="dsp-so" className="mb-1 block text-sm font-medium text-slate-700">Confirmed Sales Order *</label>
            <select
              id="dsp-so"
              required
              value={soId}
              onChange={(e) => {
                const s = orders.find((x) => x.id === e.target.value);
                setSoId(e.target.value);
                setWarehouseId(warehouses.find((w) => w.branch_id === s?.branch_id)?.id || "");
                const firstItem = s?.items?.[0];
                setItemId(firstItem?.id || "");
                if (firstItem) setUnit(firstItem.input_unit);
              }}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
            >
              <option value="">Select sales order...</option>
              {orders.map((o) => <option key={o.id} value={o.id}>{o.so_number} — {o.customer_name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="dsp-wh" className="mb-1 block text-sm font-medium text-slate-700">Source Warehouse *</label>
            <select id="dsp-wh" required value={warehouseId} onChange={(e) => setWarehouseId(e.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select warehouse...</option>
              {branchWhs.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.code})</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="dsp-item" className="mb-1 block text-sm font-medium text-slate-700">Order Line Item *</label>
            <select id="dsp-item" required value={itemId} onChange={(e) => setItemId(e.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select item...</option>
              {(selSo?.items || []).map((it) => (
                <option key={it.id} value={it.id}>
                  {it.product_name} (Remaining: {it.remaining_kg} KG)
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="dsp-qty" className="mb-1 block text-sm font-medium text-slate-700">Unit &amp; Dispatch Qty *</label>
            <div className="flex gap-2">
              <select aria-label="Unit" value={unit} onChange={(e) => setUnit(e.target.value as InputUnit)} className="min-h-11 w-1/3 rounded-lg border border-slate-300 bg-white px-2">
                <option value="BAG">BAG</option>
                <option value="KG">KG</option>
              </select>
              <input id="dsp-qty" type="text" inputMode="decimal" required value={qty} onChange={(e) => setQty(e.target.value)} className="min-h-11 w-2/3 rounded-lg border border-slate-300 px-3" />
            </div>
          </div>
          <div>
            <label htmlFor="dsp-veh" className="mb-1 block text-sm font-medium text-slate-700">Vehicle # (optional)</label>
            <input id="dsp-veh" value={vehicle} onChange={(e) => setVehicle(e.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
          </div>
          <div className="flex items-end">
            <button type="submit" disabled={saving} className="min-h-11 w-full rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900">
              {saving ? "Dispatching..." : "Dispatch Goods"}
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Recent Dispatches</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : dispatches.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No dispatches recorded yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Recent dispatches">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Dispatch # / SO #</th>
                  <th className="px-4 py-3">Customer &amp; Warehouse</th>
                  <th className="px-4 py-3">Dispatched KG</th>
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
                    <td data-label="KG" className="px-4 py-3 font-mono text-xs font-bold text-emerald-900">-{d.total_dispatched_kg} KG</td>
                    <td data-label="Status" className="px-4 py-3 capitalize text-xs font-semibold">{d.delivery_status.replace("_", " ")}</td>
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
