from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import wraps
from typing import Callable
from uuid import UUID

from flask import current_app, g, jsonify, request
from sqlalchemy import text

from app.extensions import db
from app.models.entities import (
    Branch,
    Organization,
    Permission,
    Role,
    RolePermission,
    UserBranchAssignment,
    UserProfile,
)
from app.security.jwt_utils import TokenError, decode_access_token
from app.security.rls import RLSContext, activate_system_bootstrap, activate_tenant_rls

# Canonical default roles seeded for every newly registered organization
DEFAULT_ORG_ROLES: list[dict] = [
    {
        "code": "company_owner",
        "name": "Company Owner",
        "module": "admin",
        "scope_level": "organization",
        "description": "Full organization-wide administrative control including settings, districts, branches, users, and permissions.",
        "permissions": [
            "admin.dashboard.read",
            "org.read",
            "org.update",
            "district.read",
            "district.create",
            "district.update",
            "district.deactivate",
            "branch.read",
            "branch.create",
            "branch.update",
            "branch.deactivate",
            "user.read",
            "user.create",
            "user.update",
            "user.deactivate",
            "branch_assignment.manage",
            "permission.read",
            "permission.manage",
            "audit.read",
            "inventory.view",
            "inventory.create",
            "inventory.update",
            "inventory.manage_products",
            "inventory.manage_warehouses",
            "inventory.opening_stock",
            "inventory.stock_in",
            "inventory.stock_out",
            "inventory.adjust",
            "inventory.transfer",
            "inventory.approve",
            "inventory.reports",
            "inventory.export",
            "production.view",
            "production.manage_formulas",
            "production.create_plan",
            "production.approve_plan",
            "production.create_batch",
            "production.start_batch",
            "production.issue_materials",
            "production.record_consumption",
            "production.record_output",
            "production.record_wastage",
            "production.manage_quality",
            "production.approve_quality",
            "production.complete_batch",
            "production.view_reports",
            "production.export_reports",
            "production.view_costs",
            "suppliers.view",
            "suppliers.manage",
            "purchases.view",
            "purchases.create",
            "purchases.approve",
            "purchases.receive",
            "purchases.cancel",
            "purchases.reports",
            "customers.view",
            "customers.manage",
            "sales.view",
            "sales.create",
            "sales.approve",
            "sales.dispatch",
            "sales.cancel",
            "sales.reports",
            "accounting.coa.view",
            "accounting.coa.manage",
            "accounting.periods.manage",
            "accounting.journals.view",
            "accounting.journals.create",
            "accounting.journals.approve",
            "accounting.journals.post",
            "accounting.ledger.view",
            "accounting.mappings.manage",
            "finance.taxes.manage",
            "finance.ap.view",
            "finance.ap.manage",
            "finance.ar.view",
            "finance.ar.manage",
            "finance.cash_bank.view",
            "finance.cash_bank.manage",
            "finance.expenses.view",
            "finance.expenses.manage",
            "finance.expenses.approve",
            "finance.reports.view",
            "payroll.employees.view",
            "payroll.employees.manage",
            "payroll.salaries.view",
            "payroll.runs.manage",
            "payroll.runs.approve",
            "payroll.runs.post",
            "payroll.payments.manage",
            "subscription.view",
            "subscription.manage",
            "billing.view",
            "billing.manage",
            "billing.pay",
            "usage.view",
            "notifications.view",
            "notifications.manage",
        ],
    },
    {
        "code": "district_manager",
        "name": "District Manager",
        "module": "admin",
        "scope_level": "district",
        "description": "Manages branches, branch managers, and operators within an assigned district.",
        "permissions": [
            "admin.dashboard.read",
            "org.read",
            "district.read",
            "branch.read",
            "branch.create",
            "branch.update",
            "branch.deactivate",
            "user.read",
            "user.create",
            "user.update",
            "branch_assignment.manage",
            "inventory.view",
            "inventory.create",
            "inventory.update",
            "inventory.manage_warehouses",
            "inventory.opening_stock",
            "inventory.stock_in",
            "inventory.stock_out",
            "inventory.adjust",
            "inventory.transfer",
            "inventory.approve",
            "inventory.reports",
            "inventory.export",
            "production.view",
            "production.create_plan",
            "production.approve_plan",
            "production.create_batch",
            "production.start_batch",
            "production.issue_materials",
            "production.record_consumption",
            "production.record_output",
            "production.record_wastage",
            "production.manage_quality",
            "production.approve_quality",
            "production.complete_batch",
            "production.view_reports",
            "production.export_reports",
            "production.view_costs",
            "suppliers.view",
            "suppliers.manage",
            "purchases.view",
            "purchases.create",
            "purchases.approve",
            "purchases.receive",
            "purchases.cancel",
            "purchases.reports",
            "customers.view",
            "customers.manage",
            "sales.view",
            "sales.create",
            "sales.approve",
            "sales.dispatch",
            "sales.cancel",
            "sales.reports",
            "accounting.coa.view",
            "accounting.journals.view",
            "accounting.ledger.view",
            "finance.ap.view",
            "finance.ar.view",
            "finance.cash_bank.view",
            "finance.expenses.view",
            "finance.expenses.manage",
            "finance.expenses.approve",
            "finance.reports.view",
            "payroll.employees.view",
            "subscription.view",
            "usage.view",
            "notifications.view",
        ],
    },
    {
        "code": "branch_manager",
        "name": "Branch Manager",
        "module": "admin",
        "scope_level": "branch",
        "description": "Manages assigned branch operations and branch-level staff assignments.",
        "permissions": [
            "admin.dashboard.read",
            "org.read",
            "district.read",
            "branch.read",
            "user.read",
            "user.create",
            "user.update",
            "branch_assignment.manage",
            "inventory.view",
            "inventory.create",
            "inventory.update",
            "inventory.opening_stock",
            "inventory.stock_in",
            "inventory.stock_out",
            "inventory.adjust",
            "inventory.transfer",
            "inventory.reports",
            "production.view",
            "production.create_plan",
            "production.create_batch",
            "production.start_batch",
            "production.issue_materials",
            "production.record_consumption",
            "production.record_output",
            "production.record_wastage",
            "production.manage_quality",
            "production.complete_batch",
            "production.view_reports",
            "production.view_costs",
            "suppliers.view",
            "suppliers.manage",
            "purchases.view",
            "purchases.create",
            "purchases.receive",
            "purchases.reports",
            "customers.view",
            "customers.manage",
            "sales.view",
            "sales.create",
            "sales.dispatch",
            "sales.reports",
            "finance.expenses.view",
            "finance.expenses.manage",
            "payroll.employees.view",
        ],
    },
    {
        "code": "data_entry_operator",
        "name": "Data Entry Operator",
        "module": "admin",
        "scope_level": "branch",
        "description": "Branch-scoped operational user with restricted inventory entry access within assigned branches.",
        "permissions": [
            "admin.dashboard.read",
            "org.read",
            "branch.read",
            "inventory.view",
            "inventory.stock_in",
            "inventory.stock_out",
            "production.view",
            "production.record_consumption",
            "production.record_output",
            "production.record_wastage",
            "suppliers.view",
            "purchases.view",
            "purchases.create",
            "purchases.receive",
            "customers.view",
            "sales.view",
            "sales.create",
            "sales.dispatch",
        ],
    },
    {
        "code": "accountant",
        "name": "Accountant",
        "module": "accountant",
        "scope_level": "branch",
        "description": "Accountant module user with granular Accounting, Finance, Payroll & Read-Only operational access within authorized branches.",
        "permissions": [
            "accountant.dashboard.read",
            "accountant.org.read",
            "accountant.branch.read",
            "accountant.parties.view",
            "accountant.purchases.view",
            "accountant.sales.view",
            "accountant.commercial_reports.view",
            "accountant.coa.view",
            "accountant.ledger.view",
            "accountant.journals.view",
            "accountant.journals.create",
            "accountant.reports.view",
            "accountant.invoices.manage",
            "accountant.payments.record",
            "accountant.billing.view",
            "accountant.notifications.view",
        ],
    },
]

