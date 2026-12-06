from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from flask import current_app
from sqlalchemy import func, select

from app.extensions import db
from app.models.accounting import JournalEntry
from app.models.commercial import PurchaseOrder, SalesOrder
from app.models.entities import Branch, District, Organization, Subscription, UserProfile
from app.models.inventory import StockTransaction
from app.models.saas import (
    OrganizationUsageSnapshot,
    PlatformNotification,
    SubscriptionHistory,
    SubscriptionPlan,
)
from app.services.audit_service import record_audit_event


class SubscriptionError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400, details: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def send_platform_notification(
    *,
    organization_id: UUID,
    event_type: str,
    title: str,
    message: str,
    recipient_email: str | None = None,
    metadata: dict | None = None,
) -> PlatformNotification:
    """Records an in-app notification and honestly logs email delivery status (never fakes email delivery)."""
    now = datetime.now(timezone.utc)
    in_app = PlatformNotification(
        organization_id=organization_id,
        event_type=event_type,
        channel="in_app",
        recipient_email=recipient_email,
        title=title[:200],
        message=message,
        delivery_status="sent",
        sent_at=now,
        metadata_json=metadata or {},
    )
    db.session.add(in_app)

    if recipient_email:
        email_provider = (current_app.config.get("EMAIL_PROVIDER", "unconfigured") or "unconfigured").lower()
        smtp_host = current_app.config.get("SMTP_HOST", "")
        if email_provider == "unconfigured" or not smtp_host:
            db.session.add(
                PlatformNotification(
                    organization_id=organization_id,
                    event_type=event_type,
                    channel="email",
                    recipient_email=recipient_email,
                    title=title[:200],
                    message=message,
                    delivery_status="skipped_unconfigured",
                    last_error="Email provider is not configured (set EMAIL_PROVIDER and SMTP_HOST for live email delivery).",
                    metadata_json=metadata or {},
                )
            )
    return in_app


def record_subscription_history(
    *,
    organization_id: UUID,
    subscription_id: UUID,
    event_type: str,
    old_plan_code: str | None = None,
    new_plan_code: str | None = None,
    old_status: str | None = None,
    new_status: str | None = None,
    billing_cycle: str | None = None,
    reason: str | None = None,
    actor_user_id: UUID | None = None,
    metadata: dict | None = None,
) -> SubscriptionHistory:
    row = SubscriptionHistory(
        organization_id=organization_id,
        subscription_id=subscription_id,
        event_type=event_type,
        old_plan_code=old_plan_code,
        new_plan_code=new_plan_code,
        old_status=old_status,
        new_status=new_status,
        billing_cycle=billing_cycle,
        reason=reason,
        actor_user_id=actor_user_id,
        metadata_json=metadata or {},
    )
    db.session.add(row)
    return row


def get_or_lock_subscription(org_id: UUID, *, for_update: bool = False) -> tuple[Subscription, SubscriptionPlan | None]:
    stmt = select(Subscription).where(Subscription.organization_id == org_id)
    if for_update:
        stmt = stmt.with_for_update()
    sub = db.session.execute(stmt).scalar_one_or_none()
    if sub is None:
        raise SubscriptionError("SUBSCRIPTION_NOT_FOUND", "Organization subscription record not found.", 404)
    plan = None
    if sub.plan_id is not None:
        plan = db.session.execute(select(SubscriptionPlan).where(SubscriptionPlan.id == sub.plan_id)).scalar_one_or_none()
    if plan is None:
        plan = db.session.execute(select(SubscriptionPlan).where(SubscriptionPlan.code == sub.plan_code)).scalar_one_or_none()
    return sub, plan


def evaluate_subscription_state(sub: Subscription, plan: SubscriptionPlan | None) -> str:
    """Non-destructive status evaluation honoring grace period; never deletes customer data."""
    now = datetime.now(timezone.utc)
    if sub.status in ("suspended", "cancelled", "canceled", "expired"):
        return sub.status
    if sub.status in ("trial", "trialing") and sub.trial_ends_at is not None:
        trial_end = sub.trial_ends_at if sub.trial_ends_at.tzinfo else sub.trial_ends_at.replace(tzinfo=timezone.utc)
        if now > trial_end:
            grace_end = sub.grace_period_ends_at
            if grace_end is not None:
                ge = grace_end if grace_end.tzinfo else grace_end.replace(tzinfo=timezone.utc)
                if now <= ge:
                    return "past_due"
            return "expired"
    if sub.status == "past_due" and sub.grace_period_ends_at is not None:
        ge = sub.grace_period_ends_at if sub.grace_period_ends_at.tzinfo else sub.grace_period_ends_at.replace(tzinfo=timezone.utc)
        if now > ge:
            return "expired"
    return sub.status


