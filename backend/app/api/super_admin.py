from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func, select

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Branch, District, Organization, Subscription, UserProfile
from app.models.saas import (
    PaymentTransaction,
    PlatformAuditLog,
    PlatformSetting,
    SubscriptionHistory,
    SubscriptionInvoice,
    SubscriptionPlan,
)
from app.schemas.saas import (
    PlanCreateSchema,
    PlanUpdateSchema,
    SuperAdminAssignPlanSchema,
    SuperAdminOrgStatusSchema,
)
from app.security.rate_limit import rate_limiter
from app.security.rbac import AuthContext, require_super_admin
from app.services.accounting_service import ZERO, q4
from app.services.subscription_service import (
    SubscriptionError,
    apply_plan_change,
    compute_live_usage,
    send_platform_notification,
)

super_admin_bp = Blueprint("super_admin", __name__, url_prefix="/api/v1/super-admin")


def _log_platform_action(
    ctx: AuthContext,
    *,
    action: str,
    resource_type: str,
    resource_id: UUID | None = None,
    target_organization_id: UUID | None = None,
    reason: str | None = None,
    details: dict | None = None,
) -> None:
    ip = (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "unknown")[:64]
    ua = (request.headers.get("User-Agent") or "")[:300]
    db.session.add(
        PlatformAuditLog(
            actor_user_id=ctx.user_id,
            target_organization_id=target_organization_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            reason=reason,
            ip_address=ip,
            user_agent=ua,
            details=details or {},
        )
    )


@super_admin_bp.get("/dashboard")
@require_super_admin
def super_admin_dashboard():
    orgs = db.session.execute(select(Organization).order_by(Organization.created_at.desc())).scalars().all()
    subs = db.session.execute(select(Subscription)).scalars().all()
    plans = {p.code: p for p in db.session.execute(select(SubscriptionPlan)).scalars().all()}
    payments = db.session.execute(select(PaymentTransaction)).scalars().all()
    recent_logs = db.session.execute(
        select(PlatformAuditLog).order_by(PlatformAuditLog.created_at.desc()).limit(15)
    ).scalars().all()

    active_subs = [s for s in subs if s.status == "active"]
    trial_subs = [s for s in subs if s.status in ("trial", "trialing")]
    expired_subs = [s for s in subs if s.status == "expired"]
    suspended_subs = [s for s in subs if s.status == "suspended"]
    past_due_subs = [s for s in subs if s.status == "past_due"]

    mrr = ZERO
    for s in active_subs:
        p = plans.get(s.plan_code)
        if p:
            if s.billing_cycle == "yearly":
                mrr += q4(Decimal(str(p.yearly_price)) / Decimal("12"))
            else:
                mrr += q4(p.monthly_price)
    arr = q4(mrr * Decimal("12"))

    plan_dist: dict[str, int] = {}
    for s in subs:
        plan_dist[s.plan_code] = plan_dist.get(s.plan_code, 0) + 1

    succeeded_pay = [p for p in payments if p.status == "succeeded"]
    failed_pay = [p for p in payments if p.status == "failed"]

    now = datetime.now(timezone.utc)
    upcoming_renewals = [
        {
            "organization_id": str(s.organization_id),
            "plan_code": s.plan_code,
            "status": s.status,
            "next_billing_date": s.next_billing_date.isoformat() if s.next_billing_date else None,
        }
        for s in subs
        if s.next_billing_date and s.next_billing_date >= now and s.next_billing_date <= now + timedelta(days=30)
    ]

    return jsonify({
        "metrics": {
            "total_organizations": len(orgs),
            "active_subscriptions": len(active_subs),
            "trial_subscriptions": len(trial_subs),
            "past_due_subscriptions": len(past_due_subs),
            "expired_subscriptions": len(expired_subs),
            "suspended_subscriptions": len(suspended_subs),
            "mrr": str(q4(mrr)),
            "arr": str(arr),
            "payment_succeeded_count": len(succeeded_pay),
            "payment_failed_count": len(failed_pay),
            "payment_total_collected": str(sum((q4(p.amount) for p in succeeded_pay), ZERO)),
            "rate_limiter_backend": rate_limiter.backend_mode,
        },
        "plan_distribution": [{"plan_code": k, "count": v} for k, v in sorted(plan_dist.items())],
        "recent_registrations": [o.to_dict() for o in orgs[:10]],
        "upcoming_renewals": upcoming_renewals[:15],
        "recent_activity": [l.to_dict() for l in recent_logs],
    }), 200


