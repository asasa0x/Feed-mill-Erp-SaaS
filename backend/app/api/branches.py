from __future__ import annotations

from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Branch, District
from app.models.inventory import Warehouse
from app.schemas.payloads import CreateBranchSchema, UpdateBranchSchema
from app.security.rbac import AuthContext, require_permission
from app.services.audit_service import record_audit_event
from app.services.subscription_service import SubscriptionError, enforce_resource_limit

branches_bp = Blueprint("branches", __name__, url_prefix="/api/v1/branches")


def _ensure_warehouse_for_warehouse_branch(ctx: AuthContext, branch: Branch) -> None:
    if branch.branch_type != "warehouse":
        return
    existing = db.session.execute(
        select(Warehouse.id)
        .where(
            Warehouse.organization_id == ctx.organization_id,
            Warehouse.branch_id == branch.id,
        )
        .limit(1)
    ).scalar_one_or_none()
    if existing is not None:
        return
    wh_code = f"WH-{branch.code}".upper()[:40]
    code_taken = db.session.execute(
        select(Warehouse.id).where(
            Warehouse.organization_id == ctx.organization_id,
            Warehouse.code == wh_code,
        )
    ).scalar_one_or_none()
    if code_taken is not None:
        return
    wh = Warehouse(
        organization_id=ctx.organization_id,
        branch_id=branch.id,
        code=wh_code,
        name=f"{branch.name} Warehouse"[:160],
        warehouse_type="general",
        address=branch.address,
        is_active=True,
    )
    db.session.add(wh)
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch.id,
        action="inventory.warehouse_created",
        resource_type="warehouse",
        resource_id=wh.id,
        details={"code": wh.code, "auto_provisioned_from_branch": True},
    )


def _scoped_branches_query(ctx: AuthContext):
    stmt = (
        select(Branch, District.name)
        .join(
            District,
            (District.id == Branch.district_id)
            & (District.organization_id == Branch.organization_id),
        )
        .where(Branch.organization_id == ctx.organization_id)
    )
    if ctx.scope_level == "district":
        if ctx.district_id is None:
            return stmt.where(Branch.id.is_(None))
        stmt = stmt.where(Branch.district_id == ctx.district_id)
    elif ctx.scope_level == "branch":
        if not ctx.branch_ids:
            return stmt.where(Branch.id.is_(None))
        stmt = stmt.where(Branch.id.in_(ctx.branch_ids))
    return stmt


@branches_bp.get("")
@require_permission("branch.read", module="admin")
def list_branches():
    ctx: AuthContext = g.auth
    include_inactive = request.args.get("include_inactive", "true").lower() == "true"
    district_filter = request.args.get("district_id")

    stmt = _scoped_branches_query(ctx)
    if not include_inactive:
        stmt = stmt.where(Branch.is_active.is_(True))
    if district_filter:
        try:
            stmt = stmt.where(Branch.district_id == UUID(district_filter))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid district_id filter.", 400)

    stmt = stmt.order_by(Branch.name.asc())
    rows = db.session.execute(stmt).all()
    return jsonify(
        {"branches": [b.to_dict(district_name=d_name) for b, d_name in rows]}
    ), 200