def compute_live_usage(org_id: UUID) -> dict:
    sub, plan = get_or_lock_subscription(org_id, for_update=False)
    month_start = date.today().replace(day=1)

    users_used = int(
        db.session.execute(
            select(func.count(UserProfile.id)).where(
                UserProfile.organization_id == org_id,
                UserProfile.is_active.is_(True),
            )
        ).scalar_one()
        or 0
    )
    branches_used = int(
        db.session.execute(
            select(func.count(Branch.id)).where(
                Branch.organization_id == org_id,
                Branch.is_active.is_(True),
            )
        ).scalar_one()
        or 0
    )
    districts_used = int(
        db.session.execute(
            select(func.count(District.id)).where(
                District.organization_id == org_id,
                District.is_active.is_(True),
            )
        ).scalar_one()
        or 0
    )

    stx_cnt = int(
        db.session.execute(
            select(func.count(StockTransaction.id)).where(
                StockTransaction.organization_id == org_id,
                StockTransaction.created_at >= datetime(month_start.year, month_start.month, 1, tzinfo=timezone.utc),
            )
        ).scalar_one()
        or 0
    )
    po_cnt = int(
        db.session.execute(
            select(func.count(PurchaseOrder.id)).where(
                PurchaseOrder.organization_id == org_id,
                PurchaseOrder.order_date >= month_start,
            )
        ).scalar_one()
        or 0
    )
    so_cnt = int(
        db.session.execute(
            select(func.count(SalesOrder.id)).where(
                SalesOrder.organization_id == org_id,
                SalesOrder.order_date >= month_start,
            )
        ).scalar_one()
        or 0
    )
    je_cnt = int(
        db.session.execute(
            select(func.count(JournalEntry.id)).where(
                JournalEntry.organization_id == org_id,
                JournalEntry.entry_date >= month_start,
            )
        ).scalar_one()
        or 0
    )
    monthly_tx_used = stx_cnt + po_cnt + so_cnt + je_cnt

    max_users = sub.max_users
    max_branches = sub.max_branches
    max_districts = sub.max_districts
    max_tx = sub.max_monthly_transactions
    max_storage = sub.max_storage_mb
    period_key = date.today().strftime("%Y-%m")

    snap = db.session.execute(
        select(OrganizationUsageSnapshot).where(
            OrganizationUsageSnapshot.organization_id == org_id,
            OrganizationUsageSnapshot.period_month == period_key,
        )
    ).scalar_one_or_none()
    storage_mb = float(snap.storage_mb) if snap else round(0.05 * max(1, monthly_tx_used + users_used), 2)
    reports_used = snap.reports_generated_count if snap else 0
    api_requests = snap.api_requests_count if snap else 0

    def _metric(used: int | float, limit: int) -> dict:
        pct = round((float(used) / float(limit)) * 100, 1) if limit > 0 else 0.0
        return {
            "used": used,
            "limit": limit,
            "remaining": max(0, limit - used),
            "utilization_pct": min(100.0, pct),
            "at_limit": used >= limit,
        }

    usage = {
        "period_month": period_key,
        "users": _metric(users_used, max_users),
        "branches": _metric(branches_used, max_branches),
        "districts": _metric(districts_used, max_districts),
        "monthly_transactions": _metric(monthly_tx_used, max_tx),
        "storage_mb": _metric(storage_mb, max_storage),
        "reports": _metric(reports_used, plan.max_reports if plan else 500),
        "api_requests": {"used": api_requests, "limit_per_min": plan.max_api_requests_per_min if plan else 120},
        "features": (plan.features if plan else {}) or {},
        "effective_status": evaluate_subscription_state(sub, plan),
        "upgrade_recommended": (
            users_used >= max_users
            or branches_used >= max_branches
            or districts_used >= max_districts
            or monthly_tx_used >= max_tx
        ),
    }
    return usage


