"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Briefcase, CheckCircle2, Download, Landmark, Pencil, Plus, Power, Trash2, Wallet } from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import type {
  CashBankAccount,
  EmployeeRecord,
  GLAccount,
  PaymentRecord,
  PayrollRunRecord,
  SalaryComponentRecord,
  SalaryStructureRecord,
} from "@/lib/accounting-types";
import type { Branch } from "@/lib/types";

type PayrollMode = "employees" | "structures" | "processing" | "approvals" | "payments" | "payslips" | "reports";

export function PayrollView({ mode }: { mode: PayrollMode }) {
  const { hasPermission, session } = useAuth();
  const canEmpManage = hasPermission("payroll.employees.manage") || hasPermission("accountant.payroll.manage");
  const canSalView = hasPermission("payroll.salaries.view") || hasPermission("accountant.payroll.salaries.view");
  const canRunManage = hasPermission("payroll.runs.manage") || hasPermission("accountant.payroll.manage");
  const canApprove = hasPermission("payroll.runs.approve") || hasPermission("accountant.payroll.approve");
  const canPost = hasPermission("payroll.runs.post") || hasPermission("accountant.payroll.manage");
  const canPay = hasPermission("payroll.payments.manage") || hasPermission("accountant.payroll.manage");
  const canManageCashBank =
    hasPermission("finance.cash_bank.manage") || hasPermission("accountant.payments.record");

  const [employees, setEmployees] = useState<EmployeeRecord[]>([]);
  const [components, setComponents] = useState<SalaryComponentRecord[]>([]);
  const [structures, setStructures] = useState<SalaryStructureRecord[]>([]);
  const [runs, setRuns] = useState<PayrollRunRecord[]>([]);
  const [payments, setPayments] = useState<PaymentRecord[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [cbAccounts, setCbAccounts] = useState<CashBankAccount[]>([]);
  const [glAccounts, setGlAccounts] = useState<GLAccount[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Quick-add Bank / Cash account modal state for Payroll Payments
  const [showQuickBank, setShowQuickBank] = useState(false);
  const [qbType, setQbType] = useState<"bank" | "cash">("bank");
  const [qbCode, setQbCode] = useState("");
  const [qbName, setQbName] = useState("");
  const [qbBankName, setQbBankName] = useState("");
  const [qbAccountNumber, setQbAccountNumber] = useState("");
  const [qbGlId, setQbGlId] = useState("");
  const [qbBranchId, setQbBranchId] = useState("");
  const [qbOpeningBal, setQbOpeningBal] = useState("0");

  // Employee form & edit state
  const [empBranchId, setEmpBranchId] = useState("");
  const [empName, setEmpName] = useState("");
  const [empDept, setEmpDept] = useState("");
  const [empDesig, setEmpDesig] = useState("");
  const [empJoin, setEmpJoin] = useState(new Date().toISOString().slice(0, 10));
  const [editingEmpId, setEditingEmpId] = useState<string | null>(null);
  const [empStatus, setEmpStatus] = useState<"active" | "on_leave" | "suspended" | "terminated">("active");
  const [empActionTarget, setEmpActionTarget] = useState<{ emp: EmployeeRecord; action: "deactivate" | "activate" | "delete" } | null>(null);

  // Salary structure form & selected components
  const [stEmpId, setStEmpId] = useState("");
  const [stBasic, setStBasic] = useState("");
  const [stOtRate, setStOtRate] = useState("0");
  const [stEffDate, setStEffDate] = useState(new Date().toISOString().slice(0, 10));
  const [selectedCompAmts, setSelectedCompAmts] = useState<Record<string, string>>({});
  const [compCode, setCompCode] = useState("");
  const [compName, setCompName] = useState("");
  const [compType, setCompType] = useState<"earning" | "deduction">("earning");
  const [compAmt, setCompAmt] = useState("");

  // Run + Attendance / Overtime / Bonus inputs
  const [runBranchId, setRunBranchId] = useState("");
  const [runYear, setRunYear] = useState(new Date().getFullYear());
  const [runMonth, setRunMonth] = useState(new Date().getMonth() + 1);
  const [attInputs, setAttInputs] = useState<Record<string, { working_days: string; present_days: string; overtime_hours: string; bonus_amount: string }>>({});
  const [payCbaId, setPayCbaId] = useState("");
  const [payMethod, setPayMethod] = useState<"bank_transfer" | "cash" | "cheque" | "other">("bank_transfer");
  const [payDate, setPayDate] = useState(new Date().toISOString().slice(0, 10));
  const [payRef, setPayRef] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const brEndpoint = session?.module === "accountant" ? "/api/v1/accountant/branches" : "/api/v1/branches";
      const [bRes, cbRes, glRes] = await Promise.all([
        apiRequest<{ branches: Branch[] }>(brEndpoint).catch(() => ({ branches: [] })),
        apiRequest<{ accounts: CashBankAccount[] }>("/api/v1/finance/cash-bank/accounts").catch(() => ({ accounts: [] })),
        mode === "payments" && canManageCashBank
          ? apiRequest<{ accounts: GLAccount[] }>("/api/v1/accounting/accounts?is_active=true").catch(() => ({ accounts: [] }))
          : Promise.resolve({ accounts: [] }),
      ]);
      const activeAccounts = (cbRes.accounts || []).filter((a) => a.is_active !== false);
      setBranches(bRes.branches);
      setCbAccounts(activeAccounts);
      setGlAccounts(glRes.accounts || []);
      setEmpBranchId((prev) => prev || bRes.branches[0]?.id || "");
      setRunBranchId((prev) => prev || bRes.branches[0]?.id || "");
      setPayCbaId((prev) =>
        prev && activeAccounts.some((a) => a.id === prev) ? prev : activeAccounts[0]?.id || ""
      );
      if (glRes.accounts && glRes.accounts.length > 0) {
        const defaultBankGl =
          glRes.accounts.find((g) => g.code === "1020") ||
          glRes.accounts.find((g) => g.category === "assets" && /bank/i.test(g.name)) ||
          glRes.accounts.find((g) => g.category === "assets");
        setQbGlId((prev) => prev || defaultBankGl?.id || "");
      }

      const eRes = await apiRequest<{ employees: EmployeeRecord[] }>("/api/v1/payroll/employees").catch(() => ({ employees: [] }));
      setEmployees(eRes.employees);

      if (canSalView || canRunManage || canApprove || canPay) {
        const [cRes, rRes] = await Promise.all([
          canSalView || canRunManage
            ? apiRequest<{ components: SalaryComponentRecord[] }>("/api/v1/payroll/salary-components").catch(() => ({ components: [] }))
            : Promise.resolve({ components: [] }),
          apiRequest<{ runs: PayrollRunRecord[] }>("/api/v1/payroll/runs").catch(() => ({ runs: [] })),
        ]);
        setComponents(cRes.components);
        setRuns(rRes.runs);
      }
      if (canSalView || canPay) {
        const [sRes, pRes] = await Promise.all([
          canSalView
            ? apiRequest<{ structures: SalaryStructureRecord[] }>("/api/v1/payroll/salary-structures").catch(() => ({ structures: [] }))
            : Promise.resolve({ structures: [] }),
          apiRequest<{ payments: PaymentRecord[] }>("/api/v1/payroll/payments").catch(() => ({ payments: [] })),
        ]);
        setStructures(sRes.structures);
        setPayments(pRes.payments);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load payroll data.");
    } finally {
      setLoading(false);
    }
  }, [session?.module, mode, canManageCashBank, canSalView, canRunManage, canApprove, canPay]);

  useEffect(() => {
    void load();
  }, [load]);

  const addEmployee = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      if (editingEmpId) {
        await apiRequest(`/api/v1/payroll/employees/${editingEmpId}`, {
          method: "PATCH",
          body: {
            branch_id: empBranchId,
            full_name: empName.trim(),
            department: empDept.trim(),
            designation: empDesig.trim(),
            employment_status: empStatus,
          },
        });
        setEditingEmpId(null);
        setNotice("Employee updated.");
      } else {
        await apiRequest("/api/v1/payroll/employees", {
          method: "POST",
          body: {
            branch_id: empBranchId,
            full_name: empName.trim(),
            department: empDept.trim(),
            designation: empDesig.trim(),
            joining_date: empJoin,
          },
        });
        setNotice("Employee registered.");
      }
      setEmpName("");
      setEmpDept("");
      setEmpDesig("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save employee.");
    } finally {
      setSaving(false);
    }
  };

  const confirmEmployeeAction = async () => {
    if (!empActionTarget) return;
    const { emp, action } = empActionTarget;
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      if (action === "delete") {
        await apiRequest(`/api/v1/payroll/employees/${emp.id}`, { method: "DELETE" });
        if (editingEmpId === emp.id) {
          setEditingEmpId(null);
          setEmpName("");
          setEmpDept("");
          setEmpDesig("");
        }
        setNotice(`Employee "${emp.full_name}" (${emp.employee_code}) deleted.`);
      } else {
        await apiRequest(`/api/v1/payroll/employees/${emp.id}/${action}`, { method: "POST" });
        setNotice(
          `Employee "${emp.full_name}" ${action === "deactivate" ? "deactivated" : "reactivated"}.`
        );
      }
      setEmpActionTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Failed to ${action} employee.`);
      setEmpActionTarget(null);
    } finally {
      setSaving(false);
    }
  };

  const addComponent = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      await apiRequest("/api/v1/payroll/salary-components", {
        method: "POST",
        body: { code: compCode.trim(), name: compName.trim(), component_type: compType, default_amount: compAmt || "0" },
      });
      setCompCode("");
      setCompName("");
      setCompAmt("");
      setNotice("Salary component created.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create component.");
    } finally {
      setSaving(false);
    }
  };

  const addStructure = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const items = Object.entries(selectedCompAmts)
        .filter(([, amt]) => amt !== "" && Number(amt) >= 0)
        .map(([cid, amt]) => ({ salary_component_id: cid, amount: amt || "0", percentage: "0" }));
      await apiRequest("/api/v1/payroll/salary-structures", {
        method: "POST",
        body: {
          employee_id: stEmpId,
          effective_from: stEffDate,
          basic_salary: stBasic,
          overtime_hourly_rate: stOtRate || "0",
          items,
        },
      });
      setStBasic("");
      setSelectedCompAmts({});
      setNotice("Salary structure saved.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save salary structure.");
    } finally {
      setSaving(false);
    }
  };

  const generateRun = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const branchEmps = employees.filter((emp) => emp.branch_id === runBranchId && emp.employment_status === "active");
      const attendance = branchEmps
        .filter((emp) => attInputs[emp.id])
        .map((emp) => {
          const a = attInputs[emp.id];
          return {
            employee_id: emp.id,
            working_days: a.working_days || "30",
            present_days: a.present_days || "30",
            overtime_hours: a.overtime_hours || "0",
            bonus_amount: a.bonus_amount || "0",
          };
        });
      await apiRequest("/api/v1/payroll/runs", {
        method: "POST",
        body: {
          branch_id: runBranchId,
          period_year: runYear,
          period_month: runMonth,
          attendance,
        },
      });
      setNotice("Monthly payroll run calculated.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to calculate payroll run.");
    } finally {
      setSaving(false);
    }
  };

  const runAction = async (runId: string, action: "submit" | "approve" | "post") => {
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      await apiRequest(`/api/v1/payroll/runs/${runId}/${action}`, { method: "POST" });
      setNotice(`Payroll run ${action} succeeded.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Failed to ${action} payroll.`);
    } finally {
      setSaving(false);
    }
  };

  const createQuickBankAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      let targetGlId = qbGlId;
      // If organization hasn't initialized Chart of Accounts yet, seed starter CoA automatically
      if (!targetGlId) {
        let availableGl = glAccounts;
        if (availableGl.length === 0) {
          await apiRequest("/api/v1/accounting/accounts/seed-template", { method: "POST" });
          const refreshedGl = await apiRequest<{ accounts: GLAccount[] }>(
            "/api/v1/accounting/accounts?is_active=true"
          );
          availableGl = refreshedGl.accounts || [];
          setGlAccounts(availableGl);
        }
        const preferredCode = qbType === "bank" ? "1020" : "1010";
        const matched =
          availableGl.find((g) => g.code === preferredCode) ||
          availableGl.find((g) => g.category === "assets" && new RegExp(qbType, "i").test(g.name)) ||
          availableGl.find((g) => g.category === "assets");
        if (!matched) {
          throw new Error("Please create an Asset GL account in Chart of Accounts first.");
        }
        targetGlId = matched.id;
      }

      const created = await apiRequest<{ account: CashBankAccount }>("/api/v1/finance/cash-bank/accounts", {
        method: "POST",
        body: {
          code: qbCode.trim().toUpperCase(),
          name: qbName.trim(),
          account_type: qbType,
          gl_account_id: targetGlId,
          branch_id: qbBranchId || null,
          bank_name: qbType === "bank" ? qbBankName.trim() || null : null,
          account_number: qbAccountNumber.trim() || null,
          opening_balance: qbOpeningBal || "0",
        },
      });
      setShowQuickBank(false);
      setQbCode("");
      setQbName("");
      setQbBankName("");
      setQbAccountNumber("");
      setQbOpeningBal("0");
      if (created.account?.id) {
        setPayCbaId(created.account.id);
      }
      setNotice(`Cash/Bank account "${created.account?.name || qbName}" created and selected.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : "Failed to create cash/bank account.");
    } finally {
      setSaving(false);
    }
  };

  const payBulk = async (run: PayrollRunRecord) => {
    if (!payCbaId) {
      setError("Create or select a Cash/Bank account before disbursing salaries.");
      return;
    }
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      await apiRequest(`/api/v1/payroll/runs/${run.id}/payments`, {
        method: "POST",
        body: {
          cash_bank_account_id: payCbaId,
          payment_date: payDate,
          payment_method: payMethod,
          reference_number: payRef || null,
        },
      });
      setPayRef("");
      setNotice(`Bulk salary payment disbursed for ${run.payroll_number}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Salary disbursement failed.");
    } finally {
      setSaving(false);
    }
  };

  const downloadFile = async (urlPath: string, filename: string) => {
    try {
      const token = getStoredToken();
      const res = await fetch(`${API_BASE}${urlPath}`, {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error("Download failed");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setError("Unable to download document.");
    }
  };

  const titles: Record<PayrollMode, string> = {
    employees: "Employee Management",
    structures: "Salary Structures & Components",
    processing: "Payroll Processing",
    approvals: "Payroll Approvals",
    payments: "Payroll Payments",
    payslips: "Employee Payslips (PDF)",
    reports: "Payroll Reports",
  };

  const subtitles: Record<PayrollMode, string> = {
    employees: "Add, edit, activate, or deactivate branch employees and track employment status.",
    structures: "Configure salary components and employee compensation structures.",
    processing: "Calculate monthly payroll runs with attendance, overtime, and bonus adjustments.",
    approvals: "Review, approve, and post monthly payroll runs to the ledger.",
    payments: "Disburse posted payroll runs from cash or bank accounts and review payment history.",
    payslips: "View and download employee salary payslips as PDF documents.",
    reports: "Review payroll cost summaries across branches and export CSV or PDF reports.",
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            {mode === "payments" ? <Wallet className="h-6 w-6 text-emerald-700" /> : <Briefcase className="h-6 w-6 text-emerald-700" />}
            {titles[mode]}
          </h1>
          <p className="mt-1 text-sm text-slate-600">{subtitles[mode]}</p>
        </div>
        {mode === "reports" && canSalView && (
          <div className="flex gap-2">
            <button type="button" onClick={() => void downloadFile("/api/v1/payroll/reports/summary?format=csv", "payroll-summary.csv")} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold">
              <Download className="h-4 w-4" /> Export CSV
            </button>
            <button type="button" onClick={() => void downloadFile("/api/v1/payroll/reports/summary?format=pdf", "payroll-summary.pdf")} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white">
              <Download className="h-4 w-4" /> Export PDF
            </button>
          </div>
        )}
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">{notice}</div>}

      {mode === "employees" && (
        <>
          {canEmpManage && (
            <form onSubmit={addEmployee} className="grid gap-3 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-2 lg:grid-cols-5">
              <select required value={empBranchId} onChange={(e) => setEmpBranchId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">Branch *</option>
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
              <input required value={empName} onChange={(e) => setEmpName(e.target.value)} placeholder="Full Name *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <input required value={empDept} onChange={(e) => setEmpDept(e.target.value)} placeholder="Department" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <input required value={empDesig} onChange={(e) => setEmpDesig(e.target.value)} placeholder="Designation" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <input type="date" required value={empJoin} onChange={(e) => setEmpJoin(e.target.value)} disabled={Boolean(editingEmpId)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100" />
              {editingEmpId && (
                <select value={empStatus} onChange={(e) => setEmpStatus(e.target.value as typeof empStatus)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="active">Active</option>
                  <option value="on_leave">On Leave</option>
                  <option value="suspended">Suspended</option>
                  <option value="terminated">Terminated</option>
                </select>
              )}
              <div className="flex gap-2 sm:col-span-2 lg:col-span-5">
                <button type="submit" disabled={saving} className="inline-flex min-h-11 flex-1 items-center justify-center gap-1 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">
                  <Plus className="h-4 w-4" /> {editingEmpId ? "Save Employee Changes" : "Register Employee"}
                </button>
                {editingEmpId && (
                  <button type="button" onClick={() => { setEditingEmpId(null); setEmpName(""); setEmpDept(""); setEmpDesig(""); }} className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
                )}
              </div>
            </form>
          )}
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            {loading ? <div className="p-8 text-center text-sm text-slate-500">Loading employees...</div> : employees.length === 0 ? <div className="p-8 text-center text-sm text-slate-500">No employees registered yet.</div> : (
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Code</th>
                    <th className="px-4 py-3">Name</th>
                    <th className="px-4 py-3">Branch</th>
                    <th className="px-4 py-3">Department</th>
                    <th className="px-4 py-3">Designation</th>
                    <th className="px-4 py-3">Joined</th>
                    <th className="px-4 py-3">Status</th>
                    {canEmpManage && <th className="px-4 py-3">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {employees.map((e) => (
                    <tr key={e.id}>
                      <td data-label="Code" className="px-4 py-3 font-mono text-xs font-semibold">{e.employee_code}</td>
                      <td data-label="Name" className="px-4 py-3 font-medium">{e.full_name}</td>
                      <td data-label="Branch" className="px-4 py-3 text-xs">{e.branch_name}</td>
                      <td data-label="Department" className="px-4 py-3 text-xs">{e.department}</td>
                      <td data-label="Designation" className="px-4 py-3 text-xs">{e.designation}</td>
                      <td data-label="Joined" className="px-4 py-3 text-xs text-slate-600">{e.joining_date}</td>
                      <td data-label="Status" className="px-4 py-3 text-xs">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-0.5 font-semibold uppercase ${
                            e.employment_status === "active"
                              ? "bg-emerald-100 text-emerald-800"
                              : e.employment_status === "terminated"
                                ? "bg-red-100 text-red-800"
                                : "bg-amber-100 text-amber-800"
                          }`}
                        >
                          {e.employment_status.replace("_", " ")}
                        </span>
                      </td>
                      {canEmpManage && (
                        <td data-label="Actions" className="px-4 py-3">
                          <div className="flex flex-wrap items-center gap-2.5">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingEmpId(e.id);
                                setEmpBranchId(e.branch_id);
                                setEmpName(e.full_name);
                                setEmpDept(e.department);
                                setEmpDesig(e.designation);
                                setEmpJoin(e.joining_date);
                                setEmpStatus(e.employment_status as typeof empStatus);
                              }}
                              className="inline-flex items-center gap-1 text-xs font-semibold text-blue-700 hover:underline"
                            >
                              <Pencil className="h-3.5 w-3.5" /> Edit
                            </button>
                            {e.employment_status !== "terminated" ? (
                              <button
                                type="button"
                                onClick={() => setEmpActionTarget({ emp: e, action: "deactivate" })}
                                className="inline-flex items-center gap-1 text-xs font-semibold text-amber-700 hover:underline"
                              >
                                <Power className="h-3.5 w-3.5" /> Deactivate
                              </button>
                            ) : (
                              <button
                                type="button"
                                onClick={() => setEmpActionTarget({ emp: e, action: "activate" })}
                                className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700 hover:underline"
                              >
                                <Power className="h-3.5 w-3.5" /> Activate
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => setEmpActionTarget({ emp: e, action: "delete" })}
                              className="inline-flex items-center gap-1 text-xs font-semibold text-red-700 hover:underline"
                            >
                              <Trash2 className="h-3.5 w-3.5" /> Delete
                            </button>
                          </div>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            )}
          </div>
        </>
      )}

      {mode === "structures" && (
        !canSalView ? (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
            Confidential salary data requires explicit <strong>View Employee Salaries</strong> permission.
          </div>
        ) : (
          <div className="space-y-6">
            {canRunManage && (
              <div className="grid gap-4 lg:grid-cols-2">
                <form onSubmit={addComponent} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
                  <h2 className="text-sm font-bold text-slate-900">Add Salary Component</h2>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <input required value={compCode} onChange={(e) => setCompCode(e.target.value)} placeholder="Code (e.g. HRA) *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                    <input required value={compName} onChange={(e) => setCompName(e.target.value)} placeholder="Component Name *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                    <select value={compType} onChange={(e) => setCompType(e.target.value as "earning" | "deduction")} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                      <option value="earning">Earning / Allowance</option>
                      <option value="deduction">Deduction</option>
                    </select>
                    <input type="number" step="0.01" min="0" value={compAmt} onChange={(e) => setCompAmt(e.target.value)} placeholder="Default Amount" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                  </div>
                  <button type="submit" className="min-h-10 rounded-lg bg-slate-800 px-4 py-2 text-xs font-semibold text-white">Save Component</button>
                </form>

                <form onSubmit={addStructure} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
                  <h2 className="text-sm font-bold text-slate-900">Assign Employee Salary Structure</h2>
                  <div className="grid gap-2 sm:grid-cols-3">
                    <select required value={stEmpId} onChange={(e) => setStEmpId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                      <option value="">Employee *</option>
                      {employees.map((e) => <option key={e.id} value={e.id}>{e.employee_code} — {e.full_name}</option>)}
                    </select>
                    <input type="number" step="0.01" min="0" required value={stBasic} onChange={(e) => setStBasic(e.target.value)} placeholder="Basic Salary *" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                    <input type="number" step="0.01" min="0" value={stOtRate} onChange={(e) => setStOtRate(e.target.value)} placeholder="OT Hourly Rate" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                    <input type="date" value={stEffDate} onChange={(e) => setStEffDate(e.target.value)} aria-label="Effective From" className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-3" />
                  </div>
                  {components.length > 0 && (
                    <div className="space-y-1.5 rounded-lg bg-slate-50 p-3">
                      <p className="text-xs font-semibold text-slate-700">Allowances &amp; Deductions (select &amp; set amount):</p>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {components.map((c) => {
                          const checked = Object.prototype.hasOwnProperty.call(selectedCompAmts, c.id);
                          return (
                            <div key={c.id} className="flex items-center gap-2 text-xs">
                              <input type="checkbox" checked={checked} onChange={(e) => {
                                setSelectedCompAmts((prev) => {
                                  const next = { ...prev };
                                  if (e.target.checked) next[c.id] = String(Number(c.default_amount || 0));
                                  else delete next[c.id];
                                  return next;
                                });
                              }} className="h-4 w-4 accent-emerald-700" />
                              <span className="flex-1 truncate font-medium">{c.name} ({c.component_type})</span>
                              {checked && (
                                <input type="number" step="0.01" min="0" value={selectedCompAmts[c.id]} onChange={(e) => setSelectedCompAmts((prev) => ({ ...prev, [c.id]: e.target.value }))} className="w-24 rounded border border-slate-300 px-2 py-1 text-xs" />
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  <button type="submit" disabled={saving} className="min-h-10 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white disabled:opacity-60">Save Structure</button>
                </form>
              </div>
            )}
            <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
              <div className="erp-table-wrapper">
                <table className="erp-table text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                      <th className="px-4 py-3">Employee</th>
                      <th className="px-4 py-3">Effective From</th>
                      <th className="px-4 py-3">Basic Salary</th>
                      <th className="px-4 py-3">OT Rate/Hr</th>
                      <th className="px-4 py-3">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {structures.map((s) => (
                      <tr key={s.id}>
                        <td data-label="Employee" className="px-4 py-3 font-medium">{s.employee_code} — {s.employee_name}</td>
                        <td data-label="Effective From" className="px-4 py-3 text-xs">{s.effective_from}</td>
                        <td data-label="Basic Salary" className="px-4 py-3 font-mono text-xs font-semibold">{Number(s.basic_salary).toFixed(2)}</td>
                        <td data-label="OT Rate/Hr" className="px-4 py-3 font-mono text-xs">{Number(s.overtime_hourly_rate).toFixed(2)}</td>
                        <td data-label="Status" className="px-4 py-3 text-xs font-semibold">{s.is_active ? "ACTIVE" : "HISTORICAL"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )
      )}

      {(mode === "processing" || mode === "approvals" || mode === "reports") && (
        <div className="space-y-4">
          {mode === "processing" && canRunManage && (
            <form onSubmit={generateRun} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
              <div className="grid gap-3 sm:grid-cols-4">
                <select required value={runBranchId} onChange={(e) => setRunBranchId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="">Branch *</option>
                  {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
                </select>
                <input type="number" min={2000} max={2100} value={runYear} onChange={(e) => setRunYear(Number(e.target.value))} aria-label="Year" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                <input type="number" min={1} max={12} value={runMonth} onChange={(e) => setRunMonth(Number(e.target.value))} aria-label="Month" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                <button type="submit" disabled={saving} className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{saving ? "Calculating..." : "Calculate Monthly Payroll"}</button>
              </div>
              {employees.filter((emp) => emp.branch_id === runBranchId && emp.employment_status === "active").length > 0 && (
                <div className="space-y-2 rounded-lg bg-slate-50 p-3">
                  <p className="text-xs font-semibold uppercase text-slate-600">Optional Employee Attendance, Overtime &amp; Bonus Overrides</p>
                  <div className="space-y-2">
                    {employees.filter((emp) => emp.branch_id === runBranchId && emp.employment_status === "active").map((emp) => {
                      const row = attInputs[emp.id] || { working_days: "30", present_days: "30", overtime_hours: "0", bonus_amount: "0" };
                      const setField = (k: keyof typeof row, v: string) => setAttInputs((prev) => ({ ...prev, [emp.id]: { ...row, [k]: v } }));
                      return (
                        <div key={emp.id} className="grid items-center gap-2 text-xs sm:grid-cols-5">
                          <span className="truncate font-medium text-slate-800">{emp.employee_code} — {emp.full_name}</span>
                          <input type="number" min="1" max="31" value={row.working_days} onChange={(e) => setField("working_days", e.target.value)} placeholder="Working Days" aria-label={`Working days ${emp.full_name}`} className="rounded border border-slate-300 bg-white px-2 py-1" />
                          <input type="number" min="0" max="31" value={row.present_days} onChange={(e) => setField("present_days", e.target.value)} placeholder="Present Days" aria-label={`Present days ${emp.full_name}`} className="rounded border border-slate-300 bg-white px-2 py-1" />
                          <input type="number" step="0.5" min="0" value={row.overtime_hours} onChange={(e) => setField("overtime_hours", e.target.value)} placeholder="OT Hours" aria-label={`Overtime hours ${emp.full_name}`} className="rounded border border-slate-300 bg-white px-2 py-1" />
                          <input type="number" step="0.01" min="0" value={row.bonus_amount} onChange={(e) => setField("bonus_amount", e.target.value)} placeholder="Bonus" aria-label={`Bonus ${emp.full_name}`} className="rounded border border-slate-300 bg-white px-2 py-1" />
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </form>
          )}
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Payroll #</th>
                    <th className="px-4 py-3">Branch</th>
                    <th className="px-4 py-3">Period</th>
                    <th className="px-4 py-3">Gross</th>
                    <th className="px-4 py-3">Deductions</th>
                    <th className="px-4 py-3">Net Pay</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {runs.map((r) => (
                    <tr key={r.id}>
                      <td data-label="Payroll #" className="px-4 py-3 font-mono text-xs font-semibold">{r.payroll_number}</td>
                      <td data-label="Branch" className="px-4 py-3 text-xs">{r.branch_name}</td>
                      <td data-label="Period" className="px-4 py-3 font-mono text-xs">{r.period_year}-{String(r.period_month).padStart(2, "0")}</td>
                      <td data-label="Gross" className="px-4 py-3 font-mono text-xs">{Number(r.total_gross).toFixed(2)}</td>
                      <td data-label="Deductions" className="px-4 py-3 font-mono text-xs">{Number(r.total_deductions).toFixed(2)}</td>
                      <td data-label="Net Pay" className="px-4 py-3 font-mono text-xs font-bold">{Number(r.total_net).toFixed(2)}</td>
                      <td data-label="Status" className="px-4 py-3 text-xs font-semibold uppercase">{r.status.replace("_", " ")}</td>
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex flex-wrap gap-2">
                          {r.status === "calculated" && canRunManage && <button type="button" onClick={() => void runAction(r.id, "submit")} className="text-xs font-semibold text-blue-700 hover:underline">Submit</button>}
                          {(r.status === "calculated" || r.status === "pending_approval") && canApprove && <button type="button" onClick={() => void runAction(r.id, "approve")} className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700 hover:underline"><CheckCircle2 className="h-3.5 w-3.5" />Approve</button>}
                          {r.status === "approved" && canPost && <button type="button" onClick={() => void runAction(r.id, "post")} className="text-xs font-semibold text-emerald-800 hover:underline">Post GL</button>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {mode === "payments" && (
        <div className="space-y-4">
          {canPay && (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
              {!loading && cbAccounts.length === 0 && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
                  <span>
                    No Cash or Bank accounts exist for your organization yet. Add a Bank or Cash account to select it in the disbursement dropdown.
                  </span>
                  <div className="flex items-center gap-2">
                    {canManageCashBank && (
                      <button
                        type="button"
                        onClick={() => setShowQuickBank((v) => !v)}
                        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-amber-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-900"
                      >
                        <Landmark className="h-3.5 w-3.5" />
                        {showQuickBank ? "Close Form" : "Add Bank / Cash Account"}
                      </button>
                    )}
                    <Link
                      href={session?.module === "accountant" ? "/accountant/finance/cash-bank" : "/admin/finance/cash-bank"}
                      className="inline-flex min-h-9 items-center rounded-lg border border-amber-400 bg-white px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100"
                    >
                      Open Cash &amp; Bank
                    </Link>
                  </div>
                </div>
              )}

              {showQuickBank && canManageCashBank && (
                <form onSubmit={createQuickBankAccount} className="space-y-3 rounded-lg border border-emerald-200 bg-emerald-50/50 p-4">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-semibold uppercase text-emerald-900">Quick Add Bank / Cash Account</h3>
                    <button type="button" onClick={() => setShowQuickBank(false)} className="text-xs text-slate-600 hover:underline">Cancel</button>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <select value={qbType} onChange={(e) => setQbType(e.target.value as "bank" | "cash")} className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
                      <option value="bank">Bank Account</option>
                      <option value="cash">Cash Account</option>
                    </select>
                    <input required value={qbCode} onChange={(e) => setQbCode(e.target.value)} placeholder="Code (e.g. BNK-01) *" className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-sm uppercase" />
                    <input required value={qbName} onChange={(e) => setQbName(e.target.value)} placeholder="Account Name (e.g. Main Bank) *" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm" />
                    {qbType === "bank" && (
                      <input value={qbBankName} onChange={(e) => setQbBankName(e.target.value)} placeholder="Bank Name (e.g. HBL / Meezan)" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm" />
                    )}
                    <input value={qbAccountNumber} onChange={(e) => setQbAccountNumber(e.target.value)} placeholder="Account Number (optional)" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm" />
                    <input type="number" step="0.01" value={qbOpeningBal} onChange={(e) => setQbOpeningBal(e.target.value)} placeholder="Opening Balance" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm" />
                    <select value={qbBranchId} onChange={(e) => setQbBranchId(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
                      <option value="">All Branches (Organization-wide)</option>
                      {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
                    </select>
                    {glAccounts.length > 0 && (
                      <select value={qbGlId} onChange={(e) => setQbGlId(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
                        <option value="">Auto-link Asset GL Account</option>
                        {glAccounts.filter((g) => g.category === "assets").map((g) => (
                          <option key={g.id} value={g.id}>{g.code} — {g.name}</option>
                        ))}
                      </select>
                    )}
                  </div>
                  {glAccounts.length === 0 && (
                    <p className="text-xs text-slate-600">
                      Your Chart of Accounts will be initialized automatically and linked to the default {qbType === "bank" ? "Bank (1020)" : "Cash (1010)"} account.
                    </p>
                  )}
                  <div className="flex justify-end">
                    <button type="submit" disabled={saving} className="min-h-10 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60">
                      {saving ? "Saving..." : "Save & Select Account"}
                    </button>
                  </div>
                </form>
              )}

              <div className="flex flex-wrap items-center gap-3">
                <label className="text-xs font-semibold uppercase text-slate-600">Disburse From Account:</label>
                <select value={payCbaId} onChange={(e) => setPayCbaId(e.target.value)} className="min-w-[230px] rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
                  <option value="">
                    {cbAccounts.length === 0 ? "No Cash/Bank Accounts Found" : "Select Cash/Bank Account"}
                  </option>
                  {cbAccounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      [{a.account_type.toUpperCase()}] {a.bank_name ? `${a.bank_name} — ` : ""}{a.name} ({Number(a.current_balance).toFixed(2)})
                    </option>
                  ))}
                </select>
                {canManageCashBank && cbAccounts.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setShowQuickBank((v) => !v)}
                    className="inline-flex min-h-10 items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    <Plus className="h-3.5 w-3.5" /> Add Bank/Cash
                  </button>
                )}
                <input type="date" value={payDate} onChange={(e) => setPayDate(e.target.value)} aria-label="Payment Date" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                <select value={payMethod} onChange={(e) => setPayMethod(e.target.value as typeof payMethod)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="bank_transfer">Bank Transfer</option>
                  <option value="cash">Cash</option>
                  <option value="cheque">Cheque</option>
                  <option value="other">Other</option>
                </select>
                <input value={payRef} onChange={(e) => setPayRef(e.target.value)} placeholder="Reference #" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                {runs.filter((r) => r.status === "posted").map((r) => (
                  <button key={r.id} type="button" disabled={saving || !payCbaId} onClick={() => void payBulk(r)} className="min-h-10 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white disabled:opacity-60">
                    Bulk Pay {r.payroll_number} ({Math.max(0, Number(r.total_net) - Number(r.paid_amount)).toFixed(2)})
                  </button>
                ))}
                {canPost && runs.filter((r) => r.status === "approved").map((r) => (
                  <button key={r.id} type="button" disabled={saving} onClick={() => void runAction(r.id, "post")} className="min-h-10 rounded-lg border border-emerald-700 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-900 hover:bg-emerald-100 disabled:opacity-60">
                    Post {r.payroll_number} to GL First ({Number(r.total_net).toFixed(2)})
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Payment #</th>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Recipient</th>
                    <th className="px-4 py-3">Account</th>
                    <th className="px-4 py-3">Method</th>
                    <th className="px-4 py-3">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {payments.map((p) => (
                    <tr key={p.id}>
                      <td data-label="Payment #" className="px-4 py-3 font-mono text-xs font-semibold">{p.payment_number}</td>
                      <td data-label="Date" className="px-4 py-3 text-xs">{p.payment_date}</td>
                      <td data-label="Recipient" className="px-4 py-3 font-medium">{p.employee_name}</td>
                      <td data-label="Account" className="px-4 py-3 text-xs">{p.account_name}</td>
                      <td data-label="Method" className="px-4 py-3 text-xs uppercase">{p.payment_method.replace("_", " ")}</td>
                      <td data-label="Amount" className="px-4 py-3 font-mono text-xs font-bold">{Number(p.amount).toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {mode === "payslips" && (
        !canSalView ? (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
            Payslips require explicit <strong>View Employee Salaries</strong> permission.
          </div>
        ) : (
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="erp-table-wrapper">
              <table className="erp-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Payroll #</th>
                    <th className="px-4 py-3">Employee</th>
                    <th className="px-4 py-3">Gross</th>
                    <th className="px-4 py-3">Deductions</th>
                    <th className="px-4 py-3">Net Pay</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Payslip</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {runs.flatMap((r) =>
                    (r.items || []).map((it) => (
                      <tr key={it.id}>
                        <td data-label="Payroll #" className="px-4 py-3 font-mono text-xs">{r.payroll_number}</td>
                        <td data-label="Employee" className="px-4 py-3 font-medium">{it.employee_code} — {it.employee_name}</td>
                        <td data-label="Gross" className="px-4 py-3 font-mono text-xs">{Number(it.gross_salary).toFixed(2)}</td>
                        <td data-label="Deductions" className="px-4 py-3 font-mono text-xs">{Number(it.deductions_total).toFixed(2)}</td>
                        <td data-label="Net Pay" className="px-4 py-3 font-mono text-xs font-bold">{Number(it.net_salary).toFixed(2)}</td>
                        <td data-label="Status" className="px-4 py-3 text-xs uppercase font-semibold">{it.payment_status}</td>
                        <td data-label="Payslip" className="px-4 py-3">
                          <button
                            type="button"
                            onClick={() => void downloadFile(`/api/v1/payroll/runs/${r.id}/items/${it.id}/payslip.pdf`, `payslip-${it.employee_code}.pdf`)}
                            className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700 hover:underline"
                          >
                            <Download className="h-3.5 w-3.5" /> PDF Payslip
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )
      )}
      <ConfirmDialog
        open={Boolean(empActionTarget)}
        title={
          empActionTarget?.action === "delete"
            ? `Delete employee ${empActionTarget.emp.full_name}?`
            : empActionTarget?.action === "deactivate"
              ? `Deactivate employee ${empActionTarget.emp.full_name}?`
              : `Activate employee ${empActionTarget?.emp.full_name || ""}?`
        }
        description={
          empActionTarget?.action === "delete"
            ? `Permanently delete ${empActionTarget.emp.full_name} (${empActionTarget.emp.employee_code}). Employees with existing payroll runs or salary payments cannot be deleted and should be deactivated instead.`
            : empActionTarget?.action === "deactivate"
              ? `${empActionTarget.emp.full_name} (${empActionTarget.emp.employee_code}) will be marked terminated and excluded from future payroll runs while preserving historical payroll records.`
              : `${empActionTarget?.emp.full_name || ""} will be restored to active status and included in future payroll runs.`
        }
        confirmLabel={
          empActionTarget?.action === "delete"
            ? "Delete Employee"
            : empActionTarget?.action === "deactivate"
              ? "Deactivate"
              : "Activate"
        }
        destructive={empActionTarget?.action !== "activate"}
        busy={saving}
        onConfirm={() => void confirmEmployeeAction()}
        onCancel={() => setEmpActionTarget(null)}
      />
    </div>
  );
}
