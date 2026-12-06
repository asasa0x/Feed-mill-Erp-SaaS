"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ArrowDownToLine } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Warehouse } from "@/lib/inventory-types";
import type { PurchaseOrder, PurchaseReceipt } from "@/lib/commercial-types";
import { useToast } from "@/components/ToastProvider";

export default function PurchaseReceivingPage() {
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canReceive = hasPermission("purchases.receive");

  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [receipts, setReceipts] = useState<PurchaseReceipt[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [poId, setPoId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [itemId, setItemId] = useState("");
  const [qtyKg, setQtyKg] = useState("");
  const [rejectedKg, setRejectedKg] = useState("0");
  const [invoiceRef, setInvoiceRef] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [oRes, wRes, rRes] = await Promise.all([
        apiRequest<{ purchase_orders: PurchaseOrder[] }>("/api/v1/purchases/orders"),
        apiRequest<{ warehouses: Warehouse[] }>("/api/v1/inventory/warehouses?include_inactive=false"),
        apiRequest<{ receipts: PurchaseReceipt[] }>("/api/v1/purchases/receipts"),
      ]);
      setOrders(oRes.purchase_orders.filter((p) => ["approved", "partially_received"].includes(p.status)));
      setWarehouses(wRes.warehouses);
      setReceipts(rRes.receipts);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load receiving data.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selPo = orders.find((o) => o.id === poId);
  const branchWhs = selPo ? warehouses.filter((w) => w.branch_id === selPo.branch_id) : warehouses;

  async function submitReceive(e: React.FormEvent) {
    e.preventDefault();
    if (!selPo) return;
    setSaving(true);
    try {
      await apiRequest(`/api/v1/purchases/orders/${selPo.id}/receive`, {
        method: "POST",
        body: {
          warehouse_id: warehouseId,
          supplier_invoice_ref: invoiceRef.trim() || undefined,
          items: [
            {
              purchase_order_item_id: itemId,
              input_unit: "KG",
              quantity: Number(qtyKg || 0),
              rejected_kg: Number(rejectedKg || 0),
            },
          ],
        },
      });
      notify("success", "Goods received & added to warehouse stock via Phase 2 inventory ledger.");
      setQtyKg("");
      setRejectedKg("0");
      setInvoiceRef("");
      await loadData();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Goods receipt failed.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <ArrowDownToLine className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Purchase Receiving (GRN)
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Receive partial or full supplier shipments into authorized branch warehouses and update Phase 2 stock balances automatically.
        </p>
      </div>

      {canReceive && (
        <form onSubmit={submitReceive} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label htmlFor="grn-po" className="mb-1 block text-sm font-medium text-slate-700">Approved PO *</label>
            <select
              id="grn-po"
              required
              value={poId}
              onChange={(e) => {
                const p = orders.find((x) => x.id === e.target.value);
                setPoId(e.target.value);
                setWarehouseId(warehouses.find((w) => w.branch_id === p?.branch_id)?.id || "");
                setItemId(p?.items?.[0]?.id || "");
              }}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3"
            >
              <option value="">Select PO...</option>
              {orders.map((o) => <option key={o.id} value={o.id}>{o.po_number} — {o.supplier_name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="grn-wh" className="mb-1 block text-sm font-medium text-slate-700">Destination Warehouse *</label>
            <select id="grn-wh" required value={warehouseId} onChange={(e) => setWarehouseId(e.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select warehouse...</option>
              {branchWhs.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.code})</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="grn-item" className="mb-1 block text-sm font-medium text-slate-700">PO Line Item *</label>
            <select id="grn-item" required value={itemId} onChange={(e) => setItemId(e.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3">
              <option value="">Select item...</option>
              {(selPo?.items || []).map((it) => (
                <option key={it.id} value={it.id}>
                  {it.product_name} (Remaining: {it.remaining_kg} KG)
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="grn-qty" className="mb-1 block text-sm font-medium text-slate-700">Received Good Qty (KG) *</label>
            <input id="grn-qty" type="text" inputMode="decimal" required value={qtyKg} onChange={(e) => setQtyKg(e.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
          </div>
          <div>
            <label htmlFor="grn-rej" className="mb-1 block text-sm font-medium text-slate-700">Rejected / Damaged (KG)</label>
            <input id="grn-rej" type="text" inputMode="decimal" value={rejectedKg} onChange={(e) => setRejectedKg(e.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 px-3" />
          </div>
          <div className="flex items-end">
            <button type="submit" disabled={saving} className="min-h-11 w-full rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900">
              {saving ? "Receiving..." : "Post Goods Receipt"}
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Recent Goods Receipts</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading...</div>
        ) : receipts.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No goods receipts recorded yet.</div>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Goods receipts">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">GRN # / PO #</th>
                  <th className="px-4 py-3">Supplier &amp; Warehouse</th>
                  <th className="px-4 py-3">Received KG</th>
                  <th className="px-4 py-3">Rejected KG</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {receipts.map((r) => (
                  <tr key={r.id}>
                    <td data-label="GRN" className="px-4 py-3 font-mono text-xs">
                      <div className="font-bold text-slate-900">{r.receipt_number}</div>
                      <div className="text-slate-500">{r.po_number}</div>
                    </td>
                    <td data-label="Supplier" className="px-4 py-3">
                      <div className="font-medium text-slate-900">{r.supplier_name}</div>
                      <div className="text-xs text-slate-500">{r.warehouse_name}</div>
                    </td>
                    <td data-label="Received" className="px-4 py-3 font-mono text-xs font-bold text-emerald-900">+{r.total_received_kg} KG</td>
                    <td data-label="Rejected" className="px-4 py-3 font-mono text-xs text-red-700">{r.total_rejected_kg} KG</td>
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
