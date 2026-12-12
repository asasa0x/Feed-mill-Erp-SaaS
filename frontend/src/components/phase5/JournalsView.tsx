"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Download, Eye, FileSpreadsheet, Plus, RotateCcw, Send, Trash2, XCircle } from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { GLAccount, JournalEntry } from "@/lib/accounting-types";
import type { Branch } from "@/lib/types";
import { ModalDialog } from "@/components/ModalDialog";

interface LineDraft {
  account_id: string;
  description: string;
  debit_amount: string;
  credit_amount: string;
}

export function JournalsView({ mode = "all" }: { mode?: "all" | "approvals" }) {
  const { hasPermission, session } = useAuth();
  const canCreate = hasPermission("accounting.journals.create") || hasPermission("accountant.journals.create");
  const canApprove = hasPermission("accounting.journals.approve") || hasPermission("accountant.journals.approve");
  const canPost = hasPermission("accounting.journals.post") || hasPermission("accountant.journals.post");

  const [journals, setJournals] = useState<JournalEntry[]>([]);
  const [accounts, setAccounts] = useState<GLAccount[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [viewJournal, setViewJournal] = useState<JournalEntry | null>(null);

  const [entryDate, setEntryDate] = useState(new Date().toISOString().slice(0, 10));
  const [branchId, setBranchId] = useState("");
  const [description, setDescription] = useState("");
  const [reference, setReference] = useState("");
  const [lines, setLines] = useState<LineDraft[]>([
    { account_id: "", description: "", debit_amount: "", credit_amount: "0" },
    { account_id: "", description: "", debit_amount: "0", credit_amount: "" },
  ]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const qs = mode === "approvals" ? "?status=pending_approval" : "";
      const [jRes, aRes, bRes] = await Promise.all([
        apiRequest<{ journals: JournalEntry[] }>(`/api/v1/accounting/journals${qs}`),
        apiRequest<{ accounts: GLAccount[] }>("/api/v1/accounting/accounts?is_active=true"),
        apiRequest<{ branches: Branch[] }>(session?.module === "accountant" ? "/api/v1/accountant/branches" : "/api/v1/branches").catch(() => ({ branches: [] })),
      ]);
      setJournals(jRes.journals);
      setAccounts(aRes.accounts);
      setBranches(bRes.branches);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load journals.");
    } finally {
      setLoading(false);
    }
  }, [mode, session?.module]);

  useEffect(() => {
    void load();
  }, [load]);

  const totalDebit = lines.reduce((sum, l) => sum + (Number(l.debit_amount) || 0), 0);
  const totalCredit = lines.reduce((sum, l) => sum + (Number(l.credit_amount) || 0), 0);
  const balanced = totalDebit > 0 && Math.abs(totalDebit - totalCredit) < 0.0001;

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (!balanced) {
      setError("Journal entry must be balanced (total debits must equal total credits and be > 0).");
      return;
    }
    try {
      await apiRequest("/api/v1/accounting/journals", {
        method: "POST",
        body: {
          entry_date: entryDate,
          branch_id: branchId || null,
          description,
          reference_number: reference || null,
          lines: lines.map((l) => ({
            account_id: l.account_id,
            description: l.description || null,
            debit_amount: l.debit_amount || "0",
            credit_amount: l.credit_amount || "0",
          })),
        },
      });
      setShowForm(false);
      setDescription("");
      setReference("");
      setLines([
        { account_id: "", description: "", debit_amount: "", credit_amount: "0" },
        { account_id: "", description: "", debit_amount: "0", credit_amount: "" },
      ]);
      setNotice("Draft journal entry created.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create journal entry.");
    }
  };

  const runAction = async (id: string, action: "submit" | "approve" | "post" | "reverse" | "reject") => {
    setError(null);
    setNotice(null);
    try {
      let body: Record<string, string> = {};
      if (action === "reject") {
        const reason = window.prompt("Enter rejection reason:");
        if (!reason) return;
        body = { reason };
      } else if (action === "reverse") {
        if (!window.confirm("Create a balancing reversal journal entry for this posted journal?")) return;
        body = { reason: "Audited journal reversal" };
      }
      await apiRequest(`/api/v1/accounting/journals/${id}/${action}`, {
        method: "POST",
        body: body,
      });
      setNotice(`Journal ${action} succeeded.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Failed to ${action} journal.`);
    }
  };

  const downloadPdf = async (je: JournalEntry) => {
    try {
      const token = getStoredToken();
      const res = await fetch(`${API_BASE}/api/v1/accounting/journals/${je.id}/pdf`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error("PDF download failed.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${je.journal_number}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setError("Unable to export journal PDF.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <FileSpreadsheet className="h-6 w-6 text-emerald-700" />
            {mode === "approvals" ? "Journal Approvals" : "Journal Entries"}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            {mode === "approvals"
              ? "Review, approve, or reject pending journal entries before posting to the ledger."
              : "Create manual journal entries and review automated ledger postings."}
          </p>
        </div>
        {mode === "all" && canCreate && (
          <button
            type="button"
            onClick={() => setShowForm((s) => !s)}
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
          >
            <Plus className="h-4 w-4" />
            New Manual Journal
          </button>
        )}
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">{notice}</div>}

      {showForm && canCreate && (
        <form onSubmit={handleCreate} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="block text-xs font-semibold uppercase text-slate-600">Entry Date *</label>
              <input type="date" required value={entryDate} onChange={(e) => setEntryDate(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-semibold uppercase text-slate-600">Branch</label>
              <select value={branchId} onChange={(e) => setBranchId(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">Organization-Wide</option>
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold uppercase text-slate-600">Reference #</label>
              <input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="e.g. JV-2026-01" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-semibold uppercase text-slate-600">Description *</label>
              <input required value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Journal narration" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase text-slate-600">Double-Entry Lines</h3>
              <button
                type="button"
                onClick={() => setLines((prev) => [...prev, { account_id: "", description: "", debit_amount: "0", credit_amount: "0" }])}
                className="text-xs font-semibold text-emerald-700 hover:underline"
              >
                + Add Line
              </button>
            </div>
            {lines.map((ln, idx) => (
              <div key={idx} className="grid gap-2 sm:grid-cols-12">
                <select
                  required
                  value={ln.account_id}
                  onChange={(e) => setLines((prev) => prev.map((x, i) => (i === idx ? { ...x, account_id: e.target.value } : x)))}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-4"
                >
                  <option value="">Select GL Account *</option>
                  {accounts.map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
                </select>
                <input
                  value={ln.description}
                  onChange={(e) => setLines((prev) => prev.map((x, i) => (i === idx ? { ...x, description: e.target.value } : x)))}
                  placeholder="Line memo"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-3"
                />
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={ln.debit_amount}
                  onChange={(e) => setLines((prev) => prev.map((x, i) => (i === idx ? { ...x, debit_amount: e.target.value, credit_amount: Number(e.target.value) > 0 ? "0" : x.credit_amount } : x)))}
                  placeholder="Debit"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2"
                />
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={ln.credit_amount}
                  onChange={(e) => setLines((prev) => prev.map((x, i) => (i === idx ? { ...x, credit_amount: e.target.value, debit_amount: Number(e.target.value) > 0 ? "0" : x.debit_amount } : x)))}
                  placeholder="Credit"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2"
                />
                <div className="flex items-center justify-end sm:col-span-1">
                  {lines.length > 2 && (
                    <button type="button" onClick={() => setLines((prev) => prev.filter((_, i) => i !== idx))} aria-label="Remove line" className="rounded p-1.5 text-red-600 hover:bg-red-50">
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-3">
            <div className={`text-sm font-semibold ${balanced ? "text-emerald-700" : "text-amber-700"}`}>
              Debits: {totalDebit.toFixed(2)} | Credits: {totalCredit.toFixed(2)} — {balanced ? "Balanced" : "Unbalanced"}
            </div>
            <div className="flex gap-2">
              <button type="submit" disabled={!balanced} className="min-h-11 rounded-lg bg-emerald-700 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50">
                Save Draft Journal
              </button>
              <button type="button" onClick={() => setShowForm(false)} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm text-slate-700">
                Cancel
              </button>
            </div>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading journals...</div>
        ) : journals.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">No journal entries found.</div>
        ) : (
          <div className="erp-table-wrapper">
            <table className="erp-table text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Journal #</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Source</th>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">Debit / Credit</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {journals.map((j) => (
                  <tr key={j.id}>
                    <td data-label="Journal #" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">{j.journal_number}</td>
                    <td data-label="Date" className="px-4 py-3 text-xs text-slate-600">{j.entry_date}</td>
                    <td data-label="Source" className="px-4 py-3 text-xs uppercase text-slate-500">{j.source_type.replace("_", " ")}</td>
                    <td data-label="Description" className="px-4 py-3 text-slate-800">{j.description}</td>
                    <td data-label="Debit / Credit" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                      {Number(j.total_debit).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold uppercase ${
                        j.status === "posted" ? "bg-emerald-100 text-emerald-800" :
                        j.status === "reversed" || j.status === "rejected" ? "bg-red-100 text-red-800" :
                        "bg-amber-100 text-amber-800"
                      }`}>
                        {j.status.replace("_", " ")}
                      </span>
                    </td>
                    <td data-label="Actions" className="px-4 py-3">
                      <div className="flex flex-wrap items-center gap-2">
                        {j.status === "draft" && canCreate && (
                          <button type="button" onClick={() => void runAction(j.id, "submit")} className="inline-flex items-center gap-1 text-xs font-semibold text-blue-700 hover:underline">
                            <Send className="h-3.5 w-3.5" /> Submit
                          </button>
                        )}
                        {(j.status === "draft" || j.status === "pending_approval") && canApprove && (
                          <>
                            <button type="button" onClick={() => void runAction(j.id, "approve")} className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700 hover:underline">
                              <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                            </button>
                            <button type="button" onClick={() => void runAction(j.id, "reject")} className="inline-flex items-center gap-1 text-xs font-semibold text-red-700 hover:underline">
                              <XCircle className="h-3.5 w-3.5" /> Reject
                            </button>
                          </>
                        )}
                        {(j.status === "draft" || j.status === "approved") && canPost && (
                          <button type="button" onClick={() => void runAction(j.id, "post")} className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-800 hover:underline">
                            Post
                          </button>
                        )}
                        {j.status === "posted" && canPost && (
                          <button type="button" onClick={() => void runAction(j.id, "reverse")} className="inline-flex items-center gap-1 text-xs font-semibold text-amber-700 hover:underline">
                            <RotateCcw className="h-3.5 w-3.5" /> Reverse
                          </button>
                        )}
                        <button type="button" onClick={() => setViewJournal(j)} className="inline-flex items-center gap-1 text-xs font-semibold text-slate-700 hover:underline">
                          <Eye className="h-3.5 w-3.5" /> Lines
                        </button>
                        <button type="button" onClick={() => void downloadPdf(j)} className="inline-flex items-center gap-1 text-xs font-semibold text-slate-700 hover:underline">
                          <Download className="h-3.5 w-3.5" /> PDF
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ModalDialog open={Boolean(viewJournal)} title={`Journal Entry — ${viewJournal?.journal_number || ""}`} onClose={() => setViewJournal(null)}>
        {viewJournal && (
          <div className="space-y-4 text-sm">
            <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-700">
              <p><strong>Date:</strong> {viewJournal.entry_date} · <strong>Status:</strong> {viewJournal.status.toUpperCase()} · <strong>Source:</strong> {viewJournal.source_type}</p>
              <p className="mt-1"><strong>Description:</strong> {viewJournal.description}</p>
              {viewJournal.rejected_reason && <p className="mt-1 text-red-700"><strong>Rejected Reason:</strong> {viewJournal.rejected_reason}</p>}
            </div>
            <table className="w-full text-left text-xs">
              <thead><tr className="border-b text-slate-500"><th className="py-2">Account</th><th className="py-2">Line Memo</th><th className="py-2 text-right">Debit</th><th className="py-2 text-right">Credit</th></tr></thead>
              <tbody className="divide-y">
                {(viewJournal.lines || []).map((ln) => (
                  <tr key={ln.id}>
                    <td className="py-2 font-medium">{ln.account_code} — {ln.account_name}</td>
                    <td className="py-2 text-slate-600">{ln.description || "—"}</td>
                    <td className="py-2 text-right font-mono">{Number(ln.debit_amount).toFixed(2)}</td>
                    <td className="py-2 text-right font-mono">{Number(ln.credit_amount).toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="border-t pt-2 text-right font-mono text-xs font-bold">
              Total Debit: {Number(viewJournal.total_debit).toFixed(2)} | Total Credit: {Number(viewJournal.total_credit).toFixed(2)}
            </div>
          </div>
        )}
      </ModalDialog>
    </div>
  );
}
