from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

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
    JournalEntry,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierInvoiceItem,
    SupplierPayment,
    TaxRate,
)
from app.models.commercial import (
    Customer,
    PurchaseOrder,
    PurchaseReceipt,
    SalesDispatch,
    SalesOrder,
    Supplier,
)
from app.security.rbac import AuthContext
from app.services.accounting_service import (
    ZERO,
    AccountingError,
    create_journal_entry,
    ensure_account,
    get_mapped_account,
    next_doc_number,
    q4,
    reverse_journal_entry,
)
from app.services.audit_service import record_audit_event
from app.services.inventory_service import InventoryError, ensure_branch_authorized


def _check_branch(ctx: AuthContext, branch_id: UUID) -> None:
    try:
        ensure_branch_authorized(ctx, branch_id)
    except InventoryError as exc:
        raise AccountingError(exc.code, exc.message, exc.status_code) from exc


def effective_invoice_status(status: str, due_date: date, balance_due: Decimal) -> str:
    if status in ("unpaid", "partially_paid") and q4(balance_due) > ZERO and due_date < date.today():
        return "overdue"
    return status


def _resolve_tax_rate(org_id: UUID, tax_rate_id: UUID | None) -> TaxRate | None:
    if tax_rate_id is None:
        return None
    tr = db.session.execute(
        select(TaxRate).where(TaxRate.id == tax_rate_id, TaxRate.organization_id == org_id)
    ).scalar_one_or_none()
    if tr is None or not tr.is_active:
        raise AccountingError("TAX_RATE_INVALID", "Selected tax rate is invalid or inactive.", 400)
    return tr


def _lock_cash_bank_account(ctx: AuthContext, cba_id: UUID) -> CashBankAccount:
    cba = db.session.execute(
        select(CashBankAccount)
        .where(CashBankAccount.id == cba_id, CashBankAccount.organization_id == ctx.organization_id)
        .with_for_update()
    ).scalar_one_or_none()
    if cba is None:
        raise AccountingError("CASH_BANK_ACCOUNT_NOT_FOUND", "Cash/bank account not found.", 404)
    if not cba.is_active:
        raise AccountingError("CASH_BANK_ACCOUNT_INACTIVE", "Cash/bank account is inactive.", 400)
    if cba.branch_id is not None:
        _check_branch(ctx, cba.branch_id)
    return cba


# ============================================================================
# 1. ACCOUNTS PAYABLE (SUPPLIER INVOICES, CREDIT NOTES & PAYMENTS)
# ============================================================================