# Roles each admin level is allowed to assign when creating/updating users
MANAGEABLE_TARGET_ROLES: dict[str, set[str]] = {
    "company_owner": {
        "company_owner",
        "district_manager",
        "branch_manager",
        "data_entry_operator",
        "accountant",
    },
    "district_manager": {
        "branch_manager",
        "data_entry_operator",
        "accountant",
    },
    "branch_manager": {
        "data_entry_operator",
    },
}

# Permissions that cannot be removed from company_owner (prevents tenant lockout)
PROTECTED_OWNER_PERMISSIONS: set[str] = {
    "admin.dashboard.read",
    "org.read",
    "org.update",
    "permission.read",
    "permission.manage",
}


@dataclass(frozen=True)
class AuthContext:
    user_id: UUID
    auth_user_id: UUID
    organization_id: UUID
    role_id: UUID
    role_code: str
    role_name: str
    module: str  # 'admin' | 'accountant'
    scope_level: str  # 'organization' | 'district' | 'branch'
    district_id: UUID | None
    branch_ids: tuple[UUID, ...]
    permissions: frozenset[str]
    email: str
    full_name: str
    token_jti: str | None
    token_exp: int | None
    raw_token: str
    is_platform_super_admin: bool = False

    def has_permission(self, permission_code: str) -> bool:
        return permission_code in self.permissions

    def can_access_district(self, district_id: UUID) -> bool:
        if self.scope_level == "organization":
            return True
        if self.scope_level == "district":
            return self.district_id == district_id
        return False

    def can_access_branch(self, branch: Branch) -> bool:
        if branch.organization_id != self.organization_id:
            return False
        if self.scope_level == "organization":
            return True
        if self.scope_level == "district":
            return self.district_id is not None and branch.district_id == self.district_id
        return branch.id in self.branch_ids


