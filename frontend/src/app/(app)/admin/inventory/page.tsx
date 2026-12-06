"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeftRight,
  Boxes,
  Package,
  PackageCheck,
  Scale,
  Warehouse as WarehouseIcon,
} from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";

interface InventoryDashboardResponse {
  metrics: {
    total_raw_material_kg: string;
    total_finished_product_kg: string;
    total_stock_kg: string;
    physical_bag_count: string;
    in_transit_kg: string;
    total_warehouses: number;
    low_stock_items: number;
    pending_transfers: number;
  };
  recent_movements: Array<{
    id: string;
    transaction_date: string | null;
    reference_number: string;
    transaction_type: string;
    product_name: string;
    product_sku: string;
    branch_name: string;
    warehouse_name: string;
    signed_quantity_kg: string;
    bag_quantity: string | null;
    packaging_label: string | null;
    balance_after_kg: string | null;
  }>;
}

export default function InventoryDashboardPage() {
  const [data, setData] = useState<InventoryDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const res = await apiRequest<InventoryDashboardResponse>(
          "/api/v1/inventory/dashboard"
        );
        setData(res);
      } catch (err) {
        setError(
          err instanceof ApiError
            ? err.message
            : "Unable to load inventory dashboard."
        );
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-64 animate-pulse rounded bg-slate-200" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3, 4, 5, 6].map((n) => (
            <div
              key={n}
              className="h-28 animate-pulse rounded-xl border border-slate-200 bg-white"
            />
          ))}
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-800"
      >
        {error || "Inventory dashboard unavailable."}
      </div>
    );
  }

  const m = data.metrics;
  const cards = [
    {
      label: "Raw Material Stock (KG)",
      value: `${m.total_raw_material_kg} KG`,
      icon: Package,
      href: "/admin/inventory/raw-materials",
    },
    {
      label: "Finished Feed Stock (KG)",
      value: `${m.total_finished_product_kg} KG`,
      icon: PackageCheck,
      href: "/admin/inventory/finished-products",
    },
    {
      label: "Physical Bag Count",
      value: `${m.physical_bag_count} Bags`,
      icon: Scale,
      href: "/admin/inventory/reports",
    },
    {
      label: "Active Warehouses",
      value: String(m.total_warehouses),
      icon: WarehouseIcon,
      href: "/admin/inventory/warehouses",
    },
    {
      label: "Low Stock Alerts",
      value: String(m.low_stock_items),
      icon: AlertTriangle,
      href: "/admin/inventory/alerts",
    },
    {
      label: "Pending Transfers",
      value: `${m.pending_transfers} (${m.in_transit_kg} KG in transit)`,
      icon: ArrowLeftRight,
      href: "/admin/inventory/transfers",
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Boxes className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Inventory Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Live multi-branch feed mill inventory balances reconciled in authoritative KG and physical bags.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            href="/admin/inventory/stock-in"
            className="inline-flex min-h-10 items-center rounded-lg bg-emerald-800 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-900"
          >
            + Stock In
          </Link>
          <Link
            href="/admin/inventory/stock-out"
            className="inline-flex min-h-10 items-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50"
          >
            Stock Out
          </Link>
          <Link
            href="/admin/inventory/transfers"
            className="inline-flex min-h-10 items-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50"
          >
            Transfers
          </Link>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <Link
              key={c.label}
              href={c.href}
              className="flex items-start justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-xs transition hover:border-emerald-300"
            >
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  {c.label}
                </p>
                <p className="mt-2 text-xl font-bold text-slate-900">{c.value}</p>
              </div>
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-emerald-50 text-emerald-800">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
            </Link>
          );
        })}
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">
            Recent Stock Movements
          </h2>
          <Link
            href="/admin/inventory/ledger"
            className="text-xs font-semibold text-emerald-800 hover:underline"
          >
            Full Stock Ledger
          </Link>
        </div>
        {data.recent_movements.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">
            No stock movements recorded yet. Start by creating warehouses, products, and posting opening stock or stock in.
          </p>
        ) : (
          <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Recent stock movements">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-3 py-2.5">Reference</th>
                  <th className="px-3 py-2.5">Type</th>
                  <th className="px-3 py-2.5">Product</th>
                  <th className="px-3 py-2.5">Warehouse</th>
                  <th className="px-3 py-2.5">Qty (KG)</th>
                  <th className="px-3 py-2.5">Running Bal (KG)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.recent_movements.map((mv) => (
                  <tr key={mv.id}>
                    <td data-label="Reference" className="px-3 py-2.5 font-mono text-xs font-semibold text-slate-900">
                      {mv.reference_number}
                    </td>
                    <td data-label="Type" className="px-3 py-2.5 text-xs capitalize text-slate-600">
                      {mv.transaction_type.replaceAll("_", " ")}
                    </td>
                    <td data-label="Product" className="px-3 py-2.5">
                      <div className="font-medium text-slate-900">{mv.product_name}</div>
                      {mv.bag_quantity && (
                        <div className="text-xs text-slate-500">
                          {mv.bag_quantity} bags ({mv.packaging_label})
                        </div>
                      )}
                    </td>
                    <td data-label="Warehouse" className="px-3 py-2.5 text-slate-600">
                      {mv.branch_name} · {mv.warehouse_name}
                    </td>
                    <td
                      data-label="Qty (KG)"
                      className={`px-3 py-2.5 font-mono text-xs font-semibold ${
                        mv.signed_quantity_kg.startsWith("-")
                          ? "text-red-700"
                          : "text-emerald-800"
                      }`}
                    >
                      {mv.signed_quantity_kg} KG
                    </td>
                    <td data-label="Balance (KG)" className="px-3 py-2.5 font-mono text-xs text-slate-800">
                      {mv.balance_after_kg ?? "—"} KG
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
