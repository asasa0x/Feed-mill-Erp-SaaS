from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from flask import Blueprint, Response, current_app, g, jsonify, request
from sqlalchemy import select

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Organization
from app.models.saas import (
    PaymentTransaction,
    PlatformNotification,
    SubscriptionHistory,
    SubscriptionInvoice,
    SubscriptionPlan,
)
from app.schemas.saas import (
    BillingProfileUpdateSchema,
    CancelSubscriptionSchema,
    ChangeSubscriptionPlanSchema,
    CreateCheckoutSchema,
    RefundPaymentSchema,
    VerifyPaymentSchema,
)
from app.security.rbac import AuthContext, require_any_permission, require_auth
from app.security.rls import activate_system_bootstrap
from app.services.billing_service import (
    apply_verified_payment_outcome,
    create_payment_checkout,
    generate_subscription_invoice,
    process_webhook_event,
    refund_payment_transaction,
)
from app.services.payment_gateway import PaymentGatewayError, get_payment_provider
from app.services.pdf_service import generate_styled_invoice_pdf
from app.services.subscription_service import (
    SubscriptionError,
    apply_plan_change,
    compute_live_usage,
    get_or_lock_subscription,
    record_subscription_history,
    send_platform_notification,
)

saas_bp = Blueprint("saas", __name__, url_prefix="/api/v1/saas")


@saas_bp.get("/plans")
@require_auth
def list_plans():
    rows = db.session.execute(
        select(SubscriptionPlan)
        .where(SubscriptionPlan.is_active.is_(True), SubscriptionPlan.is_public.is_(True))
        .order_by(SubscriptionPlan.sort_order.asc(), SubscriptionPlan.monthly_price.asc())
    ).scalars().all()
    return jsonify({"plans": [p.to_dict() for p in rows]}), 200


@saas_bp.get("/subscription")
@require_any_permission("subscription.view", "accountant.billing.view")
def get_current_subscription():
    ctx: AuthContext = g.auth
    try:
        sub, plan = get_or_lock_subscription(ctx.organization_id, for_update=False)
        usage = compute_live_usage(ctx.organization_id)
    except SubscriptionError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({
        "subscription": sub.to_dict(plan=plan.to_dict() if plan else None),
        "usage": usage,
        "payment_provider": {
            "active_provider": current_app.config.get("PAYMENT_PROVIDER", "sandbox"),
            "mode": "sandbox" if current_app.config.get("PAYMENT_PROVIDER", "sandbox") == "sandbox" else "live",
        },
    }), 200


@saas_bp.get("/usage")
@require_any_permission("usage.view", "subscription.view", "accountant.billing.view")
def get_usage():
    ctx: AuthContext = g.auth
    try:
        usage = compute_live_usage(ctx.organization_id)
    except SubscriptionError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"usage": usage}), 200


@saas_bp.get("/history")
@require_any_permission("subscription.view", "accountant.billing.view")
def list_subscription_history():
    ctx: AuthContext = g.auth
    rows = db.session.execute(
        select(SubscriptionHistory)
        .where(SubscriptionHistory.organization_id == ctx.organization_id)
        .order_by(SubscriptionHistory.created_at.desc())
        .limit(100)
    ).scalars().all()
    return jsonify({"history": [r.to_dict() for r in rows]}), 200


@saas_bp.post("/subscription/change-plan")
@require_any_permission("subscription.manage")
def change_subscription_plan():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(ChangeSubscriptionPlanSchema)
    if err:
        return err
    plan = db.session.execute(
        select(SubscriptionPlan).where(
            SubscriptionPlan.code == payload.plan_code.strip().lower(),
            SubscriptionPlan.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if plan is None:
        return api_error("PLAN_NOT_FOUND", f"Active plan '{payload.plan_code}' not found.", 404)

    try:
        sub, event_type = apply_plan_change(
            org_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            new_plan=plan,
            billing_cycle=payload.billing_cycle,
            reason=payload.reason,
        )
        inv = None
        if payload.generate_invoice:
            inv = generate_subscription_invoice(
                ctx=ctx,
                org_id=ctx.organization_id,
                sub=sub,
                plan=plan,
                billing_cycle=payload.billing_cycle,
                discount_amount=payload.discount_amount,
                notes=f"Subscription {event_type} to {plan.name}",
            )
        db.session.commit()
    except SubscriptionError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({
        "event_type": event_type,
        "subscription": sub.to_dict(plan=plan.to_dict()),
        "invoice": inv.to_dict() if inv else None,
    }), 200


@saas_bp.post("/subscription/renew")
@require_any_permission("subscription.manage")
def renew_subscription():
    ctx: AuthContext = g.auth
    try:
        sub, plan = get_or_lock_subscription(ctx.organization_id, for_update=True)
        if plan is None:
            return api_error("PLAN_NOT_FOUND", "Current subscription plan not found.", 404)
        inv = generate_subscription_invoice(
            ctx=ctx,
            org_id=ctx.organization_id,
            sub=sub,
            plan=plan,
            billing_cycle=sub.billing_cycle,
            notes=f"Subscription renewal ({sub.billing_cycle})",
        )
        send_platform_notification(
            organization_id=ctx.organization_id,
            event_type="subscription_renewal",
            title=f"Renewal Invoice {inv.invoice_number} Generated",
            message=f"Renewal invoice for {plan.name} ({sub.billing_cycle}) is ready. Complete payment to extend your active period.",
            recipient_email=sub.billing_email,
            metadata={"invoice_number": inv.invoice_number},
        )
        db.session.commit()
    except SubscriptionError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"subscription": sub.to_dict(plan=plan.to_dict()), "invoice": inv.to_dict()}), 201


