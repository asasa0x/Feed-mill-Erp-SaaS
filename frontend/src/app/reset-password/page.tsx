"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, EyeOff, KeyRound } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useToast } from "@/components/ToastProvider";

export default function ResetPasswordPage() {
  const router = useRouter();
  const { notify } = useToast();
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await apiRequest("/api/v1/auth/reset-password", {
        method: "POST",
        skipAuth: true,
        body: { token: token.trim(), new_password: newPassword },
      });
      notify("success", "Password updated. You can now sign in.");
      router.replace("/login");
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Password reset failed."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-dvh flex-col justify-center bg-slate-100 px-4 py-10">
      <div className="mx-auto w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="mb-4 flex items-center gap-2">
          <KeyRound className="h-5 w-5 text-emerald-800" aria-hidden="true" />
          <h1 className="text-lg font-semibold text-slate-900">
            Set a New Password
          </h1>
        </div>
        {error && (
          <div
            role="alert"
            className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          >
            {error}
          </div>
        )}
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="reset-token"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Recovery Token
            </label>
            <input
              id="reset-token"
              name="token"
              required
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="min-h-12 w-full rounded-lg border border-slate-300 px-3"
            />
          </div>
          <div>
            <label
              htmlFor="new-password"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              New Password
            </label>
            <div className="relative">
              <input
                id="new-password"
                name="new_password"
                type={showNewPassword ? "text" : "password"}
                required
                minLength={8}
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="min-h-12 w-full rounded-lg border border-slate-300 pl-3 pr-11"
              />
              <button
                type="button"
                aria-pressed={showNewPassword}
                aria-label={showNewPassword ? "Hide password" : "Show password"}
                onClick={() => setShowNewPassword((v) => !v)}
                className="absolute right-2 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-800"
              >
                {showNewPassword ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Minimum 8 characters including letters and numbers.
            </p>
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="min-h-12 w-full rounded-lg bg-emerald-800 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
          >
            {submitting ? "Updating..." : "Update Password"}
          </button>
        </form>
        <div className="mt-5 text-center text-sm">
          <Link href="/login" className="font-semibold text-emerald-800 hover:underline">
            Return to Sign In
          </Link>
        </div>
      </div>
    </div>
  );
}
