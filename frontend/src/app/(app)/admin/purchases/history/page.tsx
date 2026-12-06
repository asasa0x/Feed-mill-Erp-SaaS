"use client";

import React, { useCallback, useEffect, useState } from "react";
import { History } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type { PurchaseOrder, PurchaseReceipt } from "@/lib/commercial-types";
import { useToast } from "@/components/ToastProvider";

export default function PurchaseHistoryPage() {
  const { notify } = useToast();
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [receipts, setReceipts] = useState<PurchaseReceipt[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [oRes, rRes] = await Promise.all([
        apiRequest<{ purchase_orders: PurchaseOrder[] }>("/api/v1/purchases/orders"),
        apiRequest<{ receipts: PurchaseReceipt[] }>("/api/v1/purchases/receipts"),
      ]);
      setOrders(oRes.purchase_orders);
      setReceipts(rRes.receipts);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load purchase history.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <History className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Purchase History
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Complete audit log of purchase orders and goods receiving records across authorized branches.
        </p>
      </div>

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">Loading...</div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5">
              <h2 className="text-base font-semibold text-slate-900">All Purchase Orders ({orders.length})</h2>
            </div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Purchase order history">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">PO #</th>
                    <th className="px-4 py-3">Supplier</th>
                    <th className="px-4 py-3">Total</th>
                    <th className="px-4 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {orders.map((o) => (
                    <tr key={o.id}>
                      <td data-label="PO #" className="px-4 py-3 font-mono text-xs font-bold">{o.po_number}</td>
                      <td data-label="Supplier" className="px-4 py-3 text-xs">{o.supplier_name}</td>
                      <td data-label="Total" className="px-4 py-3 font-mono text-xs">{o.total_amount}</td>
                      <td data-label="Status" className="px-4 py-3 capitalize text-xs font-semibold">{o.status.replace("_", " ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5">
              <h2 className="text-base font-semibold text-slate-900">Receiving Audit Trail ({receipts.length})</h2>
            </div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Receiving history">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">GRN #</th>
                    <th className="px-4 py-3">PO #</th>
                    <th className="px-4 py-3">Warehouse</th>
                    <th className="px-4 py-3">Received</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {receipts.map((r) => (
                    <tr key={r.id}>
                      <td data-label="GRN" className="px-4 py-3 font-mono text-xs font-bold">{r.receipt_number}</td>
                      <td data-label="PO" className="px-4 py-3 font-mono text-xs">{r.po_number}</td>
                      <td data-label="Warehouse" className="px-4 py-3 text-xs">{r.warehouse_name}</td>
                      <td data-label="Received" className="px-4 py-3 font-mono text-xs font-bold text-emerald-900">+{r.total_received_kg} KG</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
