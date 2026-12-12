export interface GLAccount {
  id: string;
  code: string;
  name: string;
  description: string | null;
  category: "assets" | "liabilities" | "equity" | "revenue" | "cogs" | "expenses";
  normal_balance: "debit" | "credit";
  parent_account_id: string | null;
  parent_code?: string | null;
  parent_name?: string | null;
  is_active: boolean;
  opening_balance: string;
  opening_balance_type: "debit" | "credit";
  current_balance?: string;
}

export interface AccountingPeriod {
  id: string;
  fiscal_year_id: string;
  period_number: number;
  name: string;
  start_date: string;
  end_date: string;
  status: "open" | "closed" | "locked";
  reopen_reason: string | null;
}

export interface FiscalYear {
  id: string;
  name: string;
  code: string;
  start_date: string;
  end_date: string;
  status: "open" | "closed" | "locked";
  closing_journal_id: string | null;
  periods?: AccountingPeriod[];
}

export interface TaxRate {
  id: string;
  code: string;
  name: string;
  tax_type: string;
  rate_percent: string;
  output_account_id: string | null;
  input_account_id: string | null;
  output_account_name?: string | null;
  input_account_name?: string | null;
  effective_from: string;
  effective_to: string | null;
  is_active: boolean;
}

export interface AccountingMapping {
  id: string;
  mapping_key: string;
  account_id: string;
  account_code?: string | null;
  account_name?: string | null;
  description: string | null;
  is_active: boolean;
}

export interface JournalLine {
  id: string;
  line_number: number;
  account_id: string;
  account_code?: string | null;
  account_name?: string | null;
  description: string | null;
  debit_amount: string;
  credit_amount: string;
}

export interface JournalEntry {
  id: string;
  branch_id: string | null;
  branch_name?: string | null;
  journal_number: string;
  entry_date: string;
  description: string;
  reference_number: string | null;
  source_type: string;
  status: "draft" | "pending_approval" | "approved" | "posted" | "rejected" | "reversed";
  total_debit: string;
  total_credit: string;
  rejected_reason: string | null;
  lines?: JournalLine[];
}

export interface CashBankAccount {
  id: string;
  branch_id: string | null;
  branch_name?: string | null;
  gl_account_id: string;
  gl_account_code?: string | null;
  gl_account_name?: string | null;
  account_type: "cash" | "bank";
  code: string;
  name: string;
  bank_name: string | null;
  account_number: string | null;
  currency: string;
  opening_balance: string;
  current_balance: string;
  is_active: boolean;
}

export interface CashBankTransaction {
  id: string;
  branch_id: string;
  branch_name?: string | null;
  cash_bank_account_id: string;
  account_name?: string | null;
  transaction_number: string;
  transaction_type: string;
  transaction_date: string;
  amount: string;
  payment_method: string;
  reference_number: string | null;
  cheque_number: string | null;
  description: string;
  status: string;
  is_reconciled: boolean;
  statement_reference: string | null;
}

export interface InvoiceLineItem {
  id: string;
  description: string;
  quantity: string;
  unit?: string | null;
  unit_price: string;
  tax_rate_id?: string | null;
  tax_amount: string;
  line_total: string;
}

export interface SupplierInvoice {
  id: string;
  branch_id: string;
  branch_name?: string | null;
  supplier_id: string;
  supplier_name?: string | null;
  invoice_number: string;
  supplier_bill_number: string | null;
  invoice_date: string;
  due_date: string;
  subtotal: string;
  discount_amount: string;
  tax_amount: string;
  total_amount: string;
  paid_amount: string;
  credit_note_amount: string;
  balance_due: string;
  status: string;
  notes?: string | null;
  items?: InvoiceLineItem[];
}

export interface CustomerInvoice {
  id: string;
  branch_id: string;
  branch_name?: string | null;
  customer_id: string;
  customer_name?: string | null;
  invoice_number: string;
  invoice_date: string;
  due_date: string;
  subtotal: string;
  discount_amount: string;
  tax_amount: string;
  total_amount: string;
  paid_amount: string;
  credit_note_amount: string;
  balance_due: string;
  status: string;
  notes?: string | null;
  items?: InvoiceLineItem[];
}

export interface PaymentRecord {
  id: string;
  branch_id: string;
  payment_number?: string;
  receipt_number?: string;
  payment_date: string;
  amount: string;
  payment_method: string;
  reference_number: string | null;
  cheque_number?: string | null;
  supplier_name?: string | null;
  customer_name?: string | null;
  employee_name?: string | null;
  account_name?: string | null;
  invoice_number?: string | null;
  status: string;
}

export interface ExpenseCategory {
  id: string;
  code: string;
  name: string;
  default_gl_account_id: string | null;
  gl_account_name?: string | null;
  is_active: boolean;
}

export interface ExpenseRecord {
  id: string;
  branch_id: string;
  branch_name?: string | null;
  cash_bank_account_id?: string | null;
  expense_number: string;
  expense_date: string;
  category_name?: string | null;
  account_name?: string | null;
  amount: string;
  tax_amount: string;
  total_amount: string;
  payment_method: string;
  description: string;
  supporting_document_ref: string | null;
  status: string;
}

export interface EmployeeRecord {
  id: string;
  branch_id: string;
  branch_name?: string | null;
  employee_code: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  department: string;
  designation: string;
  joining_date: string;
  employment_status: string;
  bank_name?: string | null;
  bank_account_number?: string | null;
}

export interface SalaryComponentRecord {
  id: string;
  code: string;
  name: string;
  component_type: "earning" | "deduction";
  calculation_type: "fixed" | "percentage_of_basic";
  default_amount: string;
  is_taxable: boolean;
  is_active: boolean;
}

