from __future__ import annotations

from uuid import UUID

from flask import Blueprint, g, jsonify
from sqlalchemy import select

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Permission, Role, RolePermission
from app.schemas.payloads import UpdateRolePermissionsSchema
from app.security.rbac import (
    AuthContext,
    PROTECTED_OWNER_PERMISSIONS,
    require_auth,
    require_module,
    require_permission,
)
from app.services.audit_service import record_audit_event

permissions_bp = Blueprint("permissions", __name__, url_prefix="/api/v1")


@permissions_bp.get("/permissions")
@require_permission("permission.read", module="admin")
def list_permissions_catalog():
    perms = db.session.execute(
        select(Permission).order_by(Permission.module.asc(), Permission.category.asc(), Permission.code.asc())
    ).scalars().all()
    return jsonify({"permissions": [p.to_dict() for p in perms]}), 200


@permissions_bp.get("/roles")
@require_auth
@require_module("admin")
def list_organization_roles():
    ctx: AuthContext = g.auth
    if not (
        ctx.has_permission("permission.read")
        or ctx.has_permission("user.read")
        or ctx.has_permission("user.create")
    ):
        return api_error("PERMISSION_DENIED", "Not authorized to view roles.", 403)

    roles = db.session.execute(
        select(Role)
        .where(Role.organization_id == ctx.organization_id)
        .order_by(Role.module.asc(), Role.name.asc())
    ).scalars().all()

    rp_rows = db.session.execute(
        select(RolePermission.role_id, Permission.code)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(RolePermission.organization_id == ctx.organization_id)
    ).all()
    perms_by_role: dict[UUID, list[str]] = {r.id: [] for r in roles}
    for role_id, code in rp_rows:
        if role_id in perms_by_role:
            perms_by_role[role_id].append(code)

    return jsonify(
        {"roles": [r.to_dict(permissions=perms_by_role.get(r.id, [])) for r in roles]}
    ), 200


@permissions_bp.put("/roles/<uuid:role_id>/permissions")
@require_permission("permission.manage", module="admin")
def update_role_permissions(role_id: UUID):
    ctx: AuthContext = g.auth
    if ctx.scope_level != "organization":
        return api_error(
            "SCOPE_FORBIDDEN",
            "Only organization-level administrators can configure role permissions.",
            403,
        )

    payload, err = parse_json_payload(UpdateRolePermissionsSchema)
    if err is not None:
        return err

    role = db.session.execute(
        select(Role).where(
            Role.id == role_id,
            Role.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if role is None:
        return api_error("ROLE_NOT_FOUND", "Role not found in your organization.", 404)

    requested_codes = set(payload.permission_codes)

    # Validate all codes exist and strictly respect module boundary (Admin vs Accountant)
    all_perms = db.session.execute(select(Permission)).scalars().all()
    perm_by_code = {p.code: p for p in all_perms}

    unknown = requested_codes - set(perm_by_code.keys())
    if unknown:
        return api_error(
            "UNKNOWN_PERMISSIONS",
            f"Unknown permission code(s): {', '.join(sorted(unknown))}",
            400,
        )

    for code in requested_codes:
        if perm_by_code[code].module != role.module:
            return api_error(
                "MODULE_BOUNDARY_VIOLATION",
                f"Permission '{code}' belongs to module '{perm_by_code[code].module}' and cannot be assigned to '{role.module}' role '{role.code}'.",
                400,
            )

    if role.code == "company_owner":
        missing_protected = PROTECTED_OWNER_PERMISSIONS - requested_codes
        if missing_protected:
            return api_error(
                "PROTECTED_PERMISSIONS_REQUIRED",
                f"Company Owner must retain core permissions: {', '.join(sorted(missing_protected))}",
                400,
            )

    existing = db.session.execute(
        select(RolePermission).where(
            RolePermission.organization_id == ctx.organization_id,
            RolePermission.role_id == role.id,
        )
    ).scalars().all()
    for row in existing:
        db.session.delete(row)
    db.session.flush()

    for code in sorted(requested_codes):
        db.session.add(
            RolePermission(
                organization_id=ctx.organization_id,
                role_id=role.id,
                permission_id=perm_by_code[code].id,
            )
        )

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="role_permissions.updated",
        resource_type="role",
        resource_id=role.id,
        details={"role_code": role.code, "permissions": sorted(requested_codes)},
    )
    db.session.commit()
    return jsonify({"role": role.to_dict(permissions=sorted(requested_codes))}), 200