@saas_bp.post("/subscription/cancel")
@require_any_permission("subscription.manage")
def cancel_subscription():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CancelSubscriptionSchema)
    if err:
        return err
    try:
        sub, plan = get_or_lock_subscription(ctx.organization_id, for_update=True)
        old_status = sub.status
        now = datetime.now(timezone.utc)
        sub.auto_renew = False
        sub.cancelled_at = now
        if payload.immediate:
            sub.status = "cancelled"
        else:
            sub.cancel_at_period_end = True

        record_subscription_history(
            organization_id=ctx.organization_id,
            subscription_id=sub.id,
            event_type="cancelled",
            old_plan_code=sub.plan_code,
            new_plan_code=sub.plan_code,
            old_status=old_status,
            new_status=sub.status,
            billing_cycle=sub.billing_cycle,
            reason=payload.reason or "Cancelled by organization owner",
            actor_user_id=ctx.user_id,
        )
        send_platform_notification(
            organization_id=ctx.organization_id,
            event_type="subscription_expiry",
            title="Subscription Cancellation Recorded",
            message="Your subscription cancellation has been recorded. All historical business data remains safely preserved.",
            recipient_email=sub.billing_email,
        )
        db.session.commit()
    except SubscriptionError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"subscription": sub.to_dict(plan=plan.to_dict() if plan else None)}), 200


@saas_bp.patch("/billing-profile")
@require_any_permission("billing.manage", "subscription.manage")
def update_billing_profile():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(BillingProfileUpdateSchema)
    if err:
        return err
    try:
        sub, plan = get_or_lock_subscription(ctx.organization_id, for_update=True)
    except SubscriptionError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if payload.billing_email is not None:
        sub.billing_email = str(payload.billing_email).strip().lower()
    if payload.billing_company_name is not None:
        sub.billing_company_name = payload.billing_company_name.strip()
    if payload.billing_tax_id is not None:
        sub.billing_tax_id = payload.billing_tax_id.strip()
    if payload.billing_address is not None:
        sub.billing_address = payload.billing_address.strip()
    if payload.auto_renew is not None:
        sub.auto_renew = payload.auto_renew
    db.session.commit()
    return jsonify({"subscription": sub.to_dict(plan=plan.to_dict() if plan else None)}), 200


@saas_bp.get("/invoices")
@require_any_permission("billing.view", "accountant.billing.view")
def list_subscription_invoices():
    ctx: AuthContext = g.auth
    rows = db.session.execute(
        select(SubscriptionInvoice)
        .where(SubscriptionInvoice.organization_id == ctx.organization_id)
        .order_by(SubscriptionInvoice.invoice_date.desc(), SubscriptionInvoice.created_at.desc())
    ).scalars().all()
    return jsonify({"invoices": [r.to_dict() for r in rows], "count": len(rows)}), 200


