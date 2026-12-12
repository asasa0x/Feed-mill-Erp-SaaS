from __future__ import annotations

import hmac
import secrets
from flask import current_app, jsonify, request


MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def validate_csrf_if_cookie_auth():
    """Enforce CSRF token + Origin check whenever authentication uses cookies.

    Bearer-token-only requests sent via Authorization header are immune to CSRF,
    while cookie-authenticated mutating requests MUST present a matching
    X-CSRF-Token header (double-submit cookie) and an allowed Origin when present.
    """
    if request.method not in MUTATING_METHODS:
        return None
    if request.path.startswith("/api/v1/saas/webhooks/"):
        return None
    if request.path == "/api/v1/auth/refresh":
        origin = (request.headers.get("Origin") or "").rstrip("/")
        allowed_origins = current_app.config.get("CORS_ALLOWED_ORIGINS", [])
        if origin and allowed_origins and origin not in allowed_origins:
            return (
                jsonify(
                    {
                        "error": {
                            "code": "CSRF_ORIGIN_REJECTED",
                            "message": "Request origin is not permitted.",
                        }
                    }
                ),
                403,
            )
        return None

    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return None

    auth_cookie_name = current_app.config.get("AUTH_COOKIE_NAME", "fm_erp_session")
    if auth_cookie_name not in request.cookies:
        return None

    csrf_cookie_name = current_app.config.get("CSRF_COOKIE_NAME", "fm_erp_csrf")
    cookie_token = request.cookies.get(csrf_cookie_name, "")
    header_token = request.headers.get("X-CSRF-Token", "")
    if not cookie_token or not header_token or not hmac.compare_digest(cookie_token, header_token):
        return (
            jsonify(
                {
                    "error": {
                        "code": "CSRF_VALIDATION_FAILED",
                        "message": "Missing or invalid CSRF token for cookie-authenticated request.",
                    }
                }
            ),
            403,
        )

    origin = (request.headers.get("Origin") or "").rstrip("/")
    allowed_origins = current_app.config.get("CORS_ALLOWED_ORIGINS", [])
    if origin and allowed_origins and origin not in allowed_origins:
        return (
            jsonify(
                {
                    "error": {
                        "code": "CSRF_ORIGIN_REJECTED",
                        "message": "Request origin is not permitted.",
                    }
                }
            ),
            403,
        )
    return None
