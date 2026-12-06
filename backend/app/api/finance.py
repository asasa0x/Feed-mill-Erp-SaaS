from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import false, select

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.accounting import (
    CashBankAccount,
    CashBankTransaction,
    ChartOfAccount,
    CustomerCreditNote,
    CustomerInvoice,
    CustomerInvoiceItem,
    CustomerPayment,
    Expense,
    ExpenseCategory,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierInvoiceItem,
    SupplierPayment,
)
from app.models.commercial import Customer, Supplier
from app.models.entities import Branch
from app.schemas.accounting import (
    BankReconcileSchema,
    CashBankAccountCreateSchema,
    CashBankTransactionCreateSchema,
    CustomerCreditNoteCreateSchema,
    CustomerInvoiceCreateSchema,
    CustomerPaymentCreateSchema,
    ExpenseCategoryCreateSchema,
    ExpenseCreateSchema,
    ExpensePostSchema,
    RejectReasonSchema,
    SupplierCreditNoteCreateSchema,
    SupplierInvoiceCreateSchema,
    SupplierPaymentCreateSchema,
)
from app.security.rbac import AuthContext, require_any_permission
from app.services.accounting_service import ZERO, AccountingError, ensure_account, q4
from app.services.audit_service import record_audit_event
from app.services.finance_service import (
    create_customer_credit_note,
    create_customer_invoice,
    create_expense,
    create_supplier_credit_note,
    create_supplier_invoice,
    effective_invoice_status,
    post_customer_invoice,
    post_expense_to_gl,
    post_supplier_invoice,
    record_cash_bank_transaction,
    record_customer_payment,
    record_supplier_payment,
)
from app.services.inventory_service import InventoryError, ensure_branch_authorized

finance_bp = Blueprint("finance", __name__, url_prefix="/api/v1/finance")


def _branch_map(org_id: UUID) -> dict[UUID, str]:
    return {
        b.id: b.name
        for b in db.session.execute(select(Branch).where(Branch.organization_id == org_id)).scalars().all()
    }


def _apply_branch_filter(stmt, model_cls, ctx: AuthContext):
    if ctx.scope_level == "branch":
        stmt = stmt.where(model_cls.branch_id.in_(ctx.branch_ids))
    branch_id = request.args.get("branch_id")
    if branch_id:
        stmt = stmt.where(model_cls.branch_id == UUID(branch_id))
    return stmt


# ============================================================================
# 1. ACCOUNTS PAYABLE (SUPPLIER INVOICES, CREDIT NOTES, PAYMENTS & STATEMENTS)
# ============================================================================


@finance_bp.get("/ap/invoices")
@require_any_permission("finance.ap.view", "finance.ap.manage", "accountant.invoices.manage", "accountant.reports.view")
def list_supplier_invoices():
    ctx: AuthContext = g.auth
    stmt = _apply_branch_filter(
        select(SupplierInvoice).where(SupplierInvoice.organization_id == ctx.organization_id),
        SupplierInvoice,
        ctx,
    )
    supplier_id = request.args.get("supplier_id")
    if supplier_id:
        stmt = stmt.where(SupplierInvoice.supplier_id == UUID(supplier_id))
    rows = db.session.execute(stmt.order_by(SupplierInvoice.invoice_date.desc(), SupplierInvoice.created_at.desc()).limit(200)).scalars().all()

    sup_map = {s.id: s.company_name for s in db.session.execute(select(Supplier).where(Supplier.organization_id == ctx.organization_id)).scalars().all()}
    bmap = _branch_map(ctx.organization_id)
    inv_ids = [r.id for r in rows]
    items = db.session.execute(
        select(SupplierInvoiceItem).where(
            SupplierInvoiceItem.organization_id == ctx.organization_id,
            SupplierInvoiceItem.supplier_invoice_id.in_(inv_ids) if inv_ids else false(),
        )
    ).scalars().all()
    by_inv: dict[UUID, list[dict]] = {r.id: [] for r in rows}
    for it in items:
        by_inv[it.supplier_invoice_id].append(it.to_dict())

    status_filter = (request.args.get("status") or "").strip().lower()
    result = []
    for r in rows:
        eff = effective_invoice_status(r.status, r.due_date, q4(r.balance_due))
        if status_filter and eff != status_filter:
            continue
        result.append(r.to_dict(items=by_inv.get(r.id, []), supplier_name=sup_map.get(r.supplier_id), branch_name=bmap.get(r.branch_id), effective_status=eff))
    return jsonify({"invoices": result, "count": len(result)}), 200


