from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import false, select

from app.api.helpers import api_error, parse_json_payload, parse_uuid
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
from app.models.entities import Branch, Organization
from app.schemas.accounting import (
    BankReconcileSchema,
    CashBankAccountCreateSchema,
    CashBankTransactionCreateSchema,
    CustomerCreditNoteCreateSchema,
    CustomerInvoiceCreateSchema,
    CustomerInvoiceUpdateSchema,
    CustomerOpeningBalanceSchema,
    CustomerPaymentCreateSchema,
    ExpenseCategoryCreateSchema,
    ExpenseCreateSchema,
    ExpensePostSchema,
    KhataAdvanceAllocationSchema,
    KhataPaymentCreateSchema,
    RejectReasonSchema,
    SupplierCreditNoteCreateSchema,
    SupplierInvoiceCreateSchema,
    SupplierInvoiceUpdateSchema,
    SupplierOpeningBalanceSchema,
    SupplierPaymentCreateSchema,
)
from app.security.rbac import AuthContext, require_any_permission
from app.services.accounting_service import ZERO, AccountingError, ensure_account, q4
from app.services.audit_service import record_audit_event
from app.services.finance_service import (
    cancel_customer_invoice,
    cancel_supplier_invoice,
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
    update_draft_customer_invoice,
    update_draft_supplier_invoice,
)
from app.services.inventory_service import InventoryError, ensure_branch_authorized
from app.services.khata_service import (
    allocate_customer_advance,
    allocate_supplier_advance,
    get_customer_khata_directory,
    get_customer_khata_statement,
    get_supplier_khata_directory,
    get_supplier_khata_statement,
    reconcile_party_khata_with_gl,
    set_party_opening_balance,
)
from app.services.pdf_service import generate_khata_statement_pdf, generate_styled_invoice_pdf

finance_bp = Blueprint("finance", __name__, url_prefix="/api/v1/finance")


def _org_invoice_info(org: Organization) -> dict:
    return {
        "name": org.name,
        "legal_name": org.legal_name,
        "registration_number": org.registration_number,
        "tax_id": org.tax_id,
        "address": org.address,
        "contact_email": org.contact_email,
        "contact_phone": org.contact_phone,
        "currency": org.currency,
    }


def _resolve_org_bank_account(org_id: UUID, branch_id: UUID | None = None) -> CashBankAccount | None:
    accounts = db.session.execute(
        select(CashBankAccount).where(
            CashBankAccount.organization_id == org_id,
            CashBankAccount.is_active.is_(True),
        )
    ).scalars().all()
    if not accounts:
        return None
    bank_accounts = [a for a in accounts if a.account_type == "bank"]
    if branch_id:
        for a in bank_accounts:
            if a.branch_id == branch_id:
                return a
    if bank_accounts:
        return bank_accounts[0]
    if branch_id:
        for a in accounts:
            if a.branch_id == branch_id:
                return a
    return accounts[0]


def _org_party_lines(org: Organization, branch: Branch | None = None) -> list[str]:
    lines: list[str] = [org.name]
    if org.legal_name and org.legal_name.strip().lower() != org.name.strip().lower():
        lines.append(org.legal_name)
    if branch:
        lines.append(f"Branch: {branch.name} ({branch.code})")
    if org.address:
        lines.append(org.address)
    if org.registration_number:
        lines.append(f"Reg No: {org.registration_number}")
    if org.tax_id:
        lines.append(f"Tax / NTN: {org.tax_id}")
    if org.contact_email:
        lines.append(org.contact_email)
    if org.contact_phone:
        lines.append(org.contact_phone)
    return lines


def _bank_rows_for(org: Organization, cba: CashBankAccount | None, branch: Branch | None = None) -> list[tuple[str, str]]:
    if cba:
        return [
            ("Bank Name", cba.bank_name or cba.name),
            ("Holder Name", org.legal_name or org.name),
            ("Account Number", cba.account_number or cba.code),
            ("Branch / Code", f"{branch.name} ({cba.code})" if branch else cba.code),
        ]
    return [
        ("Bank Name", "Not Configured"),
        ("Holder Name", org.legal_name or org.name),
        ("Account Number", "Configure in Cash & Bank Accounts"),
        ("Branch / Code", f"{branch.name} ({branch.code})" if branch else "-"),
    ]


def _branch_map(org_id: UUID) -> dict[UUID, str]:
    return {
        b.id: b.name
        for b in db.session.execute(select(Branch).where(Branch.organization_id == org_id)).scalars().all()
    }


