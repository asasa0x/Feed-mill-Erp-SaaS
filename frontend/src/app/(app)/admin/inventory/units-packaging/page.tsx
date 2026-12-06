"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Calculator, Scale } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import type { InventoryProduct, ProductUnit } from "@/lib/inventory-types";
import { useToast } from "@/components/ToastProvider";

export default function UnitsPackagingPage() {
  const { notify } = useToast();
  const [units, setUnits] = useState<ProductUnit[]>([]);
  const [products, setProducts] = useState<InventoryProduct[]>([]);
  const [loading, setLoading] = useState(true);

  const [calcProductId, setCalcProductId] = useState("");
  const [calcPkgId, setCalcPkgId] = useState("");
  const [calcDirection, setCalcDirection] = useState<"bags_to_kg" | "kg_to_bags">("bags_to_kg");
  const [calcQty, setCalcQty] = useState("20");
  const [calcResult, setCalcResult] = useState<Record<string, unknown> | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [uRes, pRes] = await Promise.all([
        apiRequest<{ units: ProductUnit[] }>("/api/v1/inventory/units"),
        apiRequest<{ products: InventoryProduct[] }>("/api/v1/inventory/products"),
      ]);
      setUnits(uRes.units);
      setProducts(pRes.products);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load units & packaging.");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selectedProduct = products.find((p) => p.id === calcProductId) || null;
  const packagings = (selectedProduct?.packagings || []).filter((pk) => pk.is_active);

  async function runConversion(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await apiRequest<Record<string, unknown>>("/api/v1/inventory/convert", {
        method: "POST",
        body: {
          product_id: calcProductId || undefined,
          packaging_id: calcPkgId || packagings[0]?.id || undefined,
          direction: calcDirection,
          quantity: calcQty,
        },
      });
      setCalcResult(res);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Conversion failed.");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
          <Scale className="h-6 w-6 text-emerald-800" aria-hidden="true" />
          Units &amp; Packaging Configurations
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Authoritative base stock is stored in decimal KG; bag quantities are derived per configured packaging size without rounding drift.
        </p>
      </div>

      {/* Live KG <-> Bag Conversion Calculator */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <Calculator className="h-4 w-4 text-emerald-800" aria-hidden="true" />
          Exact Decimal KG ↔ Bag Conversion Calculator
        </h2>
        <form onSubmit={runConversion} className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <select
            aria-label="Product"
            required
            value={calcProductId}
            onChange={(e) => {
              const p = products.find((x) => x.id === e.target.value);
              setCalcProductId(e.target.value);
              setCalcPkgId(p?.packagings?.[0]?.id || "");
              setCalcResult(null);
            }}
            className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
          >
            <option value="">Select product...</option>
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.sku})
              </option>
            ))}
          </select>
          <select
            aria-label="Packaging size"
            required
            value={calcPkgId}
            onChange={(e) => setCalcPkgId(e.target.value)}
            className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
          >
            <option value="">Select bag size...</option>
            {packagings.map((pk) => (
              <option key={pk.id} value={pk.id}>
                {pk.label} ({pk.kg_per_bag} KG)
              </option>
            ))}
          </select>
          <select
            aria-label="Conversion direction"
            value={calcDirection}
            onChange={(e) => setCalcDirection(e.target.value as "bags_to_kg" | "kg_to_bags")}
            className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm"
          >
            <option value="bags_to_kg">Bags → KG</option>
            <option value="kg_to_bags">KG → Bags</option>
          </select>
          <input
            type="text"
            inputMode="decimal"
            required
            aria-label="Quantity"
            value={calcQty}
            onChange={(e) => setCalcQty(e.target.value)}
            className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm"
          />
          <button
            type="submit"
            className="min-h-11 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
          >
            Convert
          </button>
        </form>
        {calcResult && (
          <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950">
            {calcResult.direction === "bags_to_kg" ? (
              <p>
                <strong>{String(calcResult.bags)}</strong> ×{" "}
                <strong>{String(calcResult.kg_per_bag)} KG</strong> ={" "}
                <strong className="font-mono">{String(calcResult.total_kg)} KG</strong>
              </p>
            ) : (
              <p>
                <strong>{String(calcResult.total_kg)} KG</strong> ÷{" "}
                <strong>{String(calcResult.kg_per_bag)} KG/bag</strong> ={" "}
                <strong className="font-mono">{String(calcResult.exact_bags)} equivalent bags</strong>{" "}
                ({String(calcResult.whole_bags)} whole bags +{" "}
                {String(calcResult.remainder_loose_kg)} KG loose remainder)
              </p>
            )}
          </div>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="mb-3 text-base font-semibold text-slate-900">Organization Units</h2>
          {loading ? (
            <p className="text-sm text-slate-500">Loading...</p>
          ) : (
            <div className="space-y-2">
              {units.map((u) => (
                <div
                  key={u.id}
                  className="flex items-center justify-between rounded-lg border border-slate-200 px-4 py-3 text-sm"
                >
                  <div>
                    <p className="font-semibold text-slate-900">{u.name}</p>
                    <p className="font-mono text-xs text-slate-500">
                      {u.code} · {u.unit_type}
                    </p>
                  </div>
                  <span className="text-xs font-medium text-slate-600">
                    {u.base_factor_kg ? `${u.base_factor_kg} KG base` : "Per-product bag weight"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="mb-3 text-base font-semibold text-slate-900">
            Configured Product Packaging Sizes
          </h2>
          <div className="space-y-2">
            {products.map((p) => (
              <div key={p.id} className="rounded-lg border border-slate-200 px-4 py-3 text-sm">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-900">{p.name}</span>
                  <span className="font-mono text-xs text-slate-500">{p.sku}</span>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {(p.packagings || []).length === 0 ? (
                    <span className="text-xs text-slate-400">Loose KG only</span>
                  ) : (
                    p.packagings?.map((pk) => (
                      <span
                        key={pk.id}
                        className="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-900"
                      >
                        {pk.label} ({pk.kg_per_bag} KG)
                      </span>
                    ))
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