@finance_bp.post("/ap/invoices")
@require_any_permission("finance.ap.manage", "accountant.invoices.manage")
def api_create_supplier_invoice():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(SupplierInvoiceCreateSchema)
    if err:
        return err
    try:
        inv = create_supplier_invoice(ctx, payload.model_dump())
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    items = db.session.execute(select(SupplierInvoiceItem).where(SupplierInvoiceItem.supplier_invoice_id == inv.id)).scalars().all()
    eff = effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due))
    return jsonify({"invoice": inv.to_dict(items=[i.to_dict() for i in items], effective_status=eff)}), 201


@finance_bp.post("/ap/invoices/<uuid:invoice_id>/post")
@require_any_permission("finance.ap.manage", "accountant.invoices.manage")
def api_post_supplier_invoice(invoice_id: UUID):
    ctx: AuthContext = g.auth
    inv = db.session.execute(
        select(SupplierInvoice).where(SupplierInvoice.id == invoice_id, SupplierInvoice.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Supplier invoice not found.", 404)
    try:
        post_supplier_invoice(ctx, inv)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"invoice": inv.to_dict(effective_status=effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due)))}), 200


@finance_bp.get("/ap/payments")
@require_any_permission("finance.ap.view", "finance.ap.manage", "accountant.payments.record", "accountant.reports.view")
def list_supplier_payments():
    ctx: AuthContext = g.auth
    stmt = _apply_branch_filter(
        select(SupplierPayment).where(SupplierPayment.organization_id == ctx.organization_id),
        SupplierPayment,
        ctx,
    )
    rows = db.session.execute(stmt.order_by(SupplierPayment.payment_date.desc(), SupplierPayment.created_at.desc()).limit(200)).scalars().all()
    sup_map = {s.id: s.company_name for s in db.session.execute(select(Supplier).where(Supplier.organization_id == ctx.organization_id)).scalars().all()}
    cba_map = {c.id: c.name for c in db.session.execute(select(CashBankAccount).where(CashBankAccount.organization_id == ctx.organization_id)).scalars().all()}
    inv_map = {i.id: i.invoice_number for i in db.session.execute(select(SupplierInvoice).where(SupplierInvoice.organization_id == ctx.organization_id)).scalars().all()}
    return jsonify({
        "payments": [
            p.to_dict(
                supplier_name=sup_map.get(p.supplier_id),
                account_name=cba_map.get(p.cash_bank_account_id),
                invoice_number=inv_map.get(p.supplier_invoice_id) if p.supplier_invoice_id else None,
            )
            for p in rows
        ]
    }), 200


@finance_bp.post("/ap/payments")
@require_any_permission("finance.ap.manage", "accountant.payments.record")
def api_record_supplier_payment():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(SupplierPaymentCreateSchema)
    if err:
        return err
    try:
        pay = record_supplier_payment(ctx, payload.model_dump())
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"payment": pay.to_dict()}), 201


@finance_bp.get("/ap/credit-notes")
@require_any_permission("finance.ap.view", "finance.ap.manage", "accountant.invoices.manage")
def list_supplier_credit_notes():
    ctx: AuthContext = g.auth
    stmt = _apply_branch_filter(select(SupplierCreditNote).where(SupplierCreditNote.organization_id == ctx.organization_id), SupplierCreditNote, ctx)
    rows = db.session.execute(stmt.order_by(SupplierCreditNote.credit_date.desc()).limit(200)).scalars().all()
    sup_map = {s.id: s.company_name for s in db.session.execute(select(Supplier).where(Supplier.organization_id == ctx.organization_id)).scalars().all()}
    return jsonify({"credit_notes": [c.to_dict(supplier_name=sup_map.get(c.supplier_id)) for c in rows]}), 200


