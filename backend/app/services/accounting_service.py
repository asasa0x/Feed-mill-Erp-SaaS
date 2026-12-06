from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import func, select

from app.extensions import db
from app.models.accounting import (
    AccountingMapping,
    AccountingPeriod,
    ChartOfAccount,
    FiscalYear,
    JournalEntry,
    JournalEntryLine,
)
from app.models.commercial import SalesDispatch, SalesDispatchItem
from app.models.entities import Branch
from app.models.inventory import InventoryBalance, StockTransaction, StockTransactionItem
from app.models.production import ProductionBatch
from app.security.rbac import AuthContext
from app.services.audit_service import record_audit_event
from app.services.inventory_service import InventoryError, ensure_branch_authorized
from app.services.production_service import compute_batch_costs

QUANT = Decimal("0.0001")
ZERO = Decimal("0.0000")

CATEGORY_NORMAL_BALANCE = {
    "assets": "debit",
    "cogs": "debit",
    "expenses": "debit",
    "liabilities": "credit",
    "equity": "credit",
    "revenue": "credit",
}

# Optional starter template an organization MAY choose to apply (never hardcoded automatically)
FEEDMILL_COA_TEMPLATE: list[tuple[str, str, str, str | None]] = [
    ("1000", "Assets", "assets", None),
    ("1010", "Cash in Hand", "assets", "1000"),
    ("1020", "Bank Accounts", "assets", "1000"),
    ("1100", "Accounts Receivable", "assets", "1000"),
    ("1200", "Raw Material Inventory", "assets", "1000"),
    ("1210", "Work in Progress (Production)", "assets", "1000"),
    ("1220", "Finished Feed Inventory", "assets", "1000"),
    ("1300", "Input Tax Receivable", "assets", "1000"),
    ("2000", "Liabilities", "liabilities", None),
    ("2010", "Accounts Payable", "liabilities", "2000"),
    ("2020", "Goods Received Not Invoiced (GRNI)", "liabilities", "2000"),
    ("2100", "Output Tax Payable", "liabilities", "2000"),
    ("2200", "Salaries & Wages Payable", "liabilities", "2000"),
    ("2210", "Payroll Deductions Payable", "liabilities", "2000"),
    ("3000", "Equity", "equity", None),
    ("3010", "Owner Capital", "equity", "3000"),
    ("3020", "Retained Earnings", "equity", "3000"),
    ("4000", "Revenue", "revenue", None),
    ("4010", "Feed Sales Revenue", "revenue", "4000"),
    ("4020", "Sales Returns & Allowances", "revenue", "4000"),
    ("4030", "Sales Discounts", "revenue", "4000"),
    ("5000", "Cost of Goods Sold", "cogs", None),
    ("5010", "Cost of Feed Sold (COGS)", "cogs", "5000"),
    ("5020", "Production Material Consumption", "cogs", "5000"),
    ("5030", "Inventory Adjustments", "cogs", "5000"),
    ("5040", "Inventory & Production Wastage", "cogs", "5000"),
    ("5050", "Purchase Discounts & Returns", "cogs", "5000"),
    ("6000", "Operating Expenses", "expenses", None),
    ("6010", "Salaries & Wages Expense", "expenses", "6000"),
    ("6020", "Employee Allowances & Benefits", "expenses", "6000"),
    ("6030", "Electricity & Mill Utilities", "expenses", "6000"),
    ("6040", "Plant Maintenance & Repairs", "expenses", "6000"),
    ("6050", "Freight, Transport & Logistics", "expenses", "6000"),
    ("6060", "General & Administrative Expense", "expenses", "6000"),
]

TEMPLATE_DEFAULT_MAPPINGS: dict[str, str] = {
    "default_cash": "1010",
    "default_bank": "1020",
    "accounts_receivable": "1100",
    "raw_material_inventory": "1200",
    "production_wip": "1210",
    "finished_goods_inventory": "1220",
    "accounts_payable": "2010",
    "grni_accrual": "2020",
    "salary_payable": "2200",
    "payroll_deduction_payable": "2210",
    "retained_earnings": "3020",
    "sales_revenue": "4010",
    "sales_returns": "4020",
    "sales_discount": "4030",
    "cost_of_goods_sold": "5010",
    "production_consumption": "5020",
    "finished_goods_production": "1220",
    "inventory_adjustment": "5030",
    "inventory_wastage": "5040",
    "purchase_returns": "5050",
    "purchase_discount": "5050",
    "salary_expense": "6010",
    "allowance_expense": "6020",
}


