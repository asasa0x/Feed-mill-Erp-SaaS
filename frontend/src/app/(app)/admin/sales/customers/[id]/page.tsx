"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, BookMarked, UserCheck } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type { Customer, SalesDispatch, SalesOrder } from "@/lib/commercial-types";
import { useToast } from "@/components/ToastProvider";

interface CustomerDetailResp {
  customer: Customer;
  summary: {
    order_count: number;
    dispatch_count: number;
    total_sales_amount: string;
    total_dispatched_kg: string;
  };
  sales_orders: SalesOrder[];
  dispatches: SalesDispatch[];
}

export default function CustomerDetailPage() {
  const params = useParams<{ id: string }>();
  const { notify } = useToast();
  const [data, setData] = useState<CustomerDetailResp | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    if (!params?.id) return;
    setLoading(true);
    try {
      const res = await apiRequest<CustomerDetailResp>(`/api/v1/customers/${params.id}`);
      setData(res);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load customer.");
    } finally {
      setLoading(false);
    }
  }, [params?.id, notify]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link href="/admin/sales/customers" className="mb-2 inline-flex items-center gap-1 text-xs font-semibold text-emerald-800 hover:underline">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" /> Back to Customers
          </Link>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <UserCheck className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Customer Details {data ? `— ${data.customer.business_name}` : ""}
          </h1>
        </div>
        {data && (
          <Link
            href={`/admin/finance/customer-khata?party_id=${data.customer.id}`}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-emerald-800 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-900"
          >
            <BookMarked className="h-4 w-4" aria-hidden="true" />
            Open Khata Ledger
          </Link>
        )}
      </div>

      {loading || !data ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          {loading ? "Loading..." : "Customer not found."}
        </div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">Customer Code</p>
              <p className="mt-1 font-mono text-sm font-bold">{data.customer.customer_code}</p>
              <p className="text-xs text-slate-500">{data.customer.city || "—"}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">Sales Orders</p>
              <p className="mt-1 font-mono text-xl font-bold">{data.summary.order_count}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">Total Sales</p>
              <p className="mt-1 font-mono text-xl font-bold text-emerald-900">{data.summary.total_sales_amount}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">Total Dispatched</p>
              <p className="mt-1 font-mono text-xl font-bold">{data.summary.total_dispatched_kg} KG</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <p className="text-xs font-semibold uppercase text-slate-500">AR Balance Due</p>
              <p className="mt-1 font-mono text-xl font-bold text-amber-800">{Number((data.summary as { outstanding_balance?: string }).outstanding_balance || 0).toFixed(2)}</p>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5">
              <h2 className="text-base font-semibold text-slate-900">Customer Sales History</h2>
            </div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Customer sales history">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">SO #</th>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Branch</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Total Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.sales_orders.map((so) => (
                    <tr key={so.id}>
                      <td data-label="SO #" className="px-4 py-3 font-mono text-xs font-bold">{so.so_number}</td>
                      <td data-label="Date" className="px-4 py-3 font-mono text-xs">{so.order_date}</td>
                      <td data-label="Branch" className="px-4 py-3">{so.branch_name}</td>
                      <td data-label="Status" className="px-4 py-3 capitalize text-xs font-semibold">{so.status.replace("_", " ")}</td>
                      <td data-label="Total" className="px-4 py-3 font-mono text-xs font-bold">{so.total_amount}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