@finance_bp.post("/ap/credit-notes")
@require_any_permission("finance.ap.manage", "accountant.invoices.manage")
def api_create_supplier_credit_note():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(SupplierCreditNoteCreateSchema)
    if err:
        return err
    try:
        cn = create_supplier_credit_note(ctx, payload.model_dump())
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"credit_note": cn.to_dict()}), 201


@finance_bp.get("/ap/suppliers/<uuid:supplier_id>/statement")
@require_any_permission("finance.ap.view", "finance.ap.manage", "accountant.invoices.manage", "accountant.reports.view")
def supplier_statement(supplier_id: UUID):
    ctx: AuthContext = g.auth
    sup = db.session.execute(select(Supplier).where(Supplier.id == supplier_id, Supplier.organization_id == ctx.organization_id)).scalar_one_or_none()
    if sup is None:
        return api_error("SUPPLIER_NOT_FOUND", "Supplier not found.", 404)
    invs = db.session.execute(
        _apply_branch_filter(
            select(SupplierInvoice).where(SupplierInvoice.organization_id == ctx.organization_id, SupplierInvoice.supplier_id == supplier_id, SupplierInvoice.status != "cancelled"),
            SupplierInvoice, ctx,
        )
    ).scalars().all()
    pays = db.session.execute(
        _apply_branch_filter(
            select(SupplierPayment).where(SupplierPayment.organization_id == ctx.organization_id, SupplierPayment.supplier_id == supplier_id, SupplierPayment.status == "completed"),
            SupplierPayment, ctx,
        )
    ).scalars().all()
    cns = db.session.execute(
        _apply_branch_filter(
            select(SupplierCreditNote).where(SupplierCreditNote.organization_id == ctx.organization_id, SupplierCreditNote.supplier_id == supplier_id, SupplierCreditNote.status == "posted"),
            SupplierCreditNote, ctx,
        )
    ).scalars().all()

    events = []
    for i in invs:
        if i.status != "draft":
            events.append({"date": i.invoice_date.isoformat(), "type": "invoice", "number": i.invoice_number, "debit": "0.0000", "credit": str(q4(i.total_amount))})
    for p in pays:
        events.append({"date": p.payment_date.isoformat(), "type": "payment", "number": p.payment_number, "debit": str(q4(p.amount)), "credit": "0.0000"})
    for c in cns:
        events.append({"date": c.credit_date.isoformat(), "type": "credit_note", "number": c.credit_note_number, "debit": str(q4(c.total_amount)), "credit": "0.0000"})
    events.sort(key=lambda e: e["date"])

    running = ZERO
    for ev in events:
        running = q4(running + q4(ev["credit"]) - q4(ev["debit"]))
        ev["balance"] = str(running)

    return jsonify({
        "supplier": sup.to_dict(),
        "total_invoiced": str(sum((q4(i.total_amount) for i in invs if i.status != "draft"), ZERO)),
        "total_paid": str(sum((q4(p.amount) for p in pays), ZERO)),
        "total_credit_notes": str(sum((q4(c.total_amount) for c in cns), ZERO)),
        "outstanding_balance": str(running),
        "statement_lines": events,
    }), 200


# ============================================================================
# 2. ACCOUNTS RECEIVABLE (CUSTOMER INVOICES, CREDIT NOTES, PAYMENTS & STATEMENTS)
# ============================================================================