class AccountingError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def q4(val: Decimal | int | str) -> Decimal:
    return Decimal(str(val)).quantize(QUANT, rounding=ROUND_HALF_UP)


def next_doc_number(prefix: str, model_cls, col, org_id: UUID) -> str:
    cnt = db.session.execute(
        select(func.count(model_cls.id)).where(model_cls.organization_id == org_id)
    ).scalar_one()
    seq = int(cnt or 0) + 1
    while True:
        cand = f"{prefix}-{date.today().strftime('%Y%m')}-{seq:05d}"
        exists = db.session.execute(
            select(model_cls.id).where(model_cls.organization_id == org_id, col == cand)
        ).scalar_one_or_none()
        if exists is None:
            return cand
        seq += 1


def ensure_account(org_id: UUID, account_id: UUID, *, require_active: bool = True) -> ChartOfAccount:
    acc = db.session.execute(
        select(ChartOfAccount).where(
            ChartOfAccount.id == account_id,
            ChartOfAccount.organization_id == org_id,
        )
    ).scalar_one_or_none()
    if acc is None:
        raise AccountingError("ACCOUNT_NOT_FOUND", "GL account not found in organization.", 404)
    if require_active and not acc.is_active:
        raise AccountingError("ACCOUNT_INACTIVE", f"GL account '{acc.code} - {acc.name}' is inactive.", 400)
    return acc


def validate_account_hierarchy(org_id: UUID, account_id: UUID | None, parent_id: UUID | None, category: str) -> None:
    if parent_id is None:
        return
    if account_id is not None and parent_id == account_id:
        raise AccountingError("CIRCULAR_ACCOUNT_HIERARCHY", "An account cannot be its own parent.", 400)
    parent = ensure_account(org_id, parent_id, require_active=False)
    if parent.category != category:
        raise AccountingError(
            "INVALID_PARENT_CATEGORY",
            f"Parent account '{parent.code}' belongs to category '{parent.category}', not '{category}'.",
            400,
        )
    # Walk ancestors to guarantee acyclic tree
    visited: set[UUID] = {account_id} if account_id else set()
    cur: ChartOfAccount | None = parent
    while cur is not None:
        if cur.id in visited:
            raise AccountingError("CIRCULAR_ACCOUNT_HIERARCHY", "Circular parent-child account hierarchy detected.", 400)
        visited.add(cur.id)
        if cur.parent_account_id is None:
            break
        cur = db.session.execute(
            select(ChartOfAccount).where(
                ChartOfAccount.id == cur.parent_account_id,
                ChartOfAccount.organization_id == org_id,
            )
        ).scalar_one_or_none()


def seed_feedmill_coa_template(ctx: AuthContext) -> dict:
    """Optional organization-triggered helper to populate standard feed mill accounts & mappings."""
    existing = db.session.execute(
        select(ChartOfAccount).where(ChartOfAccount.organization_id == ctx.organization_id)
    ).scalars().all()
    by_code = {a.code: a for a in existing}
    created_accounts = 0

    for code, name, category, parent_code in FEEDMILL_COA_TEMPLATE:
        if code in by_code:
            continue
        parent_id = by_code[parent_code].id if parent_code and parent_code in by_code else None
        normal = CATEGORY_NORMAL_BALANCE[category]
        acc = ChartOfAccount(
            organization_id=ctx.organization_id,
            code=code,
            name=name,
            category=category,
            normal_balance=normal,
            parent_account_id=parent_id,
            is_active=True,
            is_system=True,
            opening_balance=ZERO,
            opening_balance_type=normal,
            created_by=ctx.user_id,
        )
        db.session.add(acc)
        db.session.flush()
        by_code[code] = acc
        created_accounts += 1

    created_mappings = 0
    for key, code in TEMPLATE_DEFAULT_MAPPINGS.items():
        if code not in by_code:
            continue
        existing_map = db.session.execute(
            select(AccountingMapping).where(
                AccountingMapping.organization_id == ctx.organization_id,
                AccountingMapping.mapping_key == key,
            )
        ).scalar_one_or_none()
        if existing_map is None:
            db.session.add(
                AccountingMapping(
                    organization_id=ctx.organization_id,
                    mapping_key=key,
                    account_id=by_code[code].id,
                    description=f"Mapped to {code} - {by_code[code].name}",
                    updated_by=ctx.user_id,
                )
            )
            created_mappings += 1

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="accounting.coa_template_applied",
        resource_type="chart_of_accounts",
        details={"created_accounts": created_accounts, "created_mappings": created_mappings},
    )
    return {"created_accounts": created_accounts, "created_mappings": created_mappings}


