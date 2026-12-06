from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

import jwt

from tests.conftest import auth_headers, login_user, register_org


def test_auth_full_lifecycle_and_error_handling(client, app):
    reg = register_org(
        client,
        org_name="Auth Test Mill",
        owner_email="auth.owner@mill.feedmill.com",
        owner_name="Auth Owner",
        password="ValidPassword123",
    )
    token = reg["access_token"]

    # 1. Valid login
    login_resp = login_user(client, "auth.owner@mill.feedmill.com", "ValidPassword123")
    assert login_resp.status_code == 200
    login_data = login_resp.get_json()
    assert login_data["access_token"]
    assert login_data["module"] == "admin"
    assert login_data["user"]["email"] == "auth.owner@mill.feedmill.com"
    assert "password_hash" not in login_data["user"]

    # 2. Invalid password
    bad_pwd = login_user(client, "auth.owner@mill.feedmill.com", "WrongPassword999")
    assert bad_pwd.status_code == 401
    assert bad_pwd.get_json()["error"]["code"] == "INVALID_CREDENTIALS"

    # 3. Unauthenticated API requests rejected
    for path in (
        "/api/v1/auth/me",
        "/api/v1/organizations/current",
        "/api/v1/districts",
        "/api/v1/branches",
        "/api/v1/users",
        "/api/v1/roles",
        "/api/v1/dashboard/admin",
        "/api/v1/accountant/dashboard",
    ):
        r = client.get(path)
        assert r.status_code == 401, f"Expected 401 for unauthenticated GET {path}"

    # 4. Expired token rejected
    expired_payload = {
        "sub": reg["user"]["auth_user_id"],
        "email": reg["user"]["email"],
        "aud": "authenticated",
        "typ": "access",
        "jti": str(uuid.uuid4()),
        "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
        "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
    }
    expired_tok = jwt.encode(
        expired_payload, app.config["JWT_SECRET_KEY"], algorithm="HS256"
    )
    r_exp = client.get("/api/v1/auth/me", headers=auth_headers(expired_tok))
    assert r_exp.status_code == 401
    assert r_exp.get_json()["error"]["code"] == "TOKEN_EXPIRED"

    # 5. Tampered / invalid signature token rejected
    bad_tok = jwt.encode(
        {
            "sub": reg["user"]["auth_user_id"],
            "aud": "authenticated",
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
        },
        "wrong-secret-key-not-matching-32-plus-bytes-long",
        algorithm="HS256",
    )
    r_bad = client.get("/api/v1/auth/me", headers=auth_headers(bad_tok))
    assert r_bad.status_code == 401
    assert r_bad.get_json()["error"]["code"] == "INVALID_TOKEN"

    # 6. Logout immediately invalidates session token
    me_before = client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert me_before.status_code == 200

    logout_resp = client.post("/api/v1/auth/logout", headers=auth_headers(token))
    assert logout_resp.status_code == 200

    me_after = client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert me_after.status_code == 401
    assert me_after.get_json()["error"]["code"] == "TOKEN_REVOKED"


def test_password_reset_and_profile_update(client):
    register_org(
        client,
        org_name="Reset Flow Mill",
        owner_email="reset.owner@mill.feedmill.com",
        password="InitialPassword1",
    )

    forgot = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "reset.owner@mill.feedmill.com"},
    )
    assert forgot.status_code == 200
    reset_token = forgot.get_json().get("reset_token")
    assert reset_token

    # Reset token cannot be used as an API access token
    misuse = client.get("/api/v1/auth/me", headers=auth_headers(reset_token))
    assert misuse.status_code == 401

    reset_ok = client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_token, "new_password": "UpdatedPassword2"},
    )
    assert reset_ok.status_code == 200

    # Reuse of consumed reset token fails
    reset_reuse = client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_token, "new_password": "AnotherPassword3"},
    )
    assert reset_reuse.status_code == 400

    # Old password fails, new password succeeds
    assert login_user(client, "reset.owner@mill.feedmill.com", "InitialPassword1").status_code == 401
    relogin = login_user(client, "reset.owner@mill.feedmill.com", "UpdatedPassword2")
    assert relogin.status_code == 200
    new_tok = relogin.get_json()["access_token"]

    # Update own profile
    prof = client.patch(
        "/api/v1/auth/profile",
        headers=auth_headers(new_tok),
        json={"full_name": "Updated Owner Name", "phone": "+92-300-9999999"},
    )
    assert prof.status_code == 200
    assert prof.get_json()["user"]["full_name"] == "Updated Owner Name"


def test_auth_rate_limiting(client, app):
    orig = app.config["RATE_LIMIT_AUTH_MAX_REQUESTS"]
    app.config["RATE_LIMIT_AUTH_MAX_REQUESTS"] = 3
    try:
        for _ in range(3):
            r = login_user(client, "nobody@rate.feedmill.com", "SomePass123")
            assert r.status_code == 401
        blocked = login_user(client, "nobody@rate.feedmill.com", "SomePass123")
        assert blocked.status_code == 429
        assert blocked.get_json()["error"]["code"] == "RATE_LIMITED"
        assert "Retry-After" in blocked.headers
    finally:
        app.config["RATE_LIMIT_AUTH_MAX_REQUESTS"] = orig