@super_admin_bp.get("/organizations")
@require_super_admin
def list_all_organizations():
    q = (request.args.get("q") or "").strip().lower()
    status_filter = (request.args.get("status") or "").strip().lower()
    plan_filter = (request.args.get("plan_code") or "").strip().lower()

    orgs = db.session.execute(select(Organization).order_by(Organization.created_at.desc())).scalars().all()
    subs = {s.organization_id: s for s in db.session.execute(select(Subscription)).scalars().all()}

    rows = []
    for o in orgs:
        sub = subs.get(o.id)
        if status_filter and o.status != status_filter:
            continue
        if plan_filter and (sub is None or sub.plan_code != plan_filter):
            continue
        if q and q not in o.name.lower() and q not in o.slug.lower() and q not in o.contact_email.lower():
            continue
        rows.append({
            **o.to_dict(),
            "subscription": sub.to_dict() if sub else None,
        })
    return jsonify({"organizations": rows, "count": len(rows)}), 200


@super_admin_bp.get("/organizations/<uuid:org_id>")
@require_super_admin
def get_organization_detail(org_id: UUID):
    org = db.session.execute(select(Organization).where(Organization.id == org_id)).scalar_one_or_none()
    if org is None:
        return api_error("ORG_NOT_FOUND", "Organization not found.", 404)
    sub = db.session.execute(select(Subscription).where(Subscription.organization_id == org_id)).scalar_one_or_none()
    invoices = db.session.execute(
        select(SubscriptionInvoice).where(SubscriptionInvoice.organization_id == org_id).order_by(SubscriptionInvoice.created_at.desc())
    ).scalars().all()
    payments = db.session.execute(
        select(PaymentTransaction).where(PaymentTransaction.organization_id == org_id).order_by(PaymentTransaction.created_at.desc())
    ).scalars().all()
    history = db.session.execute(
        select(SubscriptionHistory).where(SubscriptionHistory.organization_id == org_id).order_by(SubscriptionHistory.created_at.desc()).limit(50)
    ).scalars().all()
    usage = compute_live_usage(org_id) if sub else None
    return jsonify({
        "organization": org.to_dict(),
        "subscription": sub.to_dict() if sub else None,
        "usage": usage,
        "invoices": [i.to_dict() for i in invoices],
        "payments": [p.to_dict() for p in payments],
        "history": [h.to_dict() for h in history],
    }), 200


@super_admin_bp.post("/organizations/<uuid:org_id>/status")
@require_super_admin
def update_organization_status(org_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(SuperAdminOrgStatusSchema)
    if err:
        return err
    org = db.session.execute(select(Organization).where(Organization.id == org_id)).scalar_one_or_none()
    if org is None:
        return api_error("ORG_NOT_FOUND", "Organization not found.", 404)
    old_status = org.status
    org.status = payload.status

    sub = db.session.execute(select(Subscription).where(Subscription.organization_id == org_id)).scalar_one_or_none()
    if sub is not None and payload.status == "suspended":
        sub.status = "suspended"
    elif sub is not None and payload.status == "active" and sub.status == "suspended":
        sub.status = "active"

    _log_platform_action(
        ctx,
        action=f"super_admin.organization_{payload.status}",
        resource_type="organization",
        resource_id=org.id,
        target_organization_id=org.id,
        reason=payload.reason,
        details={"old_status": old_status, "new_status": payload.status},
    )
    db.session.commit()
    return jsonify({"organization": org.to_dict(), "subscription": sub.to_dict() if sub else None}), 200


@super_admin_bp.post("/organizations/<uuid:org_id>/assign-plan")
@require_super_admin
def assign_organization_plan(org_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(SuperAdminAssignPlanSchema)
    if err:
        return err
    plan = db.session.execute(
        select(SubscriptionPlan).where(SubscriptionPlan.code == payload.plan_code.strip().lower())
    ).scalar_one_or_none()
    if plan is None:
        return api_error("PLAN_NOT_FOUND", f"Plan '{payload.plan_code}' not found.", 404)
    try:
        sub, _ = apply_plan_change(
            org_id=org_id,
            actor_user_id=ctx.user_id,
            new_plan=plan,
            billing_cycle=payload.billing_cycle,
            target_status=payload.status,
            reason=payload.reason,
            override_limits={
                "max_users": payload.max_users,
                "max_branches": payload.max_branches,
                "max_districts": payload.max_districts,
            },
            is_platform_action=True,
        )
        _log_platform_action(
            ctx,
            action="super_admin.plan_assigned",
            resource_type="subscription",
            resource_id=sub.id,
            target_organization_id=org_id,
            reason=payload.reason,
            details={"plan_code": plan.code, "status": payload.status, "max_users": sub.max_users, "max_branches": sub.max_branches},
        )
        db.session.commit()
    except SubscriptionError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"subscription": sub.to_dict(plan=plan.to_dict())}), 200