def _apply_branch_filter(stmt, model_cls, ctx: AuthContext):
    if ctx.scope_level == "district" and ctx.district_id:
        dist_branches = select(Branch.id).where(
            Branch.organization_id == ctx.organization_id,
            Branch.district_id == ctx.district_id,
        )
        stmt = stmt.where(model_cls.branch_id.in_(dist_branches))
    elif ctx.scope_level == "branch":
        stmt = stmt.where(model_cls.branch_id.in_(ctx.branch_ids) if ctx.branch_ids else false())
    branch_id = request.args.get("branch_id")
    if branch_id:
        bid = parse_uuid(branch_id)
        if bid is not None:
            stmt = stmt.where(model_cls.branch_id == bid)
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
        ensure_branch_authorized(ctx, inv.branch_id)
        post_supplier_invoice(ctx, inv)
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"invoice": inv.to_dict(effective_status=effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due)))}), 200


@finance_bp.get("/ap/invoices/<uuid:invoice_id>")
@require_any_permission("finance.ap.view", "finance.ap.manage", "accountant.invoices.manage", "accountant.reports.view")
def get_supplier_invoice_detail(invoice_id: UUID):
    ctx: AuthContext = g.auth
    inv = db.session.execute(
        select(SupplierInvoice).where(SupplierInvoice.id == invoice_id, SupplierInvoice.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Supplier invoice not found.", 404)
    try:
        ensure_branch_authorized(ctx, inv.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    sup = db.session.execute(select(Supplier).where(Supplier.id == inv.supplier_id, Supplier.organization_id == ctx.organization_id)).scalar_one_or_none()
    branch = db.session.execute(select(Branch).where(Branch.id == inv.branch_id, Branch.organization_id == ctx.organization_id)).scalar_one_or_none()
    cba = _resolve_org_bank_account(ctx.organization_id, inv.branch_id)
    items = db.session.execute(select(SupplierInvoiceItem).where(SupplierInvoiceItem.supplier_invoice_id == inv.id, SupplierInvoiceItem.organization_id == ctx.organization_id)).scalars().all()
    pays = db.session.execute(select(SupplierPayment).where(SupplierPayment.supplier_invoice_id == inv.id, SupplierPayment.organization_id == ctx.organization_id).order_by(SupplierPayment.payment_date.asc())).scalars().all()
    eff = effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due))
    return jsonify({
        "invoice": inv.to_dict(items=[i.to_dict() for i in items], supplier_name=sup.company_name if sup else None, branch_name=branch.name if branch else None, effective_status=eff),
        "organization": _org_invoice_info(org),
        "branch": {"id": str(branch.id), "name": branch.name, "code": branch.code} if branch else None,
        "bank_account": cba.to_dict() if cba else None,
        "supplier": sup.to_dict() if sup else None,
        "payments": [p.to_dict(supplier_name=sup.company_name if sup else None, invoice_number=inv.invoice_number) for p in pays],
    }), 200


@finance_bp.patch("/ap/invoices/<uuid:invoice_id>")
@require_any_permission("finance.ap.manage", "accountant.invoices.manage")
def api_update_draft_supplier_invoice(invoice_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(SupplierInvoiceUpdateSchema)
    if err:
        return err
    inv = db.session.execute(select(SupplierInvoice).where(SupplierInvoice.id == invoice_id, SupplierInvoice.organization_id == ctx.organization_id)).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Supplier invoice not found.", 404)
    try:
        update_draft_supplier_invoice(ctx, inv, payload.model_dump(exclude_unset=True))
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    items = db.session.execute(select(SupplierInvoiceItem).where(SupplierInvoiceItem.supplier_invoice_id == inv.id)).scalars().all()
    return jsonify({"invoice": inv.to_dict(items=[i.to_dict() for i in items], effective_status=effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due)))}), 200


@finance_bp.post("/ap/invoices/<uuid:invoice_id>/cancel")
@require_any_permission("finance.ap.manage", "accountant.invoices.manage")
def api_cancel_supplier_invoice(invoice_id: UUID):
    ctx: AuthContext = g.auth
    inv = db.session.execute(select(SupplierInvoice).where(SupplierInvoice.id == invoice_id, SupplierInvoice.organization_id == ctx.organization_id)).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Supplier invoice not found.", 404)
    body = request.get_json(silent=True) or {}
    try:
        cancel_supplier_invoice(ctx, inv, reason=(body.get("reason") or "").strip() or None)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"invoice": inv.to_dict(effective_status="cancelled")}), 200


