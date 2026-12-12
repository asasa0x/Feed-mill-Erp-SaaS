from __future__ import annotations

import uuid

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.extensions import db
from app.models.entities import TimestampMixin
from app.models.inventory import dec_str


def _uuid(val) -> str | None:
    return str(val) if val is not None else None


def _dt(val) -> str | None:
    return val.isoformat() if val is not None else None


# ============================================================================
# 1. CHART OF ACCOUNTS, FISCAL YEARS, PERIODS, TAXES, MAPPINGS & JOURNALS
# ============================================================================


class ChartOfAccount(TimestampMixin, db.Model):
    __tablename__ = "chart_of_accounts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    code = Column(String(40), nullable=False)
    name = Column(String(180), nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(24), nullable=False)
    normal_balance = Column(String(10), nullable=False)
    parent_account_id = Column(UUID(as_uuid=True), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    is_system = Column(Boolean, nullable=False, default=False)
    opening_balance = Column(Numeric(18, 4), nullable=False, default=0)
    opening_balance_type = Column(String(10), nullable=False, default="debit")
    opening_balance_date = Column(Date, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, parent_code: str | None = None, parent_name: str | None = None, current_balance: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "code": self.code,
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "normal_balance": self.normal_balance,
            "parent_account_id": _uuid(self.parent_account_id),
            "is_active": self.is_active,
            "is_system": self.is_system,
            "opening_balance": dec_str(self.opening_balance),
            "opening_balance_type": self.opening_balance_type,
            "opening_balance_date": _dt(self.opening_balance_date),
            "created_by": str(self.created_by),
            "created_at": _dt(self.created_at),
            "updated_at": _dt(self.updated_at),
        }
        if parent_code is not None:
            data["parent_code"] = parent_code
        if parent_name is not None:
            data["parent_name"] = parent_name
        if current_balance is not None:
            data["current_balance"] = current_balance
        return data


class FiscalYear(TimestampMixin, db.Model):
    __tablename__ = "fiscal_years"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    name = Column(String(120), nullable=False)
    code = Column(String(40), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    status = Column(String(20), nullable=False, default="open")
    closing_journal_id = Column(UUID(as_uuid=True), nullable=True)
    closed_by = Column(UUID(as_uuid=True), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, periods: list[dict] | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "name": self.name,
            "code": self.code,
            "start_date": _dt(self.start_date),
            "end_date": _dt(self.end_date),
            "status": self.status,
            "closing_journal_id": _uuid(self.closing_journal_id),
            "closed_by": _uuid(self.closed_by),
            "closed_at": _dt(self.closed_at),
            "created_at": _dt(self.created_at),
        }
        if periods is not None:
            data["periods"] = periods
        return data


class AccountingPeriod(TimestampMixin, db.Model):
    __tablename__ = "accounting_periods"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    fiscal_year_id = Column(UUID(as_uuid=True), nullable=False)
    period_number = Column(Integer, nullable=False)
    name = Column(String(120), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    status = Column(String(20), nullable=False, default="open")
    locked_by = Column(UUID(as_uuid=True), nullable=True)
    locked_at = Column(DateTime(timezone=True), nullable=True)
    reopened_by = Column(UUID(as_uuid=True), nullable=True)
    reopened_at = Column(DateTime(timezone=True), nullable=True)
    reopen_reason = Column(Text, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "fiscal_year_id": str(self.fiscal_year_id),
            "period_number": self.period_number,
            "name": self.name,
            "start_date": _dt(self.start_date),
            "end_date": _dt(self.end_date),
            "status": self.status,
            "locked_by": _uuid(self.locked_by),
            "locked_at": _dt(self.locked_at),
            "reopened_by": _uuid(self.reopened_by),
            "reopened_at": _dt(self.reopened_at),
            "reopen_reason": self.reopen_reason,
        }


class TaxRate(TimestampMixin, db.Model):
    __tablename__ = "tax_rates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    code = Column(String(40), nullable=False)
    name = Column(String(140), nullable=False)
    tax_type = Column(String(24), nullable=False)
    rate_percent = Column(Numeric(8, 4), nullable=False)
    output_account_id = Column(UUID(as_uuid=True), nullable=True)
    input_account_id = Column(UUID(as_uuid=True), nullable=True)
    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, output_account_name: str | None = None, input_account_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "code": self.code,
            "name": self.name,
            "tax_type": self.tax_type,
            "rate_percent": dec_str(self.rate_percent),
            "output_account_id": _uuid(self.output_account_id),
            "input_account_id": _uuid(self.input_account_id),
            "effective_from": _dt(self.effective_from),
            "effective_to": _dt(self.effective_to),
            "description": self.description,
            "is_active": self.is_active,
            "created_at": _dt(self.created_at),
        }
        if output_account_name is not None:
            data["output_account_name"] = output_account_name
        if input_account_name is not None:
            data["input_account_name"] = input_account_name
        return data


class AccountingMapping(TimestampMixin, db.Model):
    __tablename__ = "accounting_mappings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    mapping_key = Column(String(64), nullable=False)
    account_id = Column(UUID(as_uuid=True), nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    updated_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, account_code: str | None = None, account_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "mapping_key": self.mapping_key,
            "account_id": str(self.account_id),
            "description": self.description,
            "is_active": self.is_active,
            "updated_at": _dt(self.updated_at),
        }
        if account_code is not None:
            data["account_code"] = account_code
        if account_name is not None:
            data["account_name"] = account_name
        return data


class JournalEntry(TimestampMixin, db.Model):
    __tablename__ = "journal_entries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=True)
    fiscal_year_id = Column(UUID(as_uuid=True), nullable=True)
    accounting_period_id = Column(UUID(as_uuid=True), nullable=True)
    journal_number = Column(String(80), nullable=False)
    entry_date = Column(Date, nullable=False)
    description = Column(Text, nullable=False)
    reference_number = Column(String(120), nullable=True)
    source_type = Column(String(36), nullable=False, default="manual")
    source_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    status = Column(String(24), nullable=False, default="draft")
    total_debit = Column(Numeric(18, 4), nullable=False, default=0)
    total_credit = Column(Numeric(18, 4), nullable=False, default=0)
    reversal_of_journal_id = Column(UUID(as_uuid=True), nullable=True)
    reversed_by_journal_id = Column(UUID(as_uuid=True), nullable=True)
    rejected_reason = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    approved_by = Column(UUID(as_uuid=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(UUID(as_uuid=True), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, *, lines: list[dict] | None = None, branch_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": _uuid(self.branch_id),
            "fiscal_year_id": _uuid(self.fiscal_year_id),
            "accounting_period_id": _uuid(self.accounting_period_id),
            "journal_number": self.journal_number,
            "entry_date": _dt(self.entry_date),
            "description": self.description,
            "reference_number": self.reference_number,
            "source_type": self.source_type,
            "source_id": _uuid(self.source_id),
            "status": self.status,
            "total_debit": dec_str(self.total_debit),
            "total_credit": dec_str(self.total_credit),
            "reversal_of_journal_id": _uuid(self.reversal_of_journal_id),
            "reversed_by_journal_id": _uuid(self.reversed_by_journal_id),
            "rejected_reason": self.rejected_reason,
            "created_by": str(self.created_by),
            "approved_by": _uuid(self.approved_by),
            "approved_at": _dt(self.approved_at),
            "posted_by": _uuid(self.posted_by),
            "posted_at": _dt(self.posted_at),
            "created_at": _dt(self.created_at),
        }
        if lines is not None:
            data["lines"] = lines
        if branch_name is not None:
            data["branch_name"] = branch_name
        return data


class JournalEntryLine(TimestampMixin, db.Model):
    __tablename__ = "journal_entry_lines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=True)
    journal_entry_id = Column(UUID(as_uuid=True), nullable=False)
    line_number = Column(Integer, nullable=False)
    account_id = Column(UUID(as_uuid=True), nullable=False)
    description = Column(Text, nullable=True)
    debit_amount = Column(Numeric(18, 4), nullable=False, default=0)
    credit_amount = Column(Numeric(18, 4), nullable=False, default=0)
    party_type = Column(String(20), nullable=True)
    party_id = Column(UUID(as_uuid=True), nullable=True)
    tax_rate_id = Column(UUID(as_uuid=True), nullable=True)

    def to_dict(self, *, account_code: str | None = None, account_name: str | None = None, account_category: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "journal_entry_id": str(self.journal_entry_id),
            "branch_id": _uuid(self.branch_id),
            "line_number": self.line_number,
            "account_id": str(self.account_id),
            "description": self.description,
            "debit_amount": dec_str(self.debit_amount),
            "credit_amount": dec_str(self.credit_amount),
            "party_type": self.party_type,
            "party_id": _uuid(self.party_id),
            "tax_rate_id": _uuid(self.tax_rate_id),
        }
        if account_code is not None:
            data["account_code"] = account_code
        if account_name is not None:
            data["account_name"] = account_name
        if account_category is not None:
            data["account_category"] = account_category
        return data


# ============================================================================
# 2. CASH, BANK & EXPENSE MANAGEMENT
# ============================================================================


class CashBankAccount(TimestampMixin, db.Model):
    __tablename__ = "cash_bank_accounts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=True)
    gl_account_id = Column(UUID(as_uuid=True), nullable=False)
    account_type = Column(String(16), nullable=False)
    code = Column(String(40), nullable=False)
    name = Column(String(160), nullable=False)
    bank_name = Column(String(140), nullable=True)
    account_number = Column(String(80), nullable=True)
    iban_or_routing = Column(String(80), nullable=True)
    currency = Column(String(10), nullable=False, default="PKR")
    opening_balance = Column(Numeric(18, 4), nullable=False, default=0)
    current_balance = Column(Numeric(18, 4), nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, gl_account_code: str | None = None, gl_account_name: str | None = None, branch_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": _uuid(self.branch_id),
            "gl_account_id": str(self.gl_account_id),
            "account_type": self.account_type,
            "code": self.code,
            "name": self.name,
            "bank_name": self.bank_name,
            "account_number": self.account_number,
            "iban_or_routing": self.iban_or_routing,
            "currency": self.currency,
            "opening_balance": dec_str(self.opening_balance),
            "current_balance": dec_str(self.current_balance),
            "is_active": self.is_active,
            "created_at": _dt(self.created_at),
        }
        if gl_account_code is not None:
            data["gl_account_code"] = gl_account_code
        if gl_account_name is not None:
            data["gl_account_name"] = gl_account_name
        if branch_name is not None:
            data["branch_name"] = branch_name
        return data


class CashBankTransaction(TimestampMixin, db.Model):
    __tablename__ = "cash_bank_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    cash_bank_account_id = Column(UUID(as_uuid=True), nullable=False)
    counter_cash_bank_account_id = Column(UUID(as_uuid=True), nullable=True)
    counter_gl_account_id = Column(UUID(as_uuid=True), nullable=True)
    transaction_number = Column(String(80), nullable=False)
    transaction_type = Column(String(28), nullable=False)
    transaction_date = Column(Date, nullable=False)
    amount = Column(Numeric(18, 4), nullable=False)
    payment_method = Column(String(24), nullable=False, default="cash")
    reference_number = Column(String(120), nullable=True)
    cheque_number = Column(String(80), nullable=True)
    cheque_date = Column(Date, nullable=True)
    description = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="completed")
    is_reconciled = Column(Boolean, nullable=False, default=False)
    reconciled_at = Column(DateTime(timezone=True), nullable=True)
    reconciled_by = Column(UUID(as_uuid=True), nullable=True)
    statement_reference = Column(String(120), nullable=True)
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, account_name: str | None = None, branch_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "cash_bank_account_id": str(self.cash_bank_account_id),
            "counter_cash_bank_account_id": _uuid(self.counter_cash_bank_account_id),
            "counter_gl_account_id": _uuid(self.counter_gl_account_id),
            "transaction_number": self.transaction_number,
            "transaction_type": self.transaction_type,
            "transaction_date": _dt(self.transaction_date),
            "amount": dec_str(self.amount),
            "payment_method": self.payment_method,
            "reference_number": self.reference_number,
            "cheque_number": self.cheque_number,
            "cheque_date": _dt(self.cheque_date),
            "description": self.description,
            "status": self.status,
            "is_reconciled": self.is_reconciled,
            "reconciled_at": _dt(self.reconciled_at),
            "statement_reference": self.statement_reference,
            "journal_entry_id": _uuid(self.journal_entry_id),
            "created_at": _dt(self.created_at),
        }
        if account_name is not None:
            data["account_name"] = account_name
        if branch_name is not None:
            data["branch_name"] = branch_name
        return data


class ExpenseCategory(TimestampMixin, db.Model):
    __tablename__ = "expense_categories"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    code = Column(String(40), nullable=False)
    name = Column(String(140), nullable=False)
    default_gl_account_id = Column(UUID(as_uuid=True), nullable=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(self, *, gl_account_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "code": self.code,
            "name": self.name,
            "default_gl_account_id": _uuid(self.default_gl_account_id),
            "description": self.description,
            "is_active": self.is_active,
        }
        if gl_account_name is not None:
            data["gl_account_name"] = gl_account_name
        return data


class Expense(TimestampMixin, db.Model):
    __tablename__ = "expenses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    expense_category_id = Column(UUID(as_uuid=True), nullable=False)
    gl_account_id = Column(UUID(as_uuid=True), nullable=False)
    cash_bank_account_id = Column(UUID(as_uuid=True), nullable=True)
    expense_number = Column(String(80), nullable=False)
    expense_date = Column(Date, nullable=False)
    amount = Column(Numeric(18, 4), nullable=False)
    tax_rate_id = Column(UUID(as_uuid=True), nullable=True)
    tax_amount = Column(Numeric(18, 4), nullable=False, default=0)
    total_amount = Column(Numeric(18, 4), nullable=False)
    payment_method = Column(String(24), nullable=False, default="cash")
    description = Column(Text, nullable=False)
    supporting_document_ref = Column(String(160), nullable=True)
    status = Column(String(24), nullable=False, default="draft")
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    approved_by = Column(UUID(as_uuid=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(UUID(as_uuid=True), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, *, category_name: str | None = None, branch_name: str | None = None, account_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "expense_category_id": str(self.expense_category_id),
            "gl_account_id": str(self.gl_account_id),
            "cash_bank_account_id": _uuid(self.cash_bank_account_id),
            "expense_number": self.expense_number,
            "expense_date": _dt(self.expense_date),
            "amount": dec_str(self.amount),
            "tax_rate_id": _uuid(self.tax_rate_id),
            "tax_amount": dec_str(self.tax_amount),
            "total_amount": dec_str(self.total_amount),
            "payment_method": self.payment_method,
            "description": self.description,
            "supporting_document_ref": self.supporting_document_ref,
            "status": self.status,
            "journal_entry_id": _uuid(self.journal_entry_id),
            "created_at": _dt(self.created_at),
            "posted_at": _dt(self.posted_at),
        }
        if category_name is not None:
            data["category_name"] = category_name
        if branch_name is not None:
            data["branch_name"] = branch_name
        if account_name is not None:
            data["account_name"] = account_name
        return data


# ============================================================================
# 3. ACCOUNTS PAYABLE (SUPPLIER FINANCE)
# ============================================================================


class SupplierInvoice(TimestampMixin, db.Model):
    __tablename__ = "supplier_invoices"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    supplier_id = Column(UUID(as_uuid=True), nullable=False)
    purchase_order_id = Column(UUID(as_uuid=True), nullable=True)
    purchase_receipt_id = Column(UUID(as_uuid=True), nullable=True)
    invoice_number = Column(String(80), nullable=False)
    supplier_bill_number = Column(String(100), nullable=True)
    invoice_date = Column(Date, nullable=False)
    due_date = Column(Date, nullable=False)
    subtotal = Column(Numeric(18, 4), nullable=False, default=0)
    discount_amount = Column(Numeric(18, 4), nullable=False, default=0)
    tax_amount = Column(Numeric(18, 4), nullable=False, default=0)
    total_amount = Column(Numeric(18, 4), nullable=False, default=0)
    paid_amount = Column(Numeric(18, 4), nullable=False, default=0)
    credit_note_amount = Column(Numeric(18, 4), nullable=False, default=0)
    balance_due = Column(Numeric(18, 4), nullable=False, default=0)
    status = Column(String(24), nullable=False, default="draft")
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    posted_by = Column(UUID(as_uuid=True), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, *, items: list[dict] | None = None, supplier_name: str | None = None, branch_name: str | None = None, effective_status: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "supplier_id": str(self.supplier_id),
            "purchase_order_id": _uuid(self.purchase_order_id),
            "purchase_receipt_id": _uuid(self.purchase_receipt_id),
            "invoice_number": self.invoice_number,
            "supplier_bill_number": self.supplier_bill_number,
            "invoice_date": _dt(self.invoice_date),
            "due_date": _dt(self.due_date),
            "subtotal": dec_str(self.subtotal),
            "discount_amount": dec_str(self.discount_amount),
            "tax_amount": dec_str(self.tax_amount),
            "total_amount": dec_str(self.total_amount),
            "paid_amount": dec_str(self.paid_amount),
            "credit_note_amount": dec_str(self.credit_note_amount),
            "balance_due": dec_str(self.balance_due),
            "status": effective_status or self.status,
            "journal_entry_id": _uuid(self.journal_entry_id),
            "notes": self.notes,
            "created_at": _dt(self.created_at),
            "posted_at": _dt(self.posted_at),
        }
        if items is not None:
            data["items"] = items
        if supplier_name is not None:
            data["supplier_name"] = supplier_name
        if branch_name is not None:
            data["branch_name"] = branch_name
        return data


class SupplierInvoiceItem(TimestampMixin, db.Model):
    __tablename__ = "supplier_invoice_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    supplier_invoice_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=True)
    account_id = Column(UUID(as_uuid=True), nullable=True)
    description = Column(String(240), nullable=False)
    quantity = Column(Numeric(18, 4), nullable=False)
    unit = Column(String(24), nullable=False, default="KG")
    unit_price = Column(Numeric(18, 4), nullable=False)
    discount_amount = Column(Numeric(18, 4), nullable=False, default=0)
    tax_rate_id = Column(UUID(as_uuid=True), nullable=True)
    tax_rate_snapshot = Column(Numeric(8, 4), nullable=False, default=0)
    tax_amount = Column(Numeric(18, 4), nullable=False, default=0)
    line_total = Column(Numeric(18, 4), nullable=False, default=0)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "supplier_invoice_id": str(self.supplier_invoice_id),
            "product_id": _uuid(self.product_id),
            "account_id": _uuid(self.account_id),
            "description": self.description,
            "quantity": dec_str(self.quantity),
            "unit": self.unit,
            "unit_price": dec_str(self.unit_price),
            "discount_amount": dec_str(self.discount_amount),
            "tax_rate_id": _uuid(self.tax_rate_id),
            "tax_rate_snapshot": dec_str(self.tax_rate_snapshot),
            "tax_amount": dec_str(self.tax_amount),
            "line_total": dec_str(self.line_total),
        }


class SupplierCreditNote(TimestampMixin, db.Model):
    __tablename__ = "supplier_credit_notes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    supplier_id = Column(UUID(as_uuid=True), nullable=False)
    supplier_invoice_id = Column(UUID(as_uuid=True), nullable=True)
    credit_note_number = Column(String(80), nullable=False)
    credit_date = Column(Date, nullable=False)
    reason = Column(Text, nullable=False)
    subtotal = Column(Numeric(18, 4), nullable=False)
    tax_rate_id = Column(UUID(as_uuid=True), nullable=True)
    tax_amount = Column(Numeric(18, 4), nullable=False, default=0)
    total_amount = Column(Numeric(18, 4), nullable=False)
    status = Column(String(20), nullable=False, default="posted")
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    posted_by = Column(UUID(as_uuid=True), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, *, supplier_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "supplier_id": str(self.supplier_id),
            "supplier_invoice_id": _uuid(self.supplier_invoice_id),
            "credit_note_number": self.credit_note_number,
            "credit_date": _dt(self.credit_date),
            "reason": self.reason,
            "subtotal": dec_str(self.subtotal),
            "tax_amount": dec_str(self.tax_amount),
            "total_amount": dec_str(self.total_amount),
            "status": self.status,
            "journal_entry_id": _uuid(self.journal_entry_id),
            "created_at": _dt(self.created_at),
        }
        if supplier_name is not None:
            data["supplier_name"] = supplier_name
        return data


class SupplierPayment(TimestampMixin, db.Model):
    __tablename__ = "supplier_payments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    supplier_id = Column(UUID(as_uuid=True), nullable=False)
    supplier_invoice_id = Column(UUID(as_uuid=True), nullable=True)
    cash_bank_account_id = Column(UUID(as_uuid=True), nullable=False)
    payment_number = Column(String(80), nullable=False)
    payment_date = Column(Date, nullable=False)
    amount = Column(Numeric(18, 4), nullable=False)
    is_advance = Column(Boolean, nullable=False, default=False)
    unallocated_amount = Column(Numeric(18, 4), nullable=False, default=0)
    payment_method = Column(String(24), nullable=False, default="bank_transfer")
    reference_number = Column(String(120), nullable=True)
    cheque_number = Column(String(80), nullable=True)
    cheque_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="completed")
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    completed_by = Column(UUID(as_uuid=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, *, supplier_name: str | None = None, account_name: str | None = None, invoice_number: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "supplier_id": str(self.supplier_id),
            "supplier_invoice_id": _uuid(self.supplier_invoice_id),
            "cash_bank_account_id": str(self.cash_bank_account_id),
            "payment_number": self.payment_number,
            "payment_date": _dt(self.payment_date),
            "amount": dec_str(self.amount),
            "is_advance": bool(self.is_advance),
            "unallocated_amount": dec_str(self.unallocated_amount),
            "payment_method": self.payment_method,
            "reference_number": self.reference_number,
            "cheque_number": self.cheque_number,
            "cheque_date": _dt(self.cheque_date),
            "status": self.status,
            "journal_entry_id": _uuid(self.journal_entry_id),
            "notes": self.notes,
            "created_at": _dt(self.created_at),
        }
        if supplier_name is not None:
            data["supplier_name"] = supplier_name
        if account_name is not None:
            data["account_name"] = account_name
        if invoice_number is not None:
            data["invoice_number"] = invoice_number
        return data


# ============================================================================
# 4. ACCOUNTS RECEIVABLE (CUSTOMER FINANCE)
# ============================================================================


class CustomerInvoice(TimestampMixin, db.Model):
    __tablename__ = "customer_invoices"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    customer_id = Column(UUID(as_uuid=True), nullable=False)
    sales_order_id = Column(UUID(as_uuid=True), nullable=True)
    sales_dispatch_id = Column(UUID(as_uuid=True), nullable=True)
    invoice_number = Column(String(80), nullable=False)
    invoice_date = Column(Date, nullable=False)
    due_date = Column(Date, nullable=False)
    subtotal = Column(Numeric(18, 4), nullable=False, default=0)
    discount_amount = Column(Numeric(18, 4), nullable=False, default=0)
    tax_amount = Column(Numeric(18, 4), nullable=False, default=0)
    total_amount = Column(Numeric(18, 4), nullable=False, default=0)
    paid_amount = Column(Numeric(18, 4), nullable=False, default=0)
    credit_note_amount = Column(Numeric(18, 4), nullable=False, default=0)
    balance_due = Column(Numeric(18, 4), nullable=False, default=0)
    status = Column(String(24), nullable=False, default="draft")
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    cogs_journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    posted_by = Column(UUID(as_uuid=True), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, *, items: list[dict] | None = None, customer_name: str | None = None, branch_name: str | None = None, effective_status: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "customer_id": str(self.customer_id),
            "sales_order_id": _uuid(self.sales_order_id),
            "sales_dispatch_id": _uuid(self.sales_dispatch_id),
            "invoice_number": self.invoice_number,
            "invoice_date": _dt(self.invoice_date),
            "due_date": _dt(self.due_date),
            "subtotal": dec_str(self.subtotal),
            "discount_amount": dec_str(self.discount_amount),
            "tax_amount": dec_str(self.tax_amount),
            "total_amount": dec_str(self.total_amount),
            "paid_amount": dec_str(self.paid_amount),
            "credit_note_amount": dec_str(self.credit_note_amount),
            "balance_due": dec_str(self.balance_due),
            "status": effective_status or self.status,
            "journal_entry_id": _uuid(self.journal_entry_id),
            "cogs_journal_entry_id": _uuid(self.cogs_journal_entry_id),
            "notes": self.notes,
            "created_at": _dt(self.created_at),
            "posted_at": _dt(self.posted_at),
        }
        if items is not None:
            data["items"] = items
        if customer_name is not None:
            data["customer_name"] = customer_name
        if branch_name is not None:
            data["branch_name"] = branch_name
        return data


class CustomerInvoiceItem(TimestampMixin, db.Model):
    __tablename__ = "customer_invoice_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    customer_invoice_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=True)
    account_id = Column(UUID(as_uuid=True), nullable=True)
    description = Column(String(240), nullable=False)
    quantity = Column(Numeric(18, 4), nullable=False)
    unit = Column(String(24), nullable=False, default="KG")
    unit_price = Column(Numeric(18, 4), nullable=False)
    discount_amount = Column(Numeric(18, 4), nullable=False, default=0)
    tax_rate_id = Column(UUID(as_uuid=True), nullable=True)
    tax_rate_snapshot = Column(Numeric(8, 4), nullable=False, default=0)
    tax_amount = Column(Numeric(18, 4), nullable=False, default=0)
    line_total = Column(Numeric(18, 4), nullable=False, default=0)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "customer_invoice_id": str(self.customer_invoice_id),
            "product_id": _uuid(self.product_id),
            "account_id": _uuid(self.account_id),
            "description": self.description,
            "quantity": dec_str(self.quantity),
            "unit": self.unit,
            "unit_price": dec_str(self.unit_price),
            "discount_amount": dec_str(self.discount_amount),
            "tax_rate_id": _uuid(self.tax_rate_id),
            "tax_rate_snapshot": dec_str(self.tax_rate_snapshot),
            "tax_amount": dec_str(self.tax_amount),
            "line_total": dec_str(self.line_total),
        }


class CustomerCreditNote(TimestampMixin, db.Model):
    __tablename__ = "customer_credit_notes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    customer_id = Column(UUID(as_uuid=True), nullable=False)
    customer_invoice_id = Column(UUID(as_uuid=True), nullable=True)
    credit_note_number = Column(String(80), nullable=False)
    credit_date = Column(Date, nullable=False)
    reason = Column(Text, nullable=False)
    subtotal = Column(Numeric(18, 4), nullable=False)
    tax_rate_id = Column(UUID(as_uuid=True), nullable=True)
    tax_amount = Column(Numeric(18, 4), nullable=False, default=0)
    total_amount = Column(Numeric(18, 4), nullable=False)
    status = Column(String(20), nullable=False, default="posted")
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    posted_by = Column(UUID(as_uuid=True), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, *, customer_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "customer_id": str(self.customer_id),
            "customer_invoice_id": _uuid(self.customer_invoice_id),
            "credit_note_number": self.credit_note_number,
            "credit_date": _dt(self.credit_date),
            "reason": self.reason,
            "subtotal": dec_str(self.subtotal),
            "tax_amount": dec_str(self.tax_amount),
            "total_amount": dec_str(self.total_amount),
            "status": self.status,
            "journal_entry_id": _uuid(self.journal_entry_id),
            "created_at": _dt(self.created_at),
        }
        if customer_name is not None:
            data["customer_name"] = customer_name
        return data


class CustomerPayment(TimestampMixin, db.Model):
    __tablename__ = "customer_payments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    customer_id = Column(UUID(as_uuid=True), nullable=False)
    customer_invoice_id = Column(UUID(as_uuid=True), nullable=True)
    cash_bank_account_id = Column(UUID(as_uuid=True), nullable=False)
    receipt_number = Column(String(80), nullable=False)
    payment_date = Column(Date, nullable=False)
    amount = Column(Numeric(18, 4), nullable=False)
    is_advance = Column(Boolean, nullable=False, default=False)
    unallocated_amount = Column(Numeric(18, 4), nullable=False, default=0)
    payment_method = Column(String(24), nullable=False, default="bank_transfer")
    reference_number = Column(String(120), nullable=True)
    cheque_number = Column(String(80), nullable=True)
    cheque_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="completed")
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    completed_by = Column(UUID(as_uuid=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, *, customer_name: str | None = None, account_name: str | None = None, invoice_number: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "customer_id": str(self.customer_id),
            "customer_invoice_id": _uuid(self.customer_invoice_id),
            "cash_bank_account_id": str(self.cash_bank_account_id),
            "receipt_number": self.receipt_number,
            "payment_date": _dt(self.payment_date),
            "amount": dec_str(self.amount),
            "is_advance": bool(self.is_advance),
            "unallocated_amount": dec_str(self.unallocated_amount),
            "payment_method": self.payment_method,
            "reference_number": self.reference_number,
            "cheque_number": self.cheque_number,
            "cheque_date": _dt(self.cheque_date),
            "status": self.status,
            "journal_entry_id": _uuid(self.journal_entry_id),
            "notes": self.notes,
            "created_at": _dt(self.created_at),
        }
        if customer_name is not None:
            data["customer_name"] = customer_name
        if account_name is not None:
            data["account_name"] = account_name
        if invoice_number is not None:
            data["invoice_number"] = invoice_number
        return data


class PartyAdvanceAllocation(TimestampMixin, db.Model):
    __tablename__ = "party_advance_allocations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    party_type = Column(String(16), nullable=False)
    supplier_id = Column(UUID(as_uuid=True), nullable=True)
    customer_id = Column(UUID(as_uuid=True), nullable=True)
    supplier_payment_id = Column(UUID(as_uuid=True), nullable=True)
    supplier_invoice_id = Column(UUID(as_uuid=True), nullable=True)
    customer_payment_id = Column(UUID(as_uuid=True), nullable=True)
    customer_invoice_id = Column(UUID(as_uuid=True), nullable=True)
    allocated_amount = Column(Numeric(18, 4), nullable=False)
    allocation_date = Column(Date, nullable=False)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "party_type": self.party_type,
            "supplier_id": _uuid(self.supplier_id),
            "customer_id": _uuid(self.customer_id),
            "supplier_payment_id": _uuid(self.supplier_payment_id),
            "supplier_invoice_id": _uuid(self.supplier_invoice_id),
            "customer_payment_id": _uuid(self.customer_payment_id),
            "customer_invoice_id": _uuid(self.customer_invoice_id),
            "allocated_amount": dec_str(self.allocated_amount),
            "allocation_date": _dt(self.allocation_date),
            "notes": self.notes,
            "created_by": _uuid(self.created_by),
            "created_at": _dt(self.created_at),
        }


# ============================================================================
# 5. PAYROLL & EMPLOYEE MANAGEMENT
# ============================================================================


class Employee(TimestampMixin, db.Model):
    __tablename__ = "employees"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    employee_code = Column(String(60), nullable=False)
    full_name = Column(String(160), nullable=False)
    email = Column(String(160), nullable=True)
    phone = Column(String(40), nullable=True)
    national_id = Column(String(60), nullable=True)
    address = Column(Text, nullable=True)
    department = Column(String(100), nullable=False, default="Operations")
    designation = Column(String(120), nullable=False, default="Staff")
    joining_date = Column(Date, nullable=False)
    employment_status = Column(String(24), nullable=False, default="active")
    bank_name = Column(String(120), nullable=True)
    bank_account_number = Column(String(80), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, branch_name: str | None = None, include_bank: bool = False) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "employee_code": self.employee_code,
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "national_id": self.national_id,
            "address": self.address,
            "department": self.department,
            "designation": self.designation,
            "joining_date": _dt(self.joining_date),
            "employment_status": self.employment_status,
            "notes": self.notes,
            "created_at": _dt(self.created_at),
        }
        if include_bank:
            data["bank_name"] = self.bank_name
            data["bank_account_number"] = self.bank_account_number
        if branch_name is not None:
            data["branch_name"] = branch_name
        return data


class SalaryComponent(TimestampMixin, db.Model):
    __tablename__ = "salary_components"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    code = Column(String(40), nullable=False)
    name = Column(String(140), nullable=False)
    component_type = Column(String(16), nullable=False)
    calculation_type = Column(String(24), nullable=False, default="fixed")
    default_amount = Column(Numeric(18, 4), nullable=False, default=0)
    is_taxable = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "code": self.code,
            "name": self.name,
            "component_type": self.component_type,
            "calculation_type": self.calculation_type,
            "default_amount": dec_str(self.default_amount),
            "is_taxable": self.is_taxable,
            "is_active": self.is_active,
        }


