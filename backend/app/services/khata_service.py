"""Khata (Party Ledger) service for Supplier & Customer accounts.

Single source of truth over existing AP/AR tables (supplier_invoices, supplier_payments,
supplier_credit_notes, customer_invoices, customer_payments, customer_credit_notes,
party_advance_allocations, and journal_entries). Uses Decimal/Numeric precision throughout
and preserves multi-tenant, branch-level RLS, and audit logging.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from app.extensions import db
from app.models.accounting import (
    ChartOfAccount,
    CustomerCreditNote,
    CustomerInvoice,
    CustomerPayment,
    JournalEntry,
    JournalEntryLine,
    PartyAdvanceAllocation,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierPayment,
)
from app.models.commercial import (
    Customer,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    SalesDispatch,
    SalesDispatchItem,
    SalesOrder,
    SalesOrderItem,
    Supplier,
)
from app.models.entities import Branch
from app.models.inventory import InventoryProduct
from app.security.rbac import AuthContext
from app.services.accounting_service import (
    AccountingError,
    ZERO,
    create_journal_entry,
    get_mapped_account,
    q4,
)
from app.services.audit_service import record_audit_event
from app.services.finance_service import (
    create_customer_invoice,
    create_supplier_invoice,
    post_customer_invoice,
    post_supplier_invoice,
)


def _allowed_branch_ids(ctx: AuthContext) -> list[UUID] | None:
    """Return authorized branch UUIDs for district/branch scoped users, or None for org-wide."""
    if ctx.scope_level == "organization":
        return None
    if ctx.scope_level == "district":
        if not ctx.district_id:
            return []
        rows = db.session.execute(
            select(Branch.id).where(
                Branch.organization_id == ctx.organization_id,
                Branch.district_id == ctx.district_id,
            )
        ).scalars().all()
        return list(rows)
    return list(ctx.branch_ids or [])


def _apply_branch_scope(stmt, model_cls, ctx: AuthContext, branch_id: UUID | None = None):
    allowed = _allowed_branch_ids(ctx)
    if allowed is not None:
        if not allowed:
            return stmt.where(model_cls.branch_id.is_(None))
        if branch_id is not None:
            if branch_id not in allowed:
                raise AccountingError("BRANCH_SCOPE_DENIED", "Branch is outside your authorized scope.", 403)
            return stmt.where(model_cls.branch_id == branch_id)
        return stmt.where(model_cls.branch_id.in_(allowed))
    if branch_id is not None:
        return stmt.where(model_cls.branch_id == branch_id)
    return stmt


def _check_branch_access(ctx: AuthContext, branch_id: UUID) -> None:
    allowed = _allowed_branch_ids(ctx)
    if allowed is not None and branch_id not in allowed:
        raise AccountingError("BRANCH_SCOPE_DENIED", "Branch is outside your authorized scope.", 403)


def _resolve_opening_equity_account(org_id: UUID) -> ChartOfAccount:
    """Resolve an active equity offset account (Retained Earnings / Owner Capital) for opening balances."""
    for code in ("3020", "3010", "3000"):
        acc = db.session.execute(
            select(ChartOfAccount).where(
                ChartOfAccount.organization_id == org_id,
                ChartOfAccount.code == code,
                ChartOfAccount.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if acc is not None:
            return acc
    acc = db.session.execute(
        select(ChartOfAccount)
        .where(
            ChartOfAccount.organization_id == org_id,
            ChartOfAccount.category == "equity",
            ChartOfAccount.is_active.is_(True),
        )
        .order_by(ChartOfAccount.code.asc())
        .limit(1)
    ).scalar_one_or_none()
    if acc is None:
        raise AccountingError(
            "EQUITY_ACCOUNT_MISSING",
            "An active Equity account is required in Chart of Accounts to post a GL-reconciled opening balance.",
            400,
        )
    return acc


def set_party_opening_balance(
    ctx: AuthContext,
    *,
    party_type: str,
    party_id: UUID,
    amount: Decimal | str | int,
    balance_type: str,
    as_of_date: date | None = None,
    branch_id: UUID | None = None,
) -> dict[str, Any]:
    """Set a supplier or customer opening balance with a balanced General Ledger journal entry."""
    if party_type not in ("supplier", "customer"):
        raise AccountingError("INVALID_PARTY_TYPE", "party_type must be 'supplier' or 'customer'.", 400)

    amt = q4(amount)
    if amt < ZERO:
        raise AccountingError("INVALID_AMOUNT", "Opening balance cannot be negative.", 400)

    if party_type == "supplier":
        if balance_type not in ("payable", "advance"):
            raise AccountingError("INVALID_BALANCE_TYPE", "Supplier opening balance type must be 'payable' or 'advance'.", 400)
        party = db.session.execute(
            select(Supplier)
            .where(Supplier.id == party_id, Supplier.organization_id == ctx.organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if party is None:
            raise AccountingError("SUPPLIER_NOT_FOUND", "Supplier not found.", 404)
        party_label = party.company_name
    else:
        if balance_type not in ("receivable", "advance"):
            raise AccountingError("INVALID_BALANCE_TYPE", "Customer opening balance type must be 'receivable' or 'advance'.", 400)
        party = db.session.execute(
            select(Customer)
            .where(Customer.id == party_id, Customer.organization_id == ctx.organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if party is None:
            raise AccountingError("CUSTOMER_NOT_FOUND", "Customer not found.", 404)
        party_label = party.business_name

    effective_branch = branch_id or party.branch_id
    if effective_branch is not None:
        _check_branch_access(ctx, effective_branch)

    if party.opening_balance_journal_id is not None:
        raise AccountingError(
            "OPENING_BALANCE_ALREADY_POSTED",
            "Opening balance has already been posted to the General Ledger for this party.",
            409,
        )

    eff_date = as_of_date or date.today()
    je: JournalEntry | None = None

    if amt > ZERO:
        equity_acc = _resolve_opening_equity_account(ctx.organization_id)
        if party_type == "supplier":
            ap_acc = get_mapped_account(ctx.organization_id, "accounts_payable")
            if balance_type == "payable":
                lines = [
                    {"account_id": equity_acc.id, "branch_id": effective_branch, "description": f"Opening payable offset — {party_label}", "debit_amount": amt, "credit_amount": ZERO},
                    {"account_id": ap_acc.id, "branch_id": effective_branch, "description": f"Supplier opening payable — {party_label}", "debit_amount": ZERO, "credit_amount": amt, "party_type": "supplier", "party_id": party.id},
                ]
            else:  # supplier advance
                lines = [
                    {"account_id": ap_acc.id, "branch_id": effective_branch, "description": f"Supplier opening advance — {party_label}", "debit_amount": amt, "credit_amount": ZERO, "party_type": "supplier", "party_id": party.id},
                    {"account_id": equity_acc.id, "branch_id": effective_branch, "description": f"Opening advance offset — {party_label}", "debit_amount": ZERO, "credit_amount": amt},
                ]
        else:
            ar_acc = get_mapped_account(ctx.organization_id, "accounts_receivable")
            if balance_type == "receivable":
                lines = [
                    {"account_id": ar_acc.id, "branch_id": effective_branch, "description": f"Customer opening receivable — {party_label}", "debit_amount": amt, "credit_amount": ZERO, "party_type": "customer", "party_id": party.id},
                    {"account_id": equity_acc.id, "branch_id": effective_branch, "description": f"Opening receivable offset — {party_label}", "debit_amount": ZERO, "credit_amount": amt},
                ]
            else:  # customer advance
                lines = [
                    {"account_id": equity_acc.id, "branch_id": effective_branch, "description": f"Opening advance offset — {party_label}", "debit_amount": amt, "credit_amount": ZERO},
                    {"account_id": ar_acc.id, "branch_id": effective_branch, "description": f"Customer opening advance — {party_label}", "debit_amount": ZERO, "credit_amount": amt, "party_type": "customer", "party_id": party.id},
                ]

        je = create_journal_entry(
            ctx,
            entry_date=eff_date,
            description=f"{party_type.title()} Opening Balance ({balance_type}) — {party_label}",
            lines=lines,
            branch_id=effective_branch,
            reference_number=f"OB-{party_type[:3].upper()}-{str(party.id)[:8].upper()}",
            source_type="manual",
            source_id=party.id,
            idempotency_key=f"khata-ob-{party_type}-{party.id}",
            auto_post=True,
        )
        party.opening_balance_journal_id = je.id

    party.opening_balance = amt
    party.opening_balance_type = balance_type
    party.opening_balance_date = eff_date
    db.session.flush()

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=effective_branch,
        action="khata.opening_balance_set",
        resource_type=party_type,
        resource_id=party.id,
        details={
            "party_type": party_type,
            "opening_balance": str(amt),
            "opening_balance_type": balance_type,
            "opening_balance_date": eff_date.isoformat(),
            "journal_entry_id": str(je.id) if je else None,
        },
    )
    return {
        party_type: party.to_dict(),
        "journal_entry_id": str(je.id) if je else None,
    }


def allocate_supplier_advance(
    ctx: AuthContext,
    *,
    supplier_id: UUID,
    payment_id: UUID,
    invoice_id: UUID,
    amount: Decimal | str | int,
    allocation_date: date | None = None,
    notes: str | None = None,
) -> PartyAdvanceAllocation:
    """Allocate an unallocated supplier advance payment to an open supplier invoice.

    Does NOT create a second Cash/Bank transaction or duplicate GL entry because the
    AP debit & Cash/Bank credit were already posted when the advance payment was recorded.
    """
    alloc_amt = q4(amount)
    if alloc_amt <= ZERO:
        raise AccountingError("INVALID_AMOUNT", "Allocation amount must be greater than zero.", 400)

    pay = db.session.execute(
        select(SupplierPayment)
        .where(
            SupplierPayment.id == payment_id,
            SupplierPayment.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if pay is None or pay.supplier_id != supplier_id:
        raise AccountingError("PAYMENT_NOT_FOUND", "Supplier advance payment not found.", 404)
    if pay.status != "completed" or not pay.is_advance:
        raise AccountingError("NOT_AN_ADVANCE", "Selected payment is not an active supplier advance.", 400)
    if alloc_amt > q4(pay.unallocated_amount):
        raise AccountingError(
            "EXCEEDS_ADVANCE_BALANCE",
            f"Allocation ({alloc_amt}) exceeds remaining unallocated advance ({pay.unallocated_amount}).",
            400,
        )

    inv = db.session.execute(
        select(SupplierInvoice)
        .where(
            SupplierInvoice.id == invoice_id,
            SupplierInvoice.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if inv is None or inv.supplier_id != supplier_id:
        raise AccountingError("INVOICE_NOT_FOUND", "Supplier invoice not found for this supplier.", 404)
    _check_branch_access(ctx, inv.branch_id)
    if inv.status in ("draft", "cancelled", "paid"):
        raise AccountingError("INVOICE_NOT_PAYABLE", f"Cannot allocate advance to invoice in '{inv.status}' status.", 400)
    if alloc_amt > q4(inv.balance_due):
        raise AccountingError(
            "EXCEEDS_INVOICE_BALANCE",
            f"Allocation ({alloc_amt}) exceeds invoice balance due ({inv.balance_due}).",
            400,
        )

    pay.unallocated_amount = q4(q4(pay.unallocated_amount) - alloc_amt)
    inv.paid_amount = q4(q4(inv.paid_amount) + alloc_amt)
    inv.balance_due = q4(q4(inv.total_amount) - q4(inv.paid_amount) - q4(inv.credit_note_amount))
    inv.status = "paid" if inv.balance_due == ZERO else "partially_paid"

    alloc = PartyAdvanceAllocation(
        organization_id=ctx.organization_id,
        branch_id=inv.branch_id,
        party_type="supplier",
        supplier_id=supplier_id,
        supplier_payment_id=pay.id,
        supplier_invoice_id=inv.id,
        allocated_amount=alloc_amt,
        allocation_date=allocation_date or date.today(),
        notes=(notes or "").strip() or None,
        created_by=ctx.user_id,
    )
    db.session.add(alloc)
    db.session.flush()

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=inv.branch_id,
        action="khata.supplier_advance_allocated",
        resource_type="party_advance_allocation",
        resource_id=alloc.id,
        details={
            "supplier_id": str(supplier_id),
            "payment_number": pay.payment_number,
            "invoice_number": inv.invoice_number,
            "allocated_amount": str(alloc_amt),
            "remaining_unallocated": str(pay.unallocated_amount),
            "invoice_balance_due": str(inv.balance_due),
        },
    )
    return alloc


def allocate_customer_advance(
    ctx: AuthContext,
    *,
    customer_id: UUID,
    payment_id: UUID,
    invoice_id: UUID,
    amount: Decimal | str | int,
    allocation_date: date | None = None,
    notes: str | None = None,
) -> PartyAdvanceAllocation:
    """Allocate an unallocated customer advance receipt to an open customer invoice.

    Does NOT create a second Cash/Bank transaction or duplicate GL entry.
    """
    alloc_amt = q4(amount)
    if alloc_amt <= ZERO:
        raise AccountingError("INVALID_AMOUNT", "Allocation amount must be greater than zero.", 400)

    pay = db.session.execute(
        select(CustomerPayment)
        .where(
            CustomerPayment.id == payment_id,
            CustomerPayment.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if pay is None or pay.customer_id != customer_id:
        raise AccountingError("PAYMENT_NOT_FOUND", "Customer advance receipt not found.", 404)
    if pay.status != "completed" or not pay.is_advance:
        raise AccountingError("NOT_AN_ADVANCE", "Selected receipt is not an active customer advance.", 400)
    if alloc_amt > q4(pay.unallocated_amount):
        raise AccountingError(
            "EXCEEDS_ADVANCE_BALANCE",
            f"Allocation ({alloc_amt}) exceeds remaining unallocated advance ({pay.unallocated_amount}).",
            400,
        )

    inv = db.session.execute(
        select(CustomerInvoice)
        .where(
            CustomerInvoice.id == invoice_id,
            CustomerInvoice.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if inv is None or inv.customer_id != customer_id:
        raise AccountingError("INVOICE_NOT_FOUND", "Customer invoice not found for this customer.", 404)
    _check_branch_access(ctx, inv.branch_id)
    if inv.status in ("draft", "cancelled", "paid"):
        raise AccountingError("INVOICE_NOT_PAYABLE", f"Cannot allocate advance to invoice in '{inv.status}' status.", 400)
    if alloc_amt > q4(inv.balance_due):
        raise AccountingError(
            "EXCEEDS_INVOICE_BALANCE",
            f"Allocation ({alloc_amt}) exceeds invoice balance due ({inv.balance_due}).",
            400,
        )

    pay.unallocated_amount = q4(q4(pay.unallocated_amount) - alloc_amt)
    inv.paid_amount = q4(q4(inv.paid_amount) + alloc_amt)
    inv.balance_due = q4(q4(inv.total_amount) - q4(inv.paid_amount) - q4(inv.credit_note_amount))
    inv.status = "paid" if inv.balance_due == ZERO else "partially_paid"

    alloc = PartyAdvanceAllocation(
        organization_id=ctx.organization_id,
        branch_id=inv.branch_id,
        party_type="customer",
        customer_id=customer_id,
        customer_payment_id=pay.id,
        customer_invoice_id=inv.id,
        allocated_amount=alloc_amt,
        allocation_date=allocation_date or date.today(),
        notes=(notes or "").strip() or None,
        created_by=ctx.user_id,
    )
    db.session.add(alloc)
    db.session.flush()

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=inv.branch_id,
        action="khata.customer_advance_allocated",
        resource_type="party_advance_allocation",
        resource_id=alloc.id,
        details={
            "customer_id": str(customer_id),
            "receipt_number": pay.receipt_number,
            "invoice_number": inv.invoice_number,
            "allocated_amount": str(alloc_amt),
            "remaining_unallocated": str(pay.unallocated_amount),
            "invoice_balance_due": str(inv.balance_due),
        },
    )
    return alloc


def _coa_mappings_ready(org_id: UUID, required_keys: tuple[str, ...]) -> bool:
    for key in required_keys:
        try:
            get_mapped_account(org_id, key)
        except AccountingError:
            return False
    return True


def auto_generate_supplier_invoice_for_receipt(
    ctx: AuthContext,
    receipt_id: UUID,
    *,
    auto_post: bool = False,
) -> dict[str, Any]:
    """Idempotently create (and safely post when COA & pricing are complete) a SupplierInvoice for a PurchaseReceipt.

    Never fails stock receiving: if COA mappings or unit pricing are incomplete, leaves the
    invoice in 'draft' (or returns skipped when received_kg == 0).
    """
    existing = db.session.execute(
        select(SupplierInvoice).where(
            SupplierInvoice.organization_id == ctx.organization_id,
            SupplierInvoice.purchase_receipt_id == receipt_id,
            SupplierInvoice.status != "cancelled",
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {"invoice": existing, "created": False, "auto_posted": existing.status != "draft", "reason": "already_exists"}

    receipt = db.session.execute(
        select(PurchaseReceipt).where(
            PurchaseReceipt.id == receipt_id,
            PurchaseReceipt.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if receipt is None:
        return {"invoice": None, "created": False, "auto_posted": False, "reason": "receipt_not_found"}

    po = db.session.execute(
        select(PurchaseOrder).where(
            PurchaseOrder.id == receipt.purchase_order_id,
            PurchaseOrder.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    sup = db.session.execute(
        select(Supplier).where(
            Supplier.id == receipt.supplier_id,
            Supplier.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    rec_items = db.session.execute(
        select(PurchaseReceiptItem).where(
            PurchaseReceiptItem.organization_id == ctx.organization_id,
            PurchaseReceiptItem.receipt_id == receipt.id,
        )
    ).scalars().all()

    po_items_by_id = {
        it.id: it
        for it in db.session.execute(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.organization_id == ctx.organization_id,
                PurchaseOrderItem.purchase_order_id == receipt.purchase_order_id,
            )
        ).scalars().all()
    }
    prod_names = {
        p.id: p.name
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }

    invoice_items: list[dict[str, Any]] = []
    has_unpriced_line = False
    for ri in rec_items:
        qty = q4(ri.received_kg)
        if qty <= ZERO:
            continue
        poi = po_items_by_id.get(ri.purchase_order_item_id)
        unit_price = q4(ri.unit_cost_per_kg) if ri.unit_cost_per_kg is not None else (q4(poi.unit_price_per_kg) if poi else ZERO)
        if unit_price <= ZERO:
            has_unpriced_line = True
        disc_pct = q4(poi.discount_pct) if poi else ZERO
        tax_pct = q4(poi.tax_pct) if poi else ZERO
        # Effective net unit price after PO line discount
        net_unit_price = q4(unit_price * (Decimal("100") - disc_pct) / Decimal("100"))
        line_sub = q4(qty * net_unit_price)
        line_tax = q4(line_sub * tax_pct / Decimal("100"))
        invoice_items.append(
            {
                "product_id": ri.product_id,
                "description": f"{prod_names.get(ri.product_id, 'Raw Material')} ({receipt.receipt_number})",
                "quantity": qty,
                "unit_price": net_unit_price,
                "tax_amount": line_tax,
            }
        )

    if not invoice_items:
        return {"invoice": None, "created": False, "auto_posted": False, "reason": "zero_received_quantity"}

    # Only auto-post if pricing is complete, no external tax/freight variance requires manual review,
    # and COA mappings are configured. Otherwise create safe draft for accountant review.
    has_po_freight_or_tax = bool(po and (q4(getattr(po, "freight_cost", ZERO) or ZERO) > ZERO))
    can_auto_post = (
        auto_post
        and not has_unpriced_line
        and not has_po_freight_or_tax
        and _coa_mappings_ready(ctx.organization_id, ("accounts_payable", "inventory"))
    )

    terms_days = int(sup.payment_terms_days) if sup and sup.payment_terms_days else 0
    inv_date = receipt.receipt_date if getattr(receipt, "receipt_date", None) else date.today()
    due_date = inv_date + timedelta(days=max(0, terms_days))

    inv = create_supplier_invoice(
        ctx,
        {
            "branch_id": receipt.branch_id,
            "supplier_id": receipt.supplier_id,
            "purchase_order_id": receipt.purchase_order_id,
            "purchase_receipt_id": receipt.id,
            "supplier_bill_number": receipt.receipt_number,
            "invoice_date": inv_date,
            "due_date": due_date,
            "notes": f"Auto-generated from Purchase Receipt {receipt.receipt_number}"
            + (f" (PO {po.po_number})" if po else ""),
            "items": invoice_items,
            "post_immediately": False,
        },
    )

    auto_posted = False
    if can_auto_post:
        nested = db.session.begin_nested()
        try:
            post_supplier_invoice(ctx, inv)
            nested.commit()
            auto_posted = True
        except AccountingError:
            nested.rollback()
            auto_posted = False

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=receipt.branch_id,
        action="khata.auto_supplier_invoice_generated",
        resource_type="supplier_invoice",
        resource_id=inv.id,
        details={
            "invoice_number": inv.invoice_number,
            "receipt_number": receipt.receipt_number,
            "total_amount": str(inv.total_amount),
            "auto_posted": auto_posted,
        },
    )
    return {"invoice": inv, "created": True, "auto_posted": auto_posted, "reason": "created"}


def auto_generate_customer_invoice_for_dispatch(
    ctx: AuthContext,
    dispatch_id: UUID,
    *,
    auto_post: bool = False,
) -> dict[str, Any]:
    """Idempotently create (and safely post when COA & pricing are complete) a CustomerInvoice for a SalesDispatch.

    Never fails stock dispatch: if COA mappings or unit pricing are incomplete, leaves the
    invoice in 'draft'.
    """
    existing = db.session.execute(
        select(CustomerInvoice).where(
            CustomerInvoice.organization_id == ctx.organization_id,
            CustomerInvoice.sales_dispatch_id == dispatch_id,
            CustomerInvoice.status != "cancelled",
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {"invoice": existing, "created": False, "auto_posted": existing.status != "draft", "reason": "already_exists"}

    dispatch = db.session.execute(
        select(SalesDispatch).where(
            SalesDispatch.id == dispatch_id,
            SalesDispatch.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if dispatch is None:
        return {"invoice": None, "created": False, "auto_posted": False, "reason": "dispatch_not_found"}

    so = db.session.execute(
        select(SalesOrder).where(
            SalesOrder.id == dispatch.sales_order_id,
            SalesOrder.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    disp_items = db.session.execute(
        select(SalesDispatchItem).where(
            SalesDispatchItem.organization_id == ctx.organization_id,
            SalesDispatchItem.dispatch_id == dispatch.id,
        )
    ).scalars().all()

    so_items_by_id = {
        it.id: it
        for it in db.session.execute(
            select(SalesOrderItem).where(
                SalesOrderItem.organization_id == ctx.organization_id,
                SalesOrderItem.sales_order_id == dispatch.sales_order_id,
            )
        ).scalars().all()
    }
    prod_names = {
        p.id: p.name
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }

    invoice_items: list[dict[str, Any]] = []
    has_unpriced_line = False
    for di in disp_items:
        qty = q4(di.dispatched_kg)
        if qty <= ZERO:
            continue
        soi = so_items_by_id.get(di.sales_order_item_id)
        unit_price = q4(soi.unit_price_per_kg) if soi else ZERO
        if unit_price <= ZERO:
            has_unpriced_line = True
        disc_pct = q4(soi.discount_pct) if soi else ZERO
        tax_pct = q4(soi.tax_pct) if soi else ZERO
        net_unit_price = q4(unit_price * (Decimal("100") - disc_pct) / Decimal("100"))
        line_sub = q4(qty * net_unit_price)
        line_tax = q4(line_sub * tax_pct / Decimal("100"))
        invoice_items.append(
            {
                "product_id": di.product_id,
                "description": f"{prod_names.get(di.product_id, 'Finished Feed')} ({dispatch.dispatch_number})",
                "quantity": qty,
                "unit_price": net_unit_price,
                "tax_amount": line_tax,
            }
        )

    if not invoice_items:
        return {"invoice": None, "created": False, "auto_posted": False, "reason": "zero_dispatched_quantity"}

    can_auto_post = auto_post and not has_unpriced_line and _coa_mappings_ready(
        ctx.organization_id, ("accounts_receivable", "sales_revenue")
    )

    inv_date = dispatch.dispatch_date if getattr(dispatch, "dispatch_date", None) else date.today()
    due_date = inv_date + timedelta(days=15)

    inv = create_customer_invoice(
        ctx,
        {
            "branch_id": dispatch.branch_id,
            "customer_id": dispatch.customer_id,
            "sales_order_id": dispatch.sales_order_id,
            "sales_dispatch_id": dispatch.id,
            "invoice_date": inv_date,
            "due_date": due_date,
            "notes": f"Auto-generated from Sales Dispatch {dispatch.dispatch_number}"
            + (f" (SO {so.so_number})" if so else ""),
            "items": invoice_items,
            "post_immediately": False,
        },
    )

    auto_posted = False
    if can_auto_post:
        nested = db.session.begin_nested()
        try:
            post_customer_invoice(ctx, inv)
            nested.commit()
            auto_posted = True
        except AccountingError:
            nested.rollback()
            auto_posted = False

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=dispatch.branch_id,
        action="khata.auto_customer_invoice_generated",
        resource_type="customer_invoice",
        resource_id=inv.id,
        details={
            "invoice_number": inv.invoice_number,
            "dispatch_number": dispatch.dispatch_number,
            "total_amount": str(inv.total_amount),
            "auto_posted": auto_posted,
        },
    )
    return {"invoice": inv, "created": True, "auto_posted": auto_posted, "reason": "created"}


def _signed_opening_balance(party_type: str, amount: Decimal, balance_type: str) -> Decimal:
    amt = q4(amount)
    if amt == ZERO:
        return ZERO
    if party_type == "supplier":
        # Positive = Payable to supplier (Credit); Negative = Advance with supplier (Debit)
        return amt if balance_type == "payable" else -amt
    # Customer: Positive = Receivable from customer (Debit); Negative = Advance from customer (Credit)
    return amt if balance_type == "receivable" else -amt


def get_supplier_khata_statement(
    ctx: AuthContext,
    supplier_id: UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    branch_id: UUID | None = None,
) -> dict[str, Any]:
    """Build complete Supplier Khata statement with opening/brought-forward & running Dr/Cr balances."""
    sup = db.session.execute(
        select(Supplier).where(Supplier.id == supplier_id, Supplier.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if sup is None:
        raise AccountingError("SUPPLIER_NOT_FOUND", "Supplier not found.", 404)

    invs = db.session.execute(
        _apply_branch_scope(
            select(SupplierInvoice).where(
                SupplierInvoice.organization_id == ctx.organization_id,
                SupplierInvoice.supplier_id == supplier_id,
                SupplierInvoice.status.notin_(("draft", "cancelled")),
            ),
            SupplierInvoice,
            ctx,
            branch_id,
        )
    ).scalars().all()
    pays = db.session.execute(
        _apply_branch_scope(
            select(SupplierPayment).where(
                SupplierPayment.organization_id == ctx.organization_id,
                SupplierPayment.supplier_id == supplier_id,
                SupplierPayment.status == "completed",
            ),
            SupplierPayment,
            ctx,
            branch_id,
        )
    ).scalars().all()
    cns = db.session.execute(
        _apply_branch_scope(
            select(SupplierCreditNote).where(
                SupplierCreditNote.organization_id == ctx.organization_id,
                SupplierCreditNote.supplier_id == supplier_id,
                SupplierCreditNote.status == "posted",
            ),
            SupplierCreditNote,
            ctx,
            branch_id,
        )
    ).scalars().all()
    allocs = db.session.execute(
        _apply_branch_scope(
            select(PartyAdvanceAllocation).where(
                PartyAdvanceAllocation.organization_id == ctx.organization_id,
                PartyAdvanceAllocation.party_type == "supplier",
                PartyAdvanceAllocation.supplier_id == supplier_id,
            ),
            PartyAdvanceAllocation,
            ctx,
            branch_id,
        )
    ).scalars().all()

    inv_num_by_id = {i.id: i.invoice_number for i in invs}

    # Include party opening balance when org-wide or matching party's branch
    include_opening = branch_id is None or sup.branch_id is None or sup.branch_id == branch_id
    raw_opening = _signed_opening_balance("supplier", q4(sup.opening_balance), sup.opening_balance_type) if include_opening else ZERO
    opening_dt = sup.opening_balance_date or (sup.created_at.date() if sup.created_at else date.today())

    all_events: list[dict[str, Any]] = []
    for i in invs:
        all_events.append(
            {
                "sort_date": i.invoice_date,
                "sort_order": 1,
                "date": i.invoice_date.isoformat(),
                "type": "purchase_invoice",
                "number": i.invoice_number,
                "reference": i.supplier_bill_number or i.invoice_number,
                "particulars": f"Purchase Invoice {i.invoice_number}" + (f" ({i.supplier_bill_number})" if i.supplier_bill_number else ""),
                "payment_method": None,
                "invoice_id": str(i.id),
                "payment_id": None,
                "debit": ZERO,
                "credit": q4(i.total_amount),
                "status": i.status,
            }
        )
    for p in pays:
        linked_inv = inv_num_by_id.get(p.supplier_invoice_id) if p.supplier_invoice_id else None
        all_events.append(
            {
                "sort_date": p.payment_date,
                "sort_order": 2,
                "date": p.payment_date.isoformat(),
                "type": "advance_payment" if p.is_advance else "payment",
                "number": p.payment_number,
                "reference": p.reference_number or p.cheque_number or p.payment_number,
                "particulars": (
                    f"Advance Payment {p.payment_number}"
                    if p.is_advance
                    else f"Payment {p.payment_number}" + (f" against {linked_inv}" if linked_inv else "")
                ),
                "payment_method": p.payment_method,
                "invoice_id": str(p.supplier_invoice_id) if p.supplier_invoice_id else None,
                "payment_id": str(p.id),
                "debit": q4(p.amount),
                "credit": ZERO,
                "status": p.status,
            }
        )
    for c in cns:
        all_events.append(
            {
                "sort_date": c.credit_date,
                "sort_order": 3,
                "date": c.credit_date.isoformat(),
                "type": "credit_note",
                "number": c.credit_note_number,
                "reference": c.credit_note_number,
                "particulars": f"Credit Note {c.credit_note_number}" + (f" — {c.reason}" if c.reason else ""),
                "payment_method": None,
                "invoice_id": str(c.supplier_invoice_id) if c.supplier_invoice_id else None,
                "payment_id": None,
                "debit": q4(c.total_amount),
                "credit": ZERO,
                "status": c.status,
            }
        )
    all_events.sort(key=lambda e: (e["sort_date"], e["sort_order"], e["number"]))

    # Compute brought-forward balance before date_from
    brought_forward = raw_opening if (date_from is None or opening_dt < date_from) else ZERO
    period_lines: list[dict[str, Any]] = []

    for ev in all_events:
        if date_from is not None and ev["sort_date"] < date_from:
            brought_forward = q4(brought_forward + ev["credit"] - ev["debit"])
            continue
        if date_to is not None and ev["sort_date"] > date_to:
            continue
        period_lines.append(ev)

    # If opening balance falls inside the requested period [date_from, date_to], show it as opening entry
    statement_rows: list[dict[str, Any]] = []
    running = brought_forward
    if date_from is not None:
        statement_rows.append(
            {
                "date": date_from.isoformat(),
                "type": "brought_forward",
                "number": "B/F",
                "reference": "Opening",
                "particulars": "Balance Brought Forward",
                "payment_method": None,
                "invoice_id": None,
                "payment_id": None,
                "debit": str(abs(brought_forward)) if brought_forward < ZERO else "0.0000",
                "credit": str(brought_forward) if brought_forward > ZERO else "0.0000",
                "balance": str(running),
                "status": "posted",
            }
        )
    elif raw_opening != ZERO:
        statement_rows.append(
            {
                "date": opening_dt.isoformat(),
                "type": "opening_balance",
                "number": "OPENING",
                "reference": "Opening",
                "particulars": f"Opening Balance ({sup.opening_balance_type.title()})",
                "payment_method": None,
                "invoice_id": None,
                "payment_id": None,
                "debit": str(abs(raw_opening)) if raw_opening < ZERO else "0.0000",
                "credit": str(raw_opening) if raw_opening > ZERO else "0.0000",
                "balance": str(running),
                "status": "posted",
            }
        )

    period_debits = ZERO
    period_credits = ZERO
    for ev in period_lines:
        if date_from is not None and raw_opening != ZERO and opening_dt >= date_from and opening_dt <= (date_to or opening_dt):
            # Opening balance dated within period is folded once at start if not already included
            pass
        running = q4(running + ev["credit"] - ev["debit"])
        period_debits = q4(period_debits + ev["debit"])
        period_credits = q4(period_credits + ev["credit"])
        statement_rows.append(
            {
                "date": ev["date"],
                "type": ev["type"],
                "number": ev["number"],
                "reference": ev["reference"],
                "particulars": ev["particulars"],
                "payment_method": ev["payment_method"],
                "invoice_id": ev["invoice_id"],
                "payment_id": ev["payment_id"],
                "debit": str(ev["debit"]),
                "credit": str(ev["credit"]),
                "balance": str(running),
                "status": ev["status"],
            }
        )

    unallocated_advance = sum((q4(p.unallocated_amount) for p in pays if p.is_advance), ZERO)
    total_invoiced = sum((q4(i.total_amount) for i in invs), ZERO)
    total_paid = sum((q4(p.amount) for p in pays), ZERO)
    total_cns = sum((q4(c.total_amount) for c in cns), ZERO)
    overall_outstanding = q4(raw_opening + total_invoiced - total_paid - total_cns)

    return {
        "party_type": "supplier",
        "supplier": sup.to_dict(),
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "opening_balance": str(raw_opening),
        "brought_forward": str(brought_forward),
        "period_debits": str(period_debits),
        "period_credits": str(period_credits),
        "closing_balance": str(running),
        "total_invoiced": str(total_invoiced),
        "total_paid": str(total_paid),
        "total_credit_notes": str(total_cns),
        "advance_balance": str(unallocated_advance),
        "outstanding_balance": str(overall_outstanding),
        "balance_side": "payable" if overall_outstanding > ZERO else ("advance" if overall_outstanding < ZERO else "settled"),
        "statement_lines": statement_rows,
        "advance_allocations": [a.to_dict() for a in allocs],
        "open_invoices": [i.to_dict() for i in invs if q4(i.balance_due) > ZERO],
        "unallocated_advances": [p.to_dict() for p in pays if p.is_advance and q4(p.unallocated_amount) > ZERO],
    }


def get_customer_khata_statement(
    ctx: AuthContext,
    customer_id: UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    branch_id: UUID | None = None,
) -> dict[str, Any]:
    """Build complete Customer Khata statement with opening/brought-forward & running Dr/Cr balances."""
    cust = db.session.execute(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if cust is None:
        raise AccountingError("CUSTOMER_NOT_FOUND", "Customer not found.", 404)

    invs = db.session.execute(
        _apply_branch_scope(
            select(CustomerInvoice).where(
                CustomerInvoice.organization_id == ctx.organization_id,
                CustomerInvoice.customer_id == customer_id,
                CustomerInvoice.status.notin_(("draft", "cancelled")),
            ),
            CustomerInvoice,
            ctx,
            branch_id,
        )
    ).scalars().all()
    pays = db.session.execute(
        _apply_branch_scope(
            select(CustomerPayment).where(
                CustomerPayment.organization_id == ctx.organization_id,
                CustomerPayment.customer_id == customer_id,
                CustomerPayment.status == "completed",
            ),
            CustomerPayment,
            ctx,
            branch_id,
        )
    ).scalars().all()
    cns = db.session.execute(
        _apply_branch_scope(
            select(CustomerCreditNote).where(
                CustomerCreditNote.organization_id == ctx.organization_id,
                CustomerCreditNote.customer_id == customer_id,
                CustomerCreditNote.status == "posted",
            ),
            CustomerCreditNote,
            ctx,
            branch_id,
        )
    ).scalars().all()
    allocs = db.session.execute(
        _apply_branch_scope(
            select(PartyAdvanceAllocation).where(
                PartyAdvanceAllocation.organization_id == ctx.organization_id,
                PartyAdvanceAllocation.party_type == "customer",
                PartyAdvanceAllocation.customer_id == customer_id,
            ),
            PartyAdvanceAllocation,
            ctx,
            branch_id,
        )
    ).scalars().all()

    inv_num_by_id = {i.id: i.invoice_number for i in invs}
    include_opening = branch_id is None or cust.branch_id is None or cust.branch_id == branch_id
    raw_opening = _signed_opening_balance("customer", q4(cust.opening_balance), cust.opening_balance_type) if include_opening else ZERO
    opening_dt = cust.opening_balance_date or (cust.created_at.date() if cust.created_at else date.today())

    all_events: list[dict[str, Any]] = []
    for i in invs:
        all_events.append(
            {
                "sort_date": i.invoice_date,
                "sort_order": 1,
                "date": i.invoice_date.isoformat(),
                "type": "sales_invoice",
                "number": i.invoice_number,
                "reference": i.invoice_number,
                "particulars": f"Sales Invoice {i.invoice_number}",
                "payment_method": None,
                "invoice_id": str(i.id),
                "payment_id": None,
                "debit": q4(i.total_amount),
                "credit": ZERO,
                "status": i.status,
            }
        )
    for p in pays:
        linked_inv = inv_num_by_id.get(p.customer_invoice_id) if p.customer_invoice_id else None
        all_events.append(
            {
                "sort_date": p.payment_date,
                "sort_order": 2,
                "date": p.payment_date.isoformat(),
                "type": "advance_receipt" if p.is_advance else "receipt",
                "number": p.receipt_number,
                "reference": p.reference_number or p.cheque_number or p.receipt_number,
                "particulars": (
                    f"Customer Advance {p.receipt_number}"
                    if p.is_advance
                    else f"Receipt {p.receipt_number}" + (f" against {linked_inv}" if linked_inv else "")
                ),
                "payment_method": p.payment_method,
                "invoice_id": str(p.customer_invoice_id) if p.customer_invoice_id else None,
                "payment_id": str(p.id),
                "debit": ZERO,
                "credit": q4(p.amount),
                "status": p.status,
            }
        )
    for c in cns:
        all_events.append(
            {
                "sort_date": c.credit_date,
                "sort_order": 3,
                "date": c.credit_date.isoformat(),
                "type": "credit_note",
                "number": c.credit_note_number,
                "reference": c.credit_note_number,
                "particulars": f"Credit Note {c.credit_note_number}" + (f" — {c.reason}" if c.reason else ""),
                "payment_method": None,
                "invoice_id": str(c.customer_invoice_id) if c.customer_invoice_id else None,
                "payment_id": None,
                "debit": ZERO,
                "credit": q4(c.total_amount),
                "status": c.status,
            }
        )
    all_events.sort(key=lambda e: (e["sort_date"], e["sort_order"], e["number"]))

    brought_forward = raw_opening if (date_from is None or opening_dt < date_from) else ZERO
    period_lines: list[dict[str, Any]] = []
    for ev in all_events:
        if date_from is not None and ev["sort_date"] < date_from:
            brought_forward = q4(brought_forward + ev["debit"] - ev["credit"])
            continue
        if date_to is not None and ev["sort_date"] > date_to:
            continue
        period_lines.append(ev)

    statement_rows: list[dict[str, Any]] = []
    running = brought_forward
    if date_from is not None:
        statement_rows.append(
            {
                "date": date_from.isoformat(),
                "type": "brought_forward",
                "number": "B/F",
                "reference": "Opening",
                "particulars": "Balance Brought Forward",
                "payment_method": None,
                "invoice_id": None,
                "payment_id": None,
                "debit": str(brought_forward) if brought_forward > ZERO else "0.0000",
                "credit": str(abs(brought_forward)) if brought_forward < ZERO else "0.0000",
                "balance": str(running),
                "status": "posted",
            }
        )
    elif raw_opening != ZERO:
        statement_rows.append(
            {
                "date": opening_dt.isoformat(),
                "type": "opening_balance",
                "number": "OPENING",
                "reference": "Opening",
                "particulars": f"Opening Balance ({cust.opening_balance_type.title()})",
                "payment_method": None,
                "invoice_id": None,
                "payment_id": None,
                "debit": str(raw_opening) if raw_opening > ZERO else "0.0000",
                "credit": str(abs(raw_opening)) if raw_opening < ZERO else "0.0000",
                "balance": str(running),
                "status": "posted",
            }
        )

    period_debits = ZERO
    period_credits = ZERO
    for ev in period_lines:
        running = q4(running + ev["debit"] - ev["credit"])
        period_debits = q4(period_debits + ev["debit"])
        period_credits = q4(period_credits + ev["credit"])
        statement_rows.append(
            {
                "date": ev["date"],
                "type": ev["type"],
                "number": ev["number"],
                "reference": ev["reference"],
                "particulars": ev["particulars"],
                "payment_method": ev["payment_method"],
                "invoice_id": ev["invoice_id"],
                "payment_id": ev["payment_id"],
                "debit": str(ev["debit"]),
                "credit": str(ev["credit"]),
                "balance": str(running),
                "status": ev["status"],
            }
        )

    unallocated_advance = sum((q4(p.unallocated_amount) for p in pays if p.is_advance), ZERO)
    total_invoiced = sum((q4(i.total_amount) for i in invs), ZERO)
    total_received = sum((q4(p.amount) for p in pays), ZERO)
    total_cns = sum((q4(c.total_amount) for c in cns), ZERO)
    overall_outstanding = q4(raw_opening + total_invoiced - total_received - total_cns)

    return {
        "party_type": "customer",
        "customer": cust.to_dict(),
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "opening_balance": str(raw_opening),
        "brought_forward": str(brought_forward),
        "period_debits": str(period_debits),
        "period_credits": str(period_credits),
        "closing_balance": str(running),
        "total_invoiced": str(total_invoiced),
        "total_received": str(total_received),
        "total_credit_notes": str(total_cns),
        "advance_balance": str(unallocated_advance),
        "outstanding_balance": str(overall_outstanding),
        "balance_side": "receivable" if overall_outstanding > ZERO else ("advance" if overall_outstanding < ZERO else "settled"),
        "statement_lines": statement_rows,
        "advance_allocations": [a.to_dict() for a in allocs],
        "open_invoices": [i.to_dict() for i in invs if q4(i.balance_due) > ZERO],
        "unallocated_advances": [p.to_dict() for p in pays if p.is_advance and q4(p.unallocated_amount) > ZERO],
    }


def get_supplier_khata_directory(
    ctx: AuthContext,
    *,
    branch_id: UUID | None = None,
    q: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Return party-wise Supplier Khata directory with aggregate KPIs."""
    if branch_id is not None:
        _check_branch_access(ctx, branch_id)
    stmt = select(Supplier).where(Supplier.organization_id == ctx.organization_id).order_by(Supplier.company_name.asc())
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (Supplier.company_name.ilike(like))
            | (Supplier.supplier_code.ilike(like))
            | (Supplier.phone.ilike(like))
        )
    suppliers = db.session.execute(stmt).scalars().all()

    rows = []
    tot_payable = ZERO
    tot_advance = ZERO
    tot_invoiced = ZERO
    tot_paid = ZERO

    for s in suppliers:
        st = get_supplier_khata_statement(ctx, s.id, branch_id=branch_id)
        bal = q4(st["outstanding_balance"])
        adv = q4(st["advance_balance"])
        side = st["balance_side"]
        if status and status != "all" and side != status:
            continue
        last_dt = st["statement_lines"][-1]["date"] if st["statement_lines"] else None
        rows.append(
            {
                "id": str(s.id),
                "supplier_code": s.supplier_code,
                "company_name": s.company_name,
                "phone": s.phone,
                "city": s.city,
                "is_active": s.is_active,
                "opening_balance": st["opening_balance"],
                "total_invoiced": st["total_invoiced"],
                "total_paid": st["total_paid"],
                "total_credit_notes": st["total_credit_notes"],
                "advance_balance": st["advance_balance"],
                "outstanding_balance": st["outstanding_balance"],
                "balance_side": side,
                "last_transaction_date": last_dt,
            }
        )
        if bal > ZERO:
            tot_payable = q4(tot_payable + bal)
        tot_advance = q4(tot_advance + adv)
        tot_invoiced = q4(tot_invoiced + q4(st["total_invoiced"]))
        tot_paid = q4(tot_paid + q4(st["total_paid"]))

    return {
        "summary": {
            "supplier_count": len(rows),
            "total_payable": str(tot_payable),
            "total_unallocated_advance": str(tot_advance),
            "total_invoiced": str(tot_invoiced),
            "total_paid": str(tot_paid),
        },
        "suppliers": rows,
    }


