"use client";

import React, { useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Building2, CheckCircle2, Eye, EyeOff } from "lucide-react";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { SessionData } from "@/lib/types";
import { useToast } from "@/components/ToastProvider";

interface RegisterResponse extends SessionData {
  access_token: string;
  refresh_token?: string;
}

type FormState = {
  organization_name: string;
  legal_name: string;
  registration_number: string;
  country: string;
  currency: string;
  timezone: string;
  owner_full_name: string;
  owner_email: string;
  owner_phone: string;
  password: string;
  confirm_password: string;
};

type FieldName = keyof FormState;
type FormErrors = Partial<Record<FieldName, string>>;

const ALLOWED_CURRENCIES = ["PKR", "USD", "AED", "SAR", "GBP", "EUR"];

const BUSINESS_NAME_RE = /^[\p{L}\p{N}_ .,&'()/-]{2,200}$/u;
const PERSON_NAME_RE = /^\p{L}+(?:[ .'-]\p{L}+)*\.?$/u;
const REG_NUMBER_RE = /^[A-Za-z0-9][A-Za-z0-9 /-]{1,99}$/;
const COUNTRY_RE = /^\p{L}+(?:[ .'-]\p{L}+)*$/u;
const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$/;

function validatePhone(value: string): string | null {
  const raw = value.replace(/[ \-().]/g, "");
  if (!raw) return "Phone number is required.";
  const normalized = raw.startsWith("0092") ? `+${raw.slice(2)}` : raw;
  if (normalized.startsWith("+92")) {
    return /^\+923\d{9}$/.test(normalized)
      ? null
      : "Enter a valid Pakistani mobile number, e.g. +92-300-1234567.";
  }
  if (normalized.startsWith("+")) {
    return /^\+[1-9]\d{7,14}$/.test(normalized)
      ? null
      : "Enter a valid international number, e.g. +971501234567.";
  }
  return /^03\d{9}$/.test(normalized)
    ? null
    : "Enter a valid phone number, e.g. 0300-1234567 or +92-300-1234567.";
}

function validateField(name: FieldName, form: FormState): string | null {
  const value = form[name].trim();
  switch (name) {
    case "organization_name":
      if (!value) return "Organization name is required.";
      if (value.length < 2) return "Organization name must be at least 2 characters.";
      if (!BUSINESS_NAME_RE.test(value) || !/\p{L}/u.test(value))
        return "Use letters, numbers, spaces and . , & ' - ( ) / only, with at least one letter.";
      return null;
    case "legal_name":
      if (!value) return null;
      if (!BUSINESS_NAME_RE.test(value) || !/\p{L}/u.test(value))
        return "Use letters, numbers, spaces and . , & ' - ( ) / only, with at least one letter.";
      return null;
    case "registration_number":
      if (!value) return null;
      return REG_NUMBER_RE.test(value)
        ? null
        : "Use letters, numbers, spaces, hyphens and slashes only (2–100 characters).";
    case "country":
      if (!value) return "Country is required.";
      return value.length >= 2 && COUNTRY_RE.test(value)
        ? null
        : "Country must contain letters only.";
    case "currency":
      if (!value) return "Base currency is required.";
      return ALLOWED_CURRENCIES.includes(value) ? null : "Select a supported currency.";
    case "owner_full_name":
      if (!value) return "Owner full name is required.";
      if (value.length < 2) return "Full name must be at least 2 characters.";
      return PERSON_NAME_RE.test(value)
        ? null
        : "Full name may contain only letters, spaces, apostrophes, hyphens and periods.";
    case "owner_email":
      if (!value) return "Work email is required.";
      return EMAIL_RE.test(value) && value.length <= 254
        ? null
        : "Enter a valid email address, e.g. owner@company.com.";
    case "owner_phone":
      return validatePhone(value);
    case "password": {
      const pwd = form.password;
      if (!pwd) return "Password is required.";
      if (pwd.length < 8) return "Password must be at least 8 characters.";
      if (pwd.length > 128) return "Password must be 128 characters or fewer.";
      if (!/[A-Za-z]/.test(pwd) || !/\d/.test(pwd))
        return "Password must contain at least one letter and one number.";
      return null;
    }
    case "confirm_password":
      if (!form.confirm_password) return "Please confirm your password.";
      return form.confirm_password === form.password ? null : "Passwords do not match.";
    default:
      return null;
  }
}

const FIELD_ORDER: FieldName[] = [
  "organization_name",
  "legal_name",
  "registration_number",
  "country",
  "currency",
  "owner_full_name",
  "owner_phone",
  "owner_email",
  "password",
  "confirm_password",
];

const FIELD_IDS: Record<FieldName, string> = {
  organization_name: "org-name",
  legal_name: "legal-name",
  registration_number: "reg-num",
  country: "country",
  currency: "currency",
  timezone: "timezone",
  owner_full_name: "owner-name",
  owner_email: "owner-email",
  owner_phone: "owner-phone",
  password: "owner-password",
  confirm_password: "owner-confirm-password",
};

function validateAll(form: FormState): FormErrors {
  const errors: FormErrors = {};
  for (const name of FIELD_ORDER) {
    const msg = validateField(name, form);
    if (msg) errors[name] = msg;
  }
  return errors;
}

function inputClass(hasError: boolean, extra = "") {
  return `min-h-12 w-full rounded-lg border px-3 ${
    hasError
      ? "border-red-500 bg-red-50/40 focus:border-red-600"
      : "border-slate-300"
  } ${extra}`;
}

function FieldError({ id, message }: { id: string; message?: string }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="mt-1 text-xs font-medium text-red-700">
      {message}
    </p>
  );
}

export default function RegisterOrganizationPage() {
  const router = useRouter();
  const { establishSession } = useAuth();
  const { notify } = useToast();
  const formRef = useRef<HTMLFormElement>(null);

  const [form, setForm] = useState<FormState>({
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
    confirm_password: "",
  });
  const [touched, setTouched] = useState<Partial<Record<FieldName, boolean>>>({});
  const [serverErrors, setServerErrors] = useState<FormErrors>({});
  const [attempted, setAttempted] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const clientErrors = useMemo(() => validateAll(form), [form]);
  const hasErrors = Object.keys(clientErrors).length > 0;

  // Errors are shown once the field was touched (blur) or a submit was attempted,
  // and disappear automatically as soon as the value becomes valid.
  const visibleError = (name: FieldName): string | undefined => {
    if (!touched[name] && !attempted) return undefined;
    return clientErrors[name] || serverErrors[name];
  };

  const setField = (name: FieldName, value: string) => {
    setForm((prev) => ({ ...prev, [name]: value }));
    setServerErrors((prev) => {
      if (!prev[name]) return prev;
      const next = { ...prev };
      delete next[name];
      return next;
    });
    if (error) setError(null);
  };

  const blurField = (name: FieldName) =>
    setTouched((prev) => (prev[name] ? prev : { ...prev, [name]: true }));

  const fieldProps = (name: FieldName) => {
    const msg = visibleError(name);
    return {
      id: FIELD_IDS[name],
      name,
      value: form[name],
      onChange: (
        e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>
      ) => setField(name, e.target.value),
      onBlur: () => blurField(name),
      "aria-invalid": msg ? true : undefined,
      "aria-describedby": msg ? `${FIELD_IDS[name]}-error` : undefined,
    };
  };

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting || success) return;
    setError(null);
    setAttempted(true);

    const errors = validateAll(form);
    const firstInvalid = FIELD_ORDER.find((n) => errors[n]);
    if (firstInvalid) {
      formRef.current
        ?.querySelector<HTMLElement>(`#${FIELD_IDS[firstInvalid]}`)
        ?.focus();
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
          owner_phone: form.owner_phone.trim(),
          password: form.password,
        },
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
      const message = `Organization "${res.organization.name}" was created successfully. Redirecting to your dashboard...`;
      setSuccess(message);
      notify("success", `Organization "${res.organization.name}" created.`);
      window.setTimeout(() => router.replace("/admin"), 1200);
    } catch (err) {
      if (err instanceof ApiError) {
        const fieldErrs: FormErrors = {};
        const knownFields = Object.keys(FIELD_IDS) as FieldName[];
        for (const d of err.details ?? []) {
          const key = (d.field === "owner_password" ? "password" : d.field) as FieldName;
          if (knownFields.includes(key) && !fieldErrs[key]) fieldErrs[key] = d.message;
        }
        if (Object.keys(fieldErrs).length > 0) {
          setServerErrors(fieldErrs);
          setError("Please correct the highlighted fields and try again.");
        } else if (err.status === 409) {
          setServerErrors({ owner_email: err.message });
          setError(err.message);
        } else {
          setError(err.message);
        }
      } else {
        setError("Organization registration failed. Please check your entries.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  const blocked = submitting || Boolean(success) || (attempted && hasErrors);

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
            Set up your company account and administrator profile to get started.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
          {success && (
            <div
              role="status"
              className="mb-5 flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-900"
            >
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              {success}
            </div>
          )}
          {error && (
            <div
              role="alert"
              className="mb-5 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-800"
            >
              {error}
            </div>
          )}

          <form
            ref={formRef}
            onSubmit={handleSubmit}
            noValidate
            className="space-y-6"
          >
            <fieldset className="space-y-4" disabled={Boolean(success)}>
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
                    {...fieldProps("organization_name")}
                    required
                    maxLength={160}
                    placeholder="Indus Agro Feed Mills Ltd."
                    className={inputClass(Boolean(visibleError("organization_name")))}
                  />
                  <FieldError id="org-name-error" message={visibleError("organization_name")} />
                </div>
                <div>
                  <label
                    htmlFor="legal-name"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Legal Entity Name
                  </label>
                  <input
                    {...fieldProps("legal_name")}
                    maxLength={200}
                    placeholder="Indus Agro Feed Mills (Pvt.) Ltd."
                    className={inputClass(Boolean(visibleError("legal_name")))}
                  />
                  <FieldError id="legal-name-error" message={visibleError("legal_name")} />
                </div>
                <div>
                  <label
                    htmlFor="reg-num"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Registration / NTN Number
                  </label>
                  <input
                    {...fieldProps("registration_number")}
                    maxLength={100}
                    placeholder="REG-2026-0041"
                    className={inputClass(Boolean(visibleError("registration_number")))}
                  />
                  <FieldError id="reg-num-error" message={visibleError("registration_number")} />
                </div>
                <div>
                  <label
                    htmlFor="country"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Country <span className="text-red-600">*</span>
                  </label>
                  <input
                    {...fieldProps("country")}
                    required
                    maxLength={80}
                    className={inputClass(Boolean(visibleError("country")))}
                  />
                  <FieldError id="country-error" message={visibleError("country")} />
                </div>
                <div>
                  <label
                    htmlFor="currency"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Base Currency <span className="text-red-600">*</span>
                  </label>
                  <select
                    {...fieldProps("currency")}
                    required
                    className={inputClass(Boolean(visibleError("currency")), "bg-white")}
                  >
                    <option value="PKR">PKR — Pakistani Rupee</option>
                    <option value="USD">USD — US Dollar</option>
                    <option value="AED">AED — UAE Dirham</option>
                    <option value="SAR">SAR — Saudi Riyal</option>
                    <option value="GBP">GBP — British Pound</option>
                    <option value="EUR">EUR — Euro</option>
                  </select>
                  <FieldError id="currency-error" message={visibleError("currency")} />
                </div>
              </div>
            </fieldset>

            <fieldset
              className="space-y-4 border-t border-slate-200 pt-5"
              disabled={Boolean(success)}
            >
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
                    {...fieldProps("owner_full_name")}
                    required
                    maxLength={160}
                    autoComplete="name"
                    placeholder="Tariq Mahmood"
                    className={inputClass(Boolean(visibleError("owner_full_name")))}
                  />
                  <FieldError id="owner-name-error" message={visibleError("owner_full_name")} />
                </div>
                <div>
                  <label
                    htmlFor="owner-phone"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Phone Number <span className="text-red-600">*</span>
                  </label>
                  <input
                    {...fieldProps("owner_phone")}
                    required
                    type="tel"
                    inputMode="tel"
                    maxLength={50}
                    autoComplete="tel"
                    placeholder="+92-300-1234567"
                    className={inputClass(Boolean(visibleError("owner_phone")))}
                  />
                  <FieldError id="owner-phone-error" message={visibleError("owner_phone")} />
                </div>
                <div className="sm:col-span-2">
                  <label
                    htmlFor="owner-email"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Owner Work Email <span className="text-red-600">*</span>
                  </label>
                  <input
                    {...fieldProps("owner_email")}
                    required
                    type="email"
                    maxLength={254}
                    autoComplete="email"
                    autoCorrect="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    placeholder="owner@indusfeeds.com"
                    className={inputClass(Boolean(visibleError("owner_email")))}
                  />
                  <FieldError id="owner-email-error" message={visibleError("owner_email")} />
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
                      {...fieldProps("password")}
                      type={showPassword ? "text" : "password"}
                      required
                      maxLength={128}
                      autoComplete="new-password"
                      className={inputClass(Boolean(visibleError("password")), "pl-3 pr-11")}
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
                  {visibleError("password") ? (
                    <FieldError id="owner-password-error" message={visibleError("password")} />
                  ) : (
                    <p className="mt-1 text-xs text-slate-500">
                      Minimum 8 characters with at least one letter and one number.
                    </p>
                  )}
                </div>
                <div>
                  <label
                    htmlFor="owner-confirm-password"
                    className="mb-1.5 block text-sm font-medium text-slate-700"
                  >
                    Confirm Password <span className="text-red-600">*</span>
                  </label>
                  <div className="relative">
                    <input
                      {...fieldProps("confirm_password")}
                      type={showConfirm ? "text" : "password"}
                      required
                      maxLength={128}
                      autoComplete="new-password"
                      className={inputClass(Boolean(visibleError("confirm_password")), "pl-3 pr-11")}
                    />
                    <button
                      type="button"
                      aria-pressed={showConfirm}
                      aria-label={showConfirm ? "Hide confirm password" : "Show confirm password"}
                      onClick={() => setShowConfirm((v) => !v)}
                      className="absolute right-2 top-2 flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100"
                    >
                      {showConfirm ? (
                        <EyeOff className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <Eye className="h-4 w-4" aria-hidden="true" />
                      )}
                    </button>
                  </div>
                  <FieldError
                    id="owner-confirm-password-error"
                    message={visibleError("confirm_password")}
                  />
                </div>
              </div>
            </fieldset>

            <button
              type="submit"
              disabled={blocked}
              className="min-h-12 w-full rounded-lg bg-emerald-800 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-900 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting
                ? "Creating Organization..."
                : success
                  ? "Organization Created"
                  : "Create Organization"}
            </button>
            {attempted && hasErrors && !success && (
              <p role="status" className="-mt-3 text-center text-xs text-red-700">
                Fix the highlighted fields to continue.
              </p>
            )}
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
