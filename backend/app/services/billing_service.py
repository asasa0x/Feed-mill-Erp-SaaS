from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import secrets
from uuid import UUID

from sqlalchemy import func, select

from app.extensions import db
from app.models.accounting import AccountingMapping, ChartOfAccount
from app.models.entities import Organization, Subscription
from app.models.saas import (
    PaymentTransaction,
    PaymentWebhookEvent,
    PlatformSetting,
    SubscriptionInvoice,
    SubscriptionPlan,
)
from app.security.rbac import AuthContext
from app.services.accounting_service import ZERO, AccountingError, create_journal_entry, q4
from app.services.audit_service import record_audit_event
from app.services.payment_gateway import PaymentGatewayError, get_payment_provider
from app.services.subscription_service import (
    SubscriptionError,
    get_or_lock_subscription,
    record_subscription_history,
    send_platform_notification,
)


def _next_saas_number(prefix: str, model_cls, col, org_id: UUID) -> str:
    cnt = int(
        db.session.execute(
            select(func.count(model_cls.id)).where(model_cls.organization_id == org_id)
        ).scalar_one()
        or 0
    ) + 1
    org_tag = str(org_id).replace("-", "")[:6].upper()
    while True:
        cand = f"{prefix}-{date.today().strftime('%Y%m')}-{org_tag}-{cnt:04d}"
        exists = db.session.execute(
            select(model_cls.id).where(model_cls.organization_id == org_id, col == cand)
        ).scalar_one_or_none()
        if exists is None:
            return cand
        cnt += 1


def _billing_tax_rate() -> Decimal:
    setting = db.session.execute(
        select(PlatformSetting).where(PlatformSetting.key == "billing_defaults")
    ).scalar_one_or_none()
    if setting and isinstance(setting.value, dict):
        return q4(setting.value.get("tax_rate_percent", 0))
    return ZERO