@finance_bp.get("/ar/invoices")
@require_any_permission("finance.ar.view", "finance.ar.manage", "accountant.invoices.manage", "accountant.reports.view")
def list_customer_invoices():
    ctx: AuthContext = g.auth
    stmt = _apply_branch_filter(
        select(CustomerInvoice).where(CustomerInvoice.organization_id == ctx.organization_id),
        CustomerInvoice,
        ctx,
    )
    customer_id = request.args.get("customer_id")
    if customer_id:
        stmt = stmt.where(CustomerInvoice.customer_id == UUID(customer_id))
    rows = db.session.execute(stmt.order_by(CustomerInvoice.invoice_date.desc(), CustomerInvoice.created_at.desc()).limit(200)).scalars().all()

    cust_map = {c.id: c.business_name for c in db.session.execute(select(Customer).where(Customer.organization_id == ctx.organization_id)).scalars().all()}
    bmap = _branch_map(ctx.organization_id)
    inv_ids = [r.id for r in rows]
    items = db.session.execute(
        select(CustomerInvoiceItem).where(
            CustomerInvoiceItem.organization_id == ctx.organization_id,
            CustomerInvoiceItem.customer_invoice_id.in_(inv_ids) if inv_ids else false(),
        )
    ).scalars().all()
    by_inv: dict[UUID, list[dict]] = {r.id: [] for r in rows}
    for it in items:
        by_inv[it.customer_invoice_id].append(it.to_dict())

    status_filter = (request.args.get("status") or "").strip().lower()
    result = []
    for r in rows:
        eff = effective_invoice_status(r.status, r.due_date, q4(r.balance_due))
        if status_filter and eff != status_filter:
            continue
        result.append(r.to_dict(items=by_inv.get(r.id, []), customer_name=cust_map.get(r.customer_id), branch_name=bmap.get(r.branch_id), effective_status=eff))
    return jsonify({"invoices": result, "count": len(result)}), 200


@finance_bp.post("/ar/invoices")
@require_any_permission("finance.ar.manage", "accountant.invoices.manage")
def api_create_customer_invoice():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CustomerInvoiceCreateSchema)
    if err:
        return err
    try:
        inv = create_customer_invoice(ctx, payload.model_dump())
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    items = db.session.execute(select(CustomerInvoiceItem).where(CustomerInvoiceItem.customer_invoice_id == inv.id)).scalars().all()
    eff = effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due))
    return jsonify({"invoice": inv.to_dict(items=[i.to_dict() for i in items], effective_status=eff)}), 201


@finance_bp.post("/ar/invoices/<uuid:invoice_id>/post")
@require_any_permission("finance.ar.manage", "accountant.invoices.manage")
def api_post_customer_invoice(invoice_id: UUID):
    ctx: AuthContext = g.auth
    inv = db.session.execute(
        select(CustomerInvoice).where(CustomerInvoice.id == invoice_id, CustomerInvoice.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Customer invoice not found.", 404)
    try:
        post_customer_invoice(ctx, inv)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"invoice": inv.to_dict(effective_status=effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due)))}), 200


@finance_bp.get("/ar/payments")
@require_any_permission("finance.ar.view", "finance.ar.manage", "accountant.payments.record", "accountant.reports.view")
def list_customer_payments():
    ctx: AuthContext = g.auth
    stmt = _apply_branch_filter(select(CustomerPayment).where(CustomerPayment.organization_id == ctx.organization_id), CustomerPayment, ctx)
    rows = db.session.execute(stmt.order_by(CustomerPayment.payment_date.desc(), CustomerPayment.created_at.desc()).limit(200)).scalars().all()
    cust_map = {c.id: c.business_name for c in db.session.execute(select(Customer).where(Customer.organization_id == ctx.organization_id)).scalars().all()}
    cba_map = {c.id: c.name for c in db.session.execute(select(CashBankAccount).where(CashBankAccount.organization_id == ctx.organization_id)).scalars().all()}
    inv_map = {i.id: i.invoice_number for i in db.session.execute(select(CustomerInvoice).where(CustomerInvoice.organization_id == ctx.organization_id)).scalars().all()}
    return jsonify({
        "payments": [
            p.to_dict(
                customer_name=cust_map.get(p.customer_id),
                account_name=cba_map.get(p.cash_bank_account_id),
                invoice_number=inv_map.get(p.customer_invoice_id) if p.customer_invoice_id else None,
            )
            for p in rows
        ]
    }), 200


