"use client";

import React from "react";
import type { CashBankAccount, InvoiceLineItem, PaymentRecord } from "@/lib/accounting-types";

export interface InvoiceOrganizationInfo {
  name: string;
  legal_name: string | null;
  registration_number?: string | null;
  tax_id: string | null;
  address: string | null;
  contact_email: string | null;
  contact_phone?: string | null;
  currency: string;
}

export interface InvoiceBranchInfo {
  id: string;
  name: string;
  code: string;
}

export interface StyledInvoiceDocumentProps {
  documentTitle: string;
  brandName: string;
  billedByLines: string[];
  billedToLines: string[];
  metaRows: Array<{ label: string; value: string }>;
  items: InvoiceLineItem[];
  currency: string;
  subtotal: string | number;
  discountAmount?: string | number;
  taxAmount?: string | number;
  totalAmount: string | number;
  paidAmount?: string | number;
  balanceDue?: string | number;
  status: string;
  bankAccount?: CashBankAccount | null;
  branch?: InvoiceBranchInfo | null;
  payments?: PaymentRecord[];
}

const ONES = [
  "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
  "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
  "Seventeen", "Eighteen", "Nineteen",
];
const TENS = [
  "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety",
];

function intToWords(n: number): string {
  if (n === 0) return "Zero";
  const under1000 = (num: number): string => {
    const out: string[] = [];
    if (num >= 100) {
      out.push(`${ONES[Math.floor(num / 100)]} Hundred`);
      num %= 100;
    }
    if (num >= 20) {
      const t = TENS[Math.floor(num / 10)];
      const o = ONES[num % 10];
      out.push(`${t} ${o}`.trim());
    } else if (num > 0) {
      out.push(ONES[num]);
    }
    return out.join(" ");
  };

  const scales: Array<[number, string]> = [
    [1_000_000_000, "Billion"],
    [1_000_000, "Million"],
    [1_000, "Thousand"],
    [1, ""],
  ];
  let rem = n;
  const parts: string[] = [];
  for (const [div, label] of scales) {
    const chunk = Math.floor(rem / div);
    rem %= div;
    if (chunk > 0) {
      parts.push(`${under1000(chunk)} ${label}`.trim());
    }
  }
  return parts.join(" ");
}

export function amountToWords(amount: string | number, currency = "PKR"): string {
  const num = Math.abs(Number(amount || 0));
  if (!Number.isFinite(num)) return "";
  const whole = Math.floor(num);
  const frac = Math.round((num - whole) * 100);
  const cur = (currency || "PKR").trim().toUpperCase();
  const names: Record<string, [string, string]> = {
    PKR: ["Rupees", "Paisa"],
    INR: ["Rupees", "Paise"],
    USD: ["Dollars", "Cents"],
    EUR: ["Euros", "Cents"],
    GBP: ["Pounds", "Pence"],
    AED: ["Dirhams", "Fils"],
    SAR: ["Riyals", "Halalas"],
  };
  const [major, minor] = names[cur] || [cur, "Cents"];
  const wholeWords = intToWords(whole);
  if (frac > 0) {
    return `${major} ${wholeWords} And ${intToWords(frac)} ${minor} Only`;
  }
  return `${major} ${wholeWords} Only`;
}

function getOrgInitials(name: string): string {
  const words = (name || "FM")
    .replace(/-/g, " ")
    .split(/\s+/)
    .filter((w) => w && /[a-zA-Z0-9]/.test(w[0]));
  if (words.length === 0) return "FM";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return `${words[0][0]}${words[1][0]}`.toUpperCase();
}

function fmtMoney(val: string | number | undefined, currency: string): string {
  const n = Number(val || 0);
  const formatted = Number.isFinite(n)
    ? n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : "0.00";
  return `${currency} ${formatted}`.trim();
}

