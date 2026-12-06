"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, CopyPlus, FlaskConical } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { ProductionFormula } from "@/lib/production-types";
import { useToast } from "@/components/ToastProvider";

export default function FormulaDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { hasPermission } = useAuth();
  const { notify } = useToast();
  const canManage = hasPermission("production.manage_formulas");

  const [formula, setFormula] = useState<ProductionFormula | null>(null);
  const [versions, setVersions] = useState<ProductionFormula[]>([]);
  const [loading, setLoading] = useState(true);
  const [cloning, setCloning] = useState(false);

  const loadData = useCallback(async () => {
    if (!params?.id) return;
    setLoading(true);
    try {
      const res = await apiRequest<{
        formula: ProductionFormula;
        versions: ProductionFormula[];
      }>(`/api/v1/production/formulas/${params.id}`);
      setFormula(res.formula);
      setVersions(res.versions);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to load formula details.");
    } finally {
      setLoading(false);
    }
  }, [params?.id, notify]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function createNewVersion() {
    if (!formula) return;
    setCloning(true);
    try {
      const res = await apiRequest<{ formula: ProductionFormula }>(
        `/api/v1/production/formulas/${formula.id}/versions`,
        {
          method: "POST",
          body: { status: "draft", notes: `Version branched from v${formula.version_number}` },
        }
      );
      notify("success", `Created version v${res.formula.version_number}.`);
      router.push(`/admin/production/formulas/${res.formula.id}`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Version creation failed.");
    } finally {
      setCloning(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link
            href="/admin/production/formulas"
            className="mb-2 inline-flex items-center gap-1 text-xs font-semibold text-emerald-800 hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Formulas
          </Link>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <FlaskConical className="h-6 w-6 text-emerald-800" aria-hidden="true" />
            Formula Details &amp; Version History
          </h1>
        </div>
        {canManage && formula && (
          <button
            type="button"
            disabled={cloning}
            onClick={() => void createNewVersion()}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
          >
            <CopyPlus className="h-4 w-4" aria-hidden="true" />
            {cloning ? "Creating..." : "Create New Version"}
          </button>
        )}
      </div>

      {loading || !formula ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          {loading ? "Loading formula..." : "Formula not found."}
        </div>
      ) : (
        <>
          <div className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <p className="text-xs font-semibold uppercase text-slate-500">Formula</p>
              <p className="mt-1 font-semibold text-slate-900">{formula.name}</p>
              <p className="font-mono text-xs text-slate-500">
                {formula.formula_code} · v{formula.version_number}
              </p>
            </div>
            <div>
              <p className="text-xs font-semibold uppercase text-slate-500">Finished Feed</p>
              <p className="mt-1 font-medium text-slate-900">{formula.finished_product_name}</p>
            </div>
            <div>
              <p className="text-xs font-semibold uppercase text-slate-500">Batch Size &amp; Variance Limit</p>
              <p className="mt-1 font-mono text-sm font-semibold text-emerald-900">
                {formula.batch_size_kg} KG (±{formula.acceptable_variance_pct}%)
              </p>
            </div>
            <div>
              <p className="text-xs font-semibold uppercase text-slate-500">Status &amp; QC</p>
              <p className="mt-1 text-sm capitalize">
                <strong>{formula.status}</strong> · {formula.requires_qc ? "QC Mandatory" : "QC Optional"}
              </p>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5">
              <h2 className="text-base font-semibold text-slate-900">Bill of Materials (Ingredients)</h2>
            </div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Formula ingredients">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Raw Material</th>
                    <th className="px-4 py-3">SKU</th>
                    <th className="px-4 py-3">Quantity (KG)</th>
                    <th className="px-4 py-3">Percentage (%)</th>
                    <th className="px-4 py-3">Wastage Allowance</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(formula.items || []).map((it) => (
                    <tr key={it.id}>
                      <td data-label="Raw Material" className="px-4 py-3 font-medium text-slate-900">
                        {it.raw_material_name}
                      </td>
                      <td data-label="SKU" className="px-4 py-3 font-mono text-xs text-slate-600">
                        {it.raw_material_sku}
                      </td>
                      <td data-label="Qty KG" className="px-4 py-3 font-mono text-xs font-semibold">
                        {it.quantity_kg} KG
                      </td>
                      <td data-label="Percent" className="px-4 py-3 font-mono text-xs">
                        {it.percentage}%
                      </td>
                      <td data-label="Wastage" className="px-4 py-3 font-mono text-xs">
                        {it.wastage_allowance_pct}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 px-5 py-3.5">
              <h2 className="text-base font-semibold text-slate-900">Version History ({versions.length})</h2>
            </div>
            <div className="erp-table-wrapper" tabIndex={0} role="region" aria-label="Version history">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Version</th>
                    <th className="px-4 py-3">Name</th>
                    <th className="px-4 py-3">Batch Size</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Created</th>
                    <th className="px-4 py-3 text-right">View</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {versions.map((v) => (
                    <tr key={v.id}>
                      <td data-label="Version" className="px-4 py-3 font-mono text-xs font-bold">v{v.version_number}</td>
                      <td data-label="Name" className="px-4 py-3">{v.name}</td>
                      <td data-label="Size" className="px-4 py-3 font-mono text-xs">{v.batch_size_kg} KG</td>
                      <td data-label="Status" className="px-4 py-3 capitalize">{v.status}</td>
                      <td data-label="Created" className="px-4 py-3 font-mono text-xs text-slate-500">
                        {v.created_at?.slice(0, 10)}
                      </td>
                      <td data-label="View" className="px-4 py-3 text-right">
                        <Link
                          href={`/admin/production/formulas/${v.id}`}
                          className="text-xs font-semibold text-emerald-800 hover:underline"
                        >
                          Open
                        </Link>
                      </td>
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
