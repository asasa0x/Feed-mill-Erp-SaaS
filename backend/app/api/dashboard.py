from __future__ import annotations

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func, select

from app.extensions import db
from app.models.entities import (
    AuditLog,
    Branch,
    District,
    Organization,
    Subscription,
    UserBranchAssignment,
    UserProfile,
)
from app.security.rbac import AuthContext, require_permission

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api/v1")


@dashboard_bp.get("/dashboard/admin")
@require_permission("admin.dashboard.read", module="admin")
def admin_dashboard_summary():
    ctx: AuthContext = g.auth

    org = db.session.execute(
        select(Organization).where(Organization.id == ctx.organization_id)
    ).scalar_one()
    sub = db.session.execute(
        select(Subscription).where(Subscription.organization_id == ctx.organization_id)
    ).scalar_one_or_none()

    # Scoped districts count
    dist_stmt = select(func.count(District.id)).where(
        District.organization_id == ctx.organization_id,
        District.is_active.is_(True),
    )
    if ctx.scope_level == "district" and ctx.district_id:
        dist_stmt = dist_stmt.where(District.id == ctx.district_id)
    elif ctx.scope_level == "branch":
        if ctx.branch_ids:
            subq = select(Branch.district_id).where(
                Branch.organization_id == ctx.organization_id,
                Branch.id.in_(ctx.branch_ids),
            )
            dist_stmt = dist_stmt.where(District.id.in_(subq))
        else:
            dist_stmt = dist_stmt.where(District.id.is_(None))
    active_districts = int(db.session.execute(dist_stmt).scalar_one())

    # Scoped branches list & count
    branch_stmt = (
        select(Branch, District.name)
        .join(
            District,
            (District.id == Branch.district_id)
            & (District.organization_id == Branch.organization_id),
        )
        .where(Branch.organization_id == ctx.organization_id)
    )
    if ctx.scope_level == "district" and ctx.district_id:
        branch_stmt = branch_stmt.where(Branch.district_id == ctx.district_id)
    elif ctx.scope_level == "branch":
        if ctx.branch_ids:
            branch_stmt = branch_stmt.where(Branch.id.in_(ctx.branch_ids))
        else:
            branch_stmt = branch_stmt.where(Branch.id.is_(None))

    branch_rows = db.session.execute(
        branch_stmt.order_by(Branch.created_at.desc()).limit(10)
    ).all()
    all_scoped_branches = db.session.execute(branch_stmt).all()
    active_branches = sum(1 for b, _ in all_scoped_branches if b.is_active)

    # Scoped active users count
    if ctx.scope_level == "organization":
        active_users = int(
            db.session.execute(
                select(func.count(UserProfile.id)).where(
                    UserProfile.organization_id == ctx.organization_id,
                    UserProfile.is_active.is_(True),
                )
            ).scalar_one()
        )
    else:
        scoped_branch_ids = [b.id for b, _ in all_scoped_branches]
        if scoped_branch_ids:
            active_users = int(
                db.session.execute(
                    select(func.count(func.distinct(UserBranchAssignment.user_id))).where(
                        UserBranchAssignment.organization_id == ctx.organization_id,
                        UserBranchAssignment.branch_id.in_(scoped_branch_ids),
                        UserBranchAssignment.is_active.is_(True),
                    )
                ).scalar_one()
            )
        else:
            active_users = 1

    recent_logs: list[dict] = []
    if ctx.has_permission("audit.read"):
        logs = db.session.execute(
            select(AuditLog)
            .where(AuditLog.organization_id == ctx.organization_id)
            .order_by(AuditLog.created_at.desc())
            .limit(10)
        ).scalars().all()
        recent_logs = [l.to_dict() for l in logs]

    return jsonify(
        {
            "module": "admin",
            "scope_level": ctx.scope_level,
            "role": {"code": ctx.role_code, "name": ctx.role_name},
            "organization": org.to_dict(),
            "subscription": sub.to_dict() if sub else None,
            "metrics": {
                "active_districts": active_districts,
                "active_branches": active_branches,
                "total_branches": len(all_scoped_branches),
                "active_users": active_users,
            },
            "recent_branches": [
                b.to_dict(district_name=d_name) for b, d_name in branch_rows
            ],
            "recent_audit_logs": recent_logs,
        }
    ), 200


@dashboard_bp.get("/audit-logs")
@require_permission("audit.read", module="admin")
def list_audit_logs():
    ctx: AuthContext = g.auth
    limit = min(max(int(request.args.get("limit", "50")), 1), 200)
    logs = db.session.execute(
        select(AuditLog)
        .where(AuditLog.organization_id == ctx.organization_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).scalars().all()
    return jsonify({"audit_logs": [l.to_dict() for l in logs]}), 200
