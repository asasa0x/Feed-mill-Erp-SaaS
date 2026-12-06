from __future__ import annotations

from app.security.auth_provider import AuthProviderError, auth_provider
from app.security.csrf import generate_csrf_token, validate_csrf_if_cookie_auth
from app.security.rate_limit import limit_auth_requests, rate_limiter
from app.security.rbac import (
    AuthContext,
    DEFAULT_ORG_ROLES,
    MANAGEABLE_TARGET_ROLES,
    PROTECTED_OWNER_PERMISSIONS,
    require_auth,
    require_module,
    require_permission,
)

__all__ = [
    "AuthProviderError",
    "auth_provider",
    "generate_csrf_token",
    "validate_csrf_if_cookie_auth",
    "limit_auth_requests",
    "rate_limiter",
    "AuthContext",
    "DEFAULT_ORG_ROLES",
    "MANAGEABLE_TARGET_ROLES",
    "PROTECTED_OWNER_PERMISSIONS",
    "require_auth",
    "require_module",
    "require_permission",
]