def get_customer_khata_directory(
    ctx: AuthContext,
    *,
    branch_id: UUID | None = None,
    q: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Return party-wise Customer Khata directory with aggregate KPIs."""
    if branch_id is not None:
        _check_branch_access(ctx, branch_id)
    stmt = select(Customer).where(Customer.organization_id == ctx.organization_id).order_by(Customer.business_name.asc())
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (Customer.business_name.ilike(like))
            | (Customer.customer_code.ilike(like))
            | (Customer.phone.ilike(like))
        )
    customers = db.session.execute(stmt).scalars().all()

    rows = []
    tot_receivable = ZERO
    tot_advance = ZERO
    tot_invoiced = ZERO
    tot_received = ZERO

    for c in customers:
        st = get_customer_khata_statement(ctx, c.id, branch_id=branch_id)
        bal = q4(st["outstanding_balance"])
        adv = q4(st["advance_balance"])
        side = st["balance_side"]
        if status and status != "all" and side != status:
            continue
        last_dt = st["statement_lines"][-1]["date"] if st["statement_lines"] else None
        rows.append(
            {
                "id": str(c.id),
                "customer_code": c.customer_code,
                "business_name": c.business_name,
                "phone": c.phone,
                "city": c.city,
                "is_active": c.is_active,
                "opening_balance": st["opening_balance"],
                "total_invoiced": st["total_invoiced"],
                "total_received": st["total_received"],
                "total_credit_notes": st["total_credit_notes"],
                "advance_balance": st["advance_balance"],
                "outstanding_balance": st["outstanding_balance"],
                "balance_side": side,
                "last_transaction_date": last_dt,
            }
        )
        if bal > ZERO:
            tot_receivable = q4(tot_receivable + bal)
        tot_advance = q4(tot_advance + adv)
        tot_invoiced = q4(tot_invoiced + q4(st["total_invoiced"]))
        tot_received = q4(tot_received + q4(st["total_received"]))

    return {
        "summary": {
            "customer_count": len(rows),
            "total_receivable": str(tot_receivable),
            "total_unallocated_advance": str(tot_advance),
            "total_invoiced": str(tot_invoiced),
            "total_received": str(tot_received),
        },
        "customers": rows,
    }


def reconcile_party_khata_with_gl(
    ctx: AuthContext,
    *,
    party_type: str,
    party_id: UUID,
    branch_id: UUID | None = None,
) -> dict[str, Any]:
    """Compare Khata net outstanding balance against posted General Ledger AP/AR party lines."""
    if party_type == "supplier":
        st = get_supplier_khata_statement(ctx, party_id, branch_id=branch_id)
        control_acc = get_mapped_account(ctx.organization_id, "accounts_payable")
    elif party_type == "customer":
        st = get_customer_khata_statement(ctx, party_id, branch_id=branch_id)
        control_acc = get_mapped_account(ctx.organization_id, "accounts_receivable")
    else:
        raise AccountingError("INVALID_PARTY_TYPE", "party_type must be 'supplier' or 'customer'.", 400)

    khata_balance = q4(st["outstanding_balance"])

    gl_stmt = (
        select(
            func.coalesce(func.sum(JournalEntryLine.debit_amount), ZERO),
            func.coalesce(func.sum(JournalEntryLine.credit_amount), ZERO),
        )
        .join(
            JournalEntry,
            (JournalEntry.id == JournalEntryLine.journal_entry_id)
            & (JournalEntry.organization_id == JournalEntryLine.organization_id),
        )
        .where(
            JournalEntryLine.organization_id == ctx.organization_id,
            JournalEntryLine.account_id == control_acc.id,
            JournalEntryLine.party_type == party_type,
            JournalEntryLine.party_id == party_id,
            JournalEntry.status.in_(("posted", "reversed")),
        )
    )
    if branch_id is not None:
        gl_stmt = gl_stmt.where(JournalEntryLine.branch_id == branch_id)

    dr_sum, cr_sum = db.session.execute(gl_stmt).one()
    dr_sum, cr_sum = q4(dr_sum), q4(cr_sum)
    gl_balance = q4(cr_sum - dr_sum) if party_type == "supplier" else q4(dr_sum - cr_sum)
    diff = q4(khata_balance - gl_balance)

    return {
        "party_type": party_type,
        "party_id": str(party_id),
        "control_account": f"{control_acc.code} - {control_acc.name}",
        "khata_balance": str(khata_balance),
        "gl_balance": str(gl_balance),
        "difference": str(diff),
        "is_reconciled": diff == ZERO,
    }
