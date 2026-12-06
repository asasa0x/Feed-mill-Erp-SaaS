from __future__ import annotations

from uuid import UUID

from flask import Blueprint, g, jsonify
from sqlalchemy import select

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Organization, Subscription
from app.schemas.payloads import UpdateOrganizationSchema
from app.security.rbac import AuthContext, require_auth, require_permission
from app.services.audit_service import record_audit_event

organizations_bp = Blueprint(
    "organizations", __name__, url_prefix="/api/v1/organizations"
)


@organizations_bp.get("/current")
@require_permission("org.read", module="admin")
def get_current_organization():
    ctx: AuthContext = g.auth
    org = db.session.execute(
        select(Organization).where(Organization.id == ctx.organization_id)
    ).scalar_one_or_none()
    if org is None:
        return api_error("ORG_NOT_FOUND", "Organization not found.", 404)

    sub = db.session.execute(
        select(Subscription).where(Subscription.organization_id == ctx.organization_id)
    ).scalar_one_or_none()

    return jsonify(
        {
            "organization": org.to_dict(),
            "subscription": sub.to_dict() if sub else None,
        }
    ), 200


@organizations_bp.get("/<uuid:org_id>")
@require_auth
def get_organization_by_id(org_id: UUID):
    """Explicit tenant boundary check: rejects any attempt to access another organization."""
    ctx: AuthContext = g.auth
    if org_id != ctx.organization_id:
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="security.cross_tenant_org_read_blocked",
            resource_type="organization",
            resource_id=org_id,
            details={"requested_org_id": str(org_id)},
        )
        db.session.commit()
        return api_error(
            "CROSS_TENANT_FORBIDDEN",
            "Access to another organization's records is strictly prohibited.",
            403,
        )

    if ctx.module == "admin" and not ctx.has_permission("org.read"):
        return api_error("PERMISSION_DENIED", "Missing org.read permission.", 403)
    if ctx.module == "accountant" and not ctx.has_permission("accountant.org.read"):
        return api_error("PERMISSION_DENIED", "Missing accountant.org.read permission.", 403)

    org = db.session.execute(
        select(Organization).where(Organization.id == ctx.organization_id)
    ).scalar_one_or_none()
    if org is None:
        return api_error("ORG_NOT_FOUND", "Organization not found.", 404)
    return jsonify({"organization": org.to_dict()}), 200


@organizations_bp.patch("/current")
@require_permission("org.update", module="admin")
def update_current_organization():
    ctx: AuthContext = g.auth
    if ctx.scope_level != "organization":
        return api_error(
            "SCOPE_FORBIDDEN",
            "Only organization-level administrators can update organization settings.",
            403,
        )

    payload, err = parse_json_payload(UpdateOrganizationSchema)
    if err is not None:
        return err

    org = db.session.execute(
        select(Organization).where(Organization.id == ctx.organization_id)
    ).scalar_one_or_none()
    if org is None:
        return api_error("ORG_NOT_FOUND", "Organization not found.", 404)

    updated_fields: list[str] = []
    for field in (
        "name",
        "legal_name",
        "registration_number",
        "tax_id",
        "contact_email",
        "contact_phone",
        "address",
        "country",
        "currency",
        "timezone",
        "status",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(org, field, str(val).lower() if field == "contact_email" else val)
            updated_fields.append(field)

    if payload.settings is not None:
        merged = dict(org.settings or {})
        merged.update(payload.settings)
        org.settings = merged
        updated_fields.append("settings")

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="organization.updated",
        resource_type="organization",
        resource_id=org.id,
        details={"updated_fields": updated_fields},
    )
    db.session.commit()
    return jsonify({"organization": org.to_dict()}), 200


@organizations_bp.patch("/<uuid:org_id>")
@require_permission("org.update", module="admin")
def update_organization_by_id(org_id: UUID):
    ctx: AuthContext = g.auth
    if org_id != ctx.organization_id:
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="security.cross_tenant_org_write_blocked",
            resource_type="organization",
            resource_id=org_id,
            details={"requested_org_id": str(org_id)},
        )
        db.session.commit()
        return api_error(
            "CROSS_TENANT_FORBIDDEN",
            "Cannot modify another organization's records.",
            403,
        )
    return update_current_organization()