@finance_bp.post("/ar/payments")
@require_any_permission("finance.ar.manage", "accountant.payments.record")
def api_record_customer_payment():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CustomerPaymentCreateSchema)
    if err:
        return err
    try:
        rcpt = record_customer_payment(ctx, payload.model_dump())
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"payment": rcpt.to_dict()}), 201


@finance_bp.get("/ar/credit-notes")
@require_any_permission("finance.ar.view", "finance.ar.manage", "accountant.invoices.manage")
def list_customer_credit_notes():
    ctx: AuthContext = g.auth
    stmt = _apply_branch_filter(select(CustomerCreditNote).where(CustomerCreditNote.organization_id == ctx.organization_id), CustomerCreditNote, ctx)
    rows = db.session.execute(stmt.order_by(CustomerCreditNote.credit_date.desc()).limit(200)).scalars().all()
    cust_map = {c.id: c.business_name for c in db.session.execute(select(Customer).where(Customer.organization_id == ctx.organization_id)).scalars().all()}
    return jsonify({"credit_notes": [c.to_dict(customer_name=cust_map.get(c.customer_id)) for c in rows]}), 200


@finance_bp.post("/ar/credit-notes")
@require_any_permission("finance.ar.manage", "accountant.invoices.manage")
def api_create_customer_credit_note():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CustomerCreditNoteCreateSchema)
    if err:
        return err
    try:
        cn = create_customer_credit_note(ctx, payload.model_dump())
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"credit_note": cn.to_dict()}), 201


@finance_bp.get("/ar/customers/<uuid:customer_id>/statement")
@require_any_permission("finance.ar.view", "finance.ar.manage", "accountant.invoices.manage", "accountant.reports.view")
def customer_statement(customer_id: UUID):
    ctx: AuthContext = g.auth
    cust = db.session.execute(select(Customer).where(Customer.id == customer_id, Customer.organization_id == ctx.organization_id)).scalar_one_or_none()
    if cust is None:
        return api_error("CUSTOMER_NOT_FOUND", "Customer not found.", 404)
    invs = db.session.execute(
        _apply_branch_filter(
            select(CustomerInvoice).where(CustomerInvoice.organization_id == ctx.organization_id, CustomerInvoice.customer_id == customer_id, CustomerInvoice.status != "cancelled"),
            CustomerInvoice, ctx,
        )
    ).scalars().all()
    pays = db.session.execute(
        _apply_branch_filter(
            select(CustomerPayment).where(CustomerPayment.organization_id == ctx.organization_id, CustomerPayment.customer_id == customer_id, CustomerPayment.status == "completed"),
            CustomerPayment, ctx,
        )
    ).scalars().all()
    cns = db.session.execute(
        _apply_branch_filter(
            select(CustomerCreditNote).where(CustomerCreditNote.organization_id == ctx.organization_id, CustomerCreditNote.customer_id == customer_id, CustomerCreditNote.status == "posted"),
            CustomerCreditNote, ctx,
        )
    ).scalars().all()

    events = []
    for i in invs:
        if i.status != "draft":
            events.append({"date": i.invoice_date.isoformat(), "type": "invoice", "number": i.invoice_number, "debit": str(q4(i.total_amount)), "credit": "0.0000"})
    for p in pays:
        events.append({"date": p.payment_date.isoformat(), "type": "payment", "number": p.receipt_number, "debit": "0.0000", "credit": str(q4(p.amount))})
    for c in cns:
        events.append({"date": c.credit_date.isoformat(), "type": "credit_note", "number": c.credit_note_number, "debit": "0.0000", "credit": str(q4(c.total_amount))})
    events.sort(key=lambda e: e["date"])

    running = ZERO
    for ev in events:
        running = q4(running + q4(ev["debit"]) - q4(ev["credit"]))
        ev["balance"] = str(running)

    return jsonify({
        "customer": cust.to_dict(),
        "total_invoiced": str(sum((q4(i.total_amount) for i in invs if i.status != "draft"), ZERO)),
        "total_received": str(sum((q4(p.amount) for p in pays), ZERO)),
        "total_credit_notes": str(sum((q4(c.total_amount) for c in cns), ZERO)),
        "outstanding_balance": str(running),
        "statement_lines": events,
    }), 200