def _try_post_subscription_gl(
    *,
    ctx: AuthContext | None,
    org_id: UUID,
    actor_user_id: UUID | None,
    source_type: str,
    source_id: UUID,
    entry_date: date,
    description: str,
    reference_number: str,
    amount: Decimal,
    is_payment: bool,
) -> UUID | None:
    """Posts SaaS subscription invoice/payment to Phase 5 Double-Entry GL when the org has COA configured."""
    if amount <= ZERO or actor_user_id is None:
        return None
    # Resolve accounts safely; if the tenant hasn't initialized Phase 5 COA yet, do not crash billing
    ap_map = db.session.execute(
        select(AccountingMapping).where(
            AccountingMapping.organization_id == org_id,
            AccountingMapping.mapping_key == "accounts_payable",
            AccountingMapping.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if ap_map is None:
        return None

    if not is_payment:
        exp_acc = db.session.execute(
            select(ChartOfAccount).where(
                ChartOfAccount.organization_id == org_id,
                ChartOfAccount.category == "expenses",
                ChartOfAccount.is_active.is_(True),
            ).order_by(ChartOfAccount.code.desc())
        ).scalars().first()
        if exp_acc is None:
            return None
        lines = [
            {"account_id": exp_acc.id, "description": description, "debit_amount": amount, "credit_amount": ZERO},
            {"account_id": ap_map.account_id, "description": f"SaaS Subscription Payable {reference_number}", "debit_amount": ZERO, "credit_amount": amount},
        ]
    else:
        bank_map = db.session.execute(
            select(AccountingMapping).where(
                AccountingMapping.organization_id == org_id,
                AccountingMapping.mapping_key.in_(["default_bank", "default_cash"]),
                AccountingMapping.is_active.is_(True),
            )
        ).scalars().first()
        if bank_map is None:
            return None
        lines = [
            {"account_id": ap_map.account_id, "description": f"SaaS Subscription Settlement {reference_number}", "debit_amount": amount, "credit_amount": ZERO},
            {"account_id": bank_map.account_id, "description": description, "debit_amount": ZERO, "credit_amount": amount},
        ]

    # Build a minimal AuthContext if triggered from webhook without an interactive user session
    effective_ctx = ctx or AuthContext(
        user_id=actor_user_id,
        auth_user_id=actor_user_id,
        organization_id=org_id,
        role_id=actor_user_id,
        role_code="system",
        role_name="System Billing",
        module="admin",
        scope_level="organization",
        district_id=None,
        branch_ids=(),
        permissions=frozenset(),
        email="billing@system.local",
        full_name="System Billing",
        token_jti=None,
        token_exp=None,
        raw_token="",
    )
    try:
        je = create_journal_entry(
            effective_ctx,
            entry_date=entry_date,
            description=description,
            lines=lines,
            branch_id=None,
            reference_number=reference_number,
            source_type=source_type,
            source_id=source_id,
            auto_post=True,
        )
        return je.id
    except AccountingError:
        return None


def generate_subscription_invoice(
    *,
    ctx: AuthContext | None,
    org_id: UUID,
    sub: Subscription,
    plan: SubscriptionPlan,
    billing_cycle: str,
    discount_amount: Decimal = ZERO,
    notes: str | None = None,
    idempotency_key: str | None = None,
) -> SubscriptionInvoice:
    if idempotency_key:
        dup = db.session.execute(
            select(SubscriptionInvoice).where(
                SubscriptionInvoice.organization_id == org_id,
                SubscriptionInvoice.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if dup is not None:
            return dup

    subtotal = q4(plan.yearly_price if billing_cycle == "yearly" else plan.monthly_price)
    disc = min(q4(discount_amount), subtotal)
    taxable = q4(subtotal - disc)
    tax_pct = _billing_tax_rate()
    tax_amt = q4(taxable * tax_pct / Decimal("100"))
    total = q4(taxable + tax_amt)

    today = date.today()
    period_days = 365 if billing_cycle == "yearly" else 30
    inv = SubscriptionInvoice(
        organization_id=org_id,
        subscription_id=sub.id,
        invoice_number=_next_saas_number("SAAS-INV", SubscriptionInvoice, SubscriptionInvoice.invoice_number, org_id),
        invoice_date=today,
        due_date=today + timedelta(days=max(1, plan.grace_period_days)),
        billing_period_start=today,
        billing_period_end=today + timedelta(days=period_days),
        plan_code=plan.code,
        plan_name_snapshot=plan.name,
        billing_cycle=billing_cycle,
        currency=plan.currency,
        subtotal=subtotal,
        discount_amount=disc,
        tax_rate_percent=tax_pct,
        tax_amount=tax_amt,
        total_amount=total,
        paid_amount=ZERO,
        balance_due=total,
        status="paid" if total == ZERO else "unpaid",
        idempotency_key=idempotency_key,
        notes=notes,
    )
    db.session.add(inv)
    db.session.flush()

    org = db.session.execute(select(Organization).where(Organization.id == org_id)).scalar_one_or_none()
    actor_id = ctx.user_id if ctx else (org.owner_user_id if org else None)
    if total > ZERO:
        je_id = _try_post_subscription_gl(
            ctx=ctx,
            org_id=org_id,
            actor_user_id=actor_id,
            source_type="subscription_invoice",
            source_id=inv.id,
            entry_date=inv.invoice_date,
            description=f"SaaS Subscription Invoice {inv.invoice_number} ({plan.name} - {billing_cycle})",
            reference_number=inv.invoice_number,
            amount=total,
            is_payment=False,
        )
        inv.journal_entry_id = je_id
        db.session.flush()
    return inv


def create_payment_checkout(
    ctx: AuthContext,
    *,
    invoice_id: UUID,
    provider_name: str | None = None,
    idempotency_key: str | None = None,
) -> tuple[PaymentTransaction, str]:
    if idempotency_key:
        existing = db.session.execute(
            select(PaymentTransaction).where(
                PaymentTransaction.organization_id == ctx.organization_id,
                PaymentTransaction.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing, f"/admin/billing/invoices?checkout_session={existing.checkout_session_id}"

    inv = db.session.execute(
        select(SubscriptionInvoice).where(
            SubscriptionInvoice.id == invoice_id,
            SubscriptionInvoice.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise SubscriptionError("INVOICE_NOT_FOUND", "Subscription invoice not found.", 404)
    if inv.status == "paid" or q4(inv.balance_due) <= ZERO:
        raise SubscriptionError("INVOICE_ALREADY_PAID", "Subscription invoice is already paid.", 409)

    sub, _ = get_or_lock_subscription(ctx.organization_id, for_update=False)
    provider = get_payment_provider(provider_name)
    checkout = provider.create_checkout_session(
        invoice_number=inv.invoice_number,
        amount=q4(inv.balance_due),
        currency=inv.currency,
        customer_email=sub.billing_email,
    )

    tx = PaymentTransaction(
        organization_id=ctx.organization_id,
        subscription_id=sub.id,
        subscription_invoice_id=inv.id,
        provider=checkout.provider,
        provider_mode=checkout.provider_mode,
        checkout_session_id=checkout.checkout_session_id,
        amount=q4(inv.balance_due),
        currency=inv.currency,
        status="checkout_created",
        idempotency_key=idempotency_key,
        metadata_json={"invoice_number": inv.invoice_number},
    )
    db.session.add(tx)
    db.session.flush()
    return tx, checkout.checkout_url


def apply_verified_payment_outcome(
    *,
    ctx: AuthContext | None,
    tx: PaymentTransaction,
    outcome: str,
    provider_payment_id: str | None = None,
    payment_method_summary: str | None = None,
    failure_reason: str | None = None,
) -> PaymentTransaction:
    if tx.status in ("succeeded", "refunded"):
        return tx  # Idempotent: never double-reconcile or double-post GL!

    sub, plan = get_or_lock_subscription(tx.organization_id, for_update=True)
    inv = (
        db.session.execute(
            select(SubscriptionInvoice)
            .where(SubscriptionInvoice.id == tx.subscription_invoice_id)
            .with_for_update()
        ).scalar_one_or_none()
        if tx.subscription_invoice_id
        else None
    )
    now = datetime.now(timezone.utc)
    org = db.session.execute(select(Organization).where(Organization.id == tx.organization_id)).scalar_one_or_none()
    actor_id = ctx.user_id if ctx else (org.owner_user_id if org else None)

    if outcome == "succeeded":
        tx.status = "succeeded"
        tx.provider_payment_id = provider_payment_id or tx.provider_payment_id
        tx.payment_method_summary = payment_method_summary or "Verified Provider Payment"
        tx.receipt_number = tx.receipt_number or _next_saas_number("SAAS-RCPT", PaymentTransaction, PaymentTransaction.receipt_number, tx.organization_id)
        tx.verified_at = now

        if inv is not None:
            inv.paid_amount = q4(q4(inv.paid_amount) + q4(tx.amount))
            inv.balance_due = max(ZERO, q4(q4(inv.total_amount) - q4(inv.paid_amount)))
            if inv.balance_due == ZERO:
                inv.status = "paid"

        old_status = sub.status
        period_days = 365 if sub.billing_cycle == "yearly" else 30
        sub.status = "active"
        sub.grace_period_ends_at = None
        sub.current_period_start = now
        sub.current_period_end = now + timedelta(days=period_days)
        sub.next_billing_date = sub.current_period_end

        je_id = _try_post_subscription_gl(
            ctx=ctx,
            org_id=tx.organization_id,
            actor_user_id=actor_id,
            source_type="subscription_payment",
            source_id=tx.id,
            entry_date=now.date(),
            description=f"SaaS Subscription Payment {tx.receipt_number}",
            reference_number=tx.receipt_number,
            amount=q4(tx.amount),
            is_payment=True,
        )
        tx.journal_entry_id = je_id

        record_subscription_history(
            organization_id=tx.organization_id,
            subscription_id=sub.id,
            event_type="activated" if old_status != "active" else "renewed",
            old_plan_code=sub.plan_code,
            new_plan_code=sub.plan_code,
            old_status=old_status,
            new_status="active",
            billing_cycle=sub.billing_cycle,
            actor_user_id=actor_id,
            reason=f"Verified payment {tx.receipt_number}",
        )
        send_platform_notification(
            organization_id=tx.organization_id,
            event_type="payment_successful",
            title=f"Payment Verified — Receipt {tx.receipt_number}",
            message=f"Payment of {tx.currency} {tx.amount} has been verified and your '{sub.plan_code}' subscription is active.",
            recipient_email=sub.billing_email,
            metadata={"receipt_number": tx.receipt_number, "amount": str(tx.amount)},
        )
        if actor_id:
            record_audit_event(
                organization_id=tx.organization_id,
                actor_user_id=actor_id,
                action="billing.payment_verified",
                resource_type="payment_transaction",
                resource_id=tx.id,
                details={"receipt_number": tx.receipt_number, "amount": str(tx.amount), "provider": tx.provider},
            )
    else:
        tx.status = "failed"
        tx.failure_reason = failure_reason or "Payment verification failed."
        old_status = sub.status
        grace_days = plan.grace_period_days if plan else 7
        sub.status = "past_due"
        sub.grace_period_ends_at = now + timedelta(days=grace_days)
        if inv is not None and inv.status == "unpaid":
            inv.status = "past_due"

        record_subscription_history(
            organization_id=tx.organization_id,
            subscription_id=sub.id,
            event_type="past_due",
            old_plan_code=sub.plan_code,
            new_plan_code=sub.plan_code,
            old_status=old_status,
            new_status="past_due",
            billing_cycle=sub.billing_cycle,
            actor_user_id=actor_id,
            reason=tx.failure_reason,
        )
        send_platform_notification(
            organization_id=tx.organization_id,
            event_type="payment_failed",
            title="Subscription Payment Failed — Grace Period Active",
            message=f"Payment failed ({tx.failure_reason}). Your data remains safe during the {grace_days}-day grace period.",
            recipient_email=sub.billing_email,
            metadata={"grace_period_ends_at": sub.grace_period_ends_at.isoformat()},
        )
    db.session.flush()
    return tx


def refund_payment_transaction(ctx: AuthContext, tx: PaymentTransaction, amount: Decimal | None, reason: str) -> PaymentTransaction:
    if tx.status != "succeeded":
        raise SubscriptionError("PAYMENT_NOT_REFUNDABLE", "Only succeeded payments can be refunded.", 400)
    refund_amt = q4(amount) if amount is not None else q4(tx.amount)
    if refund_amt > q4(tx.amount):
        raise SubscriptionError("REFUND_EXCEEDS_PAYMENT", "Refund amount exceeds original payment amount.", 400)

    provider = get_payment_provider(tx.provider)
    res = provider.refund_payment(
        provider_payment_id=tx.provider_payment_id or str(tx.id),
        amount=refund_amt,
        reason=reason,
    )
    tx.status = "refunded"
    tx.provider_refund_id = res.provider_refund_id
    tx.refund_amount = refund_amt
    tx.refunded_at = datetime.now(timezone.utc)
    if tx.subscription_invoice_id:
        inv = db.session.execute(select(SubscriptionInvoice).where(SubscriptionInvoice.id == tx.subscription_invoice_id)).scalar_one_or_none()
        if inv is not None:
            inv.status = "refunded"
            inv.balance_due = q4(inv.total_amount)
    record_audit_event(
        organization_id=tx.organization_id,
        actor_user_id=ctx.user_id,
        action="billing.payment_refunded",
        resource_type="payment_transaction",
        resource_id=tx.id,
        details={"refund_amount": str(refund_amt), "reason": reason, "provider_refund_id": res.provider_refund_id},
    )
    db.session.flush()
    return tx


def process_webhook_event(provider_name: str, raw_body: bytes, signature_header: str | None) -> tuple[dict, int]:
    provider = get_payment_provider(provider_name)
    sig_ok = provider.verify_webhook_signature(raw_body, signature_header)
    payload_hash = hashlib.sha256(raw_body).hexdigest()

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {"error": {"code": "INVALID_WEBHOOK_JSON", "message": "Malformed webhook JSON body."}}, 400

    event_id = str(payload.get("event_id") or "")
    event_type = str(payload.get("event_type") or "")
    if not event_id or not event_type:
        return {"error": {"code": "MISSING_WEBHOOK_FIELDS", "message": "event_id and event_type are required."}}, 400

    if not sig_ok:
        return {"error": {"code": "INVALID_WEBHOOK_SIGNATURE", "message": "Webhook cryptographic signature verification failed."}}, 401

    existing = db.session.execute(
        select(PaymentWebhookEvent).where(
            PaymentWebhookEvent.provider == provider.name,
            PaymentWebhookEvent.event_id == event_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {"status": "duplicate_ignored", "event_id": event_id}, 200

    ev = PaymentWebhookEvent(
        provider=provider.name,
        event_id=event_id,
        event_type=event_type,
        signature_valid=True,
        payload_hash=payload_hash,
        processing_status="received",
    )
    db.session.add(ev)
    db.session.flush()

    checkout_session_id = payload.get("checkout_session_id")
    tx = (
        db.session.execute(
            select(PaymentTransaction).where(PaymentTransaction.checkout_session_id == checkout_session_id)
        ).scalar_one_or_none()
        if checkout_session_id
        else None
    )
    if tx is None:
        ev.processing_status = "ignored"
        ev.error_message = "No matching payment transaction for checkout_session_id."
        ev.processed_at = datetime.now(timezone.utc)
        db.session.commit()
        return {"status": "ignored", "event_id": event_id}, 200

    ev.organization_id = tx.organization_id
    ev.payment_transaction_id = tx.id

    if event_type == "payment.succeeded":
        apply_verified_payment_outcome(
            ctx=None,
            tx=tx,
            outcome="succeeded",
            provider_payment_id=payload.get("provider_payment_id"),
            payment_method_summary=payload.get("payment_method_summary") or f"{provider.name} Webhook Verified",
        )
    elif event_type == "payment.failed":
        apply_verified_payment_outcome(
            ctx=None,
            tx=tx,
            outcome="failed",
            failure_reason=payload.get("failure_reason") or "Payment failed via provider webhook.",
        )

    ev.processing_status = "processed"
    ev.processed_at = datetime.now(timezone.utc)
    db.session.commit()
    return {"status": "processed", "event_id": event_id, "payment_status": tx.status}, 200