@saas_bp.get("/invoices/<uuid:invoice_id>/pdf")
@require_any_permission("billing.view", "accountant.billing.view")
def download_subscription_invoice_pdf(invoice_id: UUID):
    ctx: AuthContext = g.auth
    inv = db.session.execute(
        select(SubscriptionInvoice).where(
            SubscriptionInvoice.id == invoice_id,
            SubscriptionInvoice.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if inv is None:
        return api_error("INVOICE_NOT_FOUND", "Subscription invoice not found.", 404)
    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    org_to_lines = [org.name]
    if org.legal_name and org.legal_name.strip().lower() != org.name.strip().lower():
        org_to_lines.append(org.legal_name)
    if org.address:
        org_to_lines.append(org.address)
    if org.tax_id:
        org_to_lines.append(f"Tax / NTN: {org.tax_id}")
    if org.contact_email:
        org_to_lines.append(org.contact_email)
    if org.contact_phone:
        org_to_lines.append(org.contact_phone)

    pdf_bytes = generate_styled_invoice_pdf(
        document_title="FeedMill ERP Subscription Invoice",
        brand_name="FeedMill ERP",
        billed_by_lines=[
            "FeedMill ERP SaaS Platform",
            "Multi-Branch Feed Mill ERP Billing",
            f"Tenant Currency: {inv.currency}",
        ],
        billed_to_lines=org_to_lines,
        meta_rows=[
            ("Invoice No", inv.invoice_number),
            ("Date", inv.invoice_date.isoformat()),
            ("Due Date", inv.due_date.isoformat()),
            ("Status", inv.status.upper()),
        ],
        items=[
            {
                "description": f"{inv.plan_name_snapshot} ({inv.billing_period_start} to {inv.billing_period_end})",
                "unit": inv.billing_cycle.upper(),
                "unit_price": inv.subtotal,
                "quantity": 1,
                "line_total": inv.subtotal,
            }
        ],
        currency=inv.currency,
        subtotal=inv.subtotal,
        discount_amount=inv.discount_amount,
        tax_amount=inv.tax_amount,
        total_amount=inv.total_amount,
        paid_amount=inv.paid_amount,
        balance_due=inv.balance_due,
        bank_rows=[
            ("Billing Platform", "FeedMill ERP SaaS"),
            ("Subscriber", org.legal_name or org.name),
            ("Billing Cycle", inv.billing_cycle.title()),
            ("Period", f"{inv.billing_period_start} to {inv.billing_period_end}"),
        ],
        payment_rows=[
            ("Payment Status", inv.status.upper()),
            ("Paid / Balance", f"{inv.currency} {inv.paid_amount} Paid  |  {inv.currency} {inv.balance_due} Due"),
            ("Gateway", "Online Subscription Billing Portal"),
        ],
    )
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{inv.invoice_number}.pdf"'},
    )


@saas_bp.get("/payments")
@require_any_permission("billing.view", "accountant.billing.view")
def list_payments():
    ctx: AuthContext = g.auth
    rows = db.session.execute(
        select(PaymentTransaction)
        .where(PaymentTransaction.organization_id == ctx.organization_id)
        .order_by(PaymentTransaction.created_at.desc())
    ).scalars().all()
    return jsonify({"payments": [r.to_dict() for r in rows], "count": len(rows)}), 200


@saas_bp.post("/payments/checkout")
@require_any_permission("billing.pay")
def create_checkout():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateCheckoutSchema)
    if err:
        return err
    try:
        tx, checkout_url = create_payment_checkout(
            ctx,
            invoice_id=payload.subscription_invoice_id,
            provider_name=payload.provider,
            idempotency_key=payload.idempotency_key,
        )
        db.session.commit()
    except (SubscriptionError, PaymentGatewayError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"payment": tx.to_dict(), "checkout_url": checkout_url}), 201


