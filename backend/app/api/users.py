from __future__ import annotations

from uuid import UUID

from flask import Blueprint, g, jsonify
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import (
    Branch,
    District,
    Organization,
    Role,
    UserBranchAssignment,
    UserProfile,
)
from app.schemas.payloads import (
    AssignBranchesSchema,
    CreateUserSchema,
    UpdateUserSchema,
)
from app.security.auth_provider import AuthProviderError, auth_provider
from app.security.rbac import (
    AuthContext,
    MANAGEABLE_TARGET_ROLES,
    require_permission,
)
from app.services.audit_service import record_audit_event
from app.services.subscription_service import SubscriptionError, enforce_resource_limit

users_bp = Blueprint("users", __name__, url_prefix="/api/v1/users")


def _authorized_branch_ids_for_actor(ctx: AuthContext) -> set[UUID]:
    if ctx.scope_level == "organization":
        rows = db.session.execute(
            select(Branch.id).where(Branch.organization_id == ctx.organization_id)
        ).scalars().all()
        return set(rows)
    if ctx.scope_level == "district":
        if ctx.district_id is None:
            return set()
        rows = db.session.execute(
            select(Branch.id).where(
                Branch.organization_id == ctx.organization_id,
                Branch.district_id == ctx.district_id,
            )
        ).scalars().all()
        return set(rows)
    return set(ctx.branch_ids)


def _visible_user_ids_for_actor(ctx: AuthContext) -> set[UUID] | None:
    """Returns None for org-wide visibility, or a strict set of visible user_ids."""
    if ctx.scope_level == "organization":
        return None
    allowed_branches = _authorized_branch_ids_for_actor(ctx)
    visible: set[UUID] = {ctx.user_id}
    if allowed_branches:
        assigned_users = db.session.execute(
            select(UserBranchAssignment.user_id).where(
                UserBranchAssignment.organization_id == ctx.organization_id,
                UserBranchAssignment.branch_id.in_(allowed_branches),
                UserBranchAssignment.is_active.is_(True),
            )
        ).scalars().all()
        visible.update(assigned_users)
    if ctx.scope_level == "district" and ctx.district_id is not None:
        dist_users = db.session.execute(
            select(UserProfile.id).where(
                UserProfile.organization_id == ctx.organization_id,
                UserProfile.district_id == ctx.district_id,
            )
        ).scalars().all()
        visible.update(dist_users)
    return visible


