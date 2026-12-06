from __future__ import annotations

from sqlalchemy import select, text

from app.extensions import db
from app.models.entities import UserProfile
from tests.conftest import auth_headers, login_user, register_org


def test_sql_injection_xss_payload_tampering_and_password_hashing(client, app):
    reg = register_org(
        client,
        org_name="<script>alert('xss')</script>Safe Mill Co",
        owner_email="sec.owner@mill.feedmill.com",
        owner_name="<b>Secure Owner</b>",
        password="SecurePassword1",
    )
    tok = reg["access_token"]

    # XSS sanitized cleanly
    assert "<script>" not in reg["organization"]["name"]
    assert "Safe Mill Co" in reg["organization"]["name"]
    assert "<b>" not in reg["user"]["full_name"]
    assert reg["user"]["full_name"] == "Secure Owner"

    # Password is stored hashed with Argon2id (NEVER plain text)
    with app.app_context():
        with db.engine.begin() as conn:
            conn.execute(text("SET LOCAL app.system_bootstrap = 'true'"))
            stored_hash = conn.execute(
                select(UserProfile.password_hash).where(
                    UserProfile.email == "sec.owner@mill.feedmill.com"
                )
            ).scalar_one()
            assert stored_hash is not None
            assert stored_hash != "SecurePassword1"
            assert stored_hash.startswith("$argon2id$")

    # SQL injection attempt on login & branch district filter
    sqli_login = login_user(client, "sec.owner@mill.feedmill.com' OR '1'='1", "anything")
    assert sqli_login.status_code in (401, 422)

    sqli_filter = client.get(
        "/api/v1/branches?district_id=00000000-0000-0000-0000-000000000000' OR '1'='1",
        headers=auth_headers(tok),
    )
    assert sqli_filter.status_code == 400

    # Mass assignment / payload tampering (injecting organization_id or role_id) rejected with 422
    tamper = client.post(
        "/api/v1/districts",
        headers=auth_headers(tok),
        json={
            "name": "Normal District",
            "code": "ND01",
            "organization_id": "00000000-0000-0000-0000-000000000001",
        },
    )
    assert tamper.status_code == 422
    assert tamper.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_security_headers_cors_csrf_and_audit_logs(client):
    reg = register_org(
        client,
        org_name="Headers & CSRF Mill",
        owner_email="csrf.owner@mill.feedmill.com",
        password="CsrfPassword123",
    )
    tok = reg["access_token"]

    # Security headers present on responses
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in health.headers

    # CORS allows configured origin and blocks untrusted origin
    ok_cors = client.get(
        "/api/v1/health", headers={"Origin": "http://localhost:3000"}
    )
    assert ok_cors.headers.get("Access-Control-Allow-Origin") == "http://localhost:3000"

    bad_cors = client.get(
        "/api/v1/health", headers={"Origin": "https://evil-attacker.example"}
    )
    assert bad_cors.headers.get("Access-Control-Allow-Origin") is None

    # Cookie-based auth requires matching X-CSRF-Token on mutating requests
    cookie_login = login_user(
        client, "csrf.owner@mill.feedmill.com", "CsrfPassword123", use_cookie=True
    )
    assert cookie_login.status_code == 200
    csrf_tok = cookie_login.headers.get("X-CSRF-Token")
    assert csrf_tok

    # Without X-CSRF-Token -> rejected with 403 CSRF_VALIDATION_FAILED
    no_csrf = client.post(
        "/api/v1/districts",
        json={"name": "Cookie District", "code": "CK01"},
    )
    assert no_csrf.status_code == 403
    assert no_csrf.get_json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

    # With valid X-CSRF-Token -> succeeds
    with_csrf = client.post(
        "/api/v1/districts",
        headers={"X-CSRF-Token": csrf_tok},
        json={"name": "Cookie District", "code": "CK01"},
    )
    assert with_csrf.status_code == 201

    # Audit logs recorded for org registration, login, and district creation
    logs = client.get("/api/v1/audit-logs", headers=auth_headers(tok)).get_json()["audit_logs"]
    actions = {l["action"] for l in logs}
    assert "organization.registered" in actions
    assert "auth.login_success" in actions
    assert "district.created" in actions
