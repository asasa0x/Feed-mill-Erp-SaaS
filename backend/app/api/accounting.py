from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import false, func, select

from app.api.helpers import api_error, parse_json_payload, parse_uuid
from app.extensions import db
from app.models.accounting import (
    AccountingMapping,
    AccountingPeriod,
    ChartOfAccount,
    FiscalYear,
    JournalEntry,
    JournalEntryLine,
    TaxRate,
)
from app.models.entities import Branch
from app.schemas.accounting import (
    AccountCreateSchema,
    AccountUpdateSchema,
    AccountingMappingUpsertSchema,
    FiscalYearCreateSchema,
    JournalCreateSchema,
    JournalUpdateSchema,
    PeriodActionSchema,
    RejectReasonSchema,
    ReverseJournalSchema,
    TaxRateCreateSchema,
    TaxRateUpdateSchema,
)
from app.security.rbac import AuthContext, require_any_permission
from app.services.accounting_service import (
    CATEGORY_NORMAL_BALANCE,
    ZERO,
    AccountingError,
    close_fiscal_year_to_retained_earnings,
    create_fiscal_year_with_periods,
    create_journal_entry,
    ensure_account,
    post_inventory_transaction_to_gl,
    post_journal_entry,
    post_production_batch_to_gl,
    post_sales_dispatch_cogs_to_gl,
    q4,
    reverse_journal_entry,
    seed_feedmill_coa_template,
    validate_account_hierarchy,
    validate_and_prepare_journal_lines,
)
from app.services.audit_service import record_audit_event
from app.services.inventory_service import InventoryError, ensure_branch_authorized
from app.services.pdf_service import generate_order_pdf

accounting_bp = Blueprint("accounting", __name__, url_prefix="/api/v1/accounting")


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val)
    except ValueError:
        return None


def _hydrate_journals(ctx: AuthContext, journals: list[JournalEntry]) -> list[dict]:
    if not journals:
        return []
    je_ids = [j.id for j in journals]
    lines = db.session.execute(
        select(JournalEntryLine)
        .where(
            JournalEntryLine.organization_id == ctx.organization_id,
            JournalEntryLine.journal_entry_id.in_(je_ids),
        )
        .order_by(JournalEntryLine.line_number.asc())
    ).scalars().all()
    acc_ids = {l.account_id for l in lines}
    accs = {
        a.id: a
        for a in db.session.execute(
            select(ChartOfAccount).where(
                ChartOfAccount.organization_id == ctx.organization_id,
                ChartOfAccount.id.in_(acc_ids) if acc_ids else false(),
            )
        ).scalars().all()
    }
    branch_ids = {j.branch_id for j in journals if j.branch_id}
    branches = {
        b.id: b.name
        for b in db.session.execute(
            select(Branch).where(
                Branch.organization_id == ctx.organization_id,
                Branch.id.in_(branch_ids) if branch_ids else false(),
            )
        ).scalars().all()
    }
    by_je: dict[UUID, list[dict]] = {j.id: [] for j in journals}
    for ln in lines:
        a = accs.get(ln.account_id)
        by_je[ln.journal_entry_id].append(
            ln.to_dict(
                account_code=a.code if a else None,
                account_name=a.name if a else None,
                account_category=a.category if a else None,
            )
        )
    return [
        j.to_dict(lines=by_je.get(j.id, []), branch_name=branches.get(j.branch_id) if j.branch_id else None)
        for j in journals
    ]


# ============================================================================
# 1. CHART OF ACCOUNTS
# ============================================================================