@finance_bp.get("/ap/invoices/<uuid:invoice_id>/pdf")
@require_any_permission("finance.ap.view", "finance.ap.manage", "accountant.invoices.manage", "accountant.reports.view")
def download_supplier_invoice_pdf(invoice_id: UUID):
    ctx: AuthContext = g.auth
    inv = db.session.execute(select(SupplierInvoice).where(SupplierInvoice.id == invoice_id, SupplierInvoice.organization_id == ctx.organization_id)).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Supplier invoice not found.", 404)
    try:
        ensure_branch_authorized(ctx, inv.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    sup = db.session.execute(select(Supplier).where(Supplier.id == inv.supplier_id)).scalar_one_or_none()
    branch = db.session.execute(select(Branch).where(Branch.id == inv.branch_id, Branch.organization_id == ctx.organization_id)).scalar_one_or_none()
    cba = _resolve_org_bank_account(ctx.organization_id, inv.branch_id)
    items = db.session.execute(select(SupplierInvoiceItem).where(SupplierInvoiceItem.supplier_invoice_id == inv.id)).scalars().all()
    pays = db.session.execute(select(SupplierPayment).where(SupplierPayment.supplier_invoice_id == inv.id, SupplierPayment.organization_id == ctx.organization_id).order_by(SupplierPayment.payment_date.desc())).scalars().all()
    eff = effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due))

    sup_lines = [sup.company_name if sup else "Supplier"]
    if sup:
        if sup.contact_person:
            sup_lines.append(f"Attn: {sup.contact_person}")
        if sup.address:
            sup_lines.append(sup.address)
        if sup.city:
            sup_lines.append(sup.city)
        if sup.ntn_number:
            sup_lines.append(f"NTN: {sup.ntn_number}")
        if sup.phone:
            sup_lines.append(sup.phone)
        if sup.email:
            sup_lines.append(sup.email)

    meta_rows = [
        ("Invoice No", inv.invoice_number),
        ("Date", inv.invoice_date.isoformat()),
        ("Due Date", inv.due_date.isoformat()),
        ("Status", eff.replace("_", " ").title()),
    ]
    if inv.supplier_bill_number:
        meta_rows.append(("Bill Ref", inv.supplier_bill_number))

    last_pay = pays[0] if pays else None
    payment_rows = [
        ("Payment Status", eff.replace("_", " ").upper()),
        ("Paid / Balance", f"{org.currency} {q4(inv.paid_amount):,.2f} Paid  |  {org.currency} {q4(inv.balance_due):,.2f} Balance Due"),
        (
            "Payment Method",
            f"{last_pay.payment_method.replace('_', ' ').title()} ({last_pay.reference_number or last_pay.payment_number})"
            if last_pay
            else "Bank Transfer / Cash / Cheque",
        ),
    ]

    pdf_bytes = generate_styled_invoice_pdf(
        document_title=f"{org.name} — Supplier Invoice",
        brand_name=org.name,
        billed_by_lines=sup_lines,
        billed_to_lines=_org_party_lines(org, branch),
        meta_rows=meta_rows,
        items=[it.to_dict() for it in items],
        currency=org.currency,
        subtotal=q4(inv.subtotal),
        discount_amount=q4(inv.discount_amount),
        tax_amount=q4(inv.tax_amount),
        total_amount=q4(inv.total_amount),
        paid_amount=q4(inv.paid_amount),
        balance_due=q4(inv.balance_due),
        bank_rows=_bank_rows_for(org, cba, branch),
        payment_rows=payment_rows,
    )
    return Response(pdf_bytes, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="{inv.invoice_number}.pdf"'})


@finance_bp.get("/ap/payments/<uuid:payment_id>/receipt.pdf")
@require_any_permission("finance.ap.view", "finance.ap.manage", "accountant.payments.record", "accountant.reports.view")
def download_supplier_payment_receipt_pdf(payment_id: UUID):
    ctx: AuthContext = g.auth
    pay = db.session.execute(select(SupplierPayment).where(SupplierPayment.id == payment_id, SupplierPayment.organization_id == ctx.organization_id)).scalar_one_or_none()
    if pay is None:
        return api_error("PAYMENT_NOT_FOUND", "Supplier payment not found.", 404)
    try:
        ensure_branch_authorized(ctx, pay.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    sup = db.session.execute(select(Supplier).where(Supplier.id == pay.supplier_id)).scalar_one_or_none()
    branch = db.session.execute(select(Branch).where(Branch.id == pay.branch_id, Branch.organization_id == ctx.organization_id)).scalar_one_or_none()
    inv = db.session.execute(select(SupplierInvoice).where(SupplierInvoice.id == pay.supplier_invoice_id)).scalar_one_or_none() if pay.supplier_invoice_id else None
    cba = db.session.execute(select(CashBankAccount).where(CashBankAccount.id == pay.cash_bank_account_id)).scalar_one_or_none()
    sup_lines = [sup.company_name if sup else "Supplier"]
    if sup:
        if sup.address:
            sup_lines.append(sup.address)
        if sup.city:
            sup_lines.append(sup.city)
        if sup.phone:
            sup_lines.append(sup.phone)
    pdf_bytes = generate_styled_invoice_pdf(
        document_title=f"{org.name} — Payment Voucher",
        brand_name=org.name,
        billed_by_lines=_org_party_lines(org, branch),
        billed_to_lines=sup_lines,
        meta_rows=[
            ("Voucher No", pay.payment_number),
            ("Date", pay.payment_date.isoformat()),
            ("Invoice Ref", inv.invoice_number if inv else "On Account"),
            ("Status", pay.status.upper()),
        ],
        items=[
            {
                "description": f"Supplier Payment ({inv.invoice_number})" if inv else "Supplier Payment On Account",
                "unit": pay.payment_method.replace("_", " ").upper(),
                "unit_price": q4(pay.amount),
                "quantity": 1,
                "line_total": q4(pay.amount),
            }
        ],
        currency=org.currency,
        subtotal=q4(pay.amount),
        tax_amount=ZERO,
        total_amount=q4(pay.amount),
        paid_amount=q4(pay.amount),
        balance_due=q4(inv.balance_due) if inv else ZERO,
        bank_rows=_bank_rows_for(org, cba, branch),
        payment_rows=[
            ("Payment Method", pay.payment_method.replace("_", " ").title()),
            ("Account Used", cba.name if cba else "-"),
            ("Reference / Cheque", pay.reference_number or pay.cheque_number or pay.payment_number),
        ],
    )
    return Response(pdf_bytes, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="voucher-{pay.payment_number}.pdf"'})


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
        ensure_branch_authorized(ctx, inv.branch_id)
        post_customer_invoice(ctx, inv)
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"invoice": inv.to_dict(effective_status=effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due)))}), 200