def _hydrate_users(ctx: AuthContext, users: list[UserProfile]) -> list[dict]:
    if not users:
        return []
    user_ids = [u.id for u in users]
    roles = {
        r.id: r
        for r in db.session.execute(
            select(Role).where(Role.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    districts = {
        d.id: d.name
        for d in db.session.execute(
            select(District).where(District.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    assignment_rows = db.session.execute(
        select(UserBranchAssignment, Branch)
        .join(
            Branch,
            (Branch.id == UserBranchAssignment.branch_id)
            & (Branch.organization_id == UserBranchAssignment.organization_id),
        )
        .where(
            UserBranchAssignment.organization_id == ctx.organization_id,
            UserBranchAssignment.user_id.in_(user_ids),
            UserBranchAssignment.is_active.is_(True),
        )
    ).all()
    by_user: dict[UUID, list[dict]] = {uid: [] for uid in user_ids}
    for uba, branch in assignment_rows:
        by_user[uba.user_id].append(
            uba.to_dict(branch_name=branch.name, branch_code=branch.code)
        )

    return [
        u.to_dict(
            role=roles.get(u.role_id),
            branch_assignments=by_user.get(u.id, []),
            district_name=districts.get(u.district_id) if u.district_id else None,
        )
        for u in users
    ]


@users_bp.get("")
@require_permission("user.read", module="admin")
def list_users():
    ctx: AuthContext = g.auth
    visible_ids = _visible_user_ids_for_actor(ctx)

    stmt = select(UserProfile).where(
        UserProfile.organization_id == ctx.organization_id
    )
    if visible_ids is not None:
        stmt = stmt.where(UserProfile.id.in_(visible_ids))
    stmt = stmt.order_by(UserProfile.full_name.asc())

    users = db.session.execute(stmt).scalars().all()
    return jsonify({"users": _hydrate_users(ctx, list(users))}), 200


@users_bp.post("")
@require_permission("user.create", module="admin")
def create_user():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateUserSchema)
    if err is not None:
        return err

    manageable = MANAGEABLE_TARGET_ROLES.get(ctx.role_code, set())
    if payload.role_code not in manageable:
        return api_error(
            "ROLE_ESCALATION_FORBIDDEN",
            f"Your role ({ctx.role_code}) is not authorized to create users with role '{payload.role_code}'.",
            403,
        )

    target_role = db.session.execute(
        select(Role).where(
            Role.organization_id == ctx.organization_id,
            Role.code == payload.role_code,
            Role.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if target_role is None:
        return api_error("INVALID_ROLE", "Specified role does not exist in your organization.", 400)

    try:
        enforce_resource_limit(ctx.organization_id, "users")
    except SubscriptionError as exc:
        db.session.commit()
        return api_error(exc.code, exc.message, exc.status_code)

    # Validate district_id if supplied or required for district_manager
    resolved_district_id = payload.district_id
    if target_role.scope_level == "district":
        if resolved_district_id is None:
            return api_error(
                "DISTRICT_REQUIRED",
                "District Managers must be assigned to a district.",
                400,
            )
    if resolved_district_id is not None:
        if ctx.scope_level == "district" and ctx.district_id != resolved_district_id:
            return api_error("DISTRICT_SCOPE_FORBIDDEN", "Cannot assign user to another district.", 403)
        dist = db.session.execute(
            select(District).where(
                District.id == resolved_district_id,
                District.organization_id == ctx.organization_id,
                District.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if dist is None:
            return api_error("INVALID_DISTRICT", "District not found or inactive in your organization.", 400)

    # Validate branch_ids belong to same organization AND actor's authorized scope
    unique_branch_ids = list(dict.fromkeys(payload.branch_ids))
    if target_role.scope_level == "branch" and ctx.scope_level == "branch" and not unique_branch_ids:
        return api_error(
            "BRANCH_REQUIRED",
            "Branch-scoped users must be assigned to at least one authorized branch.",
            400,
        )

    allowed_branches = _authorized_branch_ids_for_actor(ctx)
    if unique_branch_ids:
        found_branches = db.session.execute(
            select(Branch).where(
                Branch.organization_id == ctx.organization_id,
                Branch.id.in_(unique_branch_ids),
            )
        ).scalars().all()
        found_map = {b.id: b for b in found_branches}
        if len(found_map) != len(unique_branch_ids):
            return api_error(
                "INVALID_BRANCH_ASSIGNMENT",
                "One or more branch IDs do not exist in your organization.",
                400,
            )
        for bid in unique_branch_ids:
            if bid not in allowed_branches:
                return api_error(
                    "BRANCH_SCOPE_FORBIDDEN",
                    "You are not authorized to assign users to one or more selected branches.",
                    403,
                )
            if not found_map[bid].is_active:
                return api_error(
                    "BRANCH_INACTIVE",
                    "Cannot assign users to a deactivated branch.",
                    400,
                )

    normalized_email = str(payload.email).strip().lower()

    try:
        auth_user_id, password_hash = auth_provider.create_auth_user(
            email=normalized_email,
            password=payload.password,
            full_name=payload.full_name,
        )
    except AuthProviderError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    new_user = UserProfile(
        organization_id=ctx.organization_id,
        auth_user_id=auth_user_id,
        role_id=target_role.id,
        district_id=resolved_district_id,
        email=normalized_email,
        full_name=payload.full_name,
        phone=payload.phone,
        job_title=payload.job_title,
        password_hash=password_hash,
        is_active=True,
    )
    db.session.add(new_user)
    try:
        db.session.flush()
        for idx, bid in enumerate(unique_branch_ids):
            db.session.add(
                UserBranchAssignment(
                    organization_id=ctx.organization_id,
                    user_id=new_user.id,
                    branch_id=bid,
                    assigned_by=ctx.user_id,
                    is_primary=(idx == 0),
                    is_active=True,
                )
            )
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=unique_branch_ids[0] if unique_branch_ids else None,
            action="user.created",
            resource_type="user",
            resource_id=new_user.id,
            details={
                "email": normalized_email,
                "role": target_role.code,
                "branch_count": len(unique_branch_ids),
            },
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        auth_provider.delete_auth_user_best_effort(auth_user_id)
        return api_error(
            "EMAIL_ALREADY_EXISTS",
            "A user with this email address already exists.",
            409,
        )

    hydrated = _hydrate_users(ctx, [new_user])[0]
    return jsonify({"user": hydrated}), 201


@users_bp.get("/<uuid:user_id>")
@require_permission("user.read", module="admin")
def get_user(user_id: UUID):
    ctx: AuthContext = g.auth
    visible_ids = _visible_user_ids_for_actor(ctx)
    if visible_ids is not None and user_id not in visible_ids:
        return api_error("USER_NOT_FOUND", "User not found or not authorized.", 404)

    user = db.session.execute(
        select(UserProfile).where(
            UserProfile.id == user_id,
            UserProfile.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if user is None:
        return api_error("USER_NOT_FOUND", "User not found.", 404)

    return jsonify({"user": _hydrate_users(ctx, [user])[0]}), 200


@users_bp.patch("/<uuid:user_id>")
@require_permission("user.update", module="admin")
def update_user(user_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateUserSchema)
    if err is not None:
        return err

    visible_ids = _visible_user_ids_for_actor(ctx)
    if visible_ids is not None and user_id not in visible_ids:
        return api_error("USER_NOT_FOUND", "User not found or not authorized.", 404)

    user = db.session.execute(
        select(UserProfile).where(
            UserProfile.id == user_id,
            UserProfile.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if user is None:
        return api_error("USER_NOT_FOUND", "User not found.", 404)

    current_role = db.session.execute(
        select(Role).where(
            Role.id == user.role_id, Role.organization_id == ctx.organization_id
        )
    ).scalar_one()

    manageable = MANAGEABLE_TARGET_ROLES.get(ctx.role_code, set())
    if user.id != ctx.user_id and current_role.code not in manageable:
        return api_error(
            "ROLE_HIERARCHY_FORBIDDEN",
            "You are not authorized to modify a user with a higher or equal privilege level.",
            403,
        )

    org = db.session.execute(
        select(Organization).where(Organization.id == ctx.organization_id)
    ).scalar_one()

    if payload.role_code is not None and payload.role_code != current_role.code:
        if org.owner_user_id == user.id:
            return api_error(
                "OWNER_ROLE_LOCKED",
                "Cannot change the primary organization owner's role.",
                400,
            )
        if payload.role_code not in manageable:
            return api_error(
                "ROLE_ESCALATION_FORBIDDEN",
                f"Cannot assign role '{payload.role_code}'.",
                403,
            )
        new_role = db.session.execute(
            select(Role).where(
                Role.organization_id == ctx.organization_id,
                Role.code == payload.role_code,
                Role.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if new_role is None:
            return api_error("INVALID_ROLE", "Specified role not found.", 400)
        user.role_id = new_role.id

    if payload.district_id is not None:
        if ctx.scope_level == "district" and ctx.district_id != payload.district_id:
            return api_error("DISTRICT_SCOPE_FORBIDDEN", "Cannot assign user to another district.", 403)
        dist = db.session.execute(
            select(District).where(
                District.id == payload.district_id,
                District.organization_id == ctx.organization_id,
            )
        ).scalar_one_or_none()
        if dist is None:
            return api_error("INVALID_DISTRICT", "District not found in your organization.", 400)
        user.district_id = dist.id

    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.phone is not None:
        user.phone = payload.phone
    if payload.job_title is not None:
        user.job_title = payload.job_title
    if payload.is_active is not None:
        if not payload.is_active and (user.id == ctx.user_id or org.owner_user_id == user.id):
            return api_error(
                "DEACTIVATE_FORBIDDEN",
                "Cannot deactivate yourself or the organization owner.",
                400,
            )
        user.is_active = payload.is_active

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="user.updated",
        resource_type="user",
        resource_id=user.id,
        details={"is_active": user.is_active},
    )
    db.session.commit()
    return jsonify({"user": _hydrate_users(ctx, [user])[0]}), 200


@users_bp.post("/<uuid:user_id>/deactivate")
@require_permission("user.deactivate", module="admin")
def deactivate_user(user_id: UUID):
    ctx: AuthContext = g.auth
    user = db.session.execute(
        select(UserProfile).where(
            UserProfile.id == user_id,
            UserProfile.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if user is None:
        return api_error("USER_NOT_FOUND", "User not found.", 404)

    org = db.session.execute(
        select(Organization).where(Organization.id == ctx.organization_id)
    ).scalar_one()
    if user.id == ctx.user_id or org.owner_user_id == user.id:
        return api_error(
            "DEACTIVATE_FORBIDDEN",
            "Cannot deactivate yourself or the primary organization owner.",
            400,
        )

    user.is_active = False
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="user.deactivated",
        resource_type="user",
        resource_id=user.id,
        details={"email": user.email},
    )
    db.session.commit()
    return jsonify({"user": _hydrate_users(ctx, [user])[0]}), 200


@users_bp.put("/<uuid:user_id>/branches")
@require_permission("branch_assignment.manage", module="admin")
def set_user_branch_assignments(user_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(AssignBranchesSchema)
    if err is not None:
        return err

    visible_ids = _visible_user_ids_for_actor(ctx)
    if visible_ids is not None and user_id not in visible_ids:
        return api_error("USER_NOT_FOUND", "User not found or not authorized.", 404)

    user = db.session.execute(
        select(UserProfile).where(
            UserProfile.id == user_id,
            UserProfile.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if user is None:
        return api_error("USER_NOT_FOUND", "User not found.", 404)

    target_role = db.session.execute(
        select(Role).where(
            Role.id == user.role_id, Role.organization_id == ctx.organization_id
        )
    ).scalar_one()
    manageable = MANAGEABLE_TARGET_ROLES.get(ctx.role_code, set())
    if target_role.code not in manageable and ctx.role_code != "company_owner":
        return api_error(
            "ROLE_HIERARCHY_FORBIDDEN",
            "Not authorized to modify branch assignments for this user's role.",
            403,
        )

    unique_branch_ids = list(dict.fromkeys(payload.branch_ids))
    allowed_branches = _authorized_branch_ids_for_actor(ctx)

    if unique_branch_ids:
        found = db.session.execute(
            select(Branch).where(
                Branch.organization_id == ctx.organization_id,
                Branch.id.in_(unique_branch_ids),
            )
        ).scalars().all()
        found_map = {b.id: b for b in found}
        if len(found_map) != len(unique_branch_ids):
            return api_error(
                "INVALID_BRANCH_ASSIGNMENT",
                "One or more branch IDs do not belong to your organization.",
                400,
            )
        for bid in unique_branch_ids:
            if bid not in allowed_branches:
                return api_error(
                    "BRANCH_SCOPE_FORBIDDEN",
                    "Cannot assign a user to a branch outside your authorized scope.",
                    403,
                )
            if not found_map[bid].is_active:
                return api_error(
                    "BRANCH_INACTIVE",
                    "Cannot assign a user to an inactive branch.",
                    400,
                )

    primary_id = payload.primary_branch_id
    if primary_id is not None and primary_id not in unique_branch_ids:
        return api_error(
            "INVALID_PRIMARY_BRANCH",
            "primary_branch_id must be included in branch_ids.",
            400,
        )
    if primary_id is None and unique_branch_ids:
        primary_id = unique_branch_ids[0]

    # Replace assignments inside actor's authorized scope transactionally
    existing_rows = db.session.execute(
        select(UserBranchAssignment).where(
            UserBranchAssignment.organization_id == ctx.organization_id,
            UserBranchAssignment.user_id == user.id,
        )
    ).scalars().all()
    existing_by_branch = {row.branch_id: row for row in existing_rows}

    target_set = set(unique_branch_ids)
    # Remove assignments no longer in target_set (only within actor's allowed_branches)
    for bid, row in existing_by_branch.items():
        if bid in allowed_branches and bid not in target_set:
            db.session.delete(row)

    for bid in unique_branch_ids:
        if bid in existing_by_branch:
            existing_by_branch[bid].is_active = True
            existing_by_branch[bid].is_primary = (bid == primary_id)
            existing_by_branch[bid].assigned_by = ctx.user_id
        else:
            db.session.add(
                UserBranchAssignment(
                    organization_id=ctx.organization_id,
                    user_id=user.id,
                    branch_id=bid,
                    assigned_by=ctx.user_id,
                    is_primary=(bid == primary_id),
                    is_active=True,
                )
            )

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=primary_id,
        action="user.branch_assignments_updated",
        resource_type="user",
        resource_id=user.id,
        details={"branch_ids": [str(b) for b in unique_branch_ids]},
    )
    db.session.commit()
    return jsonify({"user": _hydrate_users(ctx, [user])[0]}), 200