@accounting_bp.get("/accounts")
@require_any_permission("accounting.coa.view", "accountant.coa.view")
def list_accounts():
    ctx: AuthContext = g.auth
    stmt = select(ChartOfAccount).where(ChartOfAccount.organization_id == ctx.organization_id)
    category = (request.args.get("category") or "").strip().lower()
    if category:
        stmt = stmt.where(ChartOfAccount.category == category)
    active = request.args.get("is_active")
    if active in ("true", "false"):
        stmt = stmt.where(ChartOfAccount.is_active.is_(active == "true"))
    q = (request.args.get("q") or "").strip().lower()
    rows = db.session.execute(stmt.order_by(ChartOfAccount.code.asc())).scalars().all()
    if q:
        rows = [a for a in rows if q in a.code.lower() or q in a.name.lower()]

    by_id = {a.id: a for a in rows}
    # Compute live posted balances per account
    bal_rows = db.session.execute(
        select(
            JournalEntryLine.account_id,
            func.coalesce(func.sum(JournalEntryLine.debit_amount), 0),
            func.coalesce(func.sum(JournalEntryLine.credit_amount), 0),
        )
        .join(
            JournalEntry,
            (JournalEntry.id == JournalEntryLine.journal_entry_id)
            & (JournalEntry.organization_id == JournalEntryLine.organization_id),
        )
        .where(
            JournalEntryLine.organization_id == ctx.organization_id,
            JournalEntry.status == "posted",
        )
        .group_by(JournalEntryLine.account_id)
    ).all()
    posted_map = {acc_id: (q4(dr), q4(cr)) for acc_id, dr, cr in bal_rows}

    result = []
    for a in rows:
        dr, cr = posted_map.get(a.id, (ZERO, ZERO))
        open_dr = q4(a.opening_balance) if a.opening_balance_type == "debit" else ZERO
        open_cr = q4(a.opening_balance) if a.opening_balance_type == "credit" else ZERO
        if a.normal_balance == "debit":
            net = q4((open_dr + dr) - (open_cr + cr))
        else:
            net = q4((open_cr + cr) - (open_dr + dr))
        parent = by_id.get(a.parent_account_id) if a.parent_account_id else None
        result.append(
            a.to_dict(
                parent_code=parent.code if parent else None,
                parent_name=parent.name if parent else None,
                current_balance=str(net),
            )
        )
    return jsonify({"accounts": result, "count": len(result)}), 200


@accounting_bp.post("/accounts")
@require_any_permission("accounting.coa.manage", "accountant.coa.manage")
def create_account():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(AccountCreateSchema)
    if err:
        return err
    code = payload.code.strip().upper()
    dup = db.session.execute(
        select(ChartOfAccount.id).where(
            ChartOfAccount.organization_id == ctx.organization_id,
            ChartOfAccount.code == code,
        )
    ).scalar_one_or_none()
    if dup is not None:
        return api_error("DUPLICATE_ACCOUNT_CODE", f"Account code '{code}' already exists.", 409)

    try:
        validate_account_hierarchy(ctx.organization_id, None, payload.parent_account_id, payload.category)
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    normal = payload.normal_balance or CATEGORY_NORMAL_BALANCE[payload.category]
    acc = ChartOfAccount(
        organization_id=ctx.organization_id,
        code=code,
        name=payload.name.strip(),
        description=(payload.description or "").strip() or None,
        category=payload.category,
        normal_balance=normal,
        parent_account_id=payload.parent_account_id,
        opening_balance=q4(payload.opening_balance),
        opening_balance_type=payload.opening_balance_type or normal,
        opening_balance_date=payload.opening_balance_date,
        created_by=ctx.user_id,
    )
    db.session.add(acc)
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="accounting.account_created",
        resource_type="chart_of_account",
        resource_id=acc.id,
        details={"code": acc.code, "name": acc.name, "category": acc.category},
    )
    db.session.commit()
    return jsonify({"account": acc.to_dict()}), 201


@accounting_bp.patch("/accounts/<uuid:account_id>")
@require_any_permission("accounting.coa.manage", "accountant.coa.manage")
def update_account(account_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(AccountUpdateSchema)
    if err:
        return err
    try:
        acc = ensure_account(ctx.organization_id, account_id, require_active=False)
        if payload.clear_parent:
            acc.parent_account_id = None
        elif payload.parent_account_id is not None:
            validate_account_hierarchy(ctx.organization_id, acc.id, payload.parent_account_id, acc.category)
            acc.parent_account_id = payload.parent_account_id
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    if payload.name is not None:
        acc.name = payload.name.strip()
    if payload.description is not None:
        acc.description = payload.description.strip() or None
    if payload.is_active is not None:
        acc.is_active = payload.is_active
    if payload.opening_balance is not None:
        acc.opening_balance = q4(payload.opening_balance)
    if payload.opening_balance_type is not None:
        acc.opening_balance_type = payload.opening_balance_type
    if payload.opening_balance_date is not None:
        acc.opening_balance_date = payload.opening_balance_date

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="accounting.account_updated",
        resource_type="chart_of_account",
        resource_id=acc.id,
        details={"code": acc.code, "is_active": acc.is_active},
    )
    db.session.commit()
    return jsonify({"account": acc.to_dict()}), 200