function fmtQty(val: string | number | undefined): string {
  const n = Number(val || 0);
  if (!Number.isFinite(n)) return "0";
  return Number.isInteger(n)
    ? n.toLocaleString("en-US")
    : n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function StyledInvoiceDocument({
  documentTitle,
  brandName,
  billedByLines,
  billedToLines,
  metaRows,
  items,
  currency,
  subtotal,
  discountAmount = 0,
  taxAmount = 0,
  totalAmount,
  paidAmount = 0,
  balanceDue = 0,
  status,
  bankAccount,
  branch,
  payments = [],
}: StyledInvoiceDocumentProps) {
  const initials = getOrgInitials(brandName);
  const discountNum = Number(discountAmount || 0);
  const paidNum = Number(paidAmount || 0);
  const latestPayment = payments.length > 0 ? payments[payments.length - 1] : null;

  const bankRows = bankAccount
    ? [
        { label: "Bank Name", value: bankAccount.bank_name || bankAccount.name },
        { label: "Holder Name", value: brandName },
        { label: "Account Number", value: bankAccount.account_number || bankAccount.code },
        {
          label: "Branch / Code",
          value: branch ? `${branch.name} (${bankAccount.code})` : bankAccount.code,
        },
      ]
    : [
        { label: "Bank Name", value: "Not Configured" },
        { label: "Holder Name", value: brandName },
        { label: "Account Number", value: "Configure in Cash & Bank Accounts" },
        { label: "Branch / Code", value: branch ? `${branch.name} (${branch.code})` : "—" },
      ];

  const paymentRows = [
    { label: "Payment Status", value: status.replace("_", " ").toUpperCase() },
    {
      label: "Paid / Balance",
      value: `${fmtMoney(paidAmount, currency)} Paid  ·  ${fmtMoney(balanceDue, currency)} Balance Due`,
    },
    {
      label: "Payment Method",
      value: latestPayment
        ? `${latestPayment.payment_method.replace("_", " ").toUpperCase()} (${latestPayment.reference_number || latestPayment.receipt_number || latestPayment.payment_number || "Recorded"})`
        : "Bank Transfer / Cash / Cheque",
    },
  ];

  return (
    <div className="rounded-lg border border-[#74522B]/60 bg-[#E2D5C1] p-5 text-[#251B11] shadow-sm sm:p-7">
      {/* Header Row: Top-left Brand Badge + Centered Title */}
      <div className="relative flex flex-col items-center justify-center gap-3 pb-5 sm:flex-row">
        <div className="flex h-14 w-14 shrink-0 flex-col overflow-hidden border border-[#74522B]/60 bg-white sm:absolute sm:left-0 sm:top-0">
          <div className="flex flex-1 items-center justify-center text-base font-bold tracking-wide text-[#5A3915]">
            {initials}
          </div>
          <div className="bg-[#1E1B18] py-0.5 text-center text-[7px] font-semibold tracking-wider text-white">
            ERP BILLING
          </div>
        </div>
        <h2 className="text-center text-xl font-normal tracking-tight text-[#251B11] sm:px-16 sm:text-2xl">
          {documentTitle}
        </h2>
      </div>

      {/* 3-Column Metadata Block */}
      <div className="mt-2 grid gap-4 text-xs leading-relaxed sm:grid-cols-3">
        <div>
          <p className="mb-1 font-semibold text-[#866036]">Billed By</p>
          {billedByLines.filter(Boolean).map((line, i) => (
            <p key={i} className={i === 0 ? "font-semibold text-[#251B11]" : "text-[#251B11]"}>
              {line}
            </p>
          ))}
        </div>

        <div>
          <p className="mb-1 font-semibold text-[#866036]">Billed To</p>
          {billedToLines.filter(Boolean).map((line, i) => (
            <p key={i} className={i === 0 ? "font-semibold text-[#251B11]" : "text-[#251B11]"}>
              {line}
            </p>
          ))}
        </div>

        <div className="space-y-1">
          {metaRows.map((row) => (
            <div key={row.label} className="grid grid-cols-[84px_10px_1fr] items-baseline">
              <span className="text-[#866036]">{row.label}</span>
              <span>:</span>
              <span className="font-semibold text-[#251B11]">{row.value}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Main Itemized Table + Totals Container */}
      <div className="mt-5 overflow-x-auto border border-[#74522B]">
        <div className="p-0.5">
          <table className="w-full min-w-[500px] border-collapse text-left text-xs">
            <thead>
              <tr className="bg-[#5A3915] text-white">
                <th className="px-2.5 py-2 font-semibold">S.No</th>
                <th className="px-2.5 py-2 font-semibold">Product / Description</th>
                <th className="px-2.5 py-2 font-semibold">Unit</th>
                <th className="px-2.5 py-2 text-right font-semibold">Rate</th>
                <th className="px-2.5 py-2 text-right font-semibold">Qty</th>
                <th className="px-2.5 py-2 text-right font-semibold">Amount</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 ? (
                <tr className="border-b border-[#74522B]/60">
                  <td colSpan={6} className="px-3 py-3 text-center text-[#866036]">
                    No line items recorded.
                  </td>
                </tr>
              ) : (
                items.map((it, idx) => (
                  <tr key={it.id || idx} className="border-b border-[#74522B]/60">
                    <td className="px-2.5 py-2 font-mono">{idx + 1}</td>
                    <td className="px-2.5 py-2 font-medium">{it.description}</td>
                    <td className="px-2.5 py-2 uppercase">{it.unit || "—"}</td>
                    <td className="px-2.5 py-2 text-right font-mono">{fmtQty(it.unit_price)}</td>
                    <td className="px-2.5 py-2 text-right font-mono">{fmtQty(it.quantity)}</td>
                    <td className="px-2.5 py-2 text-right font-mono font-medium">
                      {fmtMoney(it.line_total, currency)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Right-aligned Subtotal / Discount / Tax */}
        <div className="flex justify-end px-3 py-2.5 text-xs">
          <div className="w-full max-w-[260px] space-y-1">
            <div className="grid grid-cols-[1fr_14px_auto] items-baseline">
              <span>Sub Total</span>
              <span className="text-center">:</span>
              <span className="text-right font-mono">{fmtMoney(subtotal, currency)}</span>
            </div>
            {discountNum > 0 && (
              <div className="grid grid-cols-[1fr_14px_auto] items-baseline">
                <span>Discount</span>
                <span className="text-center">:</span>
                <span className="text-right font-mono">-{fmtMoney(discountAmount, currency)}</span>
              </div>
            )}
            <div className="grid grid-cols-[1fr_14px_auto] items-baseline">
              <span>Tax</span>
              <span className="text-center">:</span>
              <span className="text-right font-mono">{fmtMoney(taxAmount, currency)}</span>
            </div>
            {paidNum > 0 && (
              <>
                <div className="grid grid-cols-[1fr_14px_auto] items-baseline text-[#3B5E2B]">
                  <span>Paid Amount</span>
                  <span className="text-center">:</span>
                  <span className="text-right font-mono">{fmtMoney(paidAmount, currency)}</span>
                </div>
                <div className="grid grid-cols-[1fr_14px_auto] items-baseline font-medium">
                  <span>Balance Due</span>
                  <span className="text-center">:</span>
                  <span className="text-right font-mono">{fmtMoney(balanceDue, currency)}</span>
                </div>
              </>
            )}
          </div>
        </div>

        {/* Highlighted Full-Width Total Band */}
        <div className="grid grid-cols-[1fr_20px_auto] items-center border-t border-[#74522B] px-3 py-2 text-sm font-bold">
          <span>Total</span>
          <span className="text-center">:</span>
          <span className="text-right font-mono">{fmtMoney(totalAmount, currency)}</span>
        </div>
      </div>

      {/* Amount in Words Band */}
      <div className="mt-2 border border-[#74522B] px-3 py-2 text-xs font-medium text-[#251B11]">
        {amountToWords(totalAmount, currency)}
      </div>

      {/* Bank Details Section */}
      <div className="mt-4">
        <p className="mb-1 text-xs font-semibold text-[#866036]">Bank Details:</p>
        <div className="space-y-1 border border-[#74522B] px-3 py-2 text-xs">
          {bankRows.map((row) => (
            <div key={row.label} className="grid grid-cols-[120px_16px_1fr] items-baseline sm:grid-cols-[150px_20px_1fr]">
              <span className="text-[#866036]">{row.label}</span>
              <span>:</span>
              <span className="text-[#251B11]">{row.value}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Payment Details Section */}
      <div className="mt-3">
        <p className="mb-1 text-xs font-semibold text-[#866036]">Payment Details:</p>
        <div className="space-y-1 border border-[#74522B] px-3 py-2 text-xs">
          {paymentRows.map((row) => (
            <div key={row.label} className="grid grid-cols-[120px_16px_1fr] items-baseline sm:grid-cols-[150px_20px_1fr]">
              <span className="text-[#866036]">{row.label}</span>
              <span>:</span>
              <span className="text-[#251B11]">{row.value}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Linked Payment History (if any) */}
      {payments.length > 0 && (
        <div className="mt-3">
          <p className="mb-1 text-xs font-semibold text-[#866036]">
            Recorded Payments ({payments.length}):
          </p>
          <div className="divide-y divide-[#74522B]/30 border border-[#74522B] px-3 py-1.5 text-xs">
            {payments.map((p) => (
              <div key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-1">
                <span className="font-mono font-medium">
                  {p.receipt_number || p.payment_number} · {p.payment_date} ·{" "}
                  {p.payment_method.replace("_", " ").toUpperCase()}
                </span>
                <span className="font-mono font-semibold">{fmtMoney(p.amount, currency)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Seal & Signature Row */}
      <div className="mt-6 flex items-end justify-between gap-4">
        <div>
          <p className="mb-1.5 text-xs font-semibold text-[#866036]">Seal</p>
          <div className="flex h-16 w-16 items-center justify-center border border-[#74522B]/60 bg-white">
            <svg viewBox="0 0 64 64" className="h-14 w-14" aria-label="Organization seal">
              <circle cx="32" cy="32" r="25" fill="none" stroke="#255391" strokeWidth="2.2" />
              <circle cx="32" cy="32" r="20" fill="none" stroke="#255391" strokeWidth="1" strokeDasharray="2 2" />
              <text x="32" y="31" textAnchor="middle" fill="#255391" fontSize="13" fontWeight="700">
                {initials}
              </text>
              <text x="32" y="42" textAnchor="middle" fill="#255391" fontSize="6.5" fontWeight="600">
                VERIFIED
              </text>
            </svg>
          </div>
        </div>

        <div className="text-right">
          <p className="mb-1.5 text-xs font-semibold text-[#866036]">Signature</p>
          <div className="flex h-16 w-16 flex-col items-center justify-end border border-[#74522B]/60 bg-white px-2 pb-2">
            <div className="mb-1 w-full border-b border-[#74522B]/70" />
            <span className="text-[9px] italic text-[#866036]">Authorized</span>
          </div>
        </div>
      </div>

      {/* Footer Thank You + Bottom Rule */}
      <div className="mt-5 border-b border-[#74522B] pb-2 text-center text-xs font-semibold text-[#866036]">
        Thank You
      </div>
    </div>
  );
}
