"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Eye } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type {
  Customer,
  PurchaseOrder,
  PurchaseReceipt,
  SalesDispatch,
  SalesOrder,
  Supplier,
} from "@/lib/commercial-types";
import { CommercialReportView } from "@/components/commercial/CommercialReportView";
import { useToast } from "@/components/ToastProvider";

export default function AccountantCommercialPage() {
  const { notify } = useToast();
  const [section, setSection] = useState<"purchases" | "sales" | "parties" | "reports">("purchases");
  const [pos, setPos] = useState<PurchaseOrder[]>([]);
  const [receipts, setReceipts] = useState<PurchaseReceipt[]>([]);
  const [sos, setSos] = useState<SalesOrder[]>([]);
  const [dispatches, setDispatches] = useState<SalesDispatch[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [pRes, sRes, supRes, custRes] = await Promise.all([
        apiRequest<{ purchase_orders: PurchaseOrder[]; receipts: PurchaseReceipt[] }>("/api/v1/accountant/purchases").catch(() => ({ purchase_orders: [], receipts: [] })),
        apiRequest<{ sales_orders: SalesOrder[]; dispatches: SalesDispatch[] }>("/api/v1/accountant/sales").catch(() => ({ sales_orders: [], dispatches: [] })),
        apiRequest<{ suppliers: Supplier[] }>("/api/v1/accountant/suppliers").catch(() => ({ suppliers: [] })),
        apiRequest<{ customers: Customer[] }>("/api/v1/accountant/customers").catch(() => ({ customers: [] })),
      ]);
      setPos(pRes.purchase_orders);
      setReceipts(pRes.receipts);
      setSos(sRes.sales_orders);
      setDispatches(sRes.dispatches);
      setSuppliers(supRes.suppliers);
      setCustomers(custRes.customers);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load read-only commercial records.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <Eye className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Purchases &amp; Sales Overview
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          View purchase orders, goods receipts, sales orders, dispatches, suppliers, customers, and reports across assigned branches.
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        {(
          [
            ["purchases", `Purchases & Receipts (${pos.length})`],
            ["sales", `Sales & Dispatches (${sos.length})`],
            ["parties", `Suppliers (${suppliers.length}) & Customers (${customers.length})`],
            ["reports", "Purchase & Sales Reports"],
          ] as const
        ).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            onClick={() => setSection(k)}
            className={`min-h-10 rounded-lg px-4 py-2 text-xs font-semibold ${
              section === k
                ? "bg-emerald-800 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {section === "reports" ? (
        <CommercialReportView
          title="Purchases & Sales Reports"
          subtitle="Branch purchase and sales reports with CSV export."
          apiBasePath="/api/v1/accountant/commercial-reports"
          tabs={[
            { key: "purchase-summary", label: "Purchase Summary" },
            { key: "supplier-wise-purchases", label: "By Supplier" },
            { key: "sales-summary", label: "Sales Summary" },
            { key: "customer-wise-sales", label: "By Customer" },
            { key: "product-wise-sales", label: "By Product" },
            { key: "purchase-vs-sales-quantity", label: "Purchase vs Sales" },
            { key: "branch-wise-purchase-sales", label: "By Branch" },
          ]}
        />
      ) : loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">Loading...</div>
      ) : section === "purchases" ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5"><h2 className="text-base font-semibold">Purchase Orders</h2></div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Accountant purchase orders">
              <table className="erp-table text-left text-sm">
                <thead><tr className="border-b text-xs uppercase text-slate-500"><th className="px-4 py-3">PO #</th><th className="px-4 py-3">Supplier</th><th className="px-4 py-3">Total</th><th className="px-4 py-3">Status</th></tr></thead>
                <tbody className="divide-y">
                  {pos.map((p) => (<tr key={p.id}><td className="px-4 py-3 font-mono text-xs font-bold">{p.po_number}</td><td className="px-4 py-3 text-xs">{p.supplier_name}</td><td className="px-4 py-3 font-mono text-xs">{p.total_amount}</td><td className="px-4 py-3 capitalize text-xs">{p.status.replace("_", " ")}</td></tr>))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5"><h2 className="text-base font-semibold">Goods Receipts</h2></div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Accountant purchase receipts">
              <table className="erp-table text-left text-sm">
                <thead><tr className="border-b text-xs uppercase text-slate-500"><th className="px-4 py-3">GRN #</th><th className="px-4 py-3">PO #</th><th className="px-4 py-3">Received</th></tr></thead>
                <tbody className="divide-y">
                  {receipts.map((r) => (<tr key={r.id}><td className="px-4 py-3 font-mono text-xs font-bold">{r.receipt_number}</td><td className="px-4 py-3 font-mono text-xs">{r.po_number}</td><td className="px-4 py-3 font-mono text-xs font-bold text-emerald-900">+{r.total_received_kg} KG</td></tr>))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : section === "sales" ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5"><h2 className="text-base font-semibold">Sales Orders</h2></div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Accountant sales orders">
              <table className="erp-table text-left text-sm">
                <thead><tr className="border-b text-xs uppercase text-slate-500"><th className="px-4 py-3">SO #</th><th className="px-4 py-3">Customer</th><th className="px-4 py-3">Total</th><th className="px-4 py-3">Status</th></tr></thead>
                <tbody className="divide-y">
                  {sos.map((s) => (<tr key={s.id}><td className="px-4 py-3 font-mono text-xs font-bold">{s.so_number}</td><td className="px-4 py-3 text-xs">{s.customer_name}</td><td className="px-4 py-3 font-mono text-xs">{s.total_amount}</td><td className="px-4 py-3 capitalize text-xs">{s.status.replace("_", " ")}</td></tr>))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5"><h2 className="text-base font-semibold">Sales Dispatches</h2></div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Accountant sales dispatches">
              <table className="erp-table text-left text-sm">
                <thead><tr className="border-b text-xs uppercase text-slate-500"><th className="px-4 py-3">Dispatch #</th><th className="px-4 py-3">SO #</th><th className="px-4 py-3">Dispatched</th></tr></thead>
                <tbody className="divide-y">
                  {dispatches.map((d) => (<tr key={d.id}><td className="px-4 py-3 font-mono text-xs font-bold">{d.dispatch_number}</td><td className="px-4 py-3 font-mono text-xs">{d.so_number}</td><td className="px-4 py-3 font-mono text-xs font-bold text-emerald-900">-{d.total_dispatched_kg} KG</td></tr>))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5"><h2 className="text-base font-semibold">Suppliers</h2></div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Accountant suppliers">
              <table className="erp-table text-left text-sm">
                <thead><tr className="border-b text-xs uppercase text-slate-500"><th className="px-4 py-3">Company</th><th className="px-4 py-3">Code</th><th className="px-4 py-3">NTN</th></tr></thead>
                <tbody className="divide-y">
                  {suppliers.map((s) => (<tr key={s.id}><td className="px-4 py-3 font-medium">{s.company_name}</td><td className="px-4 py-3 font-mono text-xs">{s.supplier_code}</td><td className="px-4 py-3 font-mono text-xs">{s.ntn_number || "—"}</td></tr>))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5"><h2 className="text-base font-semibold">Customers</h2></div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Accountant customers">
              <table className="erp-table text-left text-sm">
                <thead><tr className="border-b text-xs uppercase text-slate-500"><th className="px-4 py-3">Business</th><th className="px-4 py-3">Code</th><th className="px-4 py-3">City</th></tr></thead>
                <tbody className="divide-y">
                  {customers.map((c) => (<tr key={c.id}><td className="px-4 py-3 font-medium">{c.business_name}</td><td className="px-4 py-3 font-mono text-xs">{c.customer_code}</td><td className="px-4 py-3 text-xs">{c.city || "—"}</td></tr>))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