# ============================================================================
# 3. CASH & BANK MANAGEMENT + BANK RECONCILIATION
# ============================================================================


@finance_bp.get("/cash-bank/accounts")
@require_any_permission("finance.cash_bank.view", "finance.cash_bank.manage", "accountant.payments.record", "accountant.reports.view")
def list_cash_bank_accounts():
    ctx: AuthContext = g.auth
    stmt = select(CashBankAccount).where(CashBankAccount.organization_id == ctx.organization_id)
    if ctx.scope_level == "branch":
        stmt = stmt.where(CashBankAccount.branch_id.is_(None) | CashBankAccount.branch_id.in_(ctx.branch_ids))
    acct_type = (request.args.get("account_type") or "").strip().lower()
    if acct_type in ("cash", "bank"):
        stmt = stmt.where(CashBankAccount.account_type == acct_type)
    rows = db.session.execute(stmt.order_by(CashBankAccount.code.asc())).scalars().all()
    gl_map = {a.id: a for a in db.session.execute(select(ChartOfAccount).where(ChartOfAccount.organization_id == ctx.organization_id)).scalars().all()}
    bmap = _branch_map(ctx.organization_id)
    return jsonify({
        "accounts": [
            r.to_dict(
                gl_account_code=gl_map[r.gl_account_id].code if r.gl_account_id in gl_map else None,
                gl_account_name=gl_map[r.gl_account_id].name if r.gl_account_id in gl_map else None,
                branch_name=bmap.get(r.branch_id) if r.branch_id else None,
            )
            for r in rows
        ]
    }), 200


@finance_bp.post("/cash-bank/accounts")
@require_any_permission("finance.cash_bank.manage", "accountant.payments.record")
def create_cash_bank_account():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CashBankAccountCreateSchema)
    if err:
        return err
    code = payload.code.strip().upper()
    dup = db.session.execute(
        select(CashBankAccount.id).where(CashBankAccount.organization_id == ctx.organization_id, CashBankAccount.code == code)
    ).scalar_one_or_none()
    if dup is not None:
        return api_error("DUPLICATE_ACCOUNT_CODE", f"Cash/bank account code '{code}' already exists.", 409)
    try:
        ensure_account(ctx.organization_id, payload.gl_account_id)
        if payload.branch_id:
            ensure_branch_authorized(ctx, payload.branch_id)
    except (AccountingError, InventoryError) as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    open_bal = q4(payload.opening_balance)
    cba = CashBankAccount(
        organization_id=ctx.organization_id,
        branch_id=payload.branch_id,
        gl_account_id=payload.gl_account_id,
        account_type=payload.account_type,
        code=code,
        name=payload.name.strip(),
        bank_name=(payload.bank_name or "").strip() or None,
        account_number=(payload.account_number or "").strip() or None,
        iban_or_routing=(payload.iban_or_routing or "").strip() or None,
        currency=payload.currency.strip().upper(),
        opening_balance=open_bal,
        current_balance=open_bal,
        created_by=ctx.user_id,
    )
    db.session.add(cba)
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=payload.branch_id,
        action="finance.cash_bank_account_created",
        resource_type="cash_bank_account",
        resource_id=cba.id,
        details={"code": cba.code, "account_type": cba.account_type},
    )
    db.session.commit()
    return jsonify({"account": cba.to_dict()}), 201