def _extract_token_from_request() -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_name = current_app.config.get("AUTH_COOKIE_NAME", "fm_erp_session")
    cookie_token = request.cookies.get(cookie_name)
    if cookie_token:
        return cookie_token.strip()
    return None


def _error(code: str, message: str, status: int):
    return jsonify({"error": {"code": code, "message": message}}), status


def authenticate_request() -> tuple[AuthContext | None, tuple | None]:
    token = _extract_token_from_request()
    if not token:
        return None, _error("UNAUTHENTICATED", "Authentication is required.", 401)

    try:
        payload = decode_access_token(token)
    except TokenError as exc:
        return None, _error(exc.code, exc.message, 401)

    try:
        auth_uid = UUID(str(payload["sub"]))
    except (ValueError, KeyError):
        return None, _error("INVALID_TOKEN", "Invalid subject claim in token.", 401)

    # Controlled bootstrap lookup: resolve user, org, role, permissions & branches in 1 SQL round-trip
    activate_system_bootstrap(db.session)
    try:
        row = db.session.execute(
            text(
                """
                SELECT
                    u.id,
                    u.auth_user_id,
                    u.organization_id,
                    u.role_id,
                    u.district_id,
                    u.email,
                    u.full_name,
                    u.is_active AS user_is_active,
                    u.token_revoked_before,
                    u.is_platform_super_admin,
                    o.status AS org_status,
                    r.code AS role_code,
                    r.name AS role_name,
                    r.module AS role_module,
                    r.scope_level AS role_scope_level,
                    r.is_active AS role_is_active,
                    COALESCE(
                        (
                            SELECT array_agg(p.code)
                            FROM role_permissions rp
                            JOIN permissions p ON p.id = rp.permission_id
                            WHERE rp.organization_id = u.organization_id
                              AND rp.role_id = u.role_id
                        ),
                        ARRAY[]::text[]
                    ) AS perm_codes,
                    COALESCE(
                        (
                            SELECT array_agg(uba.branch_id)
                            FROM user_branch_assignments uba
                            WHERE uba.organization_id = u.organization_id
                              AND uba.user_id = u.id
                              AND uba.is_active = TRUE
                        ),
                        ARRAY[]::uuid[]
                    ) AS branch_ids
                FROM user_profiles u
                LEFT JOIN organizations o ON o.id = u.organization_id
                LEFT JOIN roles r ON r.id = u.role_id AND r.organization_id = u.organization_id
                WHERE u.auth_user_id = :auth_uid
                LIMIT 1
                """
            ),
            {"auth_uid": auth_uid},
        ).mappings().one_or_none()

        if row is None:
            return None, _error("USER_NOT_FOUND", "Authenticated user profile not found.", 401)
        if not row["user_is_active"]:
            return None, _error("USER_INACTIVE", "User account is deactivated.", 403)

        # Verify server-side session invalidation timestamp (strictly older than revoked second)
        token_iat = payload.get("iat")
        revoked_before = row["token_revoked_before"]
        if revoked_before is not None and token_iat is not None:
            revoked_dt = (
                revoked_before.replace(tzinfo=timezone.utc)
                if revoked_before.tzinfo is None
                else revoked_before
            )
            if int(token_iat) < int(revoked_dt.timestamp()):
                return None, _error("TOKEN_REVOKED", "Session has been invalidated. Please log in again.", 401)

        if row["org_status"] != "active":
            return None, _error("ORG_INACTIVE", "Organization is inactive or suspended.", 403)

        if not row["role_code"] or not row["role_is_active"]:
            return None, _error("ROLE_INVALID", "Assigned role is invalid or inactive.", 403)

        branch_ids_raw = row["branch_ids"] or []
        branch_ids_tuple = tuple(
            b if isinstance(b, UUID) else UUID(str(b)) for b in branch_ids_raw
        )
        district_raw = row["district_id"]
        district_uuid = (
            None
            if district_raw is None
            else (district_raw if isinstance(district_raw, UUID) else UUID(str(district_raw)))
        )

        ctx = AuthContext(
            user_id=row["id"] if isinstance(row["id"], UUID) else UUID(str(row["id"])),
            auth_user_id=row["auth_user_id"] if isinstance(row["auth_user_id"], UUID) else UUID(str(row["auth_user_id"])),
            organization_id=row["organization_id"] if isinstance(row["organization_id"], UUID) else UUID(str(row["organization_id"])),
            role_id=row["role_id"] if isinstance(row["role_id"], UUID) else UUID(str(row["role_id"])),
            role_code=row["role_code"],
            role_name=row["role_name"],
            module=row["role_module"],
            scope_level=row["role_scope_level"],
            district_id=district_uuid,
            branch_ids=branch_ids_tuple,
            permissions=frozenset(row["perm_codes"] or []),
            email=row["email"],
            full_name=row["full_name"],
            token_jti=payload.get("jti"),
            token_exp=payload.get("exp"),
            raw_token=token,
            is_platform_super_admin=bool(row["is_platform_super_admin"]),
        )
    finally:
        # End read-only bootstrap transaction before entering tenant-scoped RLS mode
        g.rls_bootstrap = False
        db.session.rollback()

    g.auth = ctx
    g._auth_request_id = id(request._get_current_object())
    # Immediately bind PostgreSQL RLS session variables & non-superuser app role
    activate_tenant_rls(
        db.session,
        RLSContext(
            organization_id=ctx.organization_id,
            user_id=ctx.user_id,
            scope_level=ctx.scope_level,
            district_id=ctx.district_id,
            is_platform_super_admin=ctx.is_platform_super_admin,
        ),
    )
    return ctx, None


