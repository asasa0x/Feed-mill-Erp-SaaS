from __future__ import annotations

from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Branch, District
from app.schemas.payloads import CreateDistrictSchema, UpdateDistrictSchema
from app.security.rbac import AuthContext, require_permission
from app.services.audit_service import record_audit_event
from app.services.subscription_service import SubscriptionError, enforce_resource_limit

districts_bp = Blueprint("districts", __name__, url_prefix="/api/v1/districts")


def _scoped_districts_query(ctx: AuthContext):
    stmt = select(District).where(District.organization_id == ctx.organization_id)
    if ctx.scope_level == "district":
        if ctx.district_id is None:
            return stmt.where(District.id.is_(None))
        stmt = stmt.where(District.id == ctx.district_id)
    elif ctx.scope_level == "branch":
        if not ctx.branch_ids:
            return stmt.where(District.id.is_(None))
        branch_dist_subq = select(Branch.district_id).where(
            Branch.organization_id == ctx.organization_id,
            Branch.id.in_(ctx.branch_ids),
        )
        stmt = stmt.where(District.id.in_(branch_dist_subq))
    return stmt


@districts_bp.get("")
@require_permission("district.read", module="admin")
def list_districts():
    ctx: AuthContext = g.auth
    include_inactive = request.args.get("include_inactive", "true").lower() == "true"

    stmt = _scoped_districts_query(ctx)
    if not include_inactive:
        stmt = stmt.where(District.is_active.is_(True))
    stmt = stmt.order_by(District.name.asc())

    districts = db.session.execute(stmt).scalars().all()

    # Count branches per district within authorized scope
    counts_stmt = (
        select(Branch.district_id, func.count(Branch.id))
        .where(Branch.organization_id == ctx.organization_id)
        .group_by(Branch.district_id)
    )
    branch_counts = dict(db.session.execute(counts_stmt).all())

    return jsonify(
        {
            "districts": [
                d.to_dict(branch_count=int(branch_counts.get(d.id, 0)))
                for d in districts
            ]
        }
    ), 200


@districts_bp.post("")
@require_permission("district.create", module="admin")
def create_district():
    ctx: AuthContext = g.auth
    if ctx.scope_level != "organization":
        return api_error(
            "SCOPE_FORBIDDEN",
            "Only organization-level administrators can create districts.",
            403,
        )

    payload, err = parse_json_payload(CreateDistrictSchema)
    if err is not None:
        return err

    dup = db.session.execute(
        select(District.id).where(
            District.organization_id == ctx.organization_id,
            (District.code == payload.code)
            | (func.lower(District.name) == payload.name.lower()),
        )
    ).scalar_one_or_none()
    if dup is not None:
        return api_error(
            "DISTRICT_DUPLICATE",
            "A district with this name or code already exists in your organization.",
            409,
        )

    try:
        enforce_resource_limit(ctx.organization_id, "districts")
    except SubscriptionError as exc:
        db.session.commit()
        return api_error(exc.code, exc.message, exc.status_code)

    district = District(
        organization_id=ctx.organization_id,
        name=payload.name,
        code=payload.code,
        region=payload.region,
        description=payload.description,
        is_active=True,
    )
    db.session.add(district)
    try:
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="district.created",
            resource_type="district",
            resource_id=district.id,
            details={"code": district.code, "name": district.name},
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        orig = getattr(exc, "orig", None)
        if getattr(orig, "pgcode", None) == "23505":
            return api_error(
                "DISTRICT_DUPLICATE",
                "A district with this name or code already exists.",
                409,
            )
        raise

    return jsonify({"district": district.to_dict(branch_count=0)}), 201