@finance_bp.get("/cash-bank/transactions")
@require_any_permission("finance.cash_bank.view", "finance.cash_bank.manage", "accountant.payments.record", "accountant.reports.view")
def list_cash_bank_transactions():
    ctx: AuthContext = g.auth
    stmt = _apply_branch_filter(select(CashBankTransaction).where(CashBankTransaction.organization_id == ctx.organization_id), CashBankTransaction, ctx)
    cba_id = request.args.get("cash_bank_account_id")
    if cba_id:
        stmt = stmt.where(CashBankTransaction.cash_bank_account_id == UUID(cba_id))
    reconciled = request.args.get("is_reconciled")
    if reconciled in ("true", "false"):
        stmt = stmt.where(CashBankTransaction.is_reconciled.is_(reconciled == "true"))
    rows = db.session.execute(stmt.order_by(CashBankTransaction.transaction_date.desc(), CashBankTransaction.created_at.desc()).limit(200)).scalars().all()
    cba_map = {c.id: c.name for c in db.session.execute(select(CashBankAccount).where(CashBankAccount.organization_id == ctx.organization_id)).scalars().all()}
    bmap = _branch_map(ctx.organization_id)
    return jsonify({
        "transactions": [t.to_dict(account_name=cba_map.get(t.cash_bank_account_id), branch_name=bmap.get(t.branch_id)) for t in rows]
    }), 200


@finance_bp.post("/cash-bank/transactions")
@require_any_permission("finance.cash_bank.manage", "accountant.payments.record")
def api_record_cash_bank_tx():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CashBankTransactionCreateSchema)
    if err:
        return err
    try:
        tx = record_cash_bank_transaction(ctx, payload.model_dump())
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"transaction": tx.to_dict()}), 201