def _current_request_auth() -> tuple[AuthContext | None, tuple | None]:
    req_id = id(request._get_current_object())
    ctx: AuthContext | None = getattr(g, "auth", None)
    if ctx is not None and getattr(g, "_auth_request_id", None) == req_id:
        return ctx, None
    return authenticate_request()


def require_auth(fn: Callable) -> Callable:
    @wraps(fn)
    def wrapper(*args, **kwargs):
        ctx, err = _current_request_auth()
        if err is not None:
            return err
        return fn(*args, **kwargs)

    return wrapper


def require_module(expected_module: str) -> Callable:
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            ctx, err = _current_request_auth()
            if err is not None:
                return err
            if ctx.module != expected_module:
                return _error(
                    "MODULE_FORBIDDEN",
                    f"Access denied: endpoint requires '{expected_module}' module access.",
                    403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def require_permission(permission_code: str, module: str | None = None) -> Callable:
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            ctx, err = _current_request_auth()
            if err is not None:
                return err
            if module is not None and ctx.module != module:
                return _error(
                    "MODULE_FORBIDDEN",
                    f"Access denied: endpoint requires '{module}' module access.",
                    403,
                )
            if not ctx.has_permission(permission_code):
                return _error(
                    "PERMISSION_DENIED",
                    f"Missing required permission: {permission_code}.",
                    403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def require_any_permission(*permission_codes: str) -> Callable:
    """Allows access when the authenticated user holds ANY of the listed permissions."""
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            ctx, err = _current_request_auth()
            if err is not None:
                return err
            if not any(ctx.has_permission(code) for code in permission_codes):
                return _error(
                    "PERMISSION_DENIED",
                    f"Missing required permission (one of: {', '.join(permission_codes)}).",
                    403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def require_super_admin(fn: Callable) -> Callable:
    """Strictly enforces platform-level Super Admin authorization verified from PostgreSQL."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        ctx, err = _current_request_auth()
        if err is not None:
            return err
        if not ctx.is_platform_super_admin:
            return _error(
                "SUPER_ADMIN_REQUIRED",
                "Platform Super Admin privileges are required to access this endpoint.",
                403,
            )
        return fn(*args, **kwargs)

    return wrapper