@super_admin_bp.get("/plans")
@require_super_admin
def sa_list_plans():
    rows = db.session.execute(
        select(SubscriptionPlan).order_by(SubscriptionPlan.sort_order.asc(), SubscriptionPlan.monthly_price.asc())
    ).scalars().all()
    return jsonify({"plans": [p.to_dict() for p in rows]}), 200


@super_admin_bp.post("/plans")
@require_super_admin
def sa_create_plan():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(PlanCreateSchema)
    if err:
        return err
    code = payload.code.strip().lower()
    dup = db.session.execute(select(SubscriptionPlan.id).where(SubscriptionPlan.code == code)).scalar_one_or_none()
    if dup is not None:
        return api_error("DUPLICATE_PLAN_CODE", f"Plan code '{code}' already exists.", 409)
    plan = SubscriptionPlan(
        code=code,
        name=payload.name.strip(),
        description=(payload.description or "").strip() or None,
        currency=payload.currency.strip().upper(),
        monthly_price=q4(payload.monthly_price),
        yearly_price=q4(payload.yearly_price),
        trial_days=payload.trial_days,
        grace_period_days=payload.grace_period_days,
        max_users=payload.max_users,
        max_branches=payload.max_branches,
        max_districts=payload.max_districts,
        max_storage_mb=payload.max_storage_mb,
        max_monthly_transactions=payload.max_monthly_transactions,
        max_reports=payload.max_reports,
        max_api_requests_per_min=payload.max_api_requests_per_min,
        features=payload.features,
        is_active=payload.is_active,
        is_public=payload.is_public,
        sort_order=payload.sort_order,
    )
    db.session.add(plan)
    db.session.flush()
    _log_platform_action(ctx, action="super_admin.plan_created", resource_type="subscription_plan", resource_id=plan.id, details={"code": plan.code})
    db.session.commit()
    return jsonify({"plan": plan.to_dict()}), 201


@super_admin_bp.patch("/plans/<uuid:plan_id>")
@require_super_admin
def sa_update_plan(plan_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(PlanUpdateSchema)
    if err:
        return err
    plan = db.session.execute(select(SubscriptionPlan).where(SubscriptionPlan.id == plan_id)).scalar_one_or_none()
    if plan is None:
        return api_error("PLAN_NOT_FOUND", "Subscription plan not found.", 404)
    for fld, val in payload.model_dump(exclude_none=True).items():
        if fld in ("monthly_price", "yearly_price"):
            setattr(plan, fld, q4(val))
        else:
            setattr(plan, fld, val)
    _log_platform_action(ctx, action="super_admin.plan_updated", resource_type="subscription_plan", resource_id=plan.id, details={"code": plan.code})
    db.session.commit()
    return jsonify({"plan": plan.to_dict()}), 200


@super_admin_bp.get("/subscriptions")
@require_super_admin
def sa_list_subscriptions():
    rows = db.session.execute(
        select(Subscription, Organization.name, Organization.slug)
        .join(Organization, Organization.id == Subscription.organization_id)
        .order_by(Subscription.updated_at.desc())
    ).all()
    return jsonify({
        "subscriptions": [
            {**sub.to_dict(), "organization_name": org_name, "organization_slug": org_slug}
            for sub, org_name, org_slug in rows
        ],
        "count": len(rows),
    }), 200


@super_admin_bp.get("/audit-logs")
@require_super_admin
def sa_list_audit_logs():
    rows = db.session.execute(
        select(PlatformAuditLog).order_by(PlatformAuditLog.created_at.desc()).limit(200)
    ).scalars().all()
    return jsonify({"audit_logs": [r.to_dict() for r in rows], "count": len(rows)}), 200


@super_admin_bp.get("/settings")
@require_super_admin
def sa_list_settings():
    rows = db.session.execute(select(PlatformSetting).order_by(PlatformSetting.key.asc())).scalars().all()
    return jsonify({"settings": [r.to_dict() for r in rows]}), 200


@super_admin_bp.put("/settings/<string:key>")
@require_super_admin
def sa_upsert_setting(key: str):
    ctx: AuthContext = g.auth
    body = request.get_json(silent=True) or {}
    val = body.get("value")
    if not isinstance(val, dict):
        return api_error("INVALID_SETTING", "Field 'value' must be a JSON object.", 400)
    setting = db.session.execute(select(PlatformSetting).where(PlatformSetting.key == key)).scalar_one_or_none()
    if setting is None:
        setting = PlatformSetting(key=key, value=val, description=body.get("description"), updated_by=ctx.user_id)
        db.session.add(setting)
    else:
        setting.value = val
        if body.get("description"):
            setting.description = body.get("description")
        setting.updated_by = ctx.user_id
    _log_platform_action(ctx, action="super_admin.setting_updated", resource_type="platform_setting", details={"key": key})
    db.session.commit()
    return jsonify({"setting": setting.to_dict()}), 200
