from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


AccountCategory = Literal["assets", "liabilities", "equity", "revenue", "cogs", "expenses"]
BalanceSide = Literal["debit", "credit"]
PaymentMethod = Literal["cash", "bank_transfer", "cheque", "other"]
TaxType = Literal["sales_tax", "purchase_tax", "withholding", "vat", "gst", "other"]
MappingKey = Literal[
    "raw_material_inventory", "finished_goods_inventory", "grni_accrual",
    "production_wip", "production_consumption", "finished_goods_production",
    "cost_of_goods_sold", "inventory_adjustment", "inventory_wastage",
    "purchase_returns", "sales_returns",
    "accounts_payable", "accounts_receivable", "sales_revenue",
    "purchase_discount", "sales_discount",
    "salary_expense", "salary_payable", "allowance_expense", "payroll_deduction_payable",
    "default_cash", "default_bank", "retained_earnings",
]


# --- Chart of Accounts ---
class AccountCreateSchema(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=1000)
    category: AccountCategory
    normal_balance: BalanceSide | None = None
    parent_account_id: UUID | None = None
    opening_balance: Decimal = Field(default=Decimal("0"), ge=0)
    opening_balance_type: BalanceSide | None = None
    opening_balance_date: date | None = None


class AccountUpdateSchema(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=1000)
    parent_account_id: UUID | None = None
    clear_parent: bool = False
    is_active: bool | None = None
    opening_balance: Decimal | None = Field(default=None, ge=0)
    opening_balance_type: BalanceSide | None = None
    opening_balance_date: date | None = None


# --- Fiscal Years & Accounting Periods ---
class FiscalYearCreateSchema(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=40)
    start_date: date
    end_date: date
    auto_create_monthly_periods: bool = True


class PeriodActionSchema(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


# --- Tax Rates ---
class TaxRateCreateSchema(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=140)
    tax_type: TaxType
    rate_percent: Decimal = Field(ge=0, le=100)
    output_account_id: UUID | None = None
    input_account_id: UUID | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    description: str | None = Field(default=None, max_length=500)


class TaxRateUpdateSchema(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    rate_percent: Decimal | None = Field(default=None, ge=0, le=100)
    output_account_id: UUID | None = None
    input_account_id: UUID | None = None
    effective_to: date | None = None
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


# --- Accounting Mappings ---
class AccountingMappingUpsertSchema(BaseModel):
    mapping_key: MappingKey
    account_id: UUID
    description: str | None = Field(default=None, max_length=500)


# --- Journal Entries ---
class JournalLineInputSchema(BaseModel):
    account_id: UUID
    branch_id: UUID | None = None
    description: str | None = Field(default=None, max_length=500)
    debit_amount: Decimal = Field(default=Decimal("0"), ge=0)
    credit_amount: Decimal = Field(default=Decimal("0"), ge=0)
    party_type: Literal["supplier", "customer", "employee"] | None = None
    party_id: UUID | None = None
    tax_rate_id: UUID | None = None


class JournalCreateSchema(BaseModel):
    branch_id: UUID | None = None
    entry_date: date
    description: str = Field(min_length=2, max_length=1000)
    reference_number: str | None = Field(default=None, max_length=120)
    idempotency_key: str | None = Field(default=None, max_length=120)
    lines: list[JournalLineInputSchema] = Field(min_length=2)


class JournalUpdateSchema(BaseModel):
    entry_date: date | None = None
    description: str | None = Field(default=None, min_length=2, max_length=1000)
    reference_number: str | None = Field(default=None, max_length=120)
    lines: list[JournalLineInputSchema] | None = Field(default=None, min_length=2)


class RejectReasonSchema(BaseModel):
    reason: str = Field(min_length=2, max_length=500)


class ReverseJournalSchema(BaseModel):
    reversal_date: date | None = None
    reason: str | None = Field(default=None, max_length=500)


# --- Cash & Bank ---
class CashBankAccountCreateSchema(BaseModel):
    branch_id: UUID | None = None
    gl_account_id: UUID
    account_type: Literal["cash", "bank"]
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    bank_name: str | None = Field(default=None, max_length=140)
    account_number: str | None = Field(default=None, max_length=80)
    iban_or_routing: str | None = Field(default=None, max_length=80)
    currency: str = Field(default="PKR", max_length=10)
    opening_balance: Decimal = Field(default=Decimal("0"))


class CashBankTransactionCreateSchema(BaseModel):
    branch_id: UUID
    cash_bank_account_id: UUID
    counter_cash_bank_account_id: UUID | None = None
    counter_gl_account_id: UUID | None = None
    transaction_type: Literal["cash_receipt", "cash_payment", "bank_receipt", "bank_payment", "internal_transfer"]
    transaction_date: date
    amount: Decimal = Field(gt=0)
    payment_method: PaymentMethod = "cash"
    reference_number: str | None = Field(default=None, max_length=120)
    cheque_number: str | None = Field(default=None, max_length=80)
    cheque_date: date | None = None
    description: str = Field(min_length=2, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)


class BankReconcileSchema(BaseModel):
    statement_reference: str = Field(min_length=1, max_length=120)


# --- Accounts Payable & Receivable ---
class InvoiceLineInputSchema(BaseModel):
    product_id: UUID | None = None
    account_id: UUID | None = None
    description: str = Field(min_length=1, max_length=240)
    quantity: Decimal = Field(gt=0)
    unit: str = Field(default="KG", max_length=24)
    unit_price: Decimal = Field(ge=0)
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    tax_rate_id: UUID | None = None


class SupplierInvoiceCreateSchema(BaseModel):
    branch_id: UUID
    supplier_id: UUID
    purchase_order_id: UUID | None = None
    purchase_receipt_id: UUID | None = None
    supplier_bill_number: str | None = Field(default=None, max_length=100)
    invoice_date: date
    due_date: date
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)
    post_immediately: bool = True
    items: list[InvoiceLineInputSchema] = Field(min_length=1)


class SupplierInvoiceUpdateSchema(BaseModel):
    supplier_bill_number: str | None = Field(default=None, max_length=100)
    invoice_date: date | None = None
    due_date: date | None = None
    discount_amount: Decimal | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1000)
    items: list[InvoiceLineInputSchema] | None = Field(default=None, min_length=1)


