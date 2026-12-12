"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Building2, Save } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { Organization, SubscriptionInfo } from "@/lib/types";
import { useToast } from "@/components/ToastProvider";
import { StatusBadge } from "@/components/StatusBadge";

export default function OrganizationSettingsPage() {
  const { hasPermission, refreshSession } = useAuth();
  const { notify } = useToast();
  const canEdit = hasPermission("org.update");

  const [org, setOrg] = useState<Organization | null>(null);
  const [sub, setSub] = useState<SubscriptionInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [form, setForm] = useState({
    name: "",
    legal_name: "",
    registration_number: "",
    tax_id: "",
    contact_email: "",
    contact_phone: "",
    address: "",
    country: "",
    currency: "PKR",
    timezone: "Asia/Karachi",
    default_weight_unit: "kg",
    bag_standard_weight_kg: "50",
  });

  useEffect(() => {
    (async () => {
      try {
        const res = await apiRequest<{
          organization: Organization;
          subscription: SubscriptionInfo | null;
        }>("/api/v1/organizations/current");
        setOrg(res.organization);
        setSub(res.subscription);
        setForm({
          name: res.organization.name || "",
          legal_name: res.organization.legal_name || "",
          registration_number: res.organization.registration_number || "",
          tax_id: res.organization.tax_id || "",
          contact_email: res.organization.contact_email || "",
          contact_phone: res.organization.contact_phone || "",
          address: res.organization.address || "",
          country: res.organization.country || "Pakistan",
          currency: res.organization.currency || "PKR",
          timezone: res.organization.timezone || "Asia/Karachi",
          default_weight_unit: String(
            res.organization.settings?.default_weight_unit || "kg"
          ),
          bag_standard_weight_kg: String(
            res.organization.settings?.bag_standard_weight_kg || "50"
          ),
        });
      } catch (err) {
        setError(
          err instanceof ApiError
            ? err.message
            : "Failed to load organization details."
        );
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!canEdit) return;
    setError(null);
    setSaving(true);
    try {
      const res = await apiRequest<{ organization: Organization }>(
        "/api/v1/organizations/current",
        {
          method: "PATCH",
          body: {
            name: form.name.trim(),
            legal_name: form.legal_name.trim() || undefined,
            registration_number: form.registration_number.trim() || undefined,
            tax_id: form.tax_id.trim() || undefined,
            contact_email: form.contact_email.trim(),
            contact_phone: form.contact_phone.trim() || undefined,
            address: form.address.trim() || undefined,
            country: form.country.trim(),
            currency: form.currency,
            timezone: form.timezone.trim(),
            settings: {
              default_weight_unit: form.default_weight_unit,
              bag_standard_weight_kg: Number(form.bag_standard_weight_kg) || 50,
            },
          },
        }
      );
      setOrg(res.organization);
      await refreshSession();
      notify("success", "Organization profile and settings saved.");
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Unable to update organization."
      );
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="h-64 animate-pulse rounded-xl border border-slate-200 bg-white" />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Organization Settings
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage company identity, regional configuration, and mill defaults.
          </p>
        </div>
        {org && (
          <StatusBadge
            active={org.status === "active"}
            label={org.status.charAt(0).toUpperCase() + org.status.slice(1)}
          />
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-800"
        >
          {error}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={handleSave}
          className="space-y-5 rounded-xl border border-slate-200 bg-white p-6 shadow-xs lg:col-span-2"
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label
                htmlFor="org-name-set"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Organization Name
              </label>
              <input
                id="org-name-set"
                required
                disabled={!canEdit}
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 disabled:bg-slate-50"
              />
            </div>
            <div>
              <label
                htmlFor="org-legal"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Legal Entity Name
              </label>
              <input
                id="org-legal"
                disabled={!canEdit}
                value={form.legal_name}
                onChange={(e) =>
                  setForm({ ...form, legal_name: e.target.value })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 disabled:bg-slate-50"
              />
            </div>
            <div>
              <label
                htmlFor="org-reg"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Registration Number
              </label>
              <input
                id="org-reg"
                disabled={!canEdit}
                value={form.registration_number}
                onChange={(e) =>
                  setForm({ ...form, registration_number: e.target.value })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 disabled:bg-slate-50"
              />
            </div>
            <div>
              <label
                htmlFor="org-tax"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Tax ID / NTN
              </label>
              <input
                id="org-tax"
                disabled={!canEdit}
                value={form.tax_id}
                onChange={(e) => setForm({ ...form, tax_id: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 disabled:bg-slate-50"
              />
            </div>
            <div>
              <label
                htmlFor="org-email"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Contact Email
              </label>
              <input
                id="org-email"
                type="email"
                required
                disabled={!canEdit}
                value={form.contact_email}
                onChange={(e) =>
                  setForm({ ...form, contact_email: e.target.value })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 disabled:bg-slate-50"
              />
            </div>
            <div>
              <label
                htmlFor="org-phone"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Contact Phone
              </label>
              <input
                id="org-phone"
                disabled={!canEdit}
                value={form.contact_phone}
                onChange={(e) =>
                  setForm({ ...form, contact_phone: e.target.value })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 disabled:bg-slate-50"
              />
            </div>
            <div>
              <label
                htmlFor="org-country"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Country
              </label>
              <input
                id="org-country"
                disabled={!canEdit}
                value={form.country}
                onChange={(e) => setForm({ ...form, country: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 disabled:bg-slate-50"
              />
            </div>
            <div>
              <label
                htmlFor="org-currency"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Currency
              </label>
              <select
                id="org-currency"
                disabled={!canEdit}
                value={form.currency}
                onChange={(e) => setForm({ ...form, currency: e.target.value })}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 disabled:bg-slate-50"
              >
                <option value="PKR">PKR</option>
                <option value="USD">USD</option>
                <option value="AED">AED</option>
                <option value="SAR">SAR</option>
                <option value="EUR">EUR</option>
                <option value="GBP">GBP</option>
              </select>
            </div>
            <div>
              <label
                htmlFor="org-bag"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Standard Feed Bag Weight (kg)
              </label>
              <input
                id="org-bag"
                type="text"
                inputMode="numeric"
                disabled={!canEdit}
                value={form.bag_standard_weight_kg}
                onChange={(e) =>
                  setForm({ ...form, bag_standard_weight_kg: e.target.value })
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 disabled:bg-slate-50"
              />
            </div>
            <div className="sm:col-span-2">
              <label
                htmlFor="org-address"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Head Office Address
              </label>
              <textarea
                id="org-address"
                rows={3}
                disabled={!canEdit}
                value={form.address}
                onChange={(e) => setForm({ ...form, address: e.target.value })}
                className="w-full rounded-lg border border-slate-300 p-3 disabled:bg-slate-50"
              />
            </div>
          </div>

          {canEdit && (
            <div className="flex justify-end border-t border-slate-100 pt-4">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
              >
                <Save className="h-4 w-4" aria-hidden="true" />
                {saving ? "Saving..." : "Save Organization Settings"}
              </button>
            </div>
          )}
        </form>

        <aside className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Building2 className="h-4 w-4 text-emerald-800" aria-hidden="true" />
              Subscription &amp; Account
            </h2>
            <dl className="mt-4 space-y-2.5 text-sm">
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Account ID</dt>
                <dd className="font-mono text-xs text-slate-800">{org?.slug}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Plan</dt>
                <dd className="font-semibold capitalize text-slate-800">
                  {sub?.plan_code === "starter_trial"
                    ? "Standard"
                    : (sub?.plan_code || "Standard").replace(/_/g, " ")}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Branch Limit</dt>
                <dd className="text-slate-800">{sub?.max_branches ?? 10}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">User Limit</dt>
                <dd className="text-slate-800">{sub?.max_users ?? 50}</dd>
              </div>
            </dl>
            <p className="mt-4 rounded-lg bg-emerald-50 p-3 text-xs text-emerald-900">
              Manage plan upgrades, usage limits, and downloadable PDF invoices in{" "}
              <Link href="/admin/billing" className="font-semibold underline">
                Subscription &amp; Billing
              </Link>
              .
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