def get_mapped_account(org_id: UUID, mapping_key: str) -> ChartOfAccount:
    mapping = db.session.execute(
        select(AccountingMapping).where(
            AccountingMapping.organization_id == org_id,
            AccountingMapping.mapping_key == mapping_key,
            AccountingMapping.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if mapping is None:
        raise AccountingError(
            "ACCOUNTING_MAPPING_MISSING",
            f"Required accounting mapping '{mapping_key}' is not configured. Configure it in Accounting Mappings before posting.",
            400,
        )
    return ensure_account(org_id, mapping.account_id, require_active=True)


def create_fiscal_year_with_periods(
    ctx: AuthContext,
    *,
    name: str,
    code: str,
    start_date: date,
    end_date: date,
    auto_create_monthly_periods: bool = True,
) -> FiscalYear:
    if end_date < start_date:
        raise AccountingError("INVALID_DATE_RANGE", "Fiscal year end date must be on or after start date.", 400)
    overlap = db.session.execute(
        select(FiscalYear.id).where(
            FiscalYear.organization_id == ctx.organization_id,
            FiscalYear.start_date <= end_date,
            FiscalYear.end_date >= start_date,
        )
    ).first()
    if overlap is not None:
        raise AccountingError("FISCAL_YEAR_OVERLAP", "Date range overlaps with an existing fiscal year.", 409)

    fy = FiscalYear(
        organization_id=ctx.organization_id,
        name=name.strip(),
        code=code.strip().upper(),
        start_date=start_date,
        end_date=end_date,
        status="open",
        created_by=ctx.user_id,
    )
    db.session.add(fy)
    db.session.flush()

    if auto_create_monthly_periods:
        cur_y, cur_m = start_date.year, start_date.month
        pnum = 1
        while pnum <= 12:
            p_start = date(cur_y, cur_m, 1)
            if p_start < start_date:
                p_start = start_date
            last_day = calendar.monthrange(cur_y, cur_m)[1]
            p_end = date(cur_y, cur_m, last_day)
            if p_end > end_date:
                p_end = end_date
            if p_start > end_date:
                break
            db.session.add(
                AccountingPeriod(
                    organization_id=ctx.organization_id,
                    fiscal_year_id=fy.id,
                    period_number=pnum,
                    name=p_start.strftime("%b %Y"),
                    start_date=p_start,
                    end_date=p_end,
                    status="open",
                )
            )
            if p_end >= end_date:
                break
            cur_m += 1
            if cur_m > 12:
                cur_m = 1
                cur_y += 1
            pnum += 1

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="accounting.fiscal_year_created",
        resource_type="fiscal_year",
        resource_id=fy.id,
        details={"code": fy.code, "start_date": start_date.isoformat(), "end_date": end_date.isoformat()},
    )
    return fy


def resolve_posting_period(org_id: UUID, entry_date: date) -> tuple[UUID | None, UUID | None]:
    """Enforces accounting period locks whenever fiscal years / periods exist for the organization."""
    period = db.session.execute(
        select(AccountingPeriod).where(
            AccountingPeriod.organization_id == org_id,
            AccountingPeriod.start_date <= entry_date,
            AccountingPeriod.end_date >= entry_date,
        )
    ).scalar_one_or_none()
    if period is not None:
        fy = db.session.execute(
            select(FiscalYear).where(
                FiscalYear.id == period.fiscal_year_id,
                FiscalYear.organization_id == org_id,
            )
        ).scalar_one()
        if fy.status in ("closed", "locked"):
            raise AccountingError(
                "FISCAL_YEAR_LOCKED",
                f"Fiscal year '{fy.name}' is {fy.status}. Posting is prohibited.",
                400,
            )
        if period.status in ("closed", "locked"):
            raise AccountingError(
                "ACCOUNTING_PERIOD_LOCKED",
                f"Accounting period '{period.name}' is {period.status}. Reopen the period with an audited reason before posting.",
                400,
            )
        return fy.id, period.id

    # If fiscal years are configured for this org, check if entry_date falls inside a closed/locked fiscal year
    fy = db.session.execute(
        select(FiscalYear).where(
            FiscalYear.organization_id == org_id,
            FiscalYear.start_date <= entry_date,
            FiscalYear.end_date >= entry_date,
        )
    ).scalar_one_or_none()
    if fy is not None:
        if fy.status in ("closed", "locked"):
            raise AccountingError(
                "FISCAL_YEAR_LOCKED",
                f"Fiscal year '{fy.name}' is {fy.status}. Posting is prohibited.",
                400,
            )
        return fy.id, None

    return None, None


def validate_and_prepare_journal_lines(
    ctx: AuthContext,
    raw_lines: list[dict],
    default_branch_id: UUID | None,
) -> tuple[list[dict], Decimal, Decimal]:
    if len(raw_lines) < 2:
        raise AccountingError("INVALID_JOURNAL_LINES", "A journal entry must have at least 2 lines.", 400)

    total_debit = ZERO
    total_credit = ZERO
    prepared: list[dict] = []

    for idx, line in enumerate(raw_lines, start=1):
        debit = q4(line.get("debit_amount", ZERO))
        credit = q4(line.get("credit_amount", ZERO))
        if debit < ZERO or credit < ZERO:
            raise AccountingError("NEGATIVE_AMOUNT", "Debit and credit amounts must be non-negative.", 400)
        if (debit > ZERO and credit > ZERO) or (debit == ZERO and credit == ZERO):
            raise AccountingError(
                "INVALID_JOURNAL_LINE",
                f"Line {idx} must have strictly either a positive debit or a positive credit amount.",
                400,
            )
        acc = ensure_account(ctx.organization_id, UUID(str(line["account_id"])), require_active=True)
        line_branch_id = line.get("branch_id") or default_branch_id
        if line_branch_id is not None:
            line_branch_id = UUID(str(line_branch_id))
            try:
                ensure_branch_authorized(ctx, line_branch_id)
            except InventoryError as exc:
                raise AccountingError(exc.code, exc.message, exc.status_code) from exc

        total_debit += debit
        total_credit += credit
        prepared.append(
            {
                "line_number": idx,
                "account_id": acc.id,
                "branch_id": line_branch_id,
                "description": (line.get("description") or "").strip() or None,
                "debit_amount": debit,
                "credit_amount": credit,
                "party_type": line.get("party_type"),
                "party_id": UUID(str(line["party_id"])) if line.get("party_id") else None,
                "tax_rate_id": UUID(str(line["tax_rate_id"])) if line.get("tax_rate_id") else None,
            }
        )

    if total_debit != total_credit or total_debit <= ZERO:
        raise AccountingError(
            "UNBALANCED_JOURNAL",
            f"Journal entry is unbalanced: total debits ({total_debit}) must equal total credits ({total_credit}) and be greater than zero.",
            400,
        )
    return prepared, q4(total_debit), q4(total_credit)


def create_journal_entry(
    ctx: AuthContext,
    *,
    entry_date: date,
    description: str,
    lines: list[dict],
    branch_id: UUID | None = None,
    reference_number: str | None = None,
    source_type: str = "manual",
    source_id: UUID | None = None,
    idempotency_key: str | None = None,
    auto_post: bool = False,
) -> JournalEntry:
    # Idempotency check
    if idempotency_key:
        existing_idemp = db.session.execute(
            select(JournalEntry).where(
                JournalEntry.organization_id == ctx.organization_id,
                JournalEntry.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing_idemp is not None:
            return existing_idemp

    # Prevent duplicate posting for the same non-manual source transaction
    if source_type != "manual" and source_id is not None:
        existing_src = db.session.execute(
            select(JournalEntry).where(
                JournalEntry.organization_id == ctx.organization_id,
                JournalEntry.source_type == source_type,
                JournalEntry.source_id == source_id,
                JournalEntry.status != "rejected",
            )
        ).scalar_one_or_none()
        if existing_src is not None:
            raise AccountingError(
                "DUPLICATE_ACCOUNTING_POSTING",
                f"Accounting entry '{existing_src.journal_number}' already exists for {source_type} ({source_id}).",
                409,
            )

    if branch_id is not None:
        try:
            ensure_branch_authorized(ctx, branch_id)
        except InventoryError as exc:
            raise AccountingError(exc.code, exc.message, exc.status_code) from exc

    fy_id, period_id = resolve_posting_period(ctx.organization_id, entry_date)
    prepared, total_debit, total_credit = validate_and_prepare_journal_lines(ctx, lines, branch_id)

    now = datetime.now(timezone.utc)
    je = JournalEntry(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        fiscal_year_id=fy_id,
        accounting_period_id=period_id,
        journal_number=next_doc_number("JE", JournalEntry, JournalEntry.journal_number, ctx.organization_id),
        entry_date=entry_date,
        description=description.strip(),
        reference_number=(reference_number or "").strip() or None,
        source_type=source_type,
        source_id=source_id,
        idempotency_key=idempotency_key,
        status="posted" if auto_post else "draft",
        total_debit=total_debit,
        total_credit=total_credit,
        created_by=ctx.user_id,
        approved_by=ctx.user_id if auto_post else None,
        approved_at=now if auto_post else None,
        posted_by=ctx.user_id if auto_post else None,
        posted_at=now if auto_post else None,
    )
    db.session.add(je)
    db.session.flush()

    for ln in prepared:
        db.session.add(
            JournalEntryLine(
                organization_id=ctx.organization_id,
                journal_entry_id=je.id,
                **ln,
            )
        )
    db.session.flush()

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch_id,
        action="accounting.journal_posted" if auto_post else "accounting.journal_created",
        resource_type="journal_entry",
        resource_id=je.id,
        details={
            "journal_number": je.journal_number,
            "source_type": source_type,
            "total_debit": str(total_debit),
            "status": je.status,
        },
    )
    return je


def post_journal_entry(ctx: AuthContext, je: JournalEntry) -> JournalEntry:
    if je.status == "posted":
        raise AccountingError("ALREADY_POSTED", "Journal entry is already posted.", 409)
    if je.status == "reversed":
        raise AccountingError("ALREADY_REVERSED", "Reversed journal entry cannot be posted.", 400)
    if je.status == "rejected":
        raise AccountingError("JOURNAL_REJECTED", "Rejected journal entry cannot be posted.", 400)
    if je.status not in ("approved", "draft"):
        raise AccountingError(
            "INVALID_JOURNAL_STATUS",
            f"Cannot post journal entry in '{je.status}' status. Approve it first.",
            400,
        )

    fy_id, period_id = resolve_posting_period(ctx.organization_id, je.entry_date)
    lines = db.session.execute(
        select(JournalEntryLine).where(
            JournalEntryLine.organization_id == ctx.organization_id,
            JournalEntryLine.journal_entry_id == je.id,
        )
    ).scalars().all()
    if len(lines) < 2:
        raise AccountingError("INVALID_JOURNAL_LINES", "Journal entry requires at least 2 lines.", 400)

    td = sum((q4(l.debit_amount) for l in lines), ZERO)
    tc = sum((q4(l.credit_amount) for l in lines), ZERO)
    if td != tc or td <= ZERO:
        raise AccountingError("UNBALANCED_JOURNAL", f"Journal entry is unbalanced ({td} vs {tc}).", 400)

    now = datetime.now(timezone.utc)
    je.fiscal_year_id = fy_id
    je.accounting_period_id = period_id
    je.total_debit = q4(td)
    je.total_credit = q4(tc)
    je.status = "posted"
    je.posted_by = ctx.user_id
    je.posted_at = now
    if je.approved_by is None:
        je.approved_by = ctx.user_id
        je.approved_at = now
    db.session.flush()

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=je.branch_id,
        action="accounting.journal_posted",
        resource_type="journal_entry",
        resource_id=je.id,
        details={"journal_number": je.journal_number, "total_debit": str(je.total_debit)},
    )
    return je


def reverse_journal_entry(
    ctx: AuthContext,
    je: JournalEntry,
    *,
    reversal_date: date | None = None,
    reason: str | None = None,
) -> JournalEntry:
    if je.status != "posted":
        raise AccountingError("CANNOT_REVERSE", "Only posted journal entries can be reversed.", 400)
    if je.reversed_by_journal_id is not None:
        raise AccountingError("ALREADY_REVERSED", "Journal entry has already been reversed.", 409)

    rev_date = reversal_date or date.today()
    orig_lines = db.session.execute(
        select(JournalEntryLine)
        .where(
            JournalEntryLine.organization_id == ctx.organization_id,
            JournalEntryLine.journal_entry_id == je.id,
        )
        .order_by(JournalEntryLine.line_number.asc())
    ).scalars().all()

    swapped_lines = [
        {
            "account_id": ln.account_id,
            "branch_id": ln.branch_id,
            "description": f"Reversal of {je.journal_number}: {ln.description or ''}".strip(),
            "debit_amount": q4(ln.credit_amount),
            "credit_amount": q4(ln.debit_amount),
            "party_type": ln.party_type,
            "party_id": ln.party_id,
            "tax_rate_id": ln.tax_rate_id,
        }
        for ln in orig_lines
    ]

    rev_desc = f"Reversal of {je.journal_number}" + (f" — {reason}" if reason else "")
    rev_je = create_journal_entry(
        ctx,
        entry_date=rev_date,
        description=rev_desc,
        lines=swapped_lines,
        branch_id=je.branch_id,
        reference_number=je.journal_number,
        source_type="reversal",
        source_id=je.id,
        auto_post=True,
    )
    rev_je.reversal_of_journal_id = je.id
    je.status = "reversed"
    je.reversed_by_journal_id = rev_je.id
    db.session.flush()

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=je.branch_id,
        action="accounting.journal_reversed",
        resource_type="journal_entry",
        resource_id=je.id,
        details={"original_journal": je.journal_number, "reversal_journal": rev_je.journal_number},
    )
    return rev_je