class EmployeeSalaryStructure(TimestampMixin, db.Model):
    __tablename__ = "employee_salary_structures"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    employee_id = Column(UUID(as_uuid=True), nullable=False)
    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=True)
    basic_salary = Column(Numeric(18, 4), nullable=False)
    overtime_hourly_rate = Column(Numeric(18, 4), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="PKR")
    is_active = Column(Boolean, nullable=False, default=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, items: list[dict] | None = None, employee_name: str | None = None, employee_code: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "employee_id": str(self.employee_id),
            "effective_from": _dt(self.effective_from),
            "effective_to": _dt(self.effective_to),
            "basic_salary": dec_str(self.basic_salary),
            "overtime_hourly_rate": dec_str(self.overtime_hourly_rate),
            "currency": self.currency,
            "is_active": self.is_active,
            "notes": self.notes,
            "created_at": _dt(self.created_at),
        }
        if items is not None:
            data["items"] = items
        if employee_name is not None:
            data["employee_name"] = employee_name
        if employee_code is not None:
            data["employee_code"] = employee_code
        return data


class EmployeeSalaryStructureItem(TimestampMixin, db.Model):
    __tablename__ = "employee_salary_structure_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    salary_structure_id = Column(UUID(as_uuid=True), nullable=False)
    salary_component_id = Column(UUID(as_uuid=True), nullable=False)
    amount = Column(Numeric(18, 4), nullable=False, default=0)
    percentage = Column(Numeric(8, 4), nullable=False, default=0)

    def to_dict(self, *, component_name: str | None = None, component_type: str | None = None, calculation_type: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "salary_structure_id": str(self.salary_structure_id),
            "salary_component_id": str(self.salary_component_id),
            "amount": dec_str(self.amount),
            "percentage": dec_str(self.percentage),
        }
        if component_name is not None:
            data["component_name"] = component_name
        if component_type is not None:
            data["component_type"] = component_type
        if calculation_type is not None:
            data["calculation_type"] = calculation_type
        return data