def enforce_resource_limit(org_id: UUID, resource: str) -> None:
    """Row-locked backend quota guard preventing concurrent race-condition bypasses."""
    sub, plan = get_or_lock_subscription(org_id, for_update=True)
    eff_status = evaluate_subscription_state(sub, plan)
    if eff_status in ("suspended", "expired", "cancelled", "canceled"):
        raise SubscriptionError(
            "SUBSCRIPTION_WRITE_RESTRICTED",
            f"Organization subscription is '{eff_status}'. Historical data remains readable, but creating new {resource} requires renewing or activating your plan.",
            402,
            {"status": eff_status, "upgrade_required": True},
        )

    if resource == "users":
        used = int(
            db.session.execute(
                select(func.count(UserProfile.id)).where(
                    UserProfile.organization_id == org_id,
                    UserProfile.is_active.is_(True),
                )
            ).scalar_one()
            or 0
        )
        limit = sub.max_users
    elif resource == "branches":
        used = int(
            db.session.execute(
                select(func.count(Branch.id)).where(
                    Branch.organization_id == org_id,
                    Branch.is_active.is_(True),
                )
            ).scalar_one()
            or 0
        )
        limit = sub.max_branches
    elif resource == "districts":
        used = int(
            db.session.execute(
                select(func.count(District.id)).where(
                    District.organization_id == org_id,
                    District.is_active.is_(True),
                )
            ).scalar_one()
            or 0
        )
        limit = sub.max_districts
    else:
        return

    if used >= limit:
        send_platform_notification(
            organization_id=org_id,
            event_type="usage_limit_reached",
            title=f"Plan {resource.title()} Limit Reached ({used}/{limit})",
            message=f"Your organization has reached the maximum {limit} active {resource} allowed on plan '{sub.plan_code}'. Upgrade your subscription to add more.",
            recipient_email=sub.billing_email,
            metadata={"resource": resource, "used": used, "limit": limit},
        )
        db.session.flush()
        raise SubscriptionError(
            "PLAN_LIMIT_REACHED",
            f"Plan limit reached: your '{sub.plan_code}' plan allows up to {limit} active {resource} (currently {used}). Upgrade your subscription to continue.",
            402,
            {"resource": resource, "used": used, "limit": limit, "upgrade_required": True},
        )


def enforce_feature_access(org_id: UUID, feature_key: str) -> None:
    sub, plan = get_or_lock_subscription(org_id, for_update=False)
    features = (plan.features if plan else {}) or {}
    if feature_key in features and not bool(features[feature_key]):
        raise SubscriptionError(
            "FEATURE_NOT_IN_PLAN",
            f"The '{feature_key}' module is not included in your current '{sub.plan_code}' plan. Upgrade to Professional or Enterprise to enable it.",
            403,
            {"feature": feature_key, "plan_code": sub.plan_code, "upgrade_required": True},
        )


def apply_plan_change(
    *,
    org_id: UUID,
    actor_user_id: UUID,
    new_plan: SubscriptionPlan,
    billing_cycle: str,
    target_status: str | None = None,
    reason: str | None = None,
    override_limits: dict | None = None,
    is_platform_action: bool = False,
) -> tuple[Subscription, str]:
    sub, old_plan = get_or_lock_subscription(org_id, for_update=True)
    old_code = sub.plan_code
    old_status = sub.status

    old_price = Decimal(str(old_plan.monthly_price)) if old_plan else Decimal("0")
    new_price = Decimal(str(new_plan.monthly_price))
    if old_code == new_plan.code:
        event_type = "renewed"
    elif new_price >= old_price:
        event_type = "upgraded"
    else:
        event_type = "downgraded"

    now = datetime.now(timezone.utc)
    period_days = 365 if billing_cycle == "yearly" else 30

    sub.plan_id = new_plan.id
    sub.plan_code = new_plan.code
    sub.billing_cycle = billing_cycle
    sub.max_users = (override_limits or {}).get("max_users") or new_plan.max_users
    sub.max_branches = (override_limits or {}).get("max_branches") or new_plan.max_branches
    sub.max_districts = (override_limits or {}).get("max_districts") or new_plan.max_districts
    sub.max_storage_mb = new_plan.max_storage_mb
    sub.max_monthly_transactions = new_plan.max_monthly_transactions
    sub.cancel_at_period_end = False
    sub.cancelled_at = None
    sub.current_period_start = now
    sub.current_period_end = now + timedelta(days=period_days)
    sub.next_billing_date = sub.current_period_end
    if target_status is not None:
        sub.status = target_status
    elif new_price == Decimal("0"):
        sub.status = "trialing"
        sub.trial_ends_at = now + timedelta(days=max(1, new_plan.trial_days))

    record_subscription_history(
        organization_id=org_id,
        subscription_id=sub.id,
        event_type=event_type,
        old_plan_code=old_code,
        new_plan_code=new_plan.code,
        old_status=old_status,
        new_status=sub.status,
        billing_cycle=billing_cycle,
        reason=reason,
        actor_user_id=actor_user_id,
    )
    send_platform_notification(
        organization_id=org_id,
        event_type="plan_changed",
        title=f"Subscription {event_type.title()}: {new_plan.name}",
        message=f"Organization plan changed from '{old_code}' to '{new_plan.name}' ({billing_cycle}).",
        recipient_email=sub.billing_email,
        metadata={"old_plan": old_code, "new_plan": new_plan.code, "billing_cycle": billing_cycle},
    )
    record_audit_event(
        organization_id=org_id,
        actor_user_id=None if is_platform_action else actor_user_id,
        action=f"subscription.{event_type}",
        resource_type="subscription",
        resource_id=sub.id,
        details={
            "old_plan": old_code,
            "new_plan": new_plan.code,
            "billing_cycle": billing_cycle,
            "status": sub.status,
            **({"platform_actor_user_id": str(actor_user_id)} if is_platform_action else {}),
        },
    )
    db.session.flush()
    return sub, event_type