@accounting_bp.post("/accounts/seed-template")
@require_any_permission("accounting.coa.manage", "accountant.coa.manage")
def apply_feedmill_coa_template():
    ctx: AuthContext = g.auth
    summary = seed_feedmill_coa_template(ctx)
    db.session.commit()
    return jsonify({"message": "Feed mill starter Chart of Accounts template applied.", **summary}), 201


# ============================================================================
# 2. FISCAL YEARS & ACCOUNTING PERIODS
# ============================================================================


@accounting_bp.get("/fiscal-years")
@require_any_permission("accounting.coa.view", "accounting.periods.manage", "accountant.coa.view", "accountant.periods.manage")
def list_fiscal_years():
    ctx: AuthContext = g.auth
    fys = db.session.execute(
        select(FiscalYear)
        .where(FiscalYear.organization_id == ctx.organization_id)
        .order_by(FiscalYear.start_date.desc())
    ).scalars().all()
    periods = db.session.execute(
        select(AccountingPeriod)
        .where(AccountingPeriod.organization_id == ctx.organization_id)
        .order_by(AccountingPeriod.period_number.asc())
    ).scalars().all()
    by_fy: dict[UUID, list[dict]] = {f.id: [] for f in fys}
    for p in periods:
        if p.fiscal_year_id in by_fy:
            by_fy[p.fiscal_year_id].append(p.to_dict())
    return jsonify({"fiscal_years": [f.to_dict(periods=by_fy.get(f.id, [])) for f in fys]}), 200


@accounting_bp.post("/fiscal-years")
@require_any_permission("accounting.periods.manage", "accountant.periods.manage")
def create_fiscal_year():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(FiscalYearCreateSchema)
    if err:
        return err
    try:
        fy = create_fiscal_year_with_periods(
            ctx,
            name=payload.name,
            code=payload.code,
            start_date=payload.start_date,
            end_date=payload.end_date,
            auto_create_monthly_periods=payload.auto_create_monthly_periods,
        )
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    periods = db.session.execute(
        select(AccountingPeriod)
        .where(AccountingPeriod.organization_id == ctx.organization_id, AccountingPeriod.fiscal_year_id == fy.id)
        .order_by(AccountingPeriod.period_number.asc())
    ).scalars().all()
    return jsonify({"fiscal_year": fy.to_dict(periods=[p.to_dict() for p in periods])}), 201