class PayrollRun(TimestampMixin, db.Model):
    __tablename__ = "payroll_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    payroll_number = Column(String(80), nullable=False)
    period_year = Column(Integer, nullable=False)
    period_month = Column(Integer, nullable=False)
    period_start_date = Column(Date, nullable=False)
    period_end_date = Column(Date, nullable=False)
    status = Column(String(24), nullable=False, default="draft")
    total_gross = Column(Numeric(18, 4), nullable=False, default=0)
    total_deductions = Column(Numeric(18, 4), nullable=False, default=0)
    total_net = Column(Numeric(18, 4), nullable=False, default=0)
    paid_amount = Column(Numeric(18, 4), nullable=False, default=0)
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    approved_by = Column(UUID(as_uuid=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(UUID(as_uuid=True), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, *, items: list[dict] | None = None, branch_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "payroll_number": self.payroll_number,
            "period_year": self.period_year,
            "period_month": self.period_month,
            "period_start_date": _dt(self.period_start_date),
            "period_end_date": _dt(self.period_end_date),
            "status": self.status,
            "total_gross": dec_str(self.total_gross),
            "total_deductions": dec_str(self.total_deductions),
            "total_net": dec_str(self.total_net),
            "paid_amount": dec_str(self.paid_amount),
            "journal_entry_id": _uuid(self.journal_entry_id),
            "notes": self.notes,
            "approved_by": _uuid(self.approved_by),
            "approved_at": _dt(self.approved_at),
            "posted_by": _uuid(self.posted_by),
            "posted_at": _dt(self.posted_at),
            "created_at": _dt(self.created_at),
        }
        if items is not None:
            data["items"] = items
        if branch_name is not None:
            data["branch_name"] = branch_name
        return data


class PayrollRunItem(TimestampMixin, db.Model):
    __tablename__ = "payroll_run_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    payroll_run_id = Column(UUID(as_uuid=True), nullable=False)
    employee_id = Column(UUID(as_uuid=True), nullable=False)
    salary_structure_id = Column(UUID(as_uuid=True), nullable=True)
    working_days = Column(Integer, nullable=False, default=30)
    present_days = Column(Numeric(8, 2), nullable=False, default=30)
    absent_days = Column(Numeric(8, 2), nullable=False, default=0)
    overtime_hours = Column(Numeric(10, 2), nullable=False, default=0)
    basic_salary = Column(Numeric(18, 4), nullable=False, default=0)
    allowances_total = Column(Numeric(18, 4), nullable=False, default=0)
    overtime_amount = Column(Numeric(18, 4), nullable=False, default=0)
    bonus_amount = Column(Numeric(18, 4), nullable=False, default=0)
    gross_salary = Column(Numeric(18, 4), nullable=False, default=0)
    deductions_total = Column(Numeric(18, 4), nullable=False, default=0)
    net_salary = Column(Numeric(18, 4), nullable=False, default=0)
    paid_amount = Column(Numeric(18, 4), nullable=False, default=0)
    payment_status = Column(String(20), nullable=False, default="unpaid")
    breakdown = Column(JSONB, nullable=False, default=dict)

    def to_dict(self, *, employee_name: str | None = None, employee_code: str | None = None, department: str | None = None, designation: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "payroll_run_id": str(self.payroll_run_id),
            "employee_id": str(self.employee_id),
            "salary_structure_id": _uuid(self.salary_structure_id),
            "working_days": self.working_days,
            "present_days": str(self.present_days),
            "absent_days": str(self.absent_days),
            "overtime_hours": str(self.overtime_hours),
            "basic_salary": dec_str(self.basic_salary),
            "allowances_total": dec_str(self.allowances_total),
            "overtime_amount": dec_str(self.overtime_amount),
            "bonus_amount": dec_str(self.bonus_amount),
            "gross_salary": dec_str(self.gross_salary),
            "deductions_total": dec_str(self.deductions_total),
            "net_salary": dec_str(self.net_salary),
            "paid_amount": dec_str(self.paid_amount),
            "payment_status": self.payment_status,
            "breakdown": self.breakdown or {},
        }
        if employee_name is not None:
            data["employee_name"] = employee_name
        if employee_code is not None:
            data["employee_code"] = employee_code
        if department is not None:
            data["department"] = department
        if designation is not None:
            data["designation"] = designation
        return data


class PayrollPayment(TimestampMixin, db.Model):
    __tablename__ = "payroll_payments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    payroll_run_id = Column(UUID(as_uuid=True), nullable=False)
    payroll_run_item_id = Column(UUID(as_uuid=True), nullable=True)
    employee_id = Column(UUID(as_uuid=True), nullable=True)
    cash_bank_account_id = Column(UUID(as_uuid=True), nullable=False)
    payment_number = Column(String(80), nullable=False)
    payment_date = Column(Date, nullable=False)
    amount = Column(Numeric(18, 4), nullable=False)
    payment_method = Column(String(24), nullable=False, default="bank_transfer")
    reference_number = Column(String(120), nullable=True)
    status = Column(String(20), nullable=False, default="completed")
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, employee_name: str | None = None, account_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "branch_id": str(self.branch_id),
            "payroll_run_id": str(self.payroll_run_id),
            "payroll_run_item_id": _uuid(self.payroll_run_item_id),
            "employee_id": _uuid(self.employee_id),
            "cash_bank_account_id": str(self.cash_bank_account_id),
            "payment_number": self.payment_number,
            "payment_date": _dt(self.payment_date),
            "amount": dec_str(self.amount),
            "payment_method": self.payment_method,
            "reference_number": self.reference_number,
            "status": self.status,
            "journal_entry_id": _uuid(self.journal_entry_id),
            "notes": self.notes,
            "created_at": _dt(self.created_at),
        }
        if employee_name is not None:
            data["employee_name"] = employee_name
        if account_name is not None:
            data["account_name"] = account_name
        return data