export interface SalaryStructureRecord {
  id: string;
  employee_id: string;
  employee_name?: string | null;
  employee_code?: string | null;
  effective_from: string;
  basic_salary: string;
  overtime_hourly_rate: string;
  currency: string;
  is_active: boolean;
  items?: Array<{
    id: string;
    salary_component_id: string;
    component_name?: string | null;
    component_type?: string | null;
    amount: string;
    percentage: string;
  }>;
}

export interface PayrollRunItemRecord {
  id: string;
  payroll_run_id: string;
  employee_id: string;
  employee_name?: string | null;
  employee_code?: string | null;
  department?: string | null;
  designation?: string | null;
  working_days: number;
  present_days: string;
  overtime_hours: string;
  basic_salary: string;
  allowances_total: string;
  overtime_amount: string;
  bonus_amount: string;
  gross_salary: string;
  deductions_total: string;
  net_salary: string;
  paid_amount: string;
  payment_status: string;
}

export interface PayrollRunRecord {
  id: string;
  branch_id: string;
  branch_name?: string | null;
  payroll_number: string;
  period_year: number;
  period_month: number;
  period_start_date: string;
  period_end_date: string;
  status: string;
  total_gross: string;
  total_deductions: string;
  total_net: string;
  paid_amount: string;
  items?: PayrollRunItemRecord[];
}

export interface KhataPagination {
  page: number;
  per_page: number;
  total: number;
  total_pages: number;
}

export interface SupplierKhataDirectorySummary {
  supplier_count: number;
  total_payable: string;
  total_unallocated_advance: string;
  total_invoiced: string;
  total_paid: string;
}

export interface CustomerKhataDirectorySummary {
  customer_count: number;
  total_receivable: string;
  total_unallocated_advance: string;
  total_invoiced: string;
  total_received: string;
}

export interface SupplierKhataRow {
  id: string;
  supplier_code: string;
  company_name: string;
  phone: string | null;
  city: string | null;
  is_active: boolean;
  opening_balance: string;
  total_invoiced: string;
  total_paid: string;
  total_credit_notes: string;
  advance_balance: string;
  outstanding_balance: string;
  balance_side: "payable" | "advance" | "settled";
  last_transaction_date: string | null;
}

export interface CustomerKhataRow {
  id: string;
  customer_code: string;
  business_name: string;
  phone: string | null;
  city: string | null;
  is_active: boolean;
  opening_balance: string;
  total_invoiced: string;
  total_received: string;
  total_credit_notes: string;
  advance_balance: string;
  outstanding_balance: string;
  balance_side: "receivable" | "advance" | "settled";
  last_transaction_date: string | null;
}

export interface KhataStatementLine {
  date: string;
  type:
    | "opening_balance"
    | "brought_forward"
    | "purchase_invoice"
    | "sales_invoice"
    | "payment"
    | "advance_payment"
    | "receipt"
    | "advance_receipt"
    | "credit_note";
  number: string;
  reference: string | null;
  particulars: string;
  payment_method: string | null;
  invoice_id: string | null;
  payment_id: string | null;
  debit: string;
  credit: string;
  balance: string;
  status: string;
}

export interface PartyAdvanceAllocationRecord {
  id: string;
  party_type: "supplier" | "customer";
  branch_id: string;
  supplier_id: string | null;
  customer_id: string | null;
  supplier_payment_id: string | null;
  customer_payment_id: string | null;
  supplier_invoice_id: string | null;
  customer_invoice_id: string | null;
  allocation_date: string;
  amount: string;
  notes: string | null;
  created_at?: string | null;
}

export interface KhataGlReconciliation {
  party_type: "supplier" | "customer";
  party_id: string;
  control_account: string;
  khata_balance: string;
  gl_balance: string;
  difference: string;
  is_reconciled: boolean;
}

export interface KhataPartyProfile {
  id: string;
  branch_id?: string | null;
  supplier_code?: string;
  company_name?: string;
  customer_code?: string;
  business_name?: string;
  contact_person?: string | null;
  phone?: string | null;
  email?: string | null;
  city?: string | null;
  address?: string | null;
  ntn_number?: string | null;
  is_active?: boolean;
  opening_balance?: string;
  opening_balance_type?: string;
  opening_balance_date?: string | null;
  opening_balance_journal_id?: string | null;
}

export interface KhataPaymentOption {
  id: string;
  branch_id: string;
  payment_number?: string;
  receipt_number?: string;
  payment_date: string;
  amount: string;
  unallocated_amount?: string;
  is_advance?: boolean;
  payment_method: string;
  reference_number?: string | null;
  status: string;
}

export interface KhataStatementResponse {
  party_type: "supplier" | "customer";
  supplier?: KhataPartyProfile;
  customer?: KhataPartyProfile;
  date_from: string | null;
  date_to: string | null;
  opening_balance: string;
  brought_forward: string;
  period_debits: string;
  period_credits: string;
  closing_balance: string;
  total_invoiced: string;
  total_paid?: string;
  total_received?: string;
  total_credit_notes: string;
  advance_balance: string;
  outstanding_balance: string;
  balance_side: "payable" | "receivable" | "advance" | "settled";
  statement_lines: KhataStatementLine[];
  advance_allocations: PartyAdvanceAllocationRecord[];
  open_invoices: Array<SupplierInvoice | CustomerInvoice>;
  unallocated_advances: KhataPaymentOption[];
  gl_reconciliation?: KhataGlReconciliation | null;
}
