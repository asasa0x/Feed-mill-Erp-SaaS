from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from flask import Blueprint, current_app, g, jsonify
from sqlalchemy import func, select

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import (
    Branch,
    District,
    Organization,
    Permission,
    Role,
    RolePermission,
    Subscription,
    UserBranchAssignment,
    UserProfile,
)
from app.schemas.payloads import (
    ForgotPasswordSchema,
    LoginSchema,
    RegisterOrganizationSchema,
    ResetPasswordSchema,
    UpdateOwnProfileSchema,
)
from app.security.auth_provider import AuthProviderError, auth_provider
from app.security.csrf import generate_csrf_token
from app.security.jwt_utils import TokenError, revoked_tokens
from app.security.rate_limit import limit_auth_requests
from app.security.rbac import AuthContext, require_auth
from app.security.rls import activate_system_bootstrap
from app.services.audit_service import record_audit_event
from app.services.provisioning_service import (
    ProvisioningError,
    register_organization_and_owner,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")


def _build_session_payload(user: UserProfile, org: Organization, role: Role, permissions: list[str], branches: list[dict], district_name: str | None) -> dict:
    return {
        "user": user.to_dict(
            role=role,
            branch_assignments=branches,
            district_name=district_name,
        ),
        "organization": org.to_dict(),
        "module": role.module,
        "scope_level": role.scope_level,
        "is_platform_super_admin": bool(user.is_platform_super_admin),
        "permissions": sorted(permissions),
    }


def _attach_session_cookies(resp, access_token: str, expires_in: int) -> str:
    csrf_token = generate_csrf_token()
    secure = bool(current_app.config.get("COOKIE_SECURE", False))
    samesite = current_app.config.get("COOKIE_SAMESITE", "Lax")
    resp.set_cookie(
        current_app.config.get("AUTH_COOKIE_NAME", "fm_erp_session"),
        access_token,
        max_age=expires_in,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    resp.set_cookie(
        current_app.config.get("CSRF_COOKIE_NAME", "fm_erp_csrf"),
        csrf_token,
        max_age=expires_in,
        httponly=False,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    return csrf_token


@auth_bp.get("/csrf-token")
def get_csrf_token():
    token = generate_csrf_token()
    resp = jsonify({"csrf_token": token})
    resp.set_cookie(
        current_app.config.get("CSRF_COOKIE_NAME", "fm_erp_csrf"),
        token,
        httponly=False,
        secure=bool(current_app.config.get("COOKIE_SECURE", False)),
        samesite=current_app.config.get("COOKIE_SAMESITE", "Lax"),
        path="/",
    )
    return resp, 200


@auth_bp.post("/register")
@limit_auth_requests("register")
def register_organization():
    payload, err = parse_json_payload(RegisterOrganizationSchema)
    if err is not None:
        return err

    try:
        org, owner, owner_role = register_organization_and_owner(payload)
    except ProvisioningError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    # Authenticate the newly created owner to issue initial session token
    try:
        sign_in_res = auth_provider.sign_in(owner.email, payload.password, owner)
    except AuthProviderError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    activate_system_bootstrap(db.session)
    perm_codes = db.session.execute(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(
            RolePermission.organization_id == org.id,
            RolePermission.role_id == owner_role.id,
        )
    ).scalars().all()
    owner.last_login_at = datetime.now(timezone.utc)
    db.session.commit()

    body = {
        "access_token": sign_in_res.access_token,
        "token_type": "Bearer",
        "expires_in": sign_in_res.expires_in,
        **_build_session_payload(owner, org, owner_role, list(perm_codes), [], None),
    }
    return jsonify(body), 201


@auth_bp.post("/login")
@limit_auth_requests("login")
def login():
    payload, err = parse_json_payload(LoginSchema)
    if err is not None:
        return err

    normalized_email = str(payload.email).strip().lower()
    activate_system_bootstrap(db.session)

    user = db.session.execute(
        select(UserProfile).where(func.lower(UserProfile.email) == normalized_email)
    ).scalar_one_or_none()

    try:
        sign_in_res = auth_provider.sign_in(normalized_email, payload.password, user)
    except AuthProviderError as exc:
        if user is not None:
            record_audit_event(
                organization_id=user.organization_id,
                actor_user_id=user.id,
                action="auth.login_failed",
                resource_type="user",
                resource_id=user.id,
                details={"reason": exc.code},
            )
            db.session.commit()
        return api_error("INVALID_CREDENTIALS", "Invalid email or password.", 401)

    if user is None:
        user = db.session.execute(
            select(UserProfile).where(UserProfile.auth_user_id == sign_in_res.auth_user_id)
        ).scalar_one_or_none()
    if user is None:
        return api_error("USER_NOT_PROVISIONED", "User profile is not provisioned in this ERP.", 403)
    if not user.is_active:
        return api_error("USER_INACTIVE", "User account is deactivated.", 403)

    org = db.session.execute(
        select(Organization).where(Organization.id == user.organization_id)
    ).scalar_one_or_none()
    if org is None or org.status != "active":
        return api_error("ORG_INACTIVE", "Organization account is suspended or inactive.", 403)

    role = db.session.execute(
        select(Role).where(
            Role.id == user.role_id,
            Role.organization_id == user.organization_id,
            Role.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if role is None:
        return api_error("ROLE_INVALID", "Assigned role is invalid.", 403)

    perm_codes = db.session.execute(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(
            RolePermission.organization_id == user.organization_id,
            RolePermission.role_id == role.id,
        )
    ).scalars().all()

    assignment_rows = db.session.execute(
        select(UserBranchAssignment, Branch)
        .join(
            Branch,
            (Branch.id == UserBranchAssignment.branch_id)
            & (Branch.organization_id == UserBranchAssignment.organization_id),
        )
        .where(
            UserBranchAssignment.organization_id == user.organization_id,
            UserBranchAssignment.user_id == user.id,
            UserBranchAssignment.is_active.is_(True),
        )
    ).all()
    branches = [
        uba.to_dict(branch_name=branch.name, branch_code=branch.code)
        for uba, branch in assignment_rows
    ]

    district_name = None
    if user.district_id:
        dist = db.session.execute(
            select(District).where(
                District.id == user.district_id,
                District.organization_id == user.organization_id,
            )
        ).scalar_one_or_none()
        district_name = dist.name if dist else None

    user.last_login_at = datetime.now(timezone.utc)
    record_audit_event(
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="auth.login_success",
        resource_type="user",
        resource_id=user.id,
        details={"role": role.code, "module": role.module},
    )
    db.session.commit()

    body = {
        "access_token": sign_in_res.access_token,
        "token_type": "Bearer",
        "expires_in": sign_in_res.expires_in,
        **_build_session_payload(user, org, role, list(perm_codes), branches, district_name),
    }

    resp = jsonify(body)
    if payload.use_cookie:
        csrf_token = _attach_session_cookies(resp, sign_in_res.access_token, sign_in_res.expires_in)
        resp.headers["X-CSRF-Token"] = csrf_token
    return resp, 200


@auth_bp.post("/logout")
@require_auth
def logout():
    ctx: AuthContext = g.auth

    # Immediately revoke current token JTI and advance server-side revocation timestamp
    if ctx.token_jti:
        revoked_tokens.revoke(ctx.token_jti, ctx.token_exp)

    user = db.session.execute(
        select(UserProfile).where(
            UserProfile.id == ctx.user_id,
            UserProfile.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if user is not None:
        user.token_revoked_before = datetime.now(timezone.utc)
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="auth.logout",
            resource_type="user",
            resource_id=ctx.user_id,
            details={},
        )
        db.session.commit()

    auth_provider.sign_out_supabase_best_effort(ctx.raw_token)

    resp = jsonify({"message": "Logged out successfully."})
    resp.delete_cookie(current_app.config.get("AUTH_COOKIE_NAME", "fm_erp_session"), path="/")
    resp.delete_cookie(current_app.config.get("CSRF_COOKIE_NAME", "fm_erp_csrf"), path="/")
    return resp, 200


@auth_bp.post("/forgot-password")
@limit_auth_requests("forgot_password")
def forgot_password():
    payload, err = parse_json_payload(ForgotPasswordSchema)
    if err is not None:
        return err

    normalized_email = str(payload.email).strip().lower()
    activate_system_bootstrap(db.session)
    user = db.session.execute(
        select(UserProfile).where(
            func.lower(UserProfile.email) == normalized_email,
            UserProfile.is_active.is_(True),
        )
    ).scalar_one_or_none()

    reset_token = auth_provider.request_password_reset(
        normalized_email, user, redirect_url=payload.redirect_url
    )
    if user is not None:
        record_audit_event(
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="auth.password_reset_requested",
            resource_type="user",
            resource_id=user.id,
            details={},
        )
        db.session.commit()

    # Never disclose whether an email exists in production
    body: dict = {
        "message": "If an account exists for that email, password reset instructions have been issued."
    }
    if current_app.config.get("TESTING") and reset_token:
        body["reset_token"] = reset_token
    return jsonify(body), 200


@auth_bp.post("/reset-password")
@limit_auth_requests("reset_password")
def reset_password():
    payload, err = parse_json_payload(ResetPasswordSchema)
    if err is not None:
        return err

    activate_system_bootstrap(db.session)

    def _lookup(auth_uid: UUID):
        return db.session.execute(
            select(UserProfile).where(UserProfile.auth_user_id == auth_uid)
        ).scalar_one_or_none()

    try:
        auth_provider.complete_password_reset(
            payload.token, payload.new_password, _lookup
        )
    except (AuthProviderError, TokenError) as exc:
        status = getattr(exc, "status_code", 400)
        return api_error(exc.code, exc.message, status)

    db.session.commit()
    return jsonify({"message": "Password has been reset successfully."}), 200


@auth_bp.get("/me")
@require_auth
def get_me():
    ctx: AuthContext = g.auth

    org = db.session.execute(
        select(Organization).where(Organization.id == ctx.organization_id)
    ).scalar_one()
    user = db.session.execute(
        select(UserProfile).where(
            UserProfile.id == ctx.user_id,
            UserProfile.organization_id == ctx.organization_id,
        )
    ).scalar_one()
    role = db.session.execute(
        select(Role).where(
            Role.id == ctx.role_id,
            Role.organization_id == ctx.organization_id,
        )
    ).scalar_one()
    sub = db.session.execute(
        select(Subscription).where(Subscription.organization_id == ctx.organization_id)
    ).scalar_one_or_none()

    assignment_rows = db.session.execute(
        select(UserBranchAssignment, Branch)
        .join(
            Branch,
            (Branch.id == UserBranchAssignment.branch_id)
            & (Branch.organization_id == UserBranchAssignment.organization_id),
        )
        .where(
            UserBranchAssignment.organization_id == ctx.organization_id,
            UserBranchAssignment.user_id == ctx.user_id,
            UserBranchAssignment.is_active.is_(True),
        )
    ).all()
    branches = [
        uba.to_dict(branch_name=branch.name, branch_code=branch.code)
        for uba, branch in assignment_rows
    ]

    district_name = None
    if user.district_id:
        dist = db.session.execute(
            select(District).where(
                District.id == user.district_id,
                District.organization_id == ctx.organization_id,
            )
        ).scalar_one_or_none()
        district_name = dist.name if dist else None

    data = _build_session_payload(
        user, org, role, list(ctx.permissions), branches, district_name
    )
    data["subscription"] = sub.to_dict() if sub else None
    return jsonify(data), 200


@auth_bp.patch("/profile")
@require_auth
def update_own_profile():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateOwnProfileSchema)
    if err is not None:
        return err

    user = db.session.execute(
        select(UserProfile).where(
            UserProfile.id == ctx.user_id,
            UserProfile.organization_id == ctx.organization_id,
        )
    ).scalar_one()

    changed: dict = {}
    if payload.full_name is not None:
        user.full_name = payload.full_name
        changed["full_name"] = payload.full_name
    if payload.phone is not None:
        user.phone = payload.phone
        changed["phone"] = payload.phone
    if payload.job_title is not None:
        user.job_title = payload.job_title
        changed["job_title"] = payload.job_title

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="profile.updated",
        resource_type="user",
        resource_id=user.id,
        details={"fields": list(changed.keys())},
    )
    db.session.commit()

    role = db.session.execute(
        select(Role).where(
            Role.id == user.role_id, Role.organization_id == ctx.organization_id
        )
    ).scalar_one()
    return jsonify({"user": user.to_dict(role=role)}), 200