@finance_bp.post("/cash-bank/transactions/<uuid:tx_id>/reconcile")
@require_any_permission("finance.cash_bank.manage", "accountant.payments.record")
def reconcile_bank_transaction(tx_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(BankReconcileSchema)
    if err:
        return err
    tx = db.session.execute(
        select(CashBankTransaction).where(CashBankTransaction.id == tx_id, CashBankTransaction.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if tx is None:
        return api_error("TRANSACTION_NOT_FOUND", "Cash/bank transaction not found.", 404)
    if tx.is_reconciled:
        return api_error("ALREADY_RECONCILED", "Transaction is already reconciled.", 409)
    tx.is_reconciled = True
    tx.reconciled_at = datetime.now(timezone.utc)
    tx.reconciled_by = ctx.user_id
    tx.statement_reference = payload.statement_reference.strip()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=tx.branch_id,
        action="finance.bank_tx_reconciled",
        resource_type="cash_bank_transaction",
        resource_id=tx.id,
        details={"transaction_number": tx.transaction_number, "statement_reference": tx.statement_reference},
    )
    db.session.commit()
    return jsonify({"transaction": tx.to_dict()}), 200


# ============================================================================
# 4. EXPENSE MANAGEMENT
# ============================================================================


@finance_bp.get("/expense-categories")
@require_any_permission("finance.expenses.view", "finance.expenses.manage", "accountant.payments.record", "accountant.reports.view")
def list_expense_categories():
    ctx: AuthContext = g.auth
    rows = db.session.execute(
        select(ExpenseCategory).where(ExpenseCategory.organization_id == ctx.organization_id).order_by(ExpenseCategory.name.asc())
    ).scalars().all()
    gl_map = {a.id: f"{a.code} - {a.name}" for a in db.session.execute(select(ChartOfAccount).where(ChartOfAccount.organization_id == ctx.organization_id)).scalars().all()}
    return jsonify({"categories": [c.to_dict(gl_account_name=gl_map.get(c.default_gl_account_id) if c.default_gl_account_id else None) for c in rows]}), 200


@finance_bp.post("/expense-categories")
@require_any_permission("finance.expenses.manage", "accountant.payments.record")
def create_expense_category():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(ExpenseCategoryCreateSchema)
    if err:
        return err
    code = payload.code.strip().upper()
    dup = db.session.execute(select(ExpenseCategory.id).where(ExpenseCategory.organization_id == ctx.organization_id, ExpenseCategory.code == code)).scalar_one_or_none()
    if dup is not None:
        return api_error("DUPLICATE_CATEGORY_CODE", f"Expense category code '{code}' already exists.", 409)
    if payload.default_gl_account_id:
        try:
            ensure_account(ctx.organization_id, payload.default_gl_account_id)
        except AccountingError as exc:
            return api_error(exc.code, exc.message, exc.status_code)
    cat = ExpenseCategory(
        organization_id=ctx.organization_id,
        code=code,
        name=payload.name.strip(),
        default_gl_account_id=payload.default_gl_account_id,
        description=(payload.description or "").strip() or None,
    )
    db.session.add(cat)
    db.session.commit()
    return jsonify({"category": cat.to_dict()}), 201


@finance_bp.get("/expenses")
@require_any_permission("finance.expenses.view", "finance.expenses.manage", "accountant.payments.record", "accountant.reports.view")
def list_expenses():
    ctx: AuthContext = g.auth
    stmt = _apply_branch_filter(select(Expense).where(Expense.organization_id == ctx.organization_id), Expense, ctx)
    status = (request.args.get("status") or "").strip().lower()
    if status:
        stmt = stmt.where(Expense.status == status)
    rows = db.session.execute(stmt.order_by(Expense.expense_date.desc(), Expense.created_at.desc()).limit(200)).scalars().all()
    cat_map = {c.id: c.name for c in db.session.execute(select(ExpenseCategory).where(ExpenseCategory.organization_id == ctx.organization_id)).scalars().all()}
    bmap = _branch_map(ctx.organization_id)
    gl_map = {a.id: f"{a.code} - {a.name}" for a in db.session.execute(select(ChartOfAccount).where(ChartOfAccount.organization_id == ctx.organization_id)).scalars().all()}
    return jsonify({
        "expenses": [
            e.to_dict(category_name=cat_map.get(e.expense_category_id), branch_name=bmap.get(e.branch_id), account_name=gl_map.get(e.gl_account_id))
            for e in rows
        ]
    }), 200


@finance_bp.post("/expenses")
@require_any_permission("finance.expenses.manage", "accountant.payments.record")
def api_create_expense():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(ExpenseCreateSchema)
    if err:
        return err
    try:
        exp = create_expense(ctx, payload.model_dump())
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"expense": exp.to_dict()}), 201


@finance_bp.post("/expenses/<uuid:expense_id>/approve")
@require_any_permission("finance.expenses.approve", "accountant.payments.record")
def approve_expense(expense_id: UUID):
    ctx: AuthContext = g.auth
    exp = db.session.execute(select(Expense).where(Expense.id == expense_id, Expense.organization_id == ctx.organization_id)).scalar_one_or_none()
    if exp is None:
        return api_error("EXPENSE_NOT_FOUND", "Expense not found.", 404)
    if exp.status not in ("draft", "pending_approval"):
        return api_error("INVALID_STATUS", f"Cannot approve expense in '{exp.status}' status.", 400)
    exp.status = "approved"
    exp.approved_by = ctx.user_id
    exp.approved_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"expense": exp.to_dict()}), 200


@finance_bp.post("/expenses/<uuid:expense_id>/post")
@require_any_permission("finance.expenses.approve", "accountant.payments.record")
def api_post_expense(expense_id: UUID):
    ctx: AuthContext = g.auth
    exp = db.session.execute(select(Expense).where(Expense.id == expense_id, Expense.organization_id == ctx.organization_id)).scalar_one_or_none()
    if exp is None:
        return api_error("EXPENSE_NOT_FOUND", "Expense not found.", 404)
    body = request.get_json(silent=True) or {}
    cba_id = UUID(str(body["cash_bank_account_id"])) if body.get("cash_bank_account_id") else None
    try:
        post_expense_to_gl(ctx, exp, cash_bank_account_id=cba_id)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"expense": exp.to_dict()}), 200