@accounting_bp.post("/fiscal-years/<uuid:fy_id>/close")
@require_any_permission("accounting.periods.manage", "accountant.periods.manage")
def close_fiscal_year(fy_id: UUID):
    ctx: AuthContext = g.auth
    fy = db.session.execute(
        select(FiscalYear).where(FiscalYear.id == fy_id, FiscalYear.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if fy is None:
        return api_error("FISCAL_YEAR_NOT_FOUND", "Fiscal year not found.", 404)
    try:
        closing_je = close_fiscal_year_to_retained_earnings(ctx, fy)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({
        "fiscal_year": fy.to_dict(),
        "closing_journal": closing_je.to_dict() if closing_je else None,
    }), 200


@accounting_bp.post("/periods/<uuid:period_id>/<string:action>")
@require_any_permission("accounting.periods.manage", "accountant.periods.manage")
def transition_accounting_period(period_id: UUID, action: str):
    ctx: AuthContext = g.auth
    if action not in ("close", "lock", "reopen"):
        return api_error("INVALID_ACTION", "Action must be close, lock, or reopen.", 400)
    period = db.session.execute(
        select(AccountingPeriod).where(
            AccountingPeriod.id == period_id,
            AccountingPeriod.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if period is None:
        return api_error("PERIOD_NOT_FOUND", "Accounting period not found.", 404)

    body = request.get_json(silent=True) or {}
    reason = (body.get("reason") or "").strip() or None
    now = datetime.now(timezone.utc)
    if action == "close":
        period.status = "closed"
    elif action == "lock":
        period.status = "locked"
        period.locked_by = ctx.user_id
        period.locked_at = now
    elif action == "reopen":
        if not reason:
            return api_error("REOPEN_REASON_REQUIRED", "An audited reason is required to reopen a closed or locked period.", 400)
        period.status = "open"
        period.reopened_by = ctx.user_id
        period.reopened_at = now
        period.reopen_reason = reason

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action=f"accounting.period_{action}",
        resource_type="accounting_period",
        resource_id=period.id,
        details={"period_name": period.name, "status": period.status, "reason": reason},
    )
    db.session.commit()
    return jsonify({"period": period.to_dict()}), 200


# ============================================================================
# 3. TAX RATES & ACCOUNTING MAPPINGS
# ============================================================================


@accounting_bp.get("/tax-rates")
@require_any_permission("accounting.coa.view", "finance.taxes.manage", "accountant.coa.view", "accountant.taxes.manage", "accountant.invoices.manage")
def list_tax_rates():
    ctx: AuthContext = g.auth
    rows = db.session.execute(
        select(TaxRate).where(TaxRate.organization_id == ctx.organization_id).order_by(TaxRate.code.asc())
    ).scalars().all()
    acc_ids = {r.output_account_id for r in rows if r.output_account_id} | {r.input_account_id for r in rows if r.input_account_id}
    accs = {
        a.id: f"{a.code} - {a.name}"
        for a in db.session.execute(
            select(ChartOfAccount).where(ChartOfAccount.organization_id == ctx.organization_id, ChartOfAccount.id.in_(acc_ids) if acc_ids else false())
        ).scalars().all()
    }
    return jsonify({
        "tax_rates": [
            r.to_dict(
                output_account_name=accs.get(r.output_account_id) if r.output_account_id else None,
                input_account_name=accs.get(r.input_account_id) if r.input_account_id else None,
            )
            for r in rows
        ]
    }), 200


@accounting_bp.post("/tax-rates")
@require_any_permission("finance.taxes.manage", "accountant.taxes.manage")
def create_tax_rate():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(TaxRateCreateSchema)
    if err:
        return err
    code = payload.code.strip().upper()
    dup = db.session.execute(
        select(TaxRate.id).where(TaxRate.organization_id == ctx.organization_id, TaxRate.code == code)
    ).scalar_one_or_none()
    if dup is not None:
        return api_error("DUPLICATE_TAX_CODE", f"Tax code '{code}' already exists.", 409)
    try:
        if payload.output_account_id:
            ensure_account(ctx.organization_id, payload.output_account_id)
        if payload.input_account_id:
            ensure_account(ctx.organization_id, payload.input_account_id)
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    tr = TaxRate(
        organization_id=ctx.organization_id,
        code=code,
        name=payload.name.strip(),
        tax_type=payload.tax_type,
        rate_percent=q4(payload.rate_percent),
        output_account_id=payload.output_account_id,
        input_account_id=payload.input_account_id,
        effective_from=payload.effective_from or date.today(),
        effective_to=payload.effective_to,
        description=(payload.description or "").strip() or None,
        created_by=ctx.user_id,
    )
    db.session.add(tr)
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="finance.tax_rate_created",
        resource_type="tax_rate",
        resource_id=tr.id,
        details={"code": tr.code, "rate_percent": str(tr.rate_percent)},
    )
    db.session.commit()
    return jsonify({"tax_rate": tr.to_dict()}), 201


@accounting_bp.patch("/tax-rates/<uuid:tax_rate_id>")
@require_any_permission("finance.taxes.manage", "accountant.taxes.manage")
def update_tax_rate(tax_rate_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(TaxRateUpdateSchema)
    if err:
        return err
    tr = db.session.execute(
        select(TaxRate).where(TaxRate.id == tax_rate_id, TaxRate.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if tr is None:
        return api_error("TAX_RATE_NOT_FOUND", "Tax rate not found.", 404)
    if payload.name is not None:
        tr.name = payload.name.strip()
    if payload.rate_percent is not None:
        tr.rate_percent = q4(payload.rate_percent)
    if payload.output_account_id is not None:
        tr.output_account_id = payload.output_account_id
    if payload.input_account_id is not None:
        tr.input_account_id = payload.input_account_id
    if payload.effective_to is not None:
        tr.effective_to = payload.effective_to
    if payload.description is not None:
        tr.description = payload.description.strip() or None
    if payload.is_active is not None:
        tr.is_active = payload.is_active
    db.session.commit()
    return jsonify({"tax_rate": tr.to_dict()}), 200


@accounting_bp.get("/mappings")
@require_any_permission("accounting.coa.view", "accounting.mappings.manage", "accountant.coa.view", "accountant.taxes.manage")
def list_accounting_mappings():
    ctx: AuthContext = g.auth
    rows = db.session.execute(
        select(AccountingMapping).where(AccountingMapping.organization_id == ctx.organization_id).order_by(AccountingMapping.mapping_key.asc())
    ).scalars().all()
    acc_ids = {r.account_id for r in rows}
    accs = {
        a.id: a
        for a in db.session.execute(
            select(ChartOfAccount).where(ChartOfAccount.organization_id == ctx.organization_id, ChartOfAccount.id.in_(acc_ids) if acc_ids else false())
        ).scalars().all()
    }
    return jsonify({
        "mappings": [
            r.to_dict(
                account_code=accs[r.account_id].code if r.account_id in accs else None,
                account_name=accs[r.account_id].name if r.account_id in accs else None,
            )
            for r in rows
        ]
    }), 200


@accounting_bp.put("/mappings")
@require_any_permission("accounting.mappings.manage", "accountant.taxes.manage")
def upsert_accounting_mapping():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(AccountingMappingUpsertSchema)
    if err:
        return err
    try:
        acc = ensure_account(ctx.organization_id, payload.account_id, require_active=True)
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    existing = db.session.execute(
        select(AccountingMapping).where(
            AccountingMapping.organization_id == ctx.organization_id,
            AccountingMapping.mapping_key == payload.mapping_key,
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = AccountingMapping(
            organization_id=ctx.organization_id,
            mapping_key=payload.mapping_key,
            account_id=acc.id,
            description=(payload.description or "").strip() or None,
            updated_by=ctx.user_id,
        )
        db.session.add(existing)
    else:
        existing.account_id = acc.id
        existing.description = (payload.description or "").strip() or existing.description
        existing.is_active = True
        existing.updated_by = ctx.user_id

    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="accounting.mapping_updated",
        resource_type="accounting_mapping",
        resource_id=existing.id,
        details={"mapping_key": existing.mapping_key, "account_code": acc.code},
    )
    db.session.commit()
    return jsonify({"mapping": existing.to_dict(account_code=acc.code, account_name=acc.name)}), 200


# ============================================================================
# 4. JOURNAL ENTRIES & APPROVAL WORKFLOW
# ============================================================================


@accounting_bp.get("/journals")
@require_any_permission("accounting.journals.view", "accountant.journals.view")
def list_journals():
    ctx: AuthContext = g.auth
    stmt = select(JournalEntry).where(JournalEntry.organization_id == ctx.organization_id)
    if ctx.scope_level == "branch":
        stmt = stmt.where(JournalEntry.branch_id.is_(None) | JournalEntry.branch_id.in_(ctx.branch_ids))

    status = (request.args.get("status") or "").strip().lower()
    if status:
        stmt = stmt.where(JournalEntry.status == status)
    source_type = (request.args.get("source_type") or "").strip().lower()
    if source_type:
        stmt = stmt.where(JournalEntry.source_type == source_type)
    date_from = _parse_date(request.args.get("date_from"))
    date_to = _parse_date(request.args.get("date_to"))
    if date_from:
        stmt = stmt.where(JournalEntry.entry_date >= date_from)
    if date_to:
        stmt = stmt.where(JournalEntry.entry_date <= date_to)
    branch_id = request.args.get("branch_id")
    if branch_id:
        try:
            stmt = stmt.where(JournalEntry.branch_id == UUID(branch_id))
        except ValueError:
            return api_error("INVALID_BRANCH_ID", "Invalid branch_id filter.", 400)

    journals = db.session.execute(stmt.order_by(JournalEntry.entry_date.desc(), JournalEntry.created_at.desc()).limit(250)).scalars().all()
    q = (request.args.get("q") or "").strip().lower()
    if q:
        journals = [
            j for j in journals
            if q in j.journal_number.lower() or q in j.description.lower() or (j.reference_number and q in j.reference_number.lower())
        ]
    return jsonify({"journals": _hydrate_journals(ctx, journals), "count": len(journals)}), 200


@accounting_bp.get("/journals/<uuid:journal_id>")
@require_any_permission("accounting.journals.view", "accountant.journals.view")
def get_journal(journal_id: UUID):
    ctx: AuthContext = g.auth
    je = db.session.execute(
        select(JournalEntry).where(JournalEntry.id == journal_id, JournalEntry.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if je is None:
        return api_error("JOURNAL_NOT_FOUND", "Journal entry not found.", 404)
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 200


@accounting_bp.post("/journals")
@require_any_permission("accounting.journals.create", "accountant.journals.create")
def create_manual_journal():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(JournalCreateSchema)
    if err:
        return err
    try:
        je = create_journal_entry(
            ctx,
            entry_date=payload.entry_date,
            description=payload.description,
            lines=[ln.model_dump() for ln in payload.lines],
            branch_id=payload.branch_id,
            reference_number=payload.reference_number,
            source_type="manual",
            idempotency_key=payload.idempotency_key,
            auto_post=False,
        )
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 201


@accounting_bp.patch("/journals/<uuid:journal_id>")
@require_any_permission("accounting.journals.create", "accountant.journals.create")
def update_draft_journal(journal_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(JournalUpdateSchema)
    if err:
        return err
    je = db.session.execute(
        select(JournalEntry).where(JournalEntry.id == journal_id, JournalEntry.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if je is None:
        return api_error("JOURNAL_NOT_FOUND", "Journal entry not found.", 404)
    if je.status != "draft":
        return api_error("JOURNAL_IMMUTABLE", "Posted, approved, or reversed journal entries cannot be edited directly. Use reversal entries for posted journals.", 400)

    try:
        if payload.entry_date is not None:
            je.entry_date = payload.entry_date
        if payload.description is not None:
            je.description = payload.description.strip()
        if payload.reference_number is not None:
            je.reference_number = payload.reference_number.strip() or None
        if payload.lines is not None:
            prepared, td, tc = validate_and_prepare_journal_lines(ctx, [l.model_dump() for l in payload.lines], je.branch_id)
            old_lines = db.session.execute(
                select(JournalEntryLine).where(JournalEntryLine.journal_entry_id == je.id, JournalEntryLine.organization_id == ctx.organization_id)
            ).scalars().all()
            for old in old_lines:
                db.session.delete(old)
            db.session.flush()
            for ln in prepared:
                db.session.add(JournalEntryLine(organization_id=ctx.organization_id, journal_entry_id=je.id, **ln))
            je.total_debit = td
            je.total_credit = tc
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 200


@accounting_bp.post("/journals/<uuid:journal_id>/submit")
@require_any_permission("accounting.journals.create", "accountant.journals.create")
def submit_journal(journal_id: UUID):
    ctx: AuthContext = g.auth
    je = db.session.execute(
        select(JournalEntry).where(JournalEntry.id == journal_id, JournalEntry.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if je is None:
        return api_error("JOURNAL_NOT_FOUND", "Journal entry not found.", 404)
    if je.status != "draft":
        return api_error("INVALID_STATUS", "Only draft journal entries can be submitted for approval.", 400)
    je.status = "pending_approval"
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=je.branch_id,
        action="accounting.journal_submitted",
        resource_type="journal_entry",
        resource_id=je.id,
        details={"journal_number": je.journal_number},
    )
    db.session.commit()
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 200


@accounting_bp.post("/journals/<uuid:journal_id>/approve")
@require_any_permission("accounting.journals.approve", "accountant.journals.approve")
def approve_journal(journal_id: UUID):
    ctx: AuthContext = g.auth
    je = db.session.execute(
        select(JournalEntry).where(JournalEntry.id == journal_id, JournalEntry.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if je is None:
        return api_error("JOURNAL_NOT_FOUND", "Journal entry not found.", 404)
    if je.status not in ("draft", "pending_approval"):
        return api_error("INVALID_STATUS", f"Cannot approve journal in '{je.status}' status.", 400)
    je.status = "approved"
    je.approved_by = ctx.user_id
    je.approved_at = datetime.now(timezone.utc)
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=je.branch_id,
        action="accounting.journal_approved",
        resource_type="journal_entry",
        resource_id=je.id,
        details={"journal_number": je.journal_number},
    )
    db.session.commit()
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 200


@accounting_bp.post("/journals/<uuid:journal_id>/reject")
@require_any_permission("accounting.journals.approve", "accountant.journals.approve")
def reject_journal(journal_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(RejectReasonSchema)
    if err:
        return err
    je = db.session.execute(
        select(JournalEntry).where(JournalEntry.id == journal_id, JournalEntry.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if je is None:
        return api_error("JOURNAL_NOT_FOUND", "Journal entry not found.", 404)
    if je.status not in ("draft", "pending_approval"):
        return api_error("INVALID_STATUS", "Only draft or pending approval journals can be rejected.", 400)
    je.status = "rejected"
    je.rejected_reason = payload.reason.strip()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=je.branch_id,
        action="accounting.journal_rejected",
        resource_type="journal_entry",
        resource_id=je.id,
        details={"journal_number": je.journal_number, "reason": je.rejected_reason},
    )
    db.session.commit()
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 200


@accounting_bp.post("/journals/<uuid:journal_id>/post")
@require_any_permission("accounting.journals.post", "accountant.journals.post")
def post_journal(journal_id: UUID):
    ctx: AuthContext = g.auth
    je = db.session.execute(
        select(JournalEntry).where(JournalEntry.id == journal_id, JournalEntry.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if je is None:
        return api_error("JOURNAL_NOT_FOUND", "Journal entry not found.", 404)
    try:
        post_journal_entry(ctx, je)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 200


@accounting_bp.post("/journals/<uuid:journal_id>/reverse")
@require_any_permission("accounting.journals.post", "accountant.journals.post")
def reverse_journal(journal_id: UUID):
    ctx: AuthContext = g.auth
    body = request.get_json(silent=True) or {}
    rev_date = _parse_date(body.get("reversal_date"))
    reason = (body.get("reason") or "").strip() or None
    je = db.session.execute(
        select(JournalEntry).where(JournalEntry.id == journal_id, JournalEntry.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if je is None:
        return api_error("JOURNAL_NOT_FOUND", "Journal entry not found.", 404)
    try:
        rev_je = reverse_journal_entry(ctx, je, reversal_date=rev_date, reason=reason)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({
        "original_journal": _hydrate_journals(ctx, [je])[0],
        "reversal_journal": _hydrate_journals(ctx, [rev_je])[0],
    }), 201


@accounting_bp.get("/journals/<uuid:journal_id>/pdf")
@require_any_permission("accounting.journals.view", "accountant.journals.view")
def journal_pdf(journal_id: UUID):
    ctx: AuthContext = g.auth
    je = db.session.execute(
        select(JournalEntry).where(JournalEntry.id == journal_id, JournalEntry.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if je is None:
        return api_error("JOURNAL_NOT_FOUND", "Journal entry not found.", 404)
    hydrated = _hydrate_journals(ctx, [je])[0]
    pdf_bytes = generate_order_pdf(
        title=f"JOURNAL VOUCHER: {je.journal_number}",
        header_lines=[
            f"Date: {hydrated['entry_date']}   Status: {hydrated['status'].upper()}   Source: {hydrated['source_type']}",
            f"Reference: {hydrated['reference_number'] or '-'}   Branch: {hydrated.get('branch_name') or 'Organization-Wide'}",
            f"Description: {hydrated['description'][:80]}",
        ],
        table_headers=["#", "Account", "Description", "Debit", "Credit"],
        rows=[
            [
                str(l["line_number"]),
                f"{l.get('account_code', '')} {l.get('account_name', '')}"[:30],
                (l.get("description") or "")[:24],
                l["debit_amount"],
                l["credit_amount"],
            ]
            for l in hydrated["lines"]
        ],
        footer_lines=[
            f"TOTAL DEBIT: {hydrated['total_debit']}    |    TOTAL CREDIT: {hydrated['total_credit']}",
            f"Generated by FeedMill ERP — Double-Entry General Ledger",
        ],
    )
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{je.journal_number}.pdf"'},
    )


# ============================================================================
# 5. GENERAL LEDGER (Account-wise Running Balances)
# ============================================================================


@accounting_bp.get("/ledger")
@require_any_permission("accounting.ledger.view", "accountant.ledger.view")
def general_ledger_view():
    ctx: AuthContext = g.auth
    account_id_str = request.args.get("account_id")
    date_from = _parse_date(request.args.get("date_from"))
    date_to = _parse_date(request.args.get("date_to"))
    branch_id_str = request.args.get("branch_id")
    branch_id = None
    if branch_id_str:
        branch_id = parse_uuid(branch_id_str)
        if branch_id is None:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
        try:
            ensure_branch_authorized(ctx, branch_id)
        except InventoryError as exc:
            return api_error(exc.code, exc.message, exc.status_code)

    if not account_id_str:
        return api_error("ACCOUNT_ID_REQUIRED", "Query parameter 'account_id' is required for General Ledger.", 400)
    try:
        acc = ensure_account(ctx.organization_id, UUID(account_id_str), require_active=False)
    except (ValueError, AccountingError) as exc:
        if isinstance(exc, AccountingError):
            return api_error(exc.code, exc.message, exc.status_code)
        return api_error("INVALID_ACCOUNT_ID", "Invalid account_id.", 400)

    # Opening balance (account opening + prior posted movements before date_from)
    open_dr = q4(acc.opening_balance) if acc.opening_balance_type == "debit" else ZERO
    open_cr = q4(acc.opening_balance) if acc.opening_balance_type == "credit" else ZERO

    base_filters = [
        JournalEntryLine.organization_id == ctx.organization_id,
        JournalEntryLine.account_id == acc.id,
        JournalEntry.status == "posted",
    ]
    if branch_id:
        base_filters.append(JournalEntryLine.branch_id == branch_id)
    elif ctx.scope_level == "branch":
        base_filters.append(JournalEntryLine.branch_id.is_(None) | JournalEntryLine.branch_id.in_(ctx.branch_ids))

    if date_from:
        prior = db.session.execute(
            select(
                func.coalesce(func.sum(JournalEntryLine.debit_amount), 0),
                func.coalesce(func.sum(JournalEntryLine.credit_amount), 0),
            )
            .join(JournalEntry, (JournalEntry.id == JournalEntryLine.journal_entry_id) & (JournalEntry.organization_id == JournalEntryLine.organization_id))
            .where(*base_filters, JournalEntry.entry_date < date_from)
        ).one()
        open_dr += q4(prior[0])
        open_cr += q4(prior[1])

    running = q4(open_dr - open_cr) if acc.normal_balance == "debit" else q4(open_cr - open_dr)
    opening_balance = running

    period_filters = list(base_filters)
    if date_from:
        period_filters.append(JournalEntry.entry_date >= date_from)
    if date_to:
        period_filters.append(JournalEntry.entry_date <= date_to)

    rows = db.session.execute(
        select(JournalEntryLine, JournalEntry)
        .join(JournalEntry, (JournalEntry.id == JournalEntryLine.journal_entry_id) & (JournalEntry.organization_id == JournalEntryLine.organization_id))
        .where(*period_filters)
        .order_by(JournalEntry.entry_date.asc(), JournalEntry.created_at.asc(), JournalEntryLine.line_number.asc())
    ).all()

    entries = []
    tot_dr = ZERO
    tot_cr = ZERO
    for ln, je in rows:
        dr = q4(ln.debit_amount)
        cr = q4(ln.credit_amount)
        tot_dr += dr
        tot_cr += cr
        if acc.normal_balance == "debit":
            running = q4(running + dr - cr)
        else:
            running = q4(running + cr - dr)
        entries.append({
            "journal_id": str(je.id),
            "journal_number": je.journal_number,
            "entry_date": je.entry_date.isoformat(),
            "reference_number": je.reference_number,
            "source_type": je.source_type,
            "source_id": str(je.source_id) if je.source_id else None,
            "description": ln.description or je.description,
            "debit_amount": str(dr),
            "credit_amount": str(cr),
            "running_balance": str(running),
        })

    return jsonify({
        "account": acc.to_dict(),
        "opening_balance": str(opening_balance),
        "total_debit": str(tot_dr),
        "total_credit": str(tot_cr),
        "closing_balance": str(running),
        "entries": entries,
    }), 200


# ============================================================================
# 6. INVENTORY, PRODUCTION & SALES DISPATCH COST ACCOUNTING POSTING
# ============================================================================


@accounting_bp.post("/integrations/inventory/<uuid:stock_tx_id>/post")
@require_any_permission("accounting.journals.post", "accountant.journals.post")
def integrate_inventory_tx(stock_tx_id: UUID):
    ctx: AuthContext = g.auth
    try:
        je = post_inventory_transaction_to_gl(ctx, stock_tx_id)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 201


@accounting_bp.post("/integrations/production/<uuid:batch_id>/post")
@require_any_permission("accounting.journals.post", "accountant.journals.post")
def integrate_production_batch(batch_id: UUID):
    ctx: AuthContext = g.auth
    try:
        je = post_production_batch_to_gl(ctx, batch_id)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 201


@accounting_bp.post("/integrations/sales-dispatch/<uuid:dispatch_id>/post-cogs")
@require_any_permission("accounting.journals.post", "accountant.journals.post")
def integrate_sales_dispatch_cogs(dispatch_id: UUID):
    ctx: AuthContext = g.auth
    try:
        je = post_sales_dispatch_cogs_to_gl(ctx, dispatch_id)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"journal": _hydrate_journals(ctx, [je])[0]}), 201
