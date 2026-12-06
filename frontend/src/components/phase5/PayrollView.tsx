"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Briefcase, CheckCircle2, Download, Plus, Wallet } from "lucide-react";
import { API_BASE, ApiError, apiRequest, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  CashBankAccount,
  EmployeeRecord,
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

  const [employees, setEmployees] = useState<EmployeeRecord[]>([]);
  const [components, setComponents] = useState<SalaryComponentRecord[]>([]);
  const [structures, setStructures] = useState<SalaryStructureRecord[]>([]);
  const [runs, setRuns] = useState<PayrollRunRecord[]>([]);
  const [payments, setPayments] = useState<PaymentRecord[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [cbAccounts, setCbAccounts] = useState<CashBankAccount[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Employee form
  const [empBranchId, setEmpBranchId] = useState("");
  const [empName, setEmpName] = useState("");
  const [empDept, setEmpDept] = useState("Production");
  const [empDesig, setEmpDesig] = useState("Mill Operator");
  const [empJoin, setEmpJoin] = useState(new Date().toISOString().slice(0, 10));

  // Salary structure form
  const [stEmpId, setStEmpId] = useState("");
  const [stBasic, setStBasic] = useState("45000");
  const [stOtRate, setStOtRate] = useState("400");
  const [compCode, setCompCode] = useState("");
  const [compName, setCompName] = useState("");
  const [compType, setCompType] = useState<"earning" | "deduction">("earning");
  const [compAmt, setCompAmt] = useState("5000");

  // Run form
  const [runBranchId, setRunBranchId] = useState("");
  const [runYear, setRunYear] = useState(new Date().getFullYear());
  const [runMonth, setRunMonth] = useState(new Date().getMonth() + 1);
  const [payCbaId, setPayCbaId] = useState("");

  const load = useCallback(async () => {
    setError(null);
    try {
      const brEndpoint = session?.module === "accountant" ? "/api/v1/accountant/branches" : "/api/v1/branches";
      const [bRes, cbRes] = await Promise.all([
        apiRequest<{ branches: Branch[] }>(brEndpoint).catch(() => ({ branches: [] })),
        apiRequest<{ accounts: CashBankAccount[] }>("/api/v1/finance/cash-bank/accounts").catch(() => ({ accounts: [] })),
      ]);
      setBranches(bRes.branches);
      setCbAccounts(cbRes.accounts);
      if (!empBranchId && bRes.branches.length > 0) setEmpBranchId(bRes.branches[0].id);
      if (!runBranchId && bRes.branches.length > 0) setRunBranchId(bRes.branches[0].id);
      if (!payCbaId && cbRes.accounts.length > 0) setPayCbaId(cbRes.accounts[0].id);

      const eRes = await apiRequest<{ employees: EmployeeRecord[] }>("/api/v1/payroll/employees").catch(() => ({ employees: [] }));
      setEmployees(eRes.employees);

      if (canSalView || canRunManage) {
        const [cRes, rRes] = await Promise.all([
          apiRequest<{ components: SalaryComponentRecord[] }>("/api/v1/payroll/salary-components").catch(() => ({ components: [] })),
          apiRequest<{ runs: PayrollRunRecord[] }>("/api/v1/payroll/runs").catch(() => ({ runs: [] })),
        ]);
        setComponents(cRes.components);
        setRuns(rRes.runs);
      }
      if (canSalView) {
        const [sRes, pRes] = await Promise.all([
          apiRequest<{ structures: SalaryStructureRecord[] }>("/api/v1/payroll/salary-structures").catch(() => ({ structures: [] })),
          apiRequest<{ payments: PaymentRecord[] }>("/api/v1/payroll/payments").catch(() => ({ payments: [] })),
        ]);
        setStructures(sRes.structures);
        setPayments(pRes.payments);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load payroll data.");
    }
  }, [session?.module, empBranchId, runBranchId, payCbaId, canSalView, canRunManage]);

  useEffect(() => {
    void load();
  }, [load]);

  const addEmployee = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/payroll/employees", {
        method: "POST",
        body: {
          branch_id: empBranchId,
          full_name: empName,
          department: empDept,
          designation: empDesig,
          joining_date: empJoin,
        },
      });
      setEmpName("");
      setNotice("Employee registered.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to register employee.");
    }
  };

  const addComponent = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest("/api/v1/payroll/salary-components", {
        method: "POST",
        body: { code: compCode, name: compName, component_type: compType, default_amount: compAmt },
      });
      setCompCode("");
      setCompName("");
      setNotice("Salary component created.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create component.");
    }
  };

  const addStructure = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest("/api/v1/payroll/salary-structures", {
        method: "POST",
        body: {
          employee_id: stEmpId,
          effective_from: new Date().toISOString().slice(0, 10),
          basic_salary: stBasic,
          overtime_hourly_rate: stOtRate,
          items: components.slice(0, 2).map((c) => ({ salary_component_id: c.id, amount: c.default_amount, percentage: "0" })),
        },
      });
      setNotice("Salary structure saved.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save salary structure.");
    }
  };

  const generateRun = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/payroll/runs", {
        method: "POST",
        body: { branch_id: runBranchId, period_year: runYear, period_month: runMonth },
      });
      setNotice("Monthly payroll run calculated.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to calculate payroll run.");
    }
  };

  const runAction = async (runId: string, action: "submit" | "approve" | "post") => {
    setError(null);
    try {
      await apiRequest(`/api/v1/payroll/runs/${runId}/${action}`, { method: "POST" });
      setNotice(`Payroll run ${action} succeeded.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Failed to ${action} payroll.`);
    }
  };

  const payBulk = async (run: PayrollRunRecord) => {
    if (!payCbaId) {
      setError("Create or select a Cash/Bank account before disbursing salaries.");
      return;
    }
    try {
      await apiRequest(`/api/v1/payroll/runs/${run.id}/payments`, {
        method: "POST",
        body: {
          cash_bank_account_id: payCbaId,
          payment_date: new Date().toISOString().slice(0, 10),
          payment_method: "bank_transfer",
        },
      });
      setNotice(`Bulk salary payment disbursed for ${run.payroll_number}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Salary disbursement failed.");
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

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            {mode === "payments" ? <Wallet className="h-6 w-6 text-emerald-700" /> : <Briefcase className="h-6 w-6 text-emerald-700" />}
            {titles[mode]}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Branch-isolated feed mill payroll with confidential salary privacy controls and GL integration.
          </p>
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
              <input type="date" required value={empJoin} onChange={(e) => setEmpJoin(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <button type="submit" className="inline-flex min-h-11 items-center justify-center gap-1 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white sm:col-span-2 lg:col-span-5">
                <Plus className="h-4 w-4" /> Register Employee
              </button>
            </form>
          )}
          <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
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
                      <td data-label="Status" className="px-4 py-3 text-xs font-semibold uppercase">{e.employment_status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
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
                  </div>
                  <button type="submit" className="min-h-10 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white">Save Structure</button>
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
            <form onSubmit={generateRun} className="grid gap-3 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-4">
              <select required value={runBranchId} onChange={(e) => setRunBranchId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">Branch *</option>
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
              <input type="number" min={2000} max={2100} value={runYear} onChange={(e) => setRunYear(Number(e.target.value))} className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <input type="number" min={1} max={12} value={runMonth} onChange={(e) => setRunMonth(Number(e.target.value))} className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <button type="submit" className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white">Calculate Monthly Payroll</button>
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
            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4">
              <label className="text-xs font-semibold uppercase text-slate-600">Disburse From Account:</label>
              <select value={payCbaId} onChange={(e) => setPayCbaId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">Select Cash/Bank Account</option>
                {cbAccounts.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.current_balance})</option>)}
              </select>
              {runs.filter((r) => r.status === "posted").map((r) => (
                <button key={r.id} type="button" onClick={() => void payBulk(r)} className="min-h-10 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white">
                  Bulk Pay {r.payroll_number} ({Number(r.total_net).toFixed(2)})
                </button>
              ))}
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
    </div>
  );
}