class SupplierCreditNoteCreateSchema(BaseModel):
    branch_id: UUID
    supplier_id: UUID
    supplier_invoice_id: UUID | None = None
    credit_date: date
    reason: str = Field(min_length=2, max_length=1000)
    subtotal: Decimal = Field(gt=0)
    tax_rate_id: UUID | None = None


class SupplierPaymentCreateSchema(BaseModel):
    branch_id: UUID
    supplier_id: UUID
    supplier_invoice_id: UUID | None = None
    cash_bank_account_id: UUID
    payment_date: date
    amount: Decimal = Field(gt=0)
    payment_method: PaymentMethod = "bank_transfer"
    reference_number: str | None = Field(default=None, max_length=120)
    cheque_number: str | None = Field(default=None, max_length=80)
    cheque_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)


class CustomerInvoiceCreateSchema(BaseModel):
    branch_id: UUID
    customer_id: UUID
    sales_order_id: UUID | None = None
    sales_dispatch_id: UUID | None = None
    invoice_date: date
    due_date: date
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)
    post_immediately: bool = True
    items: list[InvoiceLineInputSchema] = Field(min_length=1)


class CustomerInvoiceUpdateSchema(BaseModel):
    invoice_date: date | None = None
    due_date: date | None = None
    discount_amount: Decimal | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1000)
    items: list[InvoiceLineInputSchema] | None = Field(default=None, min_length=1)


class CustomerCreditNoteCreateSchema(BaseModel):
    branch_id: UUID
    customer_id: UUID
    customer_invoice_id: UUID | None = None
    credit_date: date
    reason: str = Field(min_length=2, max_length=1000)
    subtotal: Decimal = Field(gt=0)
    tax_rate_id: UUID | None = None


class CustomerPaymentCreateSchema(BaseModel):
    branch_id: UUID
    customer_id: UUID
    customer_invoice_id: UUID | None = None
    cash_bank_account_id: UUID
    payment_date: date
    amount: Decimal = Field(gt=0)
    payment_method: PaymentMethod = "bank_transfer"
    reference_number: str | None = Field(default=None, max_length=120)
    cheque_number: str | None = Field(default=None, max_length=80)
    cheque_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)


# --- Expense Management ---
class ExpenseCategoryCreateSchema(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=140)
    default_gl_account_id: UUID | None = None
    description: str | None = Field(default=None, max_length=500)


