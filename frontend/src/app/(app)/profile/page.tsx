"use client";

import React, { useState } from "react";
import { Save, Shield, UserCircle } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { useToast } from "@/components/ToastProvider";

export default function ProfileSettingsPage() {
  const { session, refreshSession } = useAuth();
  const { notify } = useToast();

  const [fullName, setFullName] = useState(session?.user.full_name || "");
  const [phone, setPhone] = useState(session?.user.phone || "");
  const [jobTitle, setJobTitle] = useState(session?.user.job_title || "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!session) return null;

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      await apiRequest("/api/v1/auth/profile", {
        method: "PATCH",
        body: {
          full_name: fullName.trim(),
          phone: phone.trim() || undefined,
          job_title: jobTitle.trim() || undefined,
        },
      });
      await refreshSession();
      notify("success", "Profile settings updated.");
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to update profile."
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Profile Settings
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Update your personal details and review your active organization role
          and permissions.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          {error}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={handleSave}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-xs lg:col-span-2"
        >
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <UserCircle className="h-5 w-5 text-emerald-800" aria-hidden="true" />
            Personal Information
          </h2>
          <div>
            <label
              htmlFor="prof-email"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Work Email
            </label>
            <input
              id="prof-email"
              type="email"
              disabled
              value={session.user.email}
              className="min-h-11 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 text-slate-500"
            />
          </div>
          <div>
            <label
              htmlFor="prof-name"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Full Name
            </label>
            <input
              id="prof-name"
              required
              minLength={2}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
            />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="prof-phone"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Phone
              </label>
              <input
                id="prof-phone"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
            <div>
              <label
                htmlFor="prof-title"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Job Title
              </label>
              <input
                id="prof-title"
                value={jobTitle}
                onChange={(e) => setJobTitle(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3"
              />
            </div>
          </div>
          <div className="flex justify-end pt-2">
            <button
              type="submit"
              disabled={saving}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
            >
              <Save className="h-4 w-4" aria-hidden="true" />
              {saving ? "Saving..." : "Save Profile"}
            </button>
          </div>
        </form>

        <aside className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <Shield className="h-4 w-4 text-emerald-800" aria-hidden="true" />
            Access Summary
          </h2>
          <dl className="mt-4 space-y-3 text-sm">
            <div>
              <dt className="text-xs font-semibold uppercase text-slate-500">
                Organization
              </dt>
              <dd className="font-medium text-slate-900">
                {session.organization.name}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase text-slate-500">
                Module &amp; Role
              </dt>
              <dd className="font-medium text-slate-900">
                {session.user.role?.name} ({session.module})
              </dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase text-slate-500">
                Authorization Scope
              </dt>
              <dd className="capitalize text-slate-800">
                {session.scope_level}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase text-slate-500">
                Granted Permissions ({session.permissions.length})
              </dt>
              <dd className="mt-1.5 flex flex-wrap gap-1">
                {session.permissions.map((code) => (
                  <span
                    key={code}
                    className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-700"
                  >
                    {code}
                  </span>
                ))}
              </dd>
            </div>
          </dl>
        </aside>
      </div>
    </div>
  );
}