@branches_bp.post("")
@require_permission("branch.create", module="admin")
def create_branch():
    ctx: AuthContext = g.auth
    if ctx.scope_level == "branch":
        return api_error(
            "SCOPE_FORBIDDEN",
            "Branch-level users cannot create new branches.",
            403,
        )

    payload, err = parse_json_payload(CreateBranchSchema)
    if err is not None:
        return err

    if ctx.scope_level == "district" and ctx.district_id != payload.district_id:
        return api_error(
            "DISTRICT_SCOPE_FORBIDDEN",
            "District managers can only create branches inside their assigned district.",
            403,
        )

    # Verify target district exists AND belongs to the authenticated organization
    district = db.session.execute(
        select(District).where(
            District.id == payload.district_id,
            District.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if district is None:
        return api_error(
            "INVALID_DISTRICT",
            "Target district does not exist in your organization.",
            400,
        )
    if not district.is_active:
        return api_error(
            "DISTRICT_INACTIVE",
            "Cannot assign a new branch to a deactivated district.",
            400,
        )

    dup = db.session.execute(
        select(Branch.id).where(
            Branch.organization_id == ctx.organization_id,
            (Branch.code == payload.code)
            | (func.lower(Branch.name) == payload.name.lower()),
        )
    ).scalar_one_or_none()
    if dup is not None:
        return api_error(
            "BRANCH_DUPLICATE",
            "A branch with this name or code already exists in your organization.",
            409,
        )

    try:
        enforce_resource_limit(ctx.organization_id, "branches")
    except SubscriptionError as exc:
        db.session.commit()
        return api_error(exc.code, exc.message, exc.status_code)

    branch = Branch(
        organization_id=ctx.organization_id,
        district_id=district.id,
        name=payload.name,
        code=payload.code,
        address=payload.address,
        phone=payload.phone,
        email=str(payload.email).lower() if payload.email else None,
        branch_type=payload.branch_type,
        is_active=True,
    )
    db.session.add(branch)
    try:
        db.session.flush()
        _ensure_warehouse_for_warehouse_branch(ctx, branch)
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=branch.id,
            action="branch.created",
            resource_type="branch",
            resource_id=branch.id,
            details={"code": branch.code, "district_id": str(district.id)},
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error(
            "BRANCH_DUPLICATE",
            "A branch with this name or code already exists.",
            409,
        )

    return jsonify({"branch": branch.to_dict(district_name=district.name)}), 201


@branches_bp.get("/<uuid:branch_id>")
@require_permission("branch.read", module="admin")
def get_branch(branch_id: UUID):
    ctx: AuthContext = g.auth
    row = db.session.execute(
        _scoped_branches_query(ctx).where(Branch.id == branch_id)
    ).first()
    if row is None:
        return api_error("BRANCH_NOT_FOUND", "Branch not found or not authorized.", 404)
    branch, district_name = row
    return jsonify({"branch": branch.to_dict(district_name=district_name)}), 200


@branches_bp.patch("/<uuid:branch_id>")
@require_permission("branch.update", module="admin")
def update_branch(branch_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateBranchSchema)
    if err is not None:
        return err

    branch = db.session.execute(
        select(Branch).where(
            Branch.id == branch_id,
            Branch.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if branch is None:
        return api_error("BRANCH_NOT_FOUND", "Branch not found.", 404)

    if not ctx.can_access_branch(branch):
        return api_error("BRANCH_SCOPE_FORBIDDEN", "Not authorized to modify this branch.", 403)

    if payload.district_id is not None and payload.district_id != branch.district_id:
        if ctx.scope_level != "organization":
            return api_error(
                "SCOPE_FORBIDDEN",
                "Only organization-level administrators can reassign a branch to another district.",
                403,
            )
        target_district = db.session.execute(
            select(District).where(
                District.id == payload.district_id,
                District.organization_id == ctx.organization_id,
            )
        ).scalar_one_or_none()
        if target_district is None:
            return api_error(
                "INVALID_DISTRICT",
                "Target district does not exist in your organization.",
                400,
            )
        branch.district_id = target_district.id

    if payload.name is not None:
        branch.name = payload.name
    if payload.code is not None:
        branch.code = payload.code
    if payload.address is not None:
        branch.address = payload.address
    if payload.phone is not None:
        branch.phone = payload.phone
    if payload.email is not None:
        branch.email = str(payload.email).lower()
    if payload.branch_type is not None:
        branch.branch_type = payload.branch_type
    if payload.is_active is not None:
        branch.is_active = payload.is_active

    try:
        db.session.flush()
        _ensure_warehouse_for_warehouse_branch(ctx, branch)
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=branch.id,
            action="branch.updated",
            resource_type="branch",
            resource_id=branch.id,
            details={"code": branch.code, "district_id": str(branch.district_id)},
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error(
            "BRANCH_DUPLICATE",
            "Another branch with this name or code already exists.",
            409,
        )

    dist = db.session.execute(
        select(District.name).where(
            District.id == branch.district_id,
            District.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    return jsonify({"branch": branch.to_dict(district_name=dist)}), 200


@branches_bp.post("/<uuid:branch_id>/deactivate")
@require_permission("branch.deactivate", module="admin")
def deactivate_branch(branch_id: UUID):
    ctx: AuthContext = g.auth
    branch = db.session.execute(
        select(Branch).where(
            Branch.id == branch_id,
            Branch.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if branch is None:
        return api_error("BRANCH_NOT_FOUND", "Branch not found.", 404)
    if not ctx.can_access_branch(branch):
        return api_error("BRANCH_SCOPE_FORBIDDEN", "Not authorized to deactivate this branch.", 403)

    branch.is_active = False
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch.id,
        action="branch.deactivated",
        resource_type="branch",
        resource_id=branch.id,
        details={"code": branch.code},
    )
    db.session.commit()
    return jsonify({"branch": branch.to_dict()}), 200


@branches_bp.post("/<uuid:branch_id>/activate")
@require_permission("branch.deactivate", module="admin")
def activate_branch(branch_id: UUID):
    ctx: AuthContext = g.auth
    branch = db.session.execute(
        select(Branch).where(
            Branch.id == branch_id,
            Branch.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if branch is None:
        return api_error("BRANCH_NOT_FOUND", "Branch not found.", 404)
    if not ctx.can_access_branch(branch):
        return api_error("BRANCH_SCOPE_FORBIDDEN", "Not authorized to activate this branch.", 403)

    branch.is_active = True
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch.id,
        action="branch.activated",
        resource_type="branch",
        resource_id=branch.id,
        details={"code": branch.code},
    )
    db.session.commit()
    return jsonify({"branch": branch.to_dict()}), 200
