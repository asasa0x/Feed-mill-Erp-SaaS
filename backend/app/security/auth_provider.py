from __future__ import annotations

from dataclasses import dataclass
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import current_app

from app.security.jwt_utils import (
    decode_password_reset_token,
    issue_local_access_token,
    issue_password_reset_token,
    revoked_tokens,
)

_password_hasher = PasswordHasher()
_test_password_hasher = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)


class AuthProviderError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass
class AuthSignInResult:
    auth_user_id: uuid.UUID
    access_token: str
    expires_in: int
    jti: str | None = None


def _active_hasher() -> PasswordHasher:
    try:
        if current_app.config.get("TESTING"):
            return _test_password_hasher
    except RuntimeError:
        pass
    return _password_hasher


def hash_password(password: str) -> str:
    return _active_hasher().hash(password)


def verify_password_hash(password_hash: str, plain_password: str) -> bool:
    if not password_hash:
        return False
    try:
        return _active_hasher().verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


class AuthProvider:
    """Unified authentication abstraction supporting Supabase Auth & Argon2id local/test mode."""

    def _is_supabase(self) -> bool:
        return current_app.config.get("AUTH_PROVIDER", "local_jwt") == "supabase"

    def _supabase_admin_client(self):
        from supabase import create_client

        url = current_app.config.get("SUPABASE_URL")
        key = current_app.config.get("SUPABASE_SERVICE_ROLE_KEY")
        if not url or not key:
            raise AuthProviderError(
                "AUTH_NOT_CONFIGURED",
                "Supabase server credentials are not configured.",
                503,
            )
        return create_client(url, key)

    def _supabase_anon_client(self):
        from supabase import create_client

        url = current_app.config.get("SUPABASE_URL")
        key = current_app.config.get("SUPABASE_ANON_KEY")
        if not url or not key:
            raise AuthProviderError(
                "AUTH_NOT_CONFIGURED",
                "Supabase anon credentials are not configured.",
                503,
            )
        return create_client(url, key)

    def create_auth_user(self, email: str, password: str, full_name: str) -> tuple[uuid.UUID, str | None]:
        """Creates an auth identity. Returns (auth_user_id, password_hash_or_none)."""
        if self._is_supabase():
            client = self._supabase_admin_client()
            try:
                res = client.auth.admin.create_user(
                    {
                        "email": email,
                        "password": password,
                        "email_confirm": True,
                        "user_metadata": {"full_name": full_name},
                    }
                )
                return uuid.UUID(str(res.user.id)), None
            except Exception as exc:
                raise AuthProviderError(
                    "AUTH_CREATE_FAILED",
                    f"Unable to register auth user with Supabase: {exc}",
                    400,
                ) from exc

        # Offline dev / automated testing mode: NEVER store plain-text passwords; hash with Argon2id
        return uuid.uuid4(), hash_password(password)

    def delete_auth_user_best_effort(self, auth_user_id: uuid.UUID) -> None:
        if not self._is_supabase():
            return
        try:
            client = self._supabase_admin_client()
            client.auth.admin.delete_user(str(auth_user_id))
        except Exception:
            pass

    def sign_in(self, email: str, password: str, user_profile) -> AuthSignInResult:
        if self._is_supabase():
            client = self._supabase_anon_client()
            try:
                res = client.auth.sign_in_with_password(
                    {"email": email, "password": password}
                )
                if not res.session or not res.user:
                    raise AuthProviderError(
                        "INVALID_CREDENTIALS", "Invalid email or password.", 401
                    )
                return AuthSignInResult(
                    auth_user_id=uuid.UUID(str(res.user.id)),
                    access_token=res.session.access_token,
                    expires_in=int(res.session.expires_in or 3600),
                )
            except AuthProviderError:
                raise
            except Exception as exc:
                raise AuthProviderError(
                    "INVALID_CREDENTIALS", "Invalid email or password.", 401
                ) from exc

        if user_profile is None or not verify_password_hash(
            user_profile.password_hash or "", password
        ):
            raise AuthProviderError(
                "INVALID_CREDENTIALS", "Invalid email or password.", 401
            )

        ttl = int(current_app.config.get("JWT_ACCESS_TTL_SECONDS", 3600))
        token, payload = issue_local_access_token(
            str(user_profile.auth_user_id), user_profile.email, ttl_seconds=ttl
        )
        return AuthSignInResult(
            auth_user_id=user_profile.auth_user_id,
            access_token=token,
            expires_in=ttl,
            jti=payload.get("jti"),
        )

    def request_password_reset(self, email: str, user_profile, redirect_url: str | None = None) -> str | None:
        if self._is_supabase():
            client = self._supabase_anon_client()
            opts = {"redirect_to": redirect_url} if redirect_url else {}
            try:
                client.auth.reset_password_for_email(email, opts)
            except Exception:
                # Never leak account existence
                pass
            return None

        if user_profile is None:
            return None
        return issue_password_reset_token(str(user_profile.auth_user_id), user_profile.email)

    def complete_password_reset(self, token: str, new_password: str, lookup_user_by_auth_id) -> None:
        if self._is_supabase():
            # For Supabase Auth, password recovery confirmation is typically completed
            # with the recovery session access token via Supabase Auth update_user
            raise AuthProviderError(
                "USE_SUPABASE_RECOVERY",
                "Use the Supabase recovery link to set a new password.",
                400,
            )

        payload = decode_password_reset_token(token)
        auth_uid = uuid.UUID(payload["sub"])
        user = lookup_user_by_auth_id(auth_uid)
        if user is None or not user.is_active:
            raise AuthProviderError("RESET_TOKEN_INVALID", "Invalid password reset request.", 400)
        user.password_hash = hash_password(new_password)
        revoked_tokens.revoke(payload.get("jti", ""), payload.get("exp"))

    def sign_out_supabase_best_effort(self, access_token: str) -> None:
        if not self._is_supabase():
            return
        try:
            client = self._supabase_admin_client()
            client.auth.admin.sign_out(access_token)
        except Exception:
            pass


auth_provider = AuthProvider()