def close_fiscal_year_to_retained_earnings(ctx: AuthContext, fy: FiscalYear) -> JournalEntry | None:
    if fy.status in ("closed", "locked"):
        raise AccountingError("ALREADY_CLOSED", "Fiscal year is already closed.", 409)
    if fy.closing_journal_id is not None:
        raise AccountingError("DUPLICATE_CLOSING_ENTRY", "Closing journal entry already exists for this fiscal year.", 409)

    retained = get_mapped_account(ctx.organization_id, "retained_earnings")

    # Compute net posted balances for P&L accounts (revenue, cogs, expenses) within fiscal year dates
    rows = db.session.execute(
        select(
            ChartOfAccount.id,
            ChartOfAccount.category,
            func.coalesce(func.sum(JournalEntryLine.debit_amount), 0),
            func.coalesce(func.sum(JournalEntryLine.credit_amount), 0),
        )
        .join(
            JournalEntryLine,
            (JournalEntryLine.account_id == ChartOfAccount.id)
            & (JournalEntryLine.organization_id == ChartOfAccount.organization_id),
        )
        .join(
            JournalEntry,
            (JournalEntry.id == JournalEntryLine.journal_entry_id)
            & (JournalEntry.organization_id == JournalEntryLine.organization_id),
        )
        .where(
            ChartOfAccount.organization_id == ctx.organization_id,
            ChartOfAccount.category.in_(["revenue", "cogs", "expenses"]),
            JournalEntry.status == "posted",
            JournalEntry.entry_date >= fy.start_date,
            JournalEntry.entry_date <= fy.end_date,
        )
        .group_by(ChartOfAccount.id, ChartOfAccount.category)
    ).all()

    closing_lines: list[dict] = []
    net_income = ZERO  # positive = profit (credit retained earnings)
    for acc_id, _cat, sum_dr, sum_cr in rows:
        dr = q4(sum_dr)
        cr = q4(sum_cr)
        diff = q4(cr - dr)  # credit balance positive
        if diff > ZERO:
            closing_lines.append({"account_id": acc_id, "debit_amount": diff, "credit_amount": ZERO, "description": f"Year-end close {fy.code}"})
            net_income += diff
        elif diff < ZERO:
            abs_d = q4(-diff)
            closing_lines.append({"account_id": acc_id, "debit_amount": ZERO, "credit_amount": abs_d, "description": f"Year-end close {fy.code}"})
            net_income -= abs_d

    closing_je = None
    if closing_lines:
        if net_income > ZERO:
            closing_lines.append({"account_id": retained.id, "debit_amount": ZERO, "credit_amount": q4(net_income), "description": f"Net profit to Retained Earnings ({fy.code})"})
        elif net_income < ZERO:
            closing_lines.append({"account_id": retained.id, "debit_amount": q4(-net_income), "credit_amount": ZERO, "description": f"Net loss to Retained Earnings ({fy.code})"})
        closing_je = create_journal_entry(
            ctx,
            entry_date=fy.end_date,
            description=f"Fiscal Year {fy.code} Closing Entry",
            lines=closing_lines,
            reference_number=f"CLOSE-{fy.code}",
            source_type="period_closing",
            source_id=fy.id,
            auto_post=True,
        )
        fy.closing_journal_id = closing_je.id

    now = datetime.now(timezone.utc)
    fy.status = "closed"
    fy.closed_by = ctx.user_id
    fy.closed_at = now
    periods = db.session.execute(
        select(AccountingPeriod).where(
            AccountingPeriod.organization_id == ctx.organization_id,
            AccountingPeriod.fiscal_year_id == fy.id,
        )
    ).scalars().all()
    for p in periods:
        if p.status == "open":
            p.status = "closed"
    db.session.flush()

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="accounting.fiscal_year_closed",
        resource_type="fiscal_year",
        resource_id=fy.id,
        details={"code": fy.code, "closing_journal_id": str(closing_je.id) if closing_je else None},
    )
    return closing_je


