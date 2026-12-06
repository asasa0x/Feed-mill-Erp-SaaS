"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Building2, Eye, EyeOff } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { SessionData } from "@/lib/types";
import { useToast } from "@/components/ToastProvider";

interface RegisterResponse extends SessionData {
  access_token: string;
}

export default function RegisterOrganizationPage() {
  const router = useRouter();
  const { establishSession } = useAuth();
  const { notify } = useToast();

  const [form, setForm] = useState({
    organization_name: "",
    legal_name: "",
    registration_number: "",
    country: "Pakistan",
    currency: "PKR",
    timezone: "Asia/Karachi",
    owner_full_name: "",
    owner_email: "",
    owner_phone: "",
    password: "",
  });
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (form.organization_name.trim().length < 2) {
      setError("Organization name must be at least 2 characters.");
      return;
    }
    if (form.password.length < 8) {
      setError("Password must be at least 8 characters with a letter and a number.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await apiRequest<RegisterResponse>("/api/v1/auth/register", {
        method: "POST",
        skipAuth: true,
        body: {
          organization_name: form.organization_name.trim(),
          legal_name: form.legal_name.trim() || undefined,
          registration_number: form.registration_number.trim() || undefined,
          country: form.country.trim(),
          currency: form.currency.trim(),
          timezone: form.timezone.trim(),
          owner_full_name: form.owner_full_name.trim(),
          owner_email: form.owner_email.trim(),
          owner_phone: form.owner_phone.trim() || undefined,
          password: form.password,
        },
      });
      establishSession(res.access_token, {
        user: res.user,
        organization: res.organization,
        module: res.module,
        scope_level: res.scope_level,
        permissions: res.permissions,
      });
      notify("success", `Organization "${res.organization.name}" created.`);
      router.replace("/admin");
    } catch (err) {
      if (err instanceof ApiError) {
        const detailMsg = err.details?.[0]?.message;
        setError(detailMsg ? `${err.message} (${detailMsg})` : err.message);
      } else {
        setError("Organization registration failed. Please check your entries.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-dvh flex-col justify-center bg-slate-100 px-4 py-10 sm:px-6">
      <div className="mx-auto w-full max-w-2xl">
        <div className="mb-6 text-center">
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-emerald-800 text-white shadow-sm">
            <Building2 className="h-6 w-6" aria-hidden="true" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Register Your Feed Mill Organization
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Create an isolated tenant workspace with Company Owner access and
            default RBAC roles.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
          {error && (
            <div
              role="alert"
              className="mb-5 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-800"
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-6">
            <fieldset className="space-y-4">
              <legend className="text-sm font-semibold uppercase tracking-wider text-slate-500">
                Organization Information
              </legend>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <label
                    htmlFor="org-name"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Organization Name <span className="text-red-600">*</span>
                  </label>
                  <input
                    id="org-name"
                    name="organization_name"
                    required
                    minLength={2}
                    value={form.organization_name}
                    onChange={(e) =>
                      setForm({ ...form, organization_name: e.target.value })
                    }
                    placeholder="Indus Agro Feed Mills Ltd."
                    className="min-h-12 w-full rounded-lg border border-slate-300 px-3"
                  />
                </div>
                <div>
                  <label
                    htmlFor="legal-name"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Legal Entity Name
                  </label>
                  <input
                    id="legal-name"
                    name="legal_name"
                    value={form.legal_name}
                    onChange={(e) =>
                      setForm({ ...form, legal_name: e.target.value })
                    }
                    placeholder="Indus Agro Feed Mills (Pvt.) Ltd."
                    className="min-h-12 w-full rounded-lg border border-slate-300 px-3"
                  />
                </div>
                <div>
                  <label
                    htmlFor="reg-num"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Registration / NTN Number
                  </label>
                  <input
                    id="reg-num"
                    name="registration_number"
                    value={form.registration_number}
                    onChange={(e) =>
                      setForm({ ...form, registration_number: e.target.value })
                    }
                    placeholder="REG-2026-0041"
                    className="min-h-12 w-full rounded-lg border border-slate-300 px-3"
                  />
                </div>
                <div>
                  <label
                    htmlFor="country"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Country
                  </label>
                  <input
                    id="country"
                    name="country"
                    value={form.country}
                    onChange={(e) =>
                      setForm({ ...form, country: e.target.value })
                    }
                    className="min-h-12 w-full rounded-lg border border-slate-300 px-3"
                  />
                </div>
                <div>
                  <label
                    htmlFor="currency"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Base Currency
                  </label>
                  <select
                    id="currency"
                    name="currency"
                    value={form.currency}
                    onChange={(e) =>
                      setForm({ ...form, currency: e.target.value })
                    }
                    className="min-h-12 w-full rounded-lg border border-slate-300 bg-white px-3"
                  >
                    <option value="PKR">PKR — Pakistani Rupee</option>
                    <option value="USD">USD — US Dollar</option>
                    <option value="AED">AED — UAE Dirham</option>
                    <option value="SAR">SAR — Saudi Riyal</option>
                    <option value="GBP">GBP — British Pound</option>
                    <option value="EUR">EUR — Euro</option>
                  </select>
                </div>
              </div>
            </fieldset>

            <fieldset className="space-y-4 border-t border-slate-200 pt-5">
              <legend className="text-sm font-semibold uppercase tracking-wider text-slate-500">
                Company Owner Account
              </legend>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="owner-name"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Owner Full Name <span className="text-red-600">*</span>
                  </label>
                  <input
                    id="owner-name"
                    name="owner_full_name"
                    required
                    autoComplete="name"
                    value={form.owner_full_name}
                    onChange={(e) =>
                      setForm({ ...form, owner_full_name: e.target.value })
                    }
                    placeholder="Tariq Mahmood"
                    className="min-h-12 w-full rounded-lg border border-slate-300 px-3"
                  />
                </div>
                <div>
                  <label
                    htmlFor="owner-phone"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Phone Number
                  </label>
                  <input
                    id="owner-phone"
                    name="owner_phone"
                    type="tel"
                    autoComplete="tel"
                    value={form.owner_phone}
                    onChange={(e) =>
                      setForm({ ...form, owner_phone: e.target.value })
                    }
                    placeholder="+92-300-1234567"
                    className="min-h-12 w-full rounded-lg border border-slate-300 px-3"
                  />
                </div>
                <div>
                  <label
                    htmlFor="owner-email"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Owner Work Email <span className="text-red-600">*</span>
                  </label>
                  <input
                    id="owner-email"
                    name="owner_email"
                    type="email"
                    required
                    autoComplete="email"
                    autoCorrect="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    value={form.owner_email}
                    onChange={(e) =>
                      setForm({ ...form, owner_email: e.target.value })
                    }
                    placeholder="owner@indusfeeds.com"
                    className="min-h-12 w-full rounded-lg border border-slate-300 px-3"
                  />
                </div>
                <div>
                  <label
                    htmlFor="owner-password"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Password <span className="text-red-600">*</span>
                  </label>
                  <div className="relative">
                    <input
                      id="owner-password"
                      name="password"
                      type={showPassword ? "text" : "password"}
                      required
                      minLength={8}
                      autoComplete="new-password"
                      aria-describedby="reg-pwd-hint"
                      value={form.password}
                      onChange={(e) =>
                        setForm({ ...form, password: e.target.value })
                      }
                      className="min-h-12 w-full rounded-lg border border-slate-300 pl-3 pr-11"
                    />
                    <button
                      type="button"
                      aria-pressed={showPassword}
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      onClick={() => setShowPassword((v) => !v)}
                      className="absolute right-2 top-2 flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100"
                    >
                      {showPassword ? (
                        <EyeOff className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <Eye className="h-4 w-4" aria-hidden="true" />
                      )}
                    </button>
                  </div>
                  <p id="reg-pwd-hint" className="mt-1 text-xs text-slate-500">
                    Minimum 8 characters with at least one letter and one number.
                  </p>
                </div>
              </div>
            </fieldset>

            <button
              type="submit"
              disabled={submitting}
              className="min-h-12 w-full rounded-lg bg-emerald-800 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-900 disabled:opacity-60"
            >
              {submitting ? "Creating Organization..." : "Create Organization Workspace"}
            </button>
          </form>

          <div className="mt-6 border-t border-slate-200 pt-4 text-center text-sm text-slate-600">
            Already registered?{" "}
            <Link
              href="/login"
              className="font-semibold text-emerald-800 hover:underline"
            >
              Sign in here
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
