"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Building2, Eye, EyeOff, KeyRound, Lock, Mail } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { SessionData } from "@/lib/types";
import { useToast } from "@/components/ToastProvider";

interface LoginResponse extends SessionData {
  access_token: string;
  refresh_token?: string;
  token_type: string;
  expires_in: number;
}

export default function LoginPage() {
  const router = useRouter();
  const { establishSession } = useAuth();
  const { notify } = useToast();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [showForgot, setShowForgot] = useState(false);
  const [forgotEmail, setForgotEmail] = useState("");
  const [forgotStatus, setForgotStatus] = useState<string | null>(null);
  const [forgotBusy, setForgotBusy] = useState(false);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError("Please enter both your email address and password.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await apiRequest<LoginResponse>("/api/v1/auth/login", {
        method: "POST",
        skipAuth: true,
        body: { email: email.trim(), password },
      });
      establishSession(
        res.access_token,
        {
          user: res.user,
          organization: res.organization,
          module: res.module,
          scope_level: res.scope_level,
          permissions: res.permissions,
        },
        res.refresh_token
      );
      notify("success", `Welcome back, ${res.user.full_name}`);
      router.replace(res.module === "accountant" ? "/accountant" : "/admin");
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to sign in. Please try again.";
      setError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleForgotSubmit(e: React.FormEvent) {
    e.preventDefault();
    setForgotStatus(null);
    if (!forgotEmail.trim()) return;
    setForgotBusy(true);
    try {
      const res = await apiRequest<{ message: string }>(
        "/api/v1/auth/forgot-password",
        {
          method: "POST",
          skipAuth: true,
          body: {
            email: forgotEmail.trim(),
            redirect_url:
              typeof window !== "undefined"
                ? `${window.location.origin}/reset-password`
                : undefined,
          },
        }
      );
      setForgotStatus(res.message);
      notify("info", "Password reset instructions requested.");
    } catch (err) {
      setForgotStatus(
        err instanceof ApiError ? err.message : "Unable to process request."
      );
    } finally {
      setForgotBusy(false);
    }
  }

  return (
    <div className="flex min-h-dvh flex-col justify-center bg-slate-100 px-4 py-10 sm:px-6">
      <div className="mx-auto w-full max-w-md">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-emerald-800 text-white shadow-sm">
            <Building2 className="h-6 w-6" aria-hidden="true" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            FeedMill ERP
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Feed Mill Operations &amp; Accounting Platform
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
          {!showForgot ? (
            <>
              <h2 className="text-lg font-semibold text-slate-900">
                Sign in to your organization
              </h2>
              <p className="mt-1 text-sm text-slate-500">
                Enter your work email and password to continue.
              </p>

              {error && (
                <div
                  role="alert"
                  className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-800"
                >
                  {error}
                </div>
              )}

              <form onSubmit={handleLogin} className="mt-5 space-y-4" noValidate>
                <div>
                  <label
                    htmlFor="login-email"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Work Email <span aria-hidden="true" className="text-red-600">*</span>
                  </label>
                  <div className="relative">
                    <Mail
                      className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-400"
                      aria-hidden="true"
                    />
                    <input
                      id="login-email"
                      name="email"
                      type="email"
                      required
                      autoComplete="username"
                      autoCorrect="off"
                      autoCapitalize="none"
                      spellCheck={false}
                      value={email}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        if (error) setError(null);
                      }}
                      placeholder="owner@yourfeedmill.com"
                      className="min-h-12 w-full rounded-lg border border-slate-300 bg-white pl-10 pr-3 text-slate-900 placeholder:text-slate-400 focus:border-emerald-700"
                    />
                  </div>
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between">
                    <label
                      htmlFor="login-password"
                      className="block text-sm font-medium text-slate-700"
                    >
                      Password <span aria-hidden="true" className="text-red-600">*</span>
                    </label>
                    <button
                      type="button"
                      onClick={() => {
                        setForgotEmail(email);
                        setShowForgot(true);
                      }}
                      className="text-xs font-semibold text-emerald-800 hover:underline"
                    >
                      Forgot password?
                    </button>
                  </div>
                  <div className="relative">
                    <Lock
                      className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-400"
                      aria-hidden="true"
                    />
                    <input
                      id="login-password"
                      name="password"
                      type={showPassword ? "text" : "password"}
                      required
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => {
                        setPassword(e.target.value);
                        if (error) setError(null);
                      }}
                      placeholder="Enter your password"
                      className="min-h-12 w-full rounded-lg border border-slate-300 bg-white pl-10 pr-12 text-slate-900 placeholder:text-slate-400 focus:border-emerald-700"
                    />
                    <button
                      type="button"
                      aria-pressed={showPassword}
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      onClick={() => setShowPassword((v) => !v)}
                      className="absolute right-2 top-2 flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                    >
                      {showPassword ? (
                        <EyeOff className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <Eye className="h-4 w-4" aria-hidden="true" />
                      )}
                    </button>
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  className="min-h-12 w-full rounded-lg bg-emerald-800 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-900 disabled:opacity-60"
                >
                  {submitting ? "Signing in..." : "Sign In"}
                </button>
              </form>

              <div className="mt-6 border-t border-slate-200 pt-5 text-center text-sm text-slate-600">
                New feed mill organization?{" "}
                <Link
                  href="/register"
                  className="font-semibold text-emerald-800 hover:underline"
                >
                  Register organization
                </Link>
              </div>
            </>
          ) : (
            <>
              <div className="flex items-center gap-2">
                <KeyRound className="h-5 w-5 text-emerald-800" aria-hidden="true" />
                <h2 className="text-lg font-semibold text-slate-900">
                  Reset your password
                </h2>
              </div>
              <p className="mt-1 text-sm text-slate-500">
                Enter your work email to receive password reset instructions.
              </p>

              {forgotStatus && (
                <div
                  role="status"
                  className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900"
                >
                  {forgotStatus}
                </div>
              )}

              <form onSubmit={handleForgotSubmit} className="mt-5 space-y-4">
                <div>
                  <label
                    htmlFor="forgot-email"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Work Email
                  </label>
                  <input
                    id="forgot-email"
                    name="email"
                    type="email"
                    required
                    autoComplete="email"
                    autoCorrect="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    value={forgotEmail}
                    onChange={(e) => setForgotEmail(e.target.value)}
                    className="min-h-12 w-full rounded-lg border border-slate-300 bg-white px-3 text-slate-900"
                  />
                </div>
                <button
                  type="submit"
                  disabled={forgotBusy}
                  className="min-h-12 w-full rounded-lg bg-emerald-800 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-900 disabled:opacity-60"
                >
                  {forgotBusy ? "Sending..." : "Send Reset Instructions"}
                </button>
                <div className="flex items-center justify-between text-xs">
                  <button
                    type="button"
                    onClick={() => setShowForgot(false)}
                    className="font-semibold text-slate-600 hover:underline"
                  >
                    Back to Sign In
                  </button>
                  <Link
                    href="/reset-password"
                    className="font-semibold text-emerald-800 hover:underline"
                  >
                    Have a reset token?
                  </Link>
                </div>
              </form>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