# ============================================================================
# INVENTORY, PRODUCTION & SALES DISPATCH COST ACCOUNTING INTEGRATION
# ============================================================================


def post_inventory_transaction_to_gl(ctx: AuthContext, stock_tx_id: UUID) -> JournalEntry:
    """Posts an existing Phase 2 StockTransaction (adjustment, opening, purchase receipt GRNI) to GL using real cost."""
    tx = db.session.execute(
        select(StockTransaction).where(
            StockTransaction.id == stock_tx_id,
            StockTransaction.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if tx is None:
        raise AccountingError("STOCK_TX_NOT_FOUND", "Stock transaction not found.", 404)

    items = db.session.execute(
        select(StockTransactionItem).where(
            StockTransactionItem.organization_id == ctx.organization_id,
            StockTransactionItem.transaction_id == tx.id,
        )
    ).scalars().all()
    total_val = sum((q4(i.total_cost) for i in items if i.total_cost is not None), ZERO)
    tx_ref = tx.reference_number or str(tx.id)[:8]
    if total_val <= ZERO:
        raise AccountingError(
            "MISSING_COST_VALUATION",
            f"Stock transaction '{tx_ref}' has no verified cost valuation. Enter unit cost instead of fabricating values.",
            400,
        )

    inv_acc = get_mapped_account(ctx.organization_id, "raw_material_inventory")
    if tx.transaction_type in ("purchase_receipt", "stock_in"):
        counter_acc = get_mapped_account(ctx.organization_id, "grni_accrual")
        lines = [
            {"account_id": inv_acc.id, "debit_amount": total_val, "credit_amount": ZERO, "description": f"Inventory receipt {tx_ref}"},
            {"account_id": counter_acc.id, "debit_amount": ZERO, "credit_amount": total_val, "description": f"GRNI accrual {tx_ref}"},
        ]
    elif tx.transaction_type in ("adjustment_in", "opening_stock"):
        counter_acc = get_mapped_account(ctx.organization_id, "inventory_adjustment")
        lines = [
            {"account_id": inv_acc.id, "debit_amount": total_val, "credit_amount": ZERO, "description": f"Inventory adjustment in {tx_ref}"},
            {"account_id": counter_acc.id, "debit_amount": ZERO, "credit_amount": total_val, "description": f"Adjustment offset {tx_ref}"},
        ]
    elif tx.transaction_type in ("adjustment_out", "stock_out"):
        counter_acc = get_mapped_account(ctx.organization_id, "inventory_wastage")
        lines = [
            {"account_id": counter_acc.id, "debit_amount": total_val, "credit_amount": ZERO, "description": f"Inventory write-off/out {tx_ref}"},
            {"account_id": inv_acc.id, "debit_amount": ZERO, "credit_amount": total_val, "description": f"Inventory reduction {tx_ref}"},
        ]
    else:
        raise AccountingError(
            "UNSUPPORTED_STOCK_TX_TYPE",
            f"Stock transaction type '{tx.transaction_type}' does not map to a standalone inventory journal.",
            400,
        )

    return create_journal_entry(
        ctx,
        entry_date=tx.transaction_date.date() if isinstance(tx.transaction_date, datetime) else date.today(),
        description=f"Inventory valuation posting for {tx_ref} ({tx.transaction_type})",
        lines=lines,
        branch_id=tx.branch_id,
        reference_number=tx_ref,
        source_type="inventory_transaction",
        source_id=tx.id,
        auto_post=True,
    )


def post_production_batch_to_gl(ctx: AuthContext, batch_id: UUID) -> JournalEntry:
    """Posts verified Phase 3 Production Batch manufacturing costs to GL (never fabricates unverified costs)."""
    batch = db.session.execute(
        select(ProductionBatch).where(
            ProductionBatch.id == batch_id,
            ProductionBatch.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if batch is None:
        raise AccountingError("BATCH_NOT_FOUND", "Production batch not found.", 404)

    costs = compute_batch_costs(batch)
    if not costs.get("actual_material_cost_verified") or costs.get("total_actual_cost") is None:
        raise AccountingError(
            "UNVERIFIED_PRODUCTION_COST",
            f"Production batch '{batch.batch_number}' lacks verified raw material or production costs. Record verified inventory costs before GL posting.",
            400,
        )
    raw_cost = q4(costs["actual_material_cost"])
    direct_cost = q4(costs.get("additional_actual_expenses") or ZERO)
    total_cost = q4(costs["total_actual_cost"])
    if total_cost <= ZERO:
        raise AccountingError(
            "UNVERIFIED_PRODUCTION_COST",
            f"Production batch '{batch.batch_number}' has zero total verified cost.",
            400,
        )

    fg_acc = get_mapped_account(ctx.organization_id, "finished_goods_inventory")
    rm_acc = get_mapped_account(ctx.organization_id, "raw_material_inventory")
    lines: list[dict] = [
        {"account_id": fg_acc.id, "debit_amount": total_cost, "credit_amount": ZERO, "description": f"Finished feed produced — Batch {batch.batch_number}"},
    ]
    if raw_cost > ZERO:
        lines.append({"account_id": rm_acc.id, "debit_amount": ZERO, "credit_amount": raw_cost, "description": f"Raw material consumed — Batch {batch.batch_number}"})
    if direct_cost > ZERO:
        cons_acc = get_mapped_account(ctx.organization_id, "production_consumption")
        lines.append({"account_id": cons_acc.id, "debit_amount": ZERO, "credit_amount": direct_cost, "description": f"Direct production overhead — Batch {batch.batch_number}"})

    entry_dt = batch.completed_at.date() if batch.completed_at else date.today()
    return create_journal_entry(
        ctx,
        entry_date=entry_dt,
        description=f"Production cost absorption for Batch {batch.batch_number}",
        lines=lines,
        branch_id=batch.branch_id,
        reference_number=batch.batch_number,
        source_type="production_batch",
        source_id=batch.id,
        auto_post=True,
    )


def post_sales_dispatch_cogs_to_gl(ctx: AuthContext, dispatch_id: UUID) -> JournalEntry:
    """Posts verified COGS for a Phase 4 SalesDispatch using its linked Phase 2 StockTransaction WAC cost."""
    disp = db.session.execute(
        select(SalesDispatch).where(
            SalesDispatch.id == dispatch_id,
            SalesDispatch.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if disp is None:
        raise AccountingError("DISPATCH_NOT_FOUND", "Sales dispatch not found.", 404)

    tx = db.session.execute(
        select(StockTransaction).where(
            StockTransaction.organization_id == ctx.organization_id,
            StockTransaction.source_sales_dispatch_id == disp.id,
        )
    ).scalar_one_or_none()
    if tx is None:
        raise AccountingError("STOCK_TX_NOT_FOUND", "No inventory stock transaction linked to this sales dispatch.", 400)

    tx_items = db.session.execute(
        select(StockTransactionItem).where(
            StockTransactionItem.organization_id == ctx.organization_id,
            StockTransactionItem.transaction_id == tx.id,
        )
    ).scalars().all()
    cogs_total = ZERO
    for i in tx_items:
        if i.total_cost is not None and q4(i.total_cost) > ZERO:
            cogs_total += q4(i.total_cost)
        else:
            bal = db.session.execute(
                select(InventoryBalance).where(
                    InventoryBalance.organization_id == ctx.organization_id,
                    InventoryBalance.warehouse_id == i.warehouse_id,
                    InventoryBalance.product_id == i.product_id,
                )
            ).scalar_one_or_none()
            if bal is not None and bal.weighted_avg_cost_per_kg is not None and q4(bal.weighted_avg_cost_per_kg) > ZERO:
                qty_kg = abs(q4(i.signed_quantity_kg))
                cogs_total += q4(qty_kg * q4(bal.weighted_avg_cost_per_kg))
    cogs_total = q4(cogs_total)
    if cogs_total <= ZERO:
        raise AccountingError(
            "MISSING_COGS_VALUATION",
            f"Sales dispatch '{disp.dispatch_number}' has no verified inventory WAC cost. Cost cannot be fabricated.",
            400,
        )

    cogs_acc = get_mapped_account(ctx.organization_id, "cost_of_goods_sold")
    fg_acc = get_mapped_account(ctx.organization_id, "finished_goods_inventory")

    return create_journal_entry(
        ctx,
        entry_date=disp.dispatch_date,
        description=f"COGS recognition for Sales Dispatch {disp.dispatch_number}",
        lines=[
            {"account_id": cogs_acc.id, "debit_amount": cogs_total, "credit_amount": ZERO, "description": f"COGS — {disp.dispatch_number}"},
            {"account_id": fg_acc.id, "debit_amount": ZERO, "credit_amount": cogs_total, "description": f"Finished goods dispatched — {disp.dispatch_number}"},
        ],
        branch_id=disp.branch_id,
        reference_number=disp.dispatch_number,
        source_type="sales_dispatch",
        source_id=disp.id,
        auto_post=True,
    )