@saas_bp.post("/payments/verify")
@require_any_permission("billing.pay")
def verify_payment():
    """Server-side payment verification with the configured provider (never trusts a bare redirect)."""
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(VerifyPaymentSchema)
    if err:
        return err
    tx = db.session.execute(
        select(PaymentTransaction)
        .where(
            PaymentTransaction.checkout_session_id == payload.checkout_session_id,
            PaymentTransaction.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if tx is None:
        return api_error("PAYMENT_NOT_FOUND", "Payment checkout session not found.", 404)
    try:
        provider = get_payment_provider(tx.provider)
        ver = provider.verify_payment(
            checkout_session_id=payload.checkout_session_id,
            simulate_outcome=payload.simulate_outcome,
            failure_reason=payload.failure_reason,
        )
        apply_verified_payment_outcome(
            ctx=ctx,
            tx=tx,
            outcome=ver.status,
            provider_payment_id=ver.provider_payment_id,
            payment_method_summary=ver.payment_method_summary,
            failure_reason=ver.failure_reason,
        )
        db.session.commit()
    except (SubscriptionError, PaymentGatewayError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"payment": tx.to_dict()}), 200


@saas_bp.post("/payments/<uuid:payment_id>/refund")
@require_any_permission("billing.manage")
def refund_payment(payment_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(RefundPaymentSchema)
    if err:
        return err
    tx = db.session.execute(
        select(PaymentTransaction)
        .where(PaymentTransaction.id == payment_id, PaymentTransaction.organization_id == ctx.organization_id)
        .with_for_update()
    ).scalar_one_or_none()
    if tx is None:
        return api_error("PAYMENT_NOT_FOUND", "Payment transaction not found.", 404)
    try:
        refund_payment_transaction(ctx, tx, payload.amount, payload.reason)
        db.session.commit()
    except (SubscriptionError, PaymentGatewayError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"payment": tx.to_dict()}), 200


@saas_bp.get("/payments/<uuid:payment_id>/receipt.pdf")
@require_any_permission("billing.view", "accountant.billing.view")
def download_payment_receipt_pdf(payment_id: UUID):
    ctx: AuthContext = g.auth
    tx = db.session.execute(
        select(PaymentTransaction).where(
            PaymentTransaction.id == payment_id,
            PaymentTransaction.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if tx is None:
        return api_error("PAYMENT_NOT_FOUND", "Payment receipt not found.", 404)
    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    org_to_lines = [org.name]
    if org.legal_name and org.legal_name.strip().lower() != org.name.strip().lower():
        org_to_lines.append(org.legal_name)
    if org.address:
        org_to_lines.append(org.address)
    if org.tax_id:
        org_to_lines.append(f"Tax / NTN: {org.tax_id}")
    if org.contact_email:
        org_to_lines.append(org.contact_email)

    pdf_bytes = generate_styled_invoice_pdf(
        document_title="FeedMill ERP — Payment Receipt",
        brand_name="FeedMill ERP",
        billed_by_lines=[
            "FeedMill ERP SaaS Platform",
            "Multi-Branch Feed Mill ERP Billing",
        ],
        billed_to_lines=org_to_lines,
        meta_rows=[
            ("Receipt No", tx.receipt_number or tx.checkout_session_id[:18]),
            ("Date", (tx.verified_at or tx.created_at).date().isoformat() if (tx.verified_at or tx.created_at) else "-"),
            ("Provider", f"{tx.provider.upper()} ({tx.provider_mode.upper()})"),
            ("Status", tx.status.upper()),
        ],
        items=[
            {
                "description": f"Subscription Payment ({tx.payment_method_summary or tx.provider.upper()})",
                "unit": tx.currency,
                "unit_price": tx.amount,
                "quantity": 1,
                "line_total": tx.amount,
            }
        ],
        currency=tx.currency,
        subtotal=tx.amount,
        tax_amount=0,
        total_amount=tx.amount,
        paid_amount=tx.amount,
        balance_due=0,
        bank_rows=[
            ("Billing Platform", "FeedMill ERP SaaS"),
            ("Subscriber", org.legal_name or org.name),
            ("Gateway Provider", f"{tx.provider.upper()} ({tx.provider_mode.upper()})"),
            ("Provider Ref", tx.provider_payment_id or tx.checkout_session_id),
        ],
        payment_rows=[
            ("Payment Status", tx.status.upper()),
            ("Payment Method", tx.payment_method_summary or tx.provider.upper()),
            ("Verified At", tx.verified_at.isoformat() if tx.verified_at else "Pending"),
        ],
    )
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="receipt-{tx.receipt_number or tx.id}.pdf"'},
    )


@saas_bp.post("/webhooks/<string:provider>")
def payment_webhook(provider: str):
    """Cryptographically signed, idempotent payment webhook receiver."""
    activate_system_bootstrap(db.session)
    raw_body = request.get_data()
    sig = request.headers.get("X-Webhook-Signature") or request.headers.get("Stripe-Signature")
    try:
        body, status = process_webhook_event(provider, raw_body, sig)
    except PaymentGatewayError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify(body), status


@saas_bp.get("/notifications")
@require_any_permission("notifications.view", "accountant.notifications.view")
def list_notifications():
    ctx: AuthContext = g.auth
    rows = db.session.execute(
        select(PlatformNotification)
        .where(PlatformNotification.organization_id == ctx.organization_id)
        .order_by(PlatformNotification.created_at.desc())
        .limit(100)
    ).scalars().all()
    return jsonify({"notifications": [r.to_dict() for r in rows], "count": len(rows)}), 200


@saas_bp.post("/notifications/<uuid:notif_id>/read")
@require_any_permission("notifications.manage", "notifications.view")
def mark_notification_read(notif_id: UUID):
    ctx: AuthContext = g.auth
    n = db.session.execute(
        select(PlatformNotification).where(
            PlatformNotification.id == notif_id,
            PlatformNotification.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if n is None:
        return api_error("NOTIFICATION_NOT_FOUND", "Notification not found.", 404)
    n.delivery_status = "read"
    n.read_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"notification": n.to_dict()}), 200


@saas_bp.post("/notifications/<uuid:notif_id>/retry")
@require_any_permission("notifications.manage")
def retry_notification(notif_id: UUID):
    ctx: AuthContext = g.auth
    n = db.session.execute(
        select(PlatformNotification).where(
            PlatformNotification.id == notif_id,
            PlatformNotification.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if n is None:
        return api_error("NOTIFICATION_NOT_FOUND", "Notification not found.", 404)
    n.retry_count += 1
    if n.channel == "email":
        provider = (current_app.config.get("EMAIL_PROVIDER", "unconfigured") or "unconfigured").lower()
        if provider == "unconfigured":
            n.delivery_status = "skipped_unconfigured"
            n.last_error = "Email provider not configured; live email delivery remains disabled."
    db.session.commit()
    return jsonify({"notification": n.to_dict()}), 200