def create_supplier_invoice(ctx: AuthContext, data: dict) -> SupplierInvoice:
    if data.get("idempotency_key"):
        dup = db.session.execute(
            select(SupplierInvoice).where(
                SupplierInvoice.organization_id == ctx.organization_id,
                SupplierInvoice.idempotency_key == data["idempotency_key"],
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AccountingError("DUPLICATE_REQUEST", f"Supplier invoice '{dup.invoice_number}' already created for this idempotency key.", 409)

    branch_id = UUID(str(data["branch_id"]))
    supplier_id = UUID(str(data["supplier_id"]))
    _check_branch(ctx, branch_id)

    sup = db.session.execute(
        select(Supplier).where(Supplier.id == supplier_id, Supplier.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if sup is None:
        raise AccountingError("SUPPLIER_NOT_FOUND", "Supplier not found.", 404)

    po_id = UUID(str(data["purchase_order_id"])) if data.get("purchase_order_id") else None
    rcpt_id = UUID(str(data["purchase_receipt_id"])) if data.get("purchase_receipt_id") else None

    if po_id is not None:
        po = db.session.execute(
            select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.organization_id == ctx.organization_id)
        ).scalar_one_or_none()
        if po is None or po.supplier_id != supplier_id:
            raise AccountingError("INVALID_PO_REFERENCE", "Purchase order does not match the selected supplier.", 400)
        if po.branch_id != branch_id:
            raise AccountingError("PO_BRANCH_MISMATCH", "Purchase order belongs to a different branch.", 400)

    if rcpt_id is not None:
        rcpt = db.session.execute(
            select(PurchaseReceipt).where(PurchaseReceipt.id == rcpt_id, PurchaseReceipt.organization_id == ctx.organization_id)
        ).scalar_one_or_none()
        if rcpt is None or rcpt.branch_id != branch_id:
            raise AccountingError("INVALID_RECEIPT_REFERENCE", "Purchase receipt not found in this branch.", 400)
        existing_rcpt_inv = db.session.execute(
            select(SupplierInvoice).where(
                SupplierInvoice.organization_id == ctx.organization_id,
                SupplierInvoice.purchase_receipt_id == rcpt_id,
                SupplierInvoice.status != "cancelled",
            )
        ).scalar_one_or_none()
        if existing_rcpt_inv is not None:
            if existing_rcpt_inv.status == "draft" and (existing_rcpt_inv.notes or "").startswith("Auto-generated from Purchase Receipt"):
                db.session.execute(
                    SupplierInvoiceItem.__table__.delete().where(
                        SupplierInvoiceItem.organization_id == ctx.organization_id,
                        SupplierInvoiceItem.supplier_invoice_id == existing_rcpt_inv.id,
                    )
                )
                db.session.delete(existing_rcpt_inv)
                db.session.flush()
            else:
                raise AccountingError(
                    "DUPLICATE_RECEIPT_INVOICE",
                    f"An active supplier invoice ({existing_rcpt_inv.invoice_number}) already exists for this purchase receipt.",
                    409,
                )

    inv_date: date = data["invoice_date"]
    due_date: date = data["due_date"]
    if due_date < inv_date:
        raise AccountingError("INVALID_DUE_DATE", "Due date cannot be earlier than invoice date.", 400)

    inv = SupplierInvoice(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        supplier_id=supplier_id,
        purchase_order_id=po_id,
        purchase_receipt_id=rcpt_id,
        invoice_number=next_doc_number("AP-INV", SupplierInvoice, SupplierInvoice.invoice_number, ctx.organization_id),
        supplier_bill_number=(data.get("supplier_bill_number") or "").strip() or None,
        invoice_date=inv_date,
        due_date=due_date,
        discount_amount=q4(data.get("discount_amount", ZERO)),
        status="draft",
        idempotency_key=data.get("idempotency_key"),
        notes=(data.get("notes") or "").strip() or None,
        created_by=ctx.user_id,
    )
    db.session.add(inv)
    db.session.flush()

    subtotal = ZERO
    tax_total = ZERO
    item_models: list[SupplierInvoiceItem] = []

    for raw in data["items"]:
        qty = q4(raw["quantity"])
        up = q4(raw["unit_price"])
        line_disc = q4(raw.get("discount_amount", ZERO))
        line_base = q4(qty * up - line_disc)
        if line_base < ZERO:
            raise AccountingError("INVALID_LINE_DISCOUNT", "Line discount exceeds line gross amount.", 400)
        tr = _resolve_tax_rate(ctx.organization_id, UUID(str(raw["tax_rate_id"])) if raw.get("tax_rate_id") else None)
        rate_pct = q4(tr.rate_percent) if tr else ZERO
        line_tax = q4(line_base * rate_pct / Decimal("100"))
        line_total = q4(line_base + line_tax)
        acc_id = UUID(str(raw["account_id"])) if raw.get("account_id") else None
        if acc_id is not None:
            ensure_account(ctx.organization_id, acc_id)

        item = SupplierInvoiceItem(
            organization_id=ctx.organization_id,
            branch_id=branch_id,
            supplier_invoice_id=inv.id,
            product_id=UUID(str(raw["product_id"])) if raw.get("product_id") else None,
            account_id=acc_id,
            description=raw["description"].strip(),
            quantity=qty,
            unit=raw.get("unit", "KG"),
            unit_price=up,
            discount_amount=line_disc,
            tax_rate_id=tr.id if tr else None,
            tax_rate_snapshot=rate_pct,
            tax_amount=line_tax,
            line_total=line_total,
        )
        db.session.add(item)
        item_models.append(item)
        subtotal += line_base
        tax_total += line_tax

    order_disc = q4(inv.discount_amount)
    if order_disc > subtotal:
        raise AccountingError("INVALID_DISCOUNT", "Invoice discount exceeds subtotal.", 400)
    total = q4(subtotal - order_disc + tax_total)
    if total <= ZERO:
        raise AccountingError("INVALID_INVOICE_TOTAL", "Invoice total must be greater than zero.", 400)

    inv.subtotal = q4(subtotal)
    inv.tax_amount = q4(tax_total)
    inv.total_amount = total
    inv.balance_due = total
    db.session.flush()

    if data.get("post_immediately", True):
        post_supplier_invoice(ctx, inv, item_models)

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch_id,
        action="finance.supplier_invoice_created",
        resource_type="supplier_invoice",
        resource_id=inv.id,
        details={"invoice_number": inv.invoice_number, "total_amount": str(inv.total_amount), "status": inv.status},
    )
    return inv


def post_supplier_invoice(ctx: AuthContext, inv: SupplierInvoice, items: list[SupplierInvoiceItem] | None = None) -> SupplierInvoice:
    if inv.status != "draft":
        raise AccountingError("ALREADY_POSTED", "Only draft supplier invoices can be posted.", 409)
    if items is None:
        items = db.session.execute(
            select(SupplierInvoiceItem).where(
                SupplierInvoiceItem.organization_id == ctx.organization_id,
                SupplierInvoiceItem.supplier_invoice_id == inv.id,
            )
        ).scalars().all()

    ap_acc = get_mapped_account(ctx.organization_id, "accounts_payable")
    default_dr_key = "grni_accrual" if inv.purchase_receipt_id else "raw_material_inventory"
    default_dr_acc = get_mapped_account(ctx.organization_id, default_dr_key)

    lines: list[dict] = []
    # Debit per line account (or default RM/GRNI account)
    for it in items:
        line_net = q4(it.quantity * it.unit_price - it.discount_amount)
        if line_net > ZERO:
            dr_acc_id = it.account_id or default_dr_acc.id
            lines.append({
                "account_id": dr_acc_id,
                "branch_id": inv.branch_id,
                "description": f"{inv.invoice_number}: {it.description}",
                "debit_amount": line_net,
                "credit_amount": ZERO,
                "party_type": "supplier",
                "party_id": inv.supplier_id,
            })
        if q4(it.tax_amount) > ZERO:
            tax_acc_id = default_dr_acc.id
            if it.tax_rate_id:
                tr = db.session.execute(select(TaxRate).where(TaxRate.id == it.tax_rate_id)).scalar_one_or_none()
                if tr and tr.input_account_id:
                    tax_acc_id = tr.input_account_id
            lines.append({
                "account_id": tax_acc_id,
                "branch_id": inv.branch_id,
                "description": f"Input Tax on {inv.invoice_number}",
                "debit_amount": q4(it.tax_amount),
                "credit_amount": ZERO,
                "party_type": "supplier",
                "party_id": inv.supplier_id,
                "tax_rate_id": it.tax_rate_id,
            })

    if q4(inv.discount_amount) > ZERO:
        disc_acc = get_mapped_account(ctx.organization_id, "purchase_discount")
        lines.append({
            "account_id": disc_acc.id,
            "branch_id": inv.branch_id,
            "description": f"Purchase discount {inv.invoice_number}",
            "debit_amount": ZERO,
            "credit_amount": q4(inv.discount_amount),
            "party_type": "supplier",
            "party_id": inv.supplier_id,
        })

    lines.append({
        "account_id": ap_acc.id,
        "branch_id": inv.branch_id,
        "description": f"Accounts Payable — {inv.invoice_number}",
        "debit_amount": ZERO,
        "credit_amount": q4(inv.total_amount),
        "party_type": "supplier",
        "party_id": inv.supplier_id,
    })

    je = create_journal_entry(
        ctx,
        entry_date=inv.invoice_date,
        description=f"Supplier Invoice {inv.invoice_number}",
        lines=lines,
        branch_id=inv.branch_id,
        reference_number=inv.invoice_number,
        source_type="supplier_invoice",
        source_id=inv.id,
        auto_post=True,
    )
    inv.journal_entry_id = je.id
    inv.status = "unpaid"
    inv.posted_by = ctx.user_id
    inv.posted_at = datetime.now(timezone.utc)
    db.session.flush()
    return inv


def record_supplier_payment(ctx: AuthContext, data: dict) -> SupplierPayment:
    if data.get("idempotency_key"):
        dup = db.session.execute(
            select(SupplierPayment).where(
                SupplierPayment.organization_id == ctx.organization_id,
                SupplierPayment.idempotency_key == data["idempotency_key"],
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AccountingError("DUPLICATE_PAYMENT", f"Duplicate supplier payment blocked (already processed as {dup.payment_number}).", 409)

    branch_id = UUID(str(data["branch_id"]))
    supplier_id = UUID(str(data["supplier_id"]))
    _check_branch(ctx, branch_id)

    sup = db.session.execute(
        select(Supplier).where(Supplier.id == supplier_id, Supplier.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if sup is None:
        raise AccountingError("SUPPLIER_NOT_FOUND", "Supplier not found.", 404)

    cba = _lock_cash_bank_account(ctx, UUID(str(data["cash_bank_account_id"])))
    amount = q4(data["amount"])
    if amount <= ZERO:
        raise AccountingError("INVALID_AMOUNT", "Payment amount must be greater than zero.", 400)

    inv: SupplierInvoice | None = None
    inv_id = UUID(str(data["supplier_invoice_id"])) if data.get("supplier_invoice_id") else None
    if inv_id is not None:
        inv = db.session.execute(
            select(SupplierInvoice)
            .where(SupplierInvoice.id == inv_id, SupplierInvoice.organization_id == ctx.organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if inv is None or inv.supplier_id != supplier_id:
            raise AccountingError("INVOICE_NOT_FOUND", "Supplier invoice not found for this supplier.", 404)
        if inv.status in ("draft", "cancelled"):
            raise AccountingError("INVOICE_NOT_PAYABLE", f"Cannot pay supplier invoice in '{inv.status}' status.", 400)
        if amount > q4(inv.balance_due):
            raise AccountingError(
                "OVERPAYMENT_NOT_ALLOWED",
                f"Payment amount ({amount}) exceeds invoice balance due ({inv.balance_due}).",
                400,
            )

    ap_acc = get_mapped_account(ctx.organization_id, "accounts_payable")
    pay = SupplierPayment(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        supplier_id=supplier_id,
        supplier_invoice_id=inv.id if inv else None,
        cash_bank_account_id=cba.id,
        payment_number=next_doc_number("AP-PAY", SupplierPayment, SupplierPayment.payment_number, ctx.organization_id),
        payment_date=data["payment_date"],
        amount=amount,
        is_advance=(inv is None),
        unallocated_amount=amount if inv is None else ZERO,
        payment_method=data.get("payment_method", "bank_transfer"),
        reference_number=(data.get("reference_number") or "").strip() or None,
        cheque_number=(data.get("cheque_number") or "").strip() or None,
        cheque_date=data.get("cheque_date"),
        status="completed",
        idempotency_key=data.get("idempotency_key"),
        notes=(data.get("notes") or "").strip() or None,
        created_by=ctx.user_id,
        completed_by=ctx.user_id,
        completed_at=datetime.now(timezone.utc),
    )
    db.session.add(pay)
    db.session.flush()

    je = create_journal_entry(
        ctx,
        entry_date=pay.payment_date,
        description=f"Supplier Payment {pay.payment_number} to {sup.company_name}",
        lines=[
            {"account_id": ap_acc.id, "branch_id": branch_id, "description": f"AP settlement {pay.payment_number}", "debit_amount": amount, "credit_amount": ZERO, "party_type": "supplier", "party_id": supplier_id},
            {"account_id": cba.gl_account_id, "branch_id": branch_id, "description": f"Paid via {cba.name}", "debit_amount": ZERO, "credit_amount": amount},
        ],
        branch_id=branch_id,
        reference_number=pay.payment_number,
        source_type="supplier_payment",
        source_id=pay.id,
        auto_post=True,
    )
    pay.journal_entry_id = je.id
    cba.current_balance = q4(q4(cba.current_balance) - amount)

    if inv is not None:
        inv.paid_amount = q4(q4(inv.paid_amount) + amount)
        inv.balance_due = q4(q4(inv.total_amount) - q4(inv.paid_amount) - q4(inv.credit_note_amount))
        inv.status = "paid" if inv.balance_due == ZERO else "partially_paid"

    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch_id,
        action="finance.supplier_payment_recorded",
        resource_type="supplier_payment",
        resource_id=pay.id,
        details={"payment_number": pay.payment_number, "amount": str(amount)},
    )
    return pay


def create_supplier_credit_note(ctx: AuthContext, data: dict) -> SupplierCreditNote:
    branch_id = UUID(str(data["branch_id"]))
    supplier_id = UUID(str(data["supplier_id"]))
    _check_branch(ctx, branch_id)
    sup = db.session.execute(
        select(Supplier).where(Supplier.id == supplier_id, Supplier.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if sup is None:
        raise AccountingError("SUPPLIER_NOT_FOUND", "Supplier not found.", 404)

    subtotal = q4(data["subtotal"])
    tr = _resolve_tax_rate(ctx.organization_id, UUID(str(data["tax_rate_id"])) if data.get("tax_rate_id") else None)
    tax_amt = q4(subtotal * q4(tr.rate_percent) / Decimal("100")) if tr else ZERO
    total = q4(subtotal + tax_amt)

    inv: SupplierInvoice | None = None
    if data.get("supplier_invoice_id"):
        inv = db.session.execute(
            select(SupplierInvoice)
            .where(SupplierInvoice.id == UUID(str(data["supplier_invoice_id"])), SupplierInvoice.organization_id == ctx.organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if inv is None or inv.supplier_id != supplier_id:
            raise AccountingError("INVOICE_NOT_FOUND", "Supplier invoice not found.", 404)
        if total > q4(inv.balance_due):
            raise AccountingError("CREDIT_EXCEEDS_BALANCE", "Credit note exceeds invoice balance due.", 400)

    ap_acc = get_mapped_account(ctx.organization_id, "accounts_payable")
    ret_acc = get_mapped_account(ctx.organization_id, "purchase_returns")

    cn = SupplierCreditNote(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        supplier_id=supplier_id,
        supplier_invoice_id=inv.id if inv else None,
        credit_note_number=next_doc_number("AP-CN", SupplierCreditNote, SupplierCreditNote.credit_note_number, ctx.organization_id),
        credit_date=data["credit_date"],
        reason=data["reason"].strip(),
        subtotal=subtotal,
        tax_rate_id=tr.id if tr else None,
        tax_amount=tax_amt,
        total_amount=total,
        status="posted",
        created_by=ctx.user_id,
        posted_by=ctx.user_id,
        posted_at=datetime.now(timezone.utc),
    )
    db.session.add(cn)
    db.session.flush()

    lines = [
        {"account_id": ap_acc.id, "branch_id": branch_id, "description": f"Supplier credit note {cn.credit_note_number}", "debit_amount": total, "credit_amount": ZERO, "party_type": "supplier", "party_id": supplier_id},
        {"account_id": ret_acc.id, "branch_id": branch_id, "description": cn.reason, "debit_amount": ZERO, "credit_amount": subtotal, "party_type": "supplier", "party_id": supplier_id},
    ]
    if tax_amt > ZERO:
        tax_acc_id = tr.input_account_id if tr and tr.input_account_id else ret_acc.id
        lines.append({"account_id": tax_acc_id, "branch_id": branch_id, "description": f"Input Tax reversal {cn.credit_note_number}", "debit_amount": ZERO, "credit_amount": tax_amt, "tax_rate_id": tr.id if tr else None})

    je = create_journal_entry(
        ctx,
        entry_date=cn.credit_date,
        description=f"Supplier Credit Note {cn.credit_note_number}",
        lines=lines,
        branch_id=branch_id,
        reference_number=cn.credit_note_number,
        source_type="supplier_credit_note",
        source_id=cn.id,
        auto_post=True,
    )
    cn.journal_entry_id = je.id
    if inv is not None:
        inv.credit_note_amount = q4(q4(inv.credit_note_amount) + total)
        inv.balance_due = q4(q4(inv.total_amount) - q4(inv.paid_amount) - q4(inv.credit_note_amount))
        if inv.balance_due == ZERO:
            inv.status = "paid"
    db.session.flush()
    return cn


# ============================================================================
# 2. ACCOUNTS RECEIVABLE (CUSTOMER INVOICES, CREDIT NOTES & PAYMENTS)
# ============================================================================


def create_customer_invoice(ctx: AuthContext, data: dict) -> CustomerInvoice:
    if data.get("idempotency_key"):
        dup = db.session.execute(
            select(CustomerInvoice).where(
                CustomerInvoice.organization_id == ctx.organization_id,
                CustomerInvoice.idempotency_key == data["idempotency_key"],
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AccountingError("DUPLICATE_REQUEST", f"Customer invoice '{dup.invoice_number}' already exists for this idempotency key.", 409)

    branch_id = UUID(str(data["branch_id"]))
    customer_id = UUID(str(data["customer_id"]))
    _check_branch(ctx, branch_id)

    cust = db.session.execute(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if cust is None:
        raise AccountingError("CUSTOMER_NOT_FOUND", "Customer not found.", 404)

    so_id = UUID(str(data["sales_order_id"])) if data.get("sales_order_id") else None
    disp_id = UUID(str(data["sales_dispatch_id"])) if data.get("sales_dispatch_id") else None

    if so_id is not None:
        so = db.session.execute(
            select(SalesOrder).where(SalesOrder.id == so_id, SalesOrder.organization_id == ctx.organization_id)
        ).scalar_one_or_none()
        if so is None or so.customer_id != customer_id:
            raise AccountingError("INVALID_SO_REFERENCE", "Sales order does not match the selected customer.", 400)
        if so.branch_id != branch_id:
            raise AccountingError("SO_BRANCH_MISMATCH", "Sales order belongs to a different branch.", 400)
        if so.status in ("draft", "cancelled"):
            raise AccountingError("SO_NOT_FULFILLED", "Cannot invoice a draft or cancelled sales order.", 400)

    if disp_id is not None:
        disp = db.session.execute(
            select(SalesDispatch).where(SalesDispatch.id == disp_id, SalesDispatch.organization_id == ctx.organization_id)
        ).scalar_one_or_none()
        if disp is None or disp.branch_id != branch_id:
            raise AccountingError("INVALID_DISPATCH_REFERENCE", "Sales dispatch not found in this branch.", 400)
        if so_id is not None and disp.sales_order_id != so_id:
            raise AccountingError("DISPATCH_SO_MISMATCH", "Sales dispatch does not belong to the specified sales order.", 400)
        so_id = disp.sales_order_id
        existing_disp_inv = db.session.execute(
            select(CustomerInvoice).where(
                CustomerInvoice.organization_id == ctx.organization_id,
                CustomerInvoice.sales_dispatch_id == disp_id,
                CustomerInvoice.status != "cancelled",
            )
        ).scalar_one_or_none()
        if existing_disp_inv is not None:
            if existing_disp_inv.status == "draft" and (existing_disp_inv.notes or "").startswith("Auto-generated from Sales Dispatch"):
                db.session.execute(
                    CustomerInvoiceItem.__table__.delete().where(
                        CustomerInvoiceItem.organization_id == ctx.organization_id,
                        CustomerInvoiceItem.customer_invoice_id == existing_disp_inv.id,
                    )
                )
                db.session.delete(existing_disp_inv)
                db.session.flush()
            else:
                raise AccountingError(
                    "DUPLICATE_DISPATCH_INVOICE",
                    f"An active customer invoice ({existing_disp_inv.invoice_number}) already exists for this sales dispatch.",
                    409,
                )

    inv_date: date = data["invoice_date"]
    due_date: date = data["due_date"]
    if due_date < inv_date:
        raise AccountingError("INVALID_DUE_DATE", "Due date cannot be earlier than invoice date.", 400)

    inv = CustomerInvoice(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        customer_id=customer_id,
        sales_order_id=so_id,
        sales_dispatch_id=disp_id,
        invoice_number=next_doc_number("AR-INV", CustomerInvoice, CustomerInvoice.invoice_number, ctx.organization_id),
        invoice_date=inv_date,
        due_date=due_date,
        discount_amount=q4(data.get("discount_amount", ZERO)),
        status="draft",
        idempotency_key=data.get("idempotency_key"),
        notes=(data.get("notes") or "").strip() or None,
        created_by=ctx.user_id,
    )
    db.session.add(inv)
    db.session.flush()

    subtotal = ZERO
    tax_total = ZERO
    item_models: list[CustomerInvoiceItem] = []

    for raw in data["items"]:
        qty = q4(raw["quantity"])
        up = q4(raw["unit_price"])
        line_disc = q4(raw.get("discount_amount", ZERO))
        line_base = q4(qty * up - line_disc)
        if line_base < ZERO:
            raise AccountingError("INVALID_LINE_DISCOUNT", "Line discount exceeds line gross amount.", 400)
        tr = _resolve_tax_rate(ctx.organization_id, UUID(str(raw["tax_rate_id"])) if raw.get("tax_rate_id") else None)
        rate_pct = q4(tr.rate_percent) if tr else ZERO
        line_tax = q4(line_base * rate_pct / Decimal("100"))
        line_total = q4(line_base + line_tax)
        acc_id = UUID(str(raw["account_id"])) if raw.get("account_id") else None
        if acc_id is not None:
            ensure_account(ctx.organization_id, acc_id)

        item = CustomerInvoiceItem(
            organization_id=ctx.organization_id,
            branch_id=branch_id,
            customer_invoice_id=inv.id,
            product_id=UUID(str(raw["product_id"])) if raw.get("product_id") else None,
            account_id=acc_id,
            description=raw["description"].strip(),
            quantity=qty,
            unit=raw.get("unit", "KG"),
            unit_price=up,
            discount_amount=line_disc,
            tax_rate_id=tr.id if tr else None,
            tax_rate_snapshot=rate_pct,
            tax_amount=line_tax,
            line_total=line_total,
        )
        db.session.add(item)
        item_models.append(item)
        subtotal += line_base
        tax_total += line_tax

    order_disc = q4(inv.discount_amount)
    if order_disc > subtotal:
        raise AccountingError("INVALID_DISCOUNT", "Invoice discount exceeds subtotal.", 400)
    total = q4(subtotal - order_disc + tax_total)
    if total <= ZERO:
        raise AccountingError("INVALID_INVOICE_TOTAL", "Invoice total must be greater than zero.", 400)

    inv.subtotal = q4(subtotal)
    inv.tax_amount = q4(tax_total)
    inv.total_amount = total
    inv.balance_due = total
    db.session.flush()

    if data.get("post_immediately", True):
        post_customer_invoice(ctx, inv, item_models)

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch_id,
        action="finance.customer_invoice_created",
        resource_type="customer_invoice",
        resource_id=inv.id,
        details={"invoice_number": inv.invoice_number, "total_amount": str(inv.total_amount), "status": inv.status},
    )
    return inv


def post_customer_invoice(ctx: AuthContext, inv: CustomerInvoice, items: list[CustomerInvoiceItem] | None = None) -> CustomerInvoice:
    if inv.status != "draft":
        raise AccountingError("ALREADY_POSTED", "Only draft customer invoices can be posted.", 409)
    if items is None:
        items = db.session.execute(
            select(CustomerInvoiceItem).where(
                CustomerInvoiceItem.organization_id == ctx.organization_id,
                CustomerInvoiceItem.customer_invoice_id == inv.id,
            )
        ).scalars().all()

    ar_acc = get_mapped_account(ctx.organization_id, "accounts_receivable")
    rev_acc = get_mapped_account(ctx.organization_id, "sales_revenue")

    lines: list[dict] = [
        {
            "account_id": ar_acc.id,
            "branch_id": inv.branch_id,
            "description": f"Accounts Receivable — {inv.invoice_number}",
            "debit_amount": q4(inv.total_amount),
            "credit_amount": ZERO,
            "party_type": "customer",
            "party_id": inv.customer_id,
        }
    ]
    if q4(inv.discount_amount) > ZERO:
        sdisc_acc = get_mapped_account(ctx.organization_id, "sales_discount")
        lines.append({
            "account_id": sdisc_acc.id,
            "branch_id": inv.branch_id,
            "description": f"Sales discount {inv.invoice_number}",
            "debit_amount": q4(inv.discount_amount),
            "credit_amount": ZERO,
            "party_type": "customer",
            "party_id": inv.customer_id,
        })

    for it in items:
        line_net = q4(it.quantity * it.unit_price - it.discount_amount)
        if line_net > ZERO:
            lines.append({
                "account_id": it.account_id or rev_acc.id,
                "branch_id": inv.branch_id,
                "description": f"{inv.invoice_number}: {it.description}",
                "debit_amount": ZERO,
                "credit_amount": line_net,
                "party_type": "customer",
                "party_id": inv.customer_id,
            })
        if q4(it.tax_amount) > ZERO:
            tax_acc_id = rev_acc.id
            if it.tax_rate_id:
                tr = db.session.execute(select(TaxRate).where(TaxRate.id == it.tax_rate_id)).scalar_one_or_none()
                if tr and tr.output_account_id:
                    tax_acc_id = tr.output_account_id
            lines.append({
                "account_id": tax_acc_id,
                "branch_id": inv.branch_id,
                "description": f"Output Tax on {inv.invoice_number}",
                "debit_amount": ZERO,
                "credit_amount": q4(it.tax_amount),
                "party_type": "customer",
                "party_id": inv.customer_id,
                "tax_rate_id": it.tax_rate_id,
            })

    je = create_journal_entry(
        ctx,
        entry_date=inv.invoice_date,
        description=f"Customer Invoice {inv.invoice_number}",
        lines=lines,
        branch_id=inv.branch_id,
        reference_number=inv.invoice_number,
        source_type="customer_invoice",
        source_id=inv.id,
        auto_post=True,
    )
    inv.journal_entry_id = je.id
    inv.status = "unpaid"
    inv.posted_by = ctx.user_id
    inv.posted_at = datetime.now(timezone.utc)
    db.session.flush()
    return inv


def record_customer_payment(ctx: AuthContext, data: dict) -> CustomerPayment:
    if data.get("idempotency_key"):
        dup = db.session.execute(
            select(CustomerPayment).where(
                CustomerPayment.organization_id == ctx.organization_id,
                CustomerPayment.idempotency_key == data["idempotency_key"],
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AccountingError("DUPLICATE_PAYMENT", f"Duplicate customer receipt blocked (already processed as {dup.receipt_number}).", 409)

    branch_id = UUID(str(data["branch_id"]))
    customer_id = UUID(str(data["customer_id"]))
    _check_branch(ctx, branch_id)
    cust = db.session.execute(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if cust is None:
        raise AccountingError("CUSTOMER_NOT_FOUND", "Customer not found.", 404)

    cba = _lock_cash_bank_account(ctx, UUID(str(data["cash_bank_account_id"])))
    amount = q4(data["amount"])
    if amount <= ZERO:
        raise AccountingError("INVALID_AMOUNT", "Receipt amount must be greater than zero.", 400)

    inv: CustomerInvoice | None = None
    inv_id = UUID(str(data["customer_invoice_id"])) if data.get("customer_invoice_id") else None
    if inv_id is not None:
        inv = db.session.execute(
            select(CustomerInvoice)
            .where(CustomerInvoice.id == inv_id, CustomerInvoice.organization_id == ctx.organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if inv is None or inv.customer_id != customer_id:
            raise AccountingError("INVOICE_NOT_FOUND", "Customer invoice not found for this customer.", 404)
        if inv.status in ("draft", "cancelled"):
            raise AccountingError("INVOICE_NOT_PAYABLE", f"Cannot collect payment for invoice in '{inv.status}' status.", 400)
        if amount > q4(inv.balance_due):
            raise AccountingError("OVERPAYMENT_NOT_ALLOWED", f"Receipt amount ({amount}) exceeds balance due ({inv.balance_due}).", 400)

    ar_acc = get_mapped_account(ctx.organization_id, "accounts_receivable")
    rcpt = CustomerPayment(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        customer_id=customer_id,
        customer_invoice_id=inv.id if inv else None,
        cash_bank_account_id=cba.id,
        receipt_number=next_doc_number("AR-RCPT", CustomerPayment, CustomerPayment.receipt_number, ctx.organization_id),
        payment_date=data["payment_date"],
        amount=amount,
        is_advance=(inv is None),
        unallocated_amount=amount if inv is None else ZERO,
        payment_method=data.get("payment_method", "bank_transfer"),
        reference_number=(data.get("reference_number") or "").strip() or None,
        cheque_number=(data.get("cheque_number") or "").strip() or None,
        cheque_date=data.get("cheque_date"),
        status="completed",
        idempotency_key=data.get("idempotency_key"),
        notes=(data.get("notes") or "").strip() or None,
        created_by=ctx.user_id,
        completed_by=ctx.user_id,
        completed_at=datetime.now(timezone.utc),
    )
    db.session.add(rcpt)
    db.session.flush()

    je = create_journal_entry(
        ctx,
        entry_date=rcpt.payment_date,
        description=f"Customer Receipt {rcpt.receipt_number} from {cust.business_name}",
        lines=[
            {"account_id": cba.gl_account_id, "branch_id": branch_id, "description": f"Received into {cba.name}", "debit_amount": amount, "credit_amount": ZERO},
            {"account_id": ar_acc.id, "branch_id": branch_id, "description": f"AR collection {rcpt.receipt_number}", "debit_amount": ZERO, "credit_amount": amount, "party_type": "customer", "party_id": customer_id},
        ],
        branch_id=branch_id,
        reference_number=rcpt.receipt_number,
        source_type="customer_payment",
        source_id=rcpt.id,
        auto_post=True,
    )
    rcpt.journal_entry_id = je.id
    cba.current_balance = q4(q4(cba.current_balance) + amount)

    if inv is not None:
        inv.paid_amount = q4(q4(inv.paid_amount) + amount)
        inv.balance_due = q4(q4(inv.total_amount) - q4(inv.paid_amount) - q4(inv.credit_note_amount))
        inv.status = "paid" if inv.balance_due == ZERO else "partially_paid"

    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch_id,
        action="finance.customer_payment_recorded",
        resource_type="customer_payment",
        resource_id=rcpt.id,
        details={"receipt_number": rcpt.receipt_number, "amount": str(amount)},
    )
    return rcpt


def create_customer_credit_note(ctx: AuthContext, data: dict) -> CustomerCreditNote:
    branch_id = UUID(str(data["branch_id"]))
    customer_id = UUID(str(data["customer_id"]))
    _check_branch(ctx, branch_id)
    cust = db.session.execute(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if cust is None:
        raise AccountingError("CUSTOMER_NOT_FOUND", "Customer not found.", 404)

    subtotal = q4(data["subtotal"])
    tr = _resolve_tax_rate(ctx.organization_id, UUID(str(data["tax_rate_id"])) if data.get("tax_rate_id") else None)
    tax_amt = q4(subtotal * q4(tr.rate_percent) / Decimal("100")) if tr else ZERO
    total = q4(subtotal + tax_amt)

    inv: CustomerInvoice | None = None
    if data.get("customer_invoice_id"):
        inv = db.session.execute(
            select(CustomerInvoice)
            .where(CustomerInvoice.id == UUID(str(data["customer_invoice_id"])), CustomerInvoice.organization_id == ctx.organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if inv is None or inv.customer_id != customer_id:
            raise AccountingError("INVOICE_NOT_FOUND", "Customer invoice not found.", 404)
        if total > q4(inv.balance_due):
            raise AccountingError("CREDIT_EXCEEDS_BALANCE", "Credit note exceeds invoice balance due.", 400)

    ar_acc = get_mapped_account(ctx.organization_id, "accounts_receivable")
    sret_acc = get_mapped_account(ctx.organization_id, "sales_returns")

    cn = CustomerCreditNote(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        customer_id=customer_id,
        customer_invoice_id=inv.id if inv else None,
        credit_note_number=next_doc_number("AR-CN", CustomerCreditNote, CustomerCreditNote.credit_note_number, ctx.organization_id),
        credit_date=data["credit_date"],
        reason=data["reason"].strip(),
        subtotal=subtotal,
        tax_rate_id=tr.id if tr else None,
        tax_amount=tax_amt,
        total_amount=total,
        status="posted",
        created_by=ctx.user_id,
        posted_by=ctx.user_id,
        posted_at=datetime.now(timezone.utc),
    )
    db.session.add(cn)
    db.session.flush()

    lines = [
        {"account_id": sret_acc.id, "branch_id": branch_id, "description": cn.reason, "debit_amount": subtotal, "credit_amount": ZERO, "party_type": "customer", "party_id": customer_id},
        {"account_id": ar_acc.id, "branch_id": branch_id, "description": f"Customer credit note {cn.credit_note_number}", "debit_amount": ZERO, "credit_amount": total, "party_type": "customer", "party_id": customer_id},
    ]
    if tax_amt > ZERO:
        tax_acc_id = tr.output_account_id if tr and tr.output_account_id else sret_acc.id
        lines.append({"account_id": tax_acc_id, "branch_id": branch_id, "description": f"Output Tax reversal {cn.credit_note_number}", "debit_amount": tax_amt, "credit_amount": ZERO, "tax_rate_id": tr.id if tr else None})

    je = create_journal_entry(
        ctx,
        entry_date=cn.credit_date,
        description=f"Customer Credit Note {cn.credit_note_number}",
        lines=lines,
        branch_id=branch_id,
        reference_number=cn.credit_note_number,
        source_type="customer_credit_note",
        source_id=cn.id,
        auto_post=True,
    )
    cn.journal_entry_id = je.id
    if inv is not None:
        inv.credit_note_amount = q4(q4(inv.credit_note_amount) + total)
        inv.balance_due = q4(q4(inv.total_amount) - q4(inv.paid_amount) - q4(inv.credit_note_amount))
        if inv.balance_due == ZERO:
            inv.status = "paid"
    db.session.flush()
    return cn


# ============================================================================
# 3. CASH & BANK TRANSACTIONS + RECONCILIATION
# ============================================================================


def record_cash_bank_transaction(ctx: AuthContext, data: dict) -> CashBankTransaction:
    if data.get("idempotency_key"):
        dup = db.session.execute(
            select(CashBankTransaction).where(
                CashBankTransaction.organization_id == ctx.organization_id,
                CashBankTransaction.idempotency_key == data["idempotency_key"],
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AccountingError("DUPLICATE_TRANSACTION", f"Transaction already processed as {dup.transaction_number}.", 409)

    branch_id = UUID(str(data["branch_id"]))
    _check_branch(ctx, branch_id)
    cba = _lock_cash_bank_account(ctx, UUID(str(data["cash_bank_account_id"])))
    ttype = data["transaction_type"]
    amount = q4(data["amount"])

    counter_cba: CashBankAccount | None = None
    counter_gl: ChartOfAccount | None = None

    if ttype == "internal_transfer":
        if not data.get("counter_cash_bank_account_id"):
            raise AccountingError("COUNTER_ACCOUNT_REQUIRED", "Destination cash/bank account is required for internal transfers.", 400)
        dest_id = UUID(str(data["counter_cash_bank_account_id"]))
        if dest_id == cba.id:
            raise AccountingError("SAME_ACCOUNT_TRANSFER", "Source and destination cash/bank accounts must be different.", 400)
        counter_cba = _lock_cash_bank_account(ctx, dest_id)
    else:
        if not data.get("counter_gl_account_id"):
            raise AccountingError("COUNTER_GL_REQUIRED", "Counter GL account is required for cash/bank receipt or payment.", 400)
        counter_gl = ensure_account(ctx.organization_id, UUID(str(data["counter_gl_account_id"])))

    tx = CashBankTransaction(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        cash_bank_account_id=cba.id,
        counter_cash_bank_account_id=counter_cba.id if counter_cba else None,
        counter_gl_account_id=counter_gl.id if counter_gl else None,
        transaction_number=next_doc_number("CB-TX", CashBankTransaction, CashBankTransaction.transaction_number, ctx.organization_id),
        transaction_type=ttype,
        transaction_date=data["transaction_date"],
        amount=amount,
        payment_method=data.get("payment_method", "cash"),
        reference_number=(data.get("reference_number") or "").strip() or None,
        cheque_number=(data.get("cheque_number") or "").strip() or None,
        cheque_date=data.get("cheque_date"),
        description=data["description"].strip(),
        status="completed",
        idempotency_key=data.get("idempotency_key"),
        created_by=ctx.user_id,
    )
    db.session.add(tx)
    db.session.flush()

    if ttype in ("cash_receipt", "bank_receipt"):
        lines = [
            {"account_id": cba.gl_account_id, "branch_id": branch_id, "description": tx.description, "debit_amount": amount, "credit_amount": ZERO},
            {"account_id": counter_gl.id, "branch_id": branch_id, "description": tx.description, "debit_amount": ZERO, "credit_amount": amount},
        ]
        cba.current_balance = q4(q4(cba.current_balance) + amount)
    elif ttype in ("cash_payment", "bank_payment"):
        lines = [
            {"account_id": counter_gl.id, "branch_id": branch_id, "description": tx.description, "debit_amount": amount, "credit_amount": ZERO},
            {"account_id": cba.gl_account_id, "branch_id": branch_id, "description": tx.description, "debit_amount": ZERO, "credit_amount": amount},
        ]
        cba.current_balance = q4(q4(cba.current_balance) - amount)
    else:  # internal_transfer: cba -> counter_cba
        lines = [
            {"account_id": counter_cba.gl_account_id, "branch_id": branch_id, "description": f"Transfer from {cba.name}", "debit_amount": amount, "credit_amount": ZERO},
            {"account_id": cba.gl_account_id, "branch_id": branch_id, "description": f"Transfer to {counter_cba.name}", "debit_amount": ZERO, "credit_amount": amount},
        ]
        cba.current_balance = q4(q4(cba.current_balance) - amount)
        counter_cba.current_balance = q4(q4(counter_cba.current_balance) + amount)

    je = create_journal_entry(
        ctx,
        entry_date=tx.transaction_date,
        description=f"{ttype.replace('_', ' ').title()} {tx.transaction_number}: {tx.description}",
        lines=lines,
        branch_id=branch_id,
        reference_number=tx.transaction_number,
        source_type="cash_bank_transaction",
        source_id=tx.id,
        auto_post=True,
    )
    tx.journal_entry_id = je.id
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch_id,
        action="finance.cash_bank_tx_recorded",
        resource_type="cash_bank_transaction",
        resource_id=tx.id,
        details={"transaction_number": tx.transaction_number, "type": ttype, "amount": str(amount)},
    )
    return tx


# ============================================================================
# 4. EXPENSE MANAGEMENT
# ============================================================================


def create_expense(ctx: AuthContext, data: dict) -> Expense:
    if data.get("idempotency_key"):
        dup = db.session.execute(
            select(Expense).where(
                Expense.organization_id == ctx.organization_id,
                Expense.idempotency_key == data["idempotency_key"],
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AccountingError("DUPLICATE_EXPENSE", f"Expense already recorded as {dup.expense_number}.", 409)

    branch_id = UUID(str(data["branch_id"]))
    _check_branch(ctx, branch_id)
    cat = db.session.execute(
        select(ExpenseCategory).where(
            ExpenseCategory.id == UUID(str(data["expense_category_id"])),
            ExpenseCategory.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if cat is None or not cat.is_active:
        raise AccountingError("EXPENSE_CATEGORY_INVALID", "Expense category not found or inactive.", 404)

    gl_id = UUID(str(data["gl_account_id"])) if data.get("gl_account_id") else cat.default_gl_account_id
    if gl_id is None:
        raise AccountingError("GL_ACCOUNT_REQUIRED", "Expense GL account is required (or set default on expense category).", 400)
    ensure_account(ctx.organization_id, gl_id)

    cba_id = UUID(str(data["cash_bank_account_id"])) if data.get("cash_bank_account_id") else None
    if cba_id is not None:
        _lock_cash_bank_account(ctx, cba_id)

    amount = q4(data["amount"])
    tr = _resolve_tax_rate(ctx.organization_id, UUID(str(data["tax_rate_id"])) if data.get("tax_rate_id") else None)
    tax_amt = q4(amount * q4(tr.rate_percent) / Decimal("100")) if tr else ZERO
    total = q4(amount + tax_amt)

    exp = Expense(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        expense_category_id=cat.id,
        gl_account_id=gl_id,
        cash_bank_account_id=cba_id,
        expense_number=next_doc_number("EXP", Expense, Expense.expense_number, ctx.organization_id),
        expense_date=data["expense_date"],
        amount=amount,
        tax_rate_id=tr.id if tr else None,
        tax_amount=tax_amt,
        total_amount=total,
        payment_method=data.get("payment_method", "cash"),
        description=data["description"].strip(),
        supporting_document_ref=(data.get("supporting_document_ref") or "").strip() or None,
        status="draft",
        idempotency_key=data.get("idempotency_key"),
        created_by=ctx.user_id,
    )
    db.session.add(exp)
    db.session.flush()
    return exp


def post_expense_to_gl(ctx: AuthContext, exp: Expense, cash_bank_account_id: UUID | None = None) -> Expense:
    if exp.status == "posted":
        raise AccountingError("ALREADY_POSTED", "Expense is already posted.", 409)
    if exp.status not in ("draft", "approved", "pending_approval"):
        raise AccountingError("INVALID_STATUS", f"Cannot post expense in '{exp.status}' status.", 400)

    cba_id = cash_bank_account_id or exp.cash_bank_account_id
    if cba_id is None:
        raise AccountingError("CASH_BANK_ACCOUNT_REQUIRED", "Select a cash/bank account to post expense payment.", 400)
    cba = _lock_cash_bank_account(ctx, cba_id)
    exp.cash_bank_account_id = cba.id

    lines = [
        {"account_id": exp.gl_account_id, "branch_id": exp.branch_id, "description": exp.description, "debit_amount": q4(exp.amount), "credit_amount": ZERO},
        {"account_id": cba.gl_account_id, "branch_id": exp.branch_id, "description": f"Expense {exp.expense_number} paid via {cba.name}", "debit_amount": ZERO, "credit_amount": q4(exp.total_amount)},
    ]
    if q4(exp.tax_amount) > ZERO:
        tax_acc_id = exp.gl_account_id
        if exp.tax_rate_id:
            tr = db.session.execute(select(TaxRate).where(TaxRate.id == exp.tax_rate_id)).scalar_one_or_none()
            if tr and tr.input_account_id:
                tax_acc_id = tr.input_account_id
        lines.append({"account_id": tax_acc_id, "branch_id": exp.branch_id, "description": f"Input Tax {exp.expense_number}", "debit_amount": q4(exp.tax_amount), "credit_amount": ZERO, "tax_rate_id": exp.tax_rate_id})

    je = create_journal_entry(
        ctx,
        entry_date=exp.expense_date,
        description=f"Expense {exp.expense_number}: {exp.description}",
        lines=lines,
        branch_id=exp.branch_id,
        reference_number=exp.expense_number,
        source_type="expense",
        source_id=exp.id,
        auto_post=True,
    )
    now = datetime.now(timezone.utc)
    exp.journal_entry_id = je.id
    exp.status = "posted"
    exp.posted_by = ctx.user_id
    exp.posted_at = now
    if exp.approved_by is None:
        exp.approved_by = ctx.user_id
        exp.approved_at = now
    cba.current_balance = q4(q4(cba.current_balance) - q4(exp.total_amount))
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=exp.branch_id,
        action="finance.expense_posted",
        resource_type="expense",
        resource_id=exp.id,
        details={"expense_number": exp.expense_number, "total_amount": str(exp.total_amount)},
    )
    return exp


# ============================================================================
# 5. BUSINESS INVOICE DRAFT EDIT & CANCELLATION (AP & AR)
# ============================================================================


def update_draft_supplier_invoice(ctx: AuthContext, inv: SupplierInvoice, data: dict) -> SupplierInvoice:
    _check_branch(ctx, inv.branch_id)
    if inv.status != "draft":
        raise AccountingError("INVOICE_NOT_EDITABLE", "Only draft supplier invoices can be edited.", 409)

    new_inv_date = data.get("invoice_date") or inv.invoice_date
    new_due_date = data.get("due_date") or inv.due_date
    if new_due_date < new_inv_date:
        raise AccountingError("INVALID_DUE_DATE", "Due date cannot be earlier than invoice date.", 400)

    inv.invoice_date = new_inv_date
    inv.due_date = new_due_date
    if "supplier_bill_number" in data and data["supplier_bill_number"] is not None:
        inv.supplier_bill_number = data["supplier_bill_number"].strip() or None
    if "notes" in data and data["notes"] is not None:
        inv.notes = data["notes"].strip() or None
    if data.get("discount_amount") is not None:
        inv.discount_amount = q4(data["discount_amount"])

    if data.get("items"):
        old_items = db.session.execute(
            select(SupplierInvoiceItem).where(
                SupplierInvoiceItem.organization_id == ctx.organization_id,
                SupplierInvoiceItem.supplier_invoice_id == inv.id,
            )
        ).scalars().all()
        for oi in old_items:
            db.session.delete(oi)
        db.session.flush()

        subtotal = ZERO
        tax_total = ZERO
        for raw in data["items"]:
            qty = q4(raw["quantity"])
            up = q4(raw["unit_price"])
            line_disc = q4(raw.get("discount_amount", ZERO))
            line_base = q4(qty * up - line_disc)
            if line_base < ZERO:
                raise AccountingError("INVALID_LINE_DISCOUNT", "Line discount exceeds line gross amount.", 400)
            tr = _resolve_tax_rate(ctx.organization_id, UUID(str(raw["tax_rate_id"])) if raw.get("tax_rate_id") else None)
            rate_pct = q4(tr.rate_percent) if tr else ZERO
            line_tax = q4(line_base * rate_pct / Decimal("100"))
            line_total = q4(line_base + line_tax)
            acc_id = UUID(str(raw["account_id"])) if raw.get("account_id") else None
            if acc_id is not None:
                ensure_account(ctx.organization_id, acc_id)
            db.session.add(
                SupplierInvoiceItem(
                    organization_id=ctx.organization_id,
                    branch_id=inv.branch_id,
                    supplier_invoice_id=inv.id,
                    product_id=UUID(str(raw["product_id"])) if raw.get("product_id") else None,
                    account_id=acc_id,
                    description=raw["description"].strip(),
                    quantity=qty,
                    unit=raw.get("unit", "KG"),
                    unit_price=up,
                    discount_amount=line_disc,
                    tax_rate_id=tr.id if tr else None,
                    tax_rate_snapshot=rate_pct,
                    tax_amount=line_tax,
                    line_total=line_total,
                )
            )
            subtotal += line_base
            tax_total += line_tax
        inv.subtotal = q4(subtotal)
        inv.tax_amount = q4(tax_total)

    order_disc = q4(inv.discount_amount)
    if order_disc > q4(inv.subtotal):
        raise AccountingError("INVALID_DISCOUNT", "Invoice discount exceeds subtotal.", 400)
    total = q4(q4(inv.subtotal) - order_disc + q4(inv.tax_amount))
    if total <= ZERO:
        raise AccountingError("INVALID_INVOICE_TOTAL", "Invoice total must be greater than zero.", 400)
    inv.total_amount = total
    inv.balance_due = total
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=inv.branch_id,
        action="finance.supplier_invoice_updated",
        resource_type="supplier_invoice",
        resource_id=inv.id,
        details={"invoice_number": inv.invoice_number, "total_amount": str(inv.total_amount)},
    )
    return inv


def cancel_supplier_invoice(ctx: AuthContext, inv: SupplierInvoice, reason: str | None = None) -> SupplierInvoice:
    _check_branch(ctx, inv.branch_id)
    if inv.status == "cancelled":
        raise AccountingError("ALREADY_CANCELLED", "Supplier invoice is already cancelled.", 409)
    if q4(inv.paid_amount) > ZERO or inv.status in ("paid", "partially_paid"):
        raise AccountingError(
            "INVOICE_HAS_PAYMENTS",
            "Cannot cancel a supplier invoice with recorded payments. Issue a credit note instead.",
            409,
        )
    if inv.journal_entry_id is not None:
        je = db.session.execute(
            select(JournalEntry).where(
                JournalEntry.id == inv.journal_entry_id,
                JournalEntry.organization_id == ctx.organization_id,
            )
        ).scalar_one_or_none()
        if je is not None and je.status == "posted":
            reverse_journal_entry(ctx, je, reason=(reason or f"Cancelled supplier invoice {inv.invoice_number}"))

    inv.status = "cancelled"
    inv.balance_due = ZERO
    if reason:
        inv.notes = f"{inv.notes}\nCancelled: {reason}".strip() if inv.notes else f"Cancelled: {reason}"
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=inv.branch_id,
        action="finance.supplier_invoice_cancelled",
        resource_type="supplier_invoice",
        resource_id=inv.id,
        details={"invoice_number": inv.invoice_number, "reason": reason or ""},
    )
    return inv


def update_draft_customer_invoice(ctx: AuthContext, inv: CustomerInvoice, data: dict) -> CustomerInvoice:
    _check_branch(ctx, inv.branch_id)
    if inv.status != "draft":
        raise AccountingError("INVOICE_NOT_EDITABLE", "Only draft customer invoices can be edited.", 409)

    new_inv_date = data.get("invoice_date") or inv.invoice_date
    new_due_date = data.get("due_date") or inv.due_date
    if new_due_date < new_inv_date:
        raise AccountingError("INVALID_DUE_DATE", "Due date cannot be earlier than invoice date.", 400)

    inv.invoice_date = new_inv_date
    inv.due_date = new_due_date
    if "notes" in data and data["notes"] is not None:
        inv.notes = data["notes"].strip() or None
    if data.get("discount_amount") is not None:
        inv.discount_amount = q4(data["discount_amount"])

    if data.get("items"):
        old_items = db.session.execute(
            select(CustomerInvoiceItem).where(
                CustomerInvoiceItem.organization_id == ctx.organization_id,
                CustomerInvoiceItem.customer_invoice_id == inv.id,
            )
        ).scalars().all()
        for oi in old_items:
            db.session.delete(oi)
        db.session.flush()

        subtotal = ZERO
        tax_total = ZERO
        for raw in data["items"]:
            qty = q4(raw["quantity"])
            up = q4(raw["unit_price"])
            line_disc = q4(raw.get("discount_amount", ZERO))
            line_base = q4(qty * up - line_disc)
            if line_base < ZERO:
                raise AccountingError("INVALID_LINE_DISCOUNT", "Line discount exceeds line gross amount.", 400)
            tr = _resolve_tax_rate(ctx.organization_id, UUID(str(raw["tax_rate_id"])) if raw.get("tax_rate_id") else None)
            rate_pct = q4(tr.rate_percent) if tr else ZERO
            line_tax = q4(line_base * rate_pct / Decimal("100"))
            line_total = q4(line_base + line_tax)
            acc_id = UUID(str(raw["account_id"])) if raw.get("account_id") else None
            if acc_id is not None:
                ensure_account(ctx.organization_id, acc_id)
            db.session.add(
                CustomerInvoiceItem(
                    organization_id=ctx.organization_id,
                    branch_id=inv.branch_id,
                    customer_invoice_id=inv.id,
                    product_id=UUID(str(raw["product_id"])) if raw.get("product_id") else None,
                    account_id=acc_id,
                    description=raw["description"].strip(),
                    quantity=qty,
                    unit=raw.get("unit", "KG"),
                    unit_price=up,
                    discount_amount=line_disc,
                    tax_rate_id=tr.id if tr else None,
                    tax_rate_snapshot=rate_pct,
                    tax_amount=line_tax,
                    line_total=line_total,
                )
            )
            subtotal += line_base
            tax_total += line_tax
        inv.subtotal = q4(subtotal)
        inv.tax_amount = q4(tax_total)

    order_disc = q4(inv.discount_amount)
    if order_disc > q4(inv.subtotal):
        raise AccountingError("INVALID_DISCOUNT", "Invoice discount exceeds subtotal.", 400)
    total = q4(q4(inv.subtotal) - order_disc + q4(inv.tax_amount))
    if total <= ZERO:
        raise AccountingError("INVALID_INVOICE_TOTAL", "Invoice total must be greater than zero.", 400)
    inv.total_amount = total
    inv.balance_due = total
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=inv.branch_id,
        action="finance.customer_invoice_updated",
        resource_type="customer_invoice",
        resource_id=inv.id,
        details={"invoice_number": inv.invoice_number, "total_amount": str(inv.total_amount)},
    )
    return inv


def cancel_customer_invoice(ctx: AuthContext, inv: CustomerInvoice, reason: str | None = None) -> CustomerInvoice:
    _check_branch(ctx, inv.branch_id)
    if inv.status == "cancelled":
        raise AccountingError("ALREADY_CANCELLED", "Customer invoice is already cancelled.", 409)
    if q4(inv.paid_amount) > ZERO or inv.status in ("paid", "partially_paid"):
        raise AccountingError(
            "INVOICE_HAS_PAYMENTS",
            "Cannot cancel a customer invoice with recorded receipts. Issue a credit note instead.",
            409,
        )
    if inv.journal_entry_id is not None:
        je = db.session.execute(
            select(JournalEntry).where(
                JournalEntry.id == inv.journal_entry_id,
                JournalEntry.organization_id == ctx.organization_id,
            )
        ).scalar_one_or_none()
        if je is not None and je.status == "posted":
            reverse_journal_entry(ctx, je, reason=(reason or f"Cancelled customer invoice {inv.invoice_number}"))

    inv.status = "cancelled"
    inv.balance_due = ZERO
    if reason:
        inv.notes = f"{inv.notes}\nCancelled: {reason}".strip() if inv.notes else f"Cancelled: {reason}"
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=inv.branch_id,
        action="finance.customer_invoice_cancelled",
        resource_type="customer_invoice",
        resource_id=inv.id,
        details={"invoice_number": inv.invoice_number, "reason": reason or ""},
    )
    return inv