@finance_bp.get("/ar/invoices/<uuid:invoice_id>")
@require_any_permission("finance.ar.view", "finance.ar.manage", "accountant.invoices.manage", "accountant.reports.view")
def get_customer_invoice_detail(invoice_id: UUID):
    ctx: AuthContext = g.auth
    inv = db.session.execute(
        select(CustomerInvoice).where(CustomerInvoice.id == invoice_id, CustomerInvoice.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Customer invoice not found.", 404)
    try:
        ensure_branch_authorized(ctx, inv.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    cust = db.session.execute(select(Customer).where(Customer.id == inv.customer_id, Customer.organization_id == ctx.organization_id)).scalar_one_or_none()
    branch = db.session.execute(select(Branch).where(Branch.id == inv.branch_id, Branch.organization_id == ctx.organization_id)).scalar_one_or_none()
    cba = _resolve_org_bank_account(ctx.organization_id, inv.branch_id)
    items = db.session.execute(select(CustomerInvoiceItem).where(CustomerInvoiceItem.customer_invoice_id == inv.id, CustomerInvoiceItem.organization_id == ctx.organization_id)).scalars().all()
    pays = db.session.execute(select(CustomerPayment).where(CustomerPayment.customer_invoice_id == inv.id, CustomerPayment.organization_id == ctx.organization_id).order_by(CustomerPayment.payment_date.asc())).scalars().all()
    eff = effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due))
    return jsonify({
        "invoice": inv.to_dict(items=[i.to_dict() for i in items], customer_name=cust.business_name if cust else None, branch_name=branch.name if branch else None, effective_status=eff),
        "organization": _org_invoice_info(org),
        "branch": {"id": str(branch.id), "name": branch.name, "code": branch.code} if branch else None,
        "bank_account": cba.to_dict() if cba else None,
        "customer": cust.to_dict() if cust else None,
        "payments": [p.to_dict(customer_name=cust.business_name if cust else None, invoice_number=inv.invoice_number) for p in pays],
    }), 200


@finance_bp.patch("/ar/invoices/<uuid:invoice_id>")
@require_any_permission("finance.ar.manage", "accountant.invoices.manage")
def api_update_draft_customer_invoice(invoice_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CustomerInvoiceUpdateSchema)
    if err:
        return err
    inv = db.session.execute(select(CustomerInvoice).where(CustomerInvoice.id == invoice_id, CustomerInvoice.organization_id == ctx.organization_id)).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Customer invoice not found.", 404)
    try:
        update_draft_customer_invoice(ctx, inv, payload.model_dump(exclude_unset=True))
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    items = db.session.execute(select(CustomerInvoiceItem).where(CustomerInvoiceItem.customer_invoice_id == inv.id)).scalars().all()
    return jsonify({"invoice": inv.to_dict(items=[i.to_dict() for i in items], effective_status=effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due)))}), 200


@finance_bp.post("/ar/invoices/<uuid:invoice_id>/cancel")
@require_any_permission("finance.ar.manage", "accountant.invoices.manage")
def api_cancel_customer_invoice(invoice_id: UUID):
    ctx: AuthContext = g.auth
    inv = db.session.execute(select(CustomerInvoice).where(CustomerInvoice.id == invoice_id, CustomerInvoice.organization_id == ctx.organization_id)).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Customer invoice not found.", 404)
    body = request.get_json(silent=True) or {}
    try:
        cancel_customer_invoice(ctx, inv, reason=(body.get("reason") or "").strip() or None)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"invoice": inv.to_dict(effective_status="cancelled")}), 200


