from __future__ import annotations

from datetime import datetime, timedelta, timezone
import threading
import uuid

import jwt
from flask import current_app


class TokenError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class RevokedTokenStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._revoked: dict[str, float] = {}

    def revoke(self, jti: str, exp_ts: float | None = None) -> None:
        if not jti:
            return
        expires = exp_ts or (datetime.now(timezone.utc).timestamp() + 86400)
        with self._lock:
            self._revoked[jti] = expires
            # Prune expired entries occasionally
            if len(self._revoked) > 5000:
                now = datetime.now(timezone.utc).timestamp()
                self._revoked = {k: v for k, v in self._revoked.items() if v > now}

    def is_revoked(self, jti: str | None) -> bool:
        if not jti:
            return False
        with self._lock:
            return jti in self._revoked

    def reset(self) -> None:
        with self._lock:
            self._revoked.clear()


revoked_tokens = RevokedTokenStore()


def issue_local_access_token(
    auth_user_id: str,
    email: str,
    ttl_seconds: int | None = None,
) -> tuple[str, dict]:
    now = datetime.now(timezone.utc)
    ttl = ttl_seconds if ttl_seconds is not None else int(current_app.config.get("JWT_ACCESS_TTL_SECONDS", 3600))
    jti = str(uuid.uuid4())
    payload = {
        "sub": str(auth_user_id),
        "email": email,
        "aud": "authenticated",
        "typ": "access",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
    }
    secret = current_app.config["JWT_SECRET_KEY"]
    token = jwt.encode(payload, secret, algorithm="HS256")
    return token, payload


def issue_local_refresh_token(
    auth_user_id: str,
    email: str,
    ttl_seconds: int | None = None,
) -> tuple[str, dict]:
    now = datetime.now(timezone.utc)
    ttl = (
        ttl_seconds
        if ttl_seconds is not None
        else int(current_app.config.get("JWT_REFRESH_TTL_SECONDS", 2592000))
    )
    jti = str(uuid.uuid4())
    payload = {
        "sub": str(auth_user_id),
        "email": email,
        "aud": "refresh",
        "typ": "refresh",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
    }
    secret = current_app.config["JWT_SECRET_KEY"]
    token = jwt.encode(payload, secret, algorithm="HS256")
    return token, payload


def decode_refresh_token(token: str) -> dict:
    secret = current_app.config["JWT_SECRET_KEY"]
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="refresh",
            options={"require": ["sub", "exp", "iat", "typ", "jti"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("REFRESH_TOKEN_EXPIRED", "Session refresh token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("REFRESH_TOKEN_INVALID", "Invalid session refresh token.") from exc

    if payload.get("typ") != "refresh":
        raise TokenError("REFRESH_TOKEN_INVALID", "Token is not a refresh token.")
    if revoked_tokens.is_revoked(payload.get("jti")):
        raise TokenError("TOKEN_REVOKED", "Session has been logged out.")
    return payload


def issue_password_reset_token(auth_user_id: str, email: str) -> str:
    now = datetime.now(timezone.utc)
    ttl = int(current_app.config.get("JWT_RESET_TTL_SECONDS", 900))
    payload = {
        "sub": str(auth_user_id),
        "email": email,
        "typ": "password_reset",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
    }
    secret = current_app.config["JWT_SECRET_KEY"]
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_password_reset_token(token: str) -> dict:
    secret = current_app.config["JWT_SECRET_KEY"]
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"], options={"require": ["sub", "exp", "typ", "jti"]})
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("RESET_TOKEN_EXPIRED", "Password reset token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("RESET_TOKEN_INVALID", "Password reset token is invalid.") from exc

    if payload.get("typ") != "password_reset":
        raise TokenError("RESET_TOKEN_INVALID", "Token is not a password reset token.")
    if revoked_tokens.is_revoked(payload.get("jti")):
        raise TokenError("RESET_TOKEN_USED", "Password reset token has already been used.")
    return payload


def decode_access_token(token: str) -> dict:
    provider = current_app.config.get("AUTH_PROVIDER", "local_jwt")
    secrets_to_try: list[str] = []
    if provider == "supabase" and current_app.config.get("SUPABASE_JWT_SECRET"):
        secrets_to_try.append(current_app.config["SUPABASE_JWT_SECRET"])
    else:
        secrets_to_try.append(current_app.config["JWT_SECRET_KEY"])
        if current_app.config.get("SUPABASE_JWT_SECRET"):
            secrets_to_try.append(current_app.config["SUPABASE_JWT_SECRET"])

    last_error: Exception | None = None
    for secret in secrets_to_try:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                audience="authenticated",
                options={"require": ["sub", "exp", "iat"]},
            )
            if payload.get("typ") in ("password_reset", "refresh"):
                raise TokenError("INVALID_TOKEN", "Non-access tokens cannot be used for API access.")
            if revoked_tokens.is_revoked(payload.get("jti")):
                raise TokenError("TOKEN_REVOKED", "Session has been logged out.")
            return payload
        except jwt.ExpiredSignatureError as exc:
            raise TokenError("TOKEN_EXPIRED", "Authentication token has expired.") from exc
        except TokenError:
            raise
        except jwt.InvalidTokenError as exc:
            last_error = exc
            continue

    raise TokenError("INVALID_TOKEN", "Invalid authentication token.") from last_error
