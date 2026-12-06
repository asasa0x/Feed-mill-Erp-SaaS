from __future__ import annotations

import fakeredis
from sqlalchemy import update

from app.extensions import db
from app.models.entities import UserProfile
from app.security.rate_limit import rate_limiter
from app.security.rls import activate_system_bootstrap
from tests.conftest import auth_headers, login_user, register_org


def _promote_super_admin(app, email: str) -> None:
    with app.app_context():
        activate_system_bootstrap(db.session)
        db.session.execute(
            update(UserProfile).where(UserProfile.email == email).values(is_platform_super_admin=True)
        )
        db.session.commit()


def test_super_admin_authorization_tenant_isolation_and_redis_distributed_rate_limiting(client, app):
    org_a = register_org(client, org_name="SA Tenant A", owner_email="owner.sata@feedmill.com")
    org_b = register_org(client, org_name="SA Tenant B", owner_email="owner.satb@feedmill.com")
    tok_a = org_a["access_token"]
    tok_b = org_b["access_token"]

    # 1. Ordinary organization owners MUST be blocked (403 SUPER_ADMIN_REQUIRED) from Super Admin endpoints
    for path in ("/api/v1/super-admin/dashboard", "/api/v1/super-admin/organizations", "/api/v1/super-admin/plans", "/api/v1/super-admin/audit-logs"):
        res = client.get(path, headers=auth_headers(tok_a))
        assert res.status_code == 403
        assert res.get_json()["error"]["code"] == "SUPER_ADMIN_REQUIRED"

    # Cross-tenant billing isolation: Org A invoice cannot be fetched by Org B
    inv_a = client.post(
        "/api/v1/saas/subscription/change-plan",
        headers=auth_headers(tok_a),
        json={"plan_code": "professional", "billing_cycle": "monthly"},
    ).get_json()["invoice"]
    assert client.get(f"/api/v1/saas/invoices/{inv_a['id']}/pdf", headers=auth_headers(tok_b)).status_code == 404

    # 2. Promote Org A owner to Platform Super Admin in DB -> full platform governance access!
    _promote_super_admin(app, "owner.sata@feedmill.com")
    sa_tok = tok_a

    dash = client.get("/api/v1/super-admin/dashboard", headers=auth_headers(sa_tok))
    assert dash.status_code == 200
    assert dash.get_json()["metrics"]["total_organizations"] >= 2

    # Create a new custom configurable plan via Super Admin
    new_plan = client.post(
        "/api/v1/super-admin/plans",
        headers=auth_headers(sa_tok),
        json={"code": "mill_pro_plus", "name": "Mill Pro Plus", "monthly_price": "55000", "yearly_price": "550000", "max_users": 200, "max_branches": 40, "features": {"inventory": True, "payroll": True}},
    )
    assert new_plan.status_code == 201

    # Suspend & reactivate Org B with mandatory audited reason
    org_b_id = org_b["organization"]["id"]
    susp = client.post(
        f"/api/v1/super-admin/organizations/{org_b_id}/status",
        headers=auth_headers(sa_tok),
        json={"status": "suspended", "reason": "Manual compliance hold"},
    )
    assert susp.status_code == 200 and susp.get_json()["organization"]["status"] == "suspended"

    # Org B user is blocked while suspended (ORG_INACTIVE)
    assert client.get("/api/v1/dashboard/admin", headers=auth_headers(tok_b)).status_code == 403

    # Reactivate Org B -> Org B regains access!
    react = client.post(
        f"/api/v1/super-admin/organizations/{org_b_id}/status",
        headers=auth_headers(sa_tok),
        json={"status": "active", "reason": "Compliance review cleared"},
    )
    assert react.status_code == 200
    assert client.get("/api/v1/dashboard/admin", headers=auth_headers(tok_b)).status_code == 200

    # Platform audit logs recorded every sensitive Super Admin action
    logs = client.get("/api/v1/super-admin/audit-logs", headers=auth_headers(sa_tok)).get_json()["audit_logs"]
    actions = {l["action"] for l in logs}
    assert {"super_admin.plan_created", "super_admin.organization_suspended", "super_admin.organization_active"}.issubset(actions)

    # 3. Redis Distributed Rate Limiter verification (via fakeredis shared server simulating multi-worker Redis)
    fake_redis = fakeredis.FakeRedis(decode_responses=True)
    rate_limiter.set_redis_client(fake_redis)
    try:
        assert rate_limiter.backend_mode == "redis"
        ok1, _ = rate_limiter.check("shared_worker_key", 2, 60)
        ok2, _ = rate_limiter.check("shared_worker_key", 2, 60)
        ok3, retry_after = rate_limiter.check("shared_worker_key", 2, 60)
        assert ok1 is True and ok2 is True and ok3 is False and retry_after >= 1

        # Verify general API rate limit returns 429 API_RATE_LIMITED
        old_api_max = app.config["RATE_LIMIT_API_MAX_REQUESTS"]
        app.config["RATE_LIMIT_API_MAX_REQUESTS"] = 2
        rate_limiter.reset()
        try:
            assert client.get("/api/v1/saas/plans", headers=auth_headers(tok_b)).status_code == 200
            assert client.get("/api/v1/saas/plans", headers=auth_headers(tok_b)).status_code == 200
            r3 = client.get("/api/v1/saas/plans", headers=auth_headers(tok_b))
            assert r3.status_code == 429 and r3.get_json()["error"]["code"] == "API_RATE_LIMITED"
        finally:
            app.config["RATE_LIMIT_API_MAX_REQUESTS"] = old_api_max
    finally:
        rate_limiter.set_redis_client(None)