@finance_bp.get("/ar/invoices/<uuid:invoice_id>/pdf")
@require_any_permission("finance.ar.view", "finance.ar.manage", "accountant.invoices.manage", "accountant.reports.view")
def download_customer_invoice_pdf(invoice_id: UUID):
    ctx: AuthContext = g.auth
    inv = db.session.execute(select(CustomerInvoice).where(CustomerInvoice.id == invoice_id, CustomerInvoice.organization_id == ctx.organization_id)).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Customer invoice not found.", 404)
    try:
        ensure_branch_authorized(ctx, inv.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    cust = db.session.execute(select(Customer).where(Customer.id == inv.customer_id)).scalar_one_or_none()
    branch = db.session.execute(select(Branch).where(Branch.id == inv.branch_id, Branch.organization_id == ctx.organization_id)).scalar_one_or_none()
    cba = _resolve_org_bank_account(ctx.organization_id, inv.branch_id)
    items = db.session.execute(select(CustomerInvoiceItem).where(CustomerInvoiceItem.customer_invoice_id == inv.id)).scalars().all()
    pays = db.session.execute(select(CustomerPayment).where(CustomerPayment.customer_invoice_id == inv.id, CustomerPayment.organization_id == ctx.organization_id).order_by(CustomerPayment.payment_date.desc())).scalars().all()
    eff = effective_invoice_status(inv.status, inv.due_date, q4(inv.balance_due))

    cust_lines = [cust.business_name if cust else "Customer"]
    if cust:
        if cust.contact_person:
            cust_lines.append(f"Attn: {cust.contact_person}")
        if cust.billing_address or cust.delivery_address:
            cust_lines.append(cust.billing_address or cust.delivery_address)
        if cust.city:
            cust_lines.append(cust.city)
        if cust.ntn_number:
            cust_lines.append(f"NTN: {cust.ntn_number}")
        if cust.phone:
            cust_lines.append(cust.phone)
        if cust.email:
            cust_lines.append(cust.email)

    last_pay = pays[0] if pays else None
    payment_rows = [
        ("Payment Status", eff.replace("_", " ").upper()),
        ("Paid / Balance", f"{org.currency} {q4(inv.paid_amount):,.2f} Paid  |  {org.currency} {q4(inv.balance_due):,.2f} Balance Due"),
        (
            "Payment Method",
            f"{last_pay.payment_method.replace('_', ' ').title()} ({last_pay.reference_number or last_pay.receipt_number})"
            if last_pay
            else "Bank Transfer / Cash / Cheque",
        ),
    ]

    pdf_bytes = generate_styled_invoice_pdf(
        document_title=f"{org.name} Invoice",
        brand_name=org.name,
        billed_by_lines=_org_party_lines(org, branch),
        billed_to_lines=cust_lines,
        meta_rows=[
            ("Invoice No", inv.invoice_number),
            ("Date", inv.invoice_date.isoformat()),
            ("Due Date", inv.due_date.isoformat()),
            ("Status", eff.replace("_", " ").title()),
        ],
        items=[it.to_dict() for it in items],
        currency=org.currency,
        subtotal=q4(inv.subtotal),
        discount_amount=q4(inv.discount_amount),
        tax_amount=q4(inv.tax_amount),
        total_amount=q4(inv.total_amount),
        paid_amount=q4(inv.paid_amount),
        balance_due=q4(inv.balance_due),
        bank_rows=_bank_rows_for(org, cba, branch),
        payment_rows=payment_rows,
    )
    return Response(pdf_bytes, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="{inv.invoice_number}.pdf"'})


@finance_bp.get("/ar/payments/<uuid:payment_id>/receipt.pdf")
@require_any_permission("finance.ar.view", "finance.ar.manage", "accountant.payments.record", "accountant.reports.view")
def download_customer_payment_receipt_pdf(payment_id: UUID):
    ctx: AuthContext = g.auth
    pay = db.session.execute(select(CustomerPayment).where(CustomerPayment.id == payment_id, CustomerPayment.organization_id == ctx.organization_id)).scalar_one_or_none()
    if pay is None:
        return api_error("PAYMENT_NOT_FOUND", "Customer payment receipt not found.", 404)
    try:
        ensure_branch_authorized(ctx, pay.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    cust = db.session.execute(select(Customer).where(Customer.id == pay.customer_id)).scalar_one_or_none()
    branch = db.session.execute(select(Branch).where(Branch.id == pay.branch_id, Branch.organization_id == ctx.organization_id)).scalar_one_or_none()
    inv = db.session.execute(select(CustomerInvoice).where(CustomerInvoice.id == pay.customer_invoice_id)).scalar_one_or_none() if pay.customer_invoice_id else None
    cba = db.session.execute(select(CashBankAccount).where(CashBankAccount.id == pay.cash_bank_account_id)).scalar_one_or_none()
    cust_lines = [cust.business_name if cust else "Customer"]
    if cust:
        if cust.billing_address or cust.delivery_address:
            cust_lines.append(cust.billing_address or cust.delivery_address)
        if cust.city:
            cust_lines.append(cust.city)
        if cust.phone:
            cust_lines.append(cust.phone)
    pdf_bytes = generate_styled_invoice_pdf(
        document_title=f"{org.name} — Payment Receipt",
        brand_name=org.name,
        billed_by_lines=_org_party_lines(org, branch),
        billed_to_lines=cust_lines,
        meta_rows=[
            ("Receipt No", pay.receipt_number),
            ("Date", pay.payment_date.isoformat()),
            ("Invoice Ref", inv.invoice_number if inv else "On Account"),
            ("Status", pay.status.upper()),
        ],
        items=[
            {
                "description": f"Payment Received ({inv.invoice_number})" if inv else "Customer Payment On Account",
                "unit": pay.payment_method.replace("_", " ").upper(),
                "unit_price": q4(pay.amount),
                "quantity": 1,
                "line_total": q4(pay.amount),
            }
        ],
        currency=org.currency,
        subtotal=q4(pay.amount),
        tax_amount=ZERO,
        total_amount=q4(pay.amount),
        paid_amount=q4(pay.amount),
        balance_due=q4(inv.balance_due) if inv else ZERO,
        bank_rows=_bank_rows_for(org, cba, branch),
        payment_rows=[
            ("Payment Method", pay.payment_method.replace("_", " ").title()),
            ("Deposit Account", cba.name if cba else "-"),
            ("Reference / Cheque", pay.reference_number or pay.cheque_number or pay.receipt_number),
        ],
    )
    return Response(pdf_bytes, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="receipt-{pay.receipt_number}.pdf"'})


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
@require_any_permission(
    "finance.cash_bank.view",
    "finance.cash_bank.manage",
    "payroll.payments.manage",
    "accountant.payments.record",
    "accountant.payroll.manage",
    "accountant.reports.view",
)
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


# ============================================================================
# 5. SUPPLIER & CUSTOMER KHATA (PARTY LEDGER) REST APIs
# ============================================================================


def _parse_khata_filters():
    """Safely parse & validate optional Khata query parameters (branch_id, date_from, date_to)."""
    raw_branch = (request.args.get("branch_id") or "").strip()
    branch_id = None
    if raw_branch:
        branch_id = parse_uuid(raw_branch)
        if branch_id is None:
            return None, None, None, api_error("INVALID_BRANCH_ID", "Invalid branch_id UUID.", 400)

    def _parse_dt(param: str):
        raw = (request.args.get(param) or "").strip()
        if not raw:
            return None, None
        try:
            return date.fromisoformat(raw), None
        except ValueError:
            return None, api_error("INVALID_DATE", f"Invalid ISO date for '{param}' (expected YYYY-MM-DD).", 400)

    date_from, err = _parse_dt("date_from")
    if err is not None:
        return None, None, None, err
    date_to, err = _parse_dt("date_to")
    if err is not None:
        return None, None, None, err
    if date_from and date_to and date_from > date_to:
        return None, None, None, api_error("INVALID_DATE_RANGE", "date_from cannot be later than date_to.", 400)

    return branch_id, date_from, date_to, None


def _paginate_list(items: list, *, default_per_page: int = 50):
    try:
        page = max(1, int(request.args.get("page", "1")))
        per_page = min(200, max(1, int(request.args.get("per_page", str(default_per_page)))))
    except ValueError:
        return None, None, api_error("INVALID_PAGINATION", "page and per_page must be positive integers.", 400)
    total = len(items)
    start = (page - 1) * per_page
    end = start + per_page
    return items[start:end], {
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": (total + per_page - 1) // per_page if total else 0,
    }, None


@finance_bp.get("/khata/suppliers")
@require_any_permission(
    "finance.ap.view",
    "finance.ap.manage",
    "accountant.invoices.manage",
    "accountant.reports.view",
    "accountant.parties.view",
)
def api_supplier_khata_directory():
    ctx: AuthContext = g.auth
    branch_id, _, _, err = _parse_khata_filters()
    if err is not None:
        return err
    status_filter = (request.args.get("status") or "all").strip().lower()
    if status_filter not in ("all", "payable", "advance", "settled"):
        return api_error("INVALID_STATUS", "status must be one of: all, payable, advance, settled.", 400)
    q_text = (request.args.get("q") or "").strip() or None
    try:
        result = get_supplier_khata_directory(ctx, branch_id=branch_id, q=q_text, status=status_filter)
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    paged_rows, pagination, p_err = _paginate_list(result["suppliers"])
    if p_err is not None:
        return p_err
    return jsonify({"summary": result["summary"], "suppliers": paged_rows, "pagination": pagination}), 200


@finance_bp.get("/khata/suppliers/<uuid:supplier_id>")
@require_any_permission(
    "finance.ap.view",
    "finance.ap.manage",
    "accountant.invoices.manage",
    "accountant.reports.view",
    "accountant.parties.view",
)
def api_supplier_khata_statement(supplier_id: UUID):
    ctx: AuthContext = g.auth
    branch_id, date_from, date_to, err = _parse_khata_filters()
    if err is not None:
        return err
    try:
        st = get_supplier_khata_statement(
            ctx, supplier_id, date_from=date_from, date_to=date_to, branch_id=branch_id
        )
        include_rec = (request.args.get("include_reconciliation") or "true").strip().lower() != "false"
        if include_rec:
            try:
                st["gl_reconciliation"] = reconcile_party_khata_with_gl(
                    ctx, party_type="supplier", party_id=supplier_id, branch_id=branch_id
                )
            except AccountingError:
                st["gl_reconciliation"] = None
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify(st), 200


@finance_bp.get("/khata/suppliers/<uuid:supplier_id>/pdf")
@require_any_permission(
    "finance.ap.view",
    "finance.ap.manage",
    "accountant.invoices.manage",
    "accountant.reports.view",
    "accountant.parties.view",
)
def api_supplier_khata_pdf(supplier_id: UUID):
    ctx: AuthContext = g.auth
    branch_id, date_from, date_to, err = _parse_khata_filters()
    if err is not None:
        return err
    try:
        st = get_supplier_khata_statement(
            ctx, supplier_id, date_from=date_from, date_to=date_to, branch_id=branch_id
        )
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    org = db.session.get(Organization, ctx.organization_id)
    sup = st["supplier"]
    pdf_bytes = generate_khata_statement_pdf(
        org_name=org.name if org else "FeedMill ERP",
        party_type="supplier",
        party_name=sup["company_name"],
        party_code=sup["supplier_code"],
        party_phone=sup.get("phone"),
        party_city=sup.get("city"),
        currency=org.currency if org else "PKR",
        date_from=st["date_from"],
        date_to=st["date_to"],
        opening_balance=st["brought_forward"] if date_from else st["opening_balance"],
        total_debits=st["period_debits"],
        total_credits=st["period_credits"],
        advance_balance=st["advance_balance"],
        closing_balance=st["closing_balance"],
        balance_side=st["balance_side"],
        statement_lines=st["statement_lines"],
    )
    filename = f"supplier-khata-{sup['supplier_code']}.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@finance_bp.post("/khata/suppliers/<uuid:supplier_id>/opening-balance")
@require_any_permission("finance.ap.manage", "accounting.coa.manage")
def api_supplier_khata_opening_balance(supplier_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(SupplierOpeningBalanceSchema)
    if err is not None:
        return err
    try:
        res = set_party_opening_balance(
            ctx,
            party_type="supplier",
            party_id=supplier_id,
            amount=payload.amount,
            balance_type=payload.balance_type,
            as_of_date=payload.as_of_date,
            branch_id=payload.branch_id,
        )
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify(res), 200


@finance_bp.post("/khata/suppliers/<uuid:supplier_id>/payments")
@require_any_permission("finance.ap.manage", "accountant.payments.record")
def api_supplier_khata_payment(supplier_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(KhataPaymentCreateSchema)
    if err is not None:
        return err
    data = payload.model_dump()
    data["supplier_id"] = supplier_id
    data["supplier_invoice_id"] = data.pop("invoice_id", None)
    try:
        pay = record_supplier_payment(ctx, data)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"payment": pay.to_dict()}), 201


@finance_bp.post("/khata/suppliers/<uuid:supplier_id>/allocate-advance")
@require_any_permission("finance.ap.manage", "accountant.payments.record")
def api_supplier_khata_allocate_advance(supplier_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(KhataAdvanceAllocationSchema)
    if err is not None:
        return err
    try:
        alloc = allocate_supplier_advance(
            ctx,
            supplier_id=supplier_id,
            payment_id=payload.payment_id,
            invoice_id=payload.invoice_id,
            amount=payload.amount,
            allocation_date=payload.allocation_date,
            notes=payload.notes,
        )
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"allocation": alloc.to_dict()}), 201


@finance_bp.get("/khata/customers")
@require_any_permission(
    "finance.ar.view",
    "finance.ar.manage",
    "accountant.invoices.manage",
    "accountant.reports.view",
    "accountant.parties.view",
)
def api_customer_khata_directory():
    ctx: AuthContext = g.auth
    branch_id, _, _, err = _parse_khata_filters()
    if err is not None:
        return err
    status_filter = (request.args.get("status") or "all").strip().lower()
    if status_filter not in ("all", "receivable", "advance", "settled"):
        return api_error("INVALID_STATUS", "status must be one of: all, receivable, advance, settled.", 400)
    q_text = (request.args.get("q") or "").strip() or None
    try:
        result = get_customer_khata_directory(ctx, branch_id=branch_id, q=q_text, status=status_filter)
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    paged_rows, pagination, p_err = _paginate_list(result["customers"])
    if p_err is not None:
        return p_err
    return jsonify({"summary": result["summary"], "customers": paged_rows, "pagination": pagination}), 200


@finance_bp.get("/khata/customers/<uuid:customer_id>")
@require_any_permission(
    "finance.ar.view",
    "finance.ar.manage",
    "accountant.invoices.manage",
    "accountant.reports.view",
    "accountant.parties.view",
)
def api_customer_khata_statement(customer_id: UUID):
    ctx: AuthContext = g.auth
    branch_id, date_from, date_to, err = _parse_khata_filters()
    if err is not None:
        return err
    try:
        st = get_customer_khata_statement(
            ctx, customer_id, date_from=date_from, date_to=date_to, branch_id=branch_id
        )
        include_rec = (request.args.get("include_reconciliation") or "true").strip().lower() != "false"
        if include_rec:
            try:
                st["gl_reconciliation"] = reconcile_party_khata_with_gl(
                    ctx, party_type="customer", party_id=customer_id, branch_id=branch_id
                )
            except AccountingError:
                st["gl_reconciliation"] = None
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify(st), 200


@finance_bp.get("/khata/customers/<uuid:customer_id>/pdf")
@require_any_permission(
    "finance.ar.view",
    "finance.ar.manage",
    "accountant.invoices.manage",
    "accountant.reports.view",
    "accountant.parties.view",
)
def api_customer_khata_pdf(customer_id: UUID):
    ctx: AuthContext = g.auth
    branch_id, date_from, date_to, err = _parse_khata_filters()
    if err is not None:
        return err
    try:
        st = get_customer_khata_statement(
            ctx, customer_id, date_from=date_from, date_to=date_to, branch_id=branch_id
        )
    except AccountingError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    org = db.session.get(Organization, ctx.organization_id)
    cust = st["customer"]
    pdf_bytes = generate_khata_statement_pdf(
        org_name=org.name if org else "FeedMill ERP",
        party_type="customer",
        party_name=cust["business_name"],
        party_code=cust["customer_code"],
        party_phone=cust.get("phone"),
        party_city=cust.get("city"),
        currency=org.currency if org else "PKR",
        date_from=st["date_from"],
        date_to=st["date_to"],
        opening_balance=st["brought_forward"] if date_from else st["opening_balance"],
        total_debits=st["period_debits"],
        total_credits=st["period_credits"],
        advance_balance=st["advance_balance"],
        closing_balance=st["closing_balance"],
        balance_side=st["balance_side"],
        statement_lines=st["statement_lines"],
    )
    filename = f"customer-khata-{cust['customer_code']}.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@finance_bp.post("/khata/customers/<uuid:customer_id>/opening-balance")
@require_any_permission("finance.ar.manage", "accounting.coa.manage")
def api_customer_khata_opening_balance(customer_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CustomerOpeningBalanceSchema)
    if err is not None:
        return err
    try:
        res = set_party_opening_balance(
            ctx,
            party_type="customer",
            party_id=customer_id,
            amount=payload.amount,
            balance_type=payload.balance_type,
            as_of_date=payload.as_of_date,
            branch_id=payload.branch_id,
        )
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify(res), 200


@finance_bp.post("/khata/customers/<uuid:customer_id>/payments")
@require_any_permission("finance.ar.manage", "accountant.payments.record")
def api_customer_khata_payment(customer_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(KhataPaymentCreateSchema)
    if err is not None:
        return err
    data = payload.model_dump()
    data["customer_id"] = customer_id
    data["customer_invoice_id"] = data.pop("invoice_id", None)
    try:
        rcpt = record_customer_payment(ctx, data)
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"payment": rcpt.to_dict()}), 201


@finance_bp.post("/khata/customers/<uuid:customer_id>/allocate-advance")
@require_any_permission("finance.ar.manage", "accountant.payments.record")
def api_customer_khata_allocate_advance(customer_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(KhataAdvanceAllocationSchema)
    if err is not None:
        return err
    try:
        alloc = allocate_customer_advance(
            ctx,
            customer_id=customer_id,
            payment_id=payload.payment_id,
            invoice_id=payload.invoice_id,
            amount=payload.amount,
            allocation_date=payload.allocation_date,
            notes=payload.notes,
        )
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"allocation": alloc.to_dict()}), 201