@districts_bp.get("/<uuid:district_id>")
@require_permission("district.read", module="admin")
def get_district(district_id: UUID):
    ctx: AuthContext = g.auth
    district = db.session.execute(
        _scoped_districts_query(ctx).where(District.id == district_id)
    ).scalar_one_or_none()
    if district is None:
        return api_error("DISTRICT_NOT_FOUND", "District not found or not authorized.", 404)

    branch_count = db.session.execute(
        select(func.count(Branch.id)).where(
            Branch.organization_id == ctx.organization_id,
            Branch.district_id == district.id,
        )
    ).scalar_one()
    return jsonify({"district": district.to_dict(branch_count=int(branch_count))}), 200


@districts_bp.patch("/<uuid:district_id>")
@require_permission("district.update", module="admin")
def update_district(district_id: UUID):
    ctx: AuthContext = g.auth
    if not ctx.can_access_district(district_id):
        return api_error("SCOPE_FORBIDDEN", "Not authorized to modify this district.", 403)

    payload, err = parse_json_payload(UpdateDistrictSchema)
    if err is not None:
        return err

    district = db.session.execute(
        select(District).where(
            District.id == district_id,
            District.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if district is None:
        return api_error("DISTRICT_NOT_FOUND", "District not found.", 404)

    if payload.name is not None:
        district.name = payload.name
    if payload.code is not None:
        district.code = payload.code
    if payload.region is not None:
        district.region = payload.region
    if payload.description is not None:
        district.description = payload.description
    if payload.is_active is not None:
        if ctx.scope_level != "organization":
            return api_error(
                "SCOPE_FORBIDDEN",
                "Only organization-level administrators can change district active status.",
                403,
            )
        district.is_active = payload.is_active

    try:
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="district.updated",
            resource_type="district",
            resource_id=district.id,
            details={"name": district.name, "code": district.code, "is_active": district.is_active},
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error(
            "DISTRICT_DUPLICATE",
            "Another district with this name or code already exists.",
            409,
        )

    return jsonify({"district": district.to_dict()}), 200


@districts_bp.post("/<uuid:district_id>/deactivate")
@require_permission("district.deactivate", module="admin")
def deactivate_district(district_id: UUID):
    ctx: AuthContext = g.auth
    if ctx.scope_level != "organization":
        return api_error(
            "SCOPE_FORBIDDEN",
            "Only organization-level administrators can deactivate districts.",
            403,
        )

    district = db.session.execute(
        select(District).where(
            District.id == district_id,
            District.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if district is None:
        return api_error("DISTRICT_NOT_FOUND", "District not found.", 404)

    district.is_active = False
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="district.deactivated",
        resource_type="district",
        resource_id=district.id,
        details={"code": district.code},
    )
    db.session.commit()
    return jsonify({"district": district.to_dict()}), 200


@districts_bp.post("/<uuid:district_id>/activate")
@require_permission("district.deactivate", module="admin")
def activate_district(district_id: UUID):
    ctx: AuthContext = g.auth
    if ctx.scope_level != "organization":
        return api_error(
            "SCOPE_FORBIDDEN",
            "Only organization-level administrators can reactivate districts.",
            403,
        )

    district = db.session.execute(
        select(District).where(
            District.id == district_id,
            District.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if district is None:
        return api_error("DISTRICT_NOT_FOUND", "District not found.", 404)

    district.is_active = True
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="district.activated",
        resource_type="district",
        resource_id=district.id,
        details={"code": district.code},
    )
    db.session.commit()
    return jsonify({"district": district.to_dict()}), 200


@districts_bp.delete("/<uuid:district_id>")
@require_permission("district.deactivate", module="admin")
def delete_district_rejected(district_id: UUID):
    """Hard delete is blocked for cross-tenant safety; check scope first, then guide to deactivate."""
    ctx: AuthContext = g.auth
    district = db.session.execute(
        select(District).where(
            District.id == district_id,
            District.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if district is None:
        return api_error("DISTRICT_NOT_FOUND", "District not found.", 404)
    return api_error(
        "USE_DEACTIVATE",
        "Districts are deactivated rather than hard-deleted to preserve audit integrity. Use POST /deactivate.",
        405,
    )