class ExpenseCreateSchema(BaseModel):
    branch_id: UUID
    expense_category_id: UUID
    gl_account_id: UUID | None = None
    cash_bank_account_id: UUID | None = None
    expense_date: date
    amount: Decimal = Field(gt=0)
    tax_rate_id: UUID | None = None
    payment_method: PaymentMethod = "cash"
    description: str = Field(min_length=2, max_length=1000)
    supporting_document_ref: str | None = Field(default=None, max_length=160)
    idempotency_key: str | None = Field(default=None, max_length=120)


class ExpensePostSchema(BaseModel):
    cash_bank_account_id: UUID | None = None


# --- Payroll & Employee Management ---
class EmployeeCreateSchema(BaseModel):
    branch_id: UUID
    employee_code: str | None = Field(default=None, max_length=60)
    full_name: str = Field(min_length=2, max_length=160)
    email: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    national_id: str | None = Field(default=None, max_length=60)
    address: str | None = Field(default=None, max_length=500)
    department: str = Field(default="Operations", max_length=100)
    designation: str = Field(default="Staff", max_length=120)
    joining_date: date
    employment_status: Literal["active", "on_leave", "suspended", "terminated"] = "active"
    bank_name: str | None = Field(default=None, max_length=120)
    bank_account_number: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)


class EmployeeUpdateSchema(BaseModel):
    branch_id: UUID | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    email: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    department: str | None = Field(default=None, max_length=100)
    designation: str | None = Field(default=None, max_length=120)
    employment_status: Literal["active", "on_leave", "suspended", "terminated"] | None = None
    bank_name: str | None = Field(default=None, max_length=120)
    bank_account_number: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)


class SalaryComponentCreateSchema(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=140)
    component_type: Literal["earning", "deduction"]
    calculation_type: Literal["fixed", "percentage_of_basic"] = "fixed"
    default_amount: Decimal = Field(default=Decimal("0"), ge=0)
    is_taxable: bool = True


class SalaryStructureItemInput(BaseModel):
    salary_component_id: UUID
    amount: Decimal = Field(default=Decimal("0"), ge=0)
    percentage: Decimal = Field(default=Decimal("0"), ge=0, le=100)


class SalaryStructureCreateSchema(BaseModel):
    employee_id: UUID
    effective_from: date
    effective_to: date | None = None
    basic_salary: Decimal = Field(ge=0)
    overtime_hourly_rate: Decimal = Field(default=Decimal("0"), ge=0)
    currency: str = Field(default="PKR", max_length=10)
    notes: str | None = Field(default=None, max_length=500)
    items: list[SalaryStructureItemInput] = Field(default_factory=list)


class AttendanceInputItem(BaseModel):
    employee_id: UUID
    working_days: int = Field(default=30, gt=0, le=31)
    present_days: Decimal = Field(default=Decimal("30"), ge=0, le=31)
    overtime_hours: Decimal = Field(default=Decimal("0"), ge=0)
    bonus_amount: Decimal = Field(default=Decimal("0"), ge=0)


class PayrollRunCreateSchema(BaseModel):
    branch_id: UUID
    period_year: int = Field(ge=2000, le=2100)
    period_month: int = Field(ge=1, le=12)
    notes: str | None = Field(default=None, max_length=1000)
    attendance: list[AttendanceInputItem] = Field(default_factory=list)


class PayrollPaymentCreateSchema(BaseModel):
    payroll_run_item_id: UUID | None = None  # None = bulk pay all unpaid items in run
    cash_bank_account_id: UUID
    payment_date: date
    amount: Decimal | None = Field(default=None, gt=0)
    payment_method: PaymentMethod = "bank_transfer"
    reference_number: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=120)


# ============================================================================
# KHATA (PARTY LEDGER) STRICT PAYLOAD SCHEMAS
# ============================================================================


class SupplierOpeningBalanceSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(ge=0)
    balance_type: Literal["payable", "advance"] = "payable"
    as_of_date: date | None = None
    branch_id: UUID | None = None


class CustomerOpeningBalanceSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(ge=0)
    balance_type: Literal["receivable", "advance"] = "receivable"
    as_of_date: date | None = None
    branch_id: UUID | None = None


class KhataAdvanceAllocationSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_id: UUID
    invoice_id: UUID
    amount: Decimal = Field(gt=0)
    allocation_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)


class KhataPaymentCreateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: UUID
    invoice_id: UUID | None = None
    cash_bank_account_id: UUID
    payment_date: date
    amount: Decimal = Field(gt=0)
    payment_method: PaymentMethod = "bank_transfer"
    reference_number: str | None = Field(default=None, max_length=120)
    cheque_number: str | None = Field(default=None, max_length=80)
    cheque_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)
