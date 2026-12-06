from __future__ import annotations

from sqlalchemy import update

from app.extensions import db
from app.models.entities import UserProfile
from app.security.rls import activate_system_bootstrap
from tests.conftest import auth_headers, login_user, register_org


def _promote_super_admin(app, email: str) -> None:
    with app.app_context():
        activate_system_bootstrap(db.session)
        db.session.execute(
            update(UserProfile).where(UserProfile.email == email).values(is_platform_super_admin=True)
        )
        db.session.commit()


def test_subscription_lifecycle_limits_feature_gating_and_notifications(client, app):
    # Provision a Platform Super Admin org + a Tenant org
    sa_org = register_org(client, org_name="Platform HQ", owner_email="sa.phase6@feedmill.com")
    _promote_super_admin(app, "sa.phase6@feedmill.com")
    sa_tok = sa_org["access_token"]

    org = register_org(client, org_name="Limit Test Mill", owner_email="owner.limit6@feedmill.com")
    tok = org["access_token"]
    org_id = org["organization"]["id"]

    # 1. Public/authenticated plan catalog returns 4 configurable plans
    plans_res = client.get("/api/v1/saas/plans", headers=auth_headers(tok))
    assert plans_res.status_code == 200
    assert len(plans_res.get_json()["plans"]) >= 4

    # 2. Initial trial subscription + welcome trial notification present
    sub_res = client.get("/api/v1/saas/subscription", headers=auth_headers(tok)).get_json()
    assert sub_res["subscription"]["plan_code"] == "starter_trial"
    assert sub_res["subscription"]["status"] == "trialing"
    notifs = client.get("/api/v1/saas/notifications", headers=auth_headers(tok)).get_json()["notifications"]
    assert any(n["event_type"] == "trial_starting" for n in notifs)

    # 3. Upgrade to Professional (yearly), then Downgrade to Basic (monthly -> payroll: false!)
    up = client.post(
        "/api/v1/saas/subscription/change-plan",
        headers=auth_headers(tok),
        json={"plan_code": "professional", "billing_cycle": "yearly", "reason": "Expanding branches"},
    )
    assert up.status_code == 200
    assert up.get_json()["event_type"] == "upgraded"
    assert up.get_json()["invoice"]["billing_cycle"] == "yearly"

    down = client.post(
        "/api/v1/saas/subscription/change-plan",
        headers=auth_headers(tok),
        json={"plan_code": "basic", "billing_cycle": "monthly", "reason": "Cost optimization"},
    )
    assert down.status_code == 200
    assert down.get_json()["event_type"] == "downgraded"

    # 4. Feature enforcement: Basic plan excludes payroll -> POST /api/v1/payroll/runs MUST return 403 FEATURE_NOT_IN_PLAN
    d1 = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "Dist 1", "code": "LD1"}).get_json()["district"]
    b1 = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": d1["id"], "name": "Branch 1", "code": "LB1"}).get_json()["branch"]
    blocked_payroll = client.post(
        "/api/v1/payroll/runs",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "period_year": 2026, "period_month": 12},
    )
    assert blocked_payroll.status_code == 403
    assert blocked_payroll.get_json()["error"]["code"] == "FEATURE_NOT_IN_PLAN"

    # 5. Backend row-locked usage limit enforcement (Super Admin sets tight limits: 1 user, 1 branch, 1 district)
    assign = client.post(
        f"/api/v1/super-admin/organizations/{org_id}/assign-plan",
        headers=auth_headers(sa_tok),
        json={"plan_code": "basic", "billing_cycle": "monthly", "status": "active", "max_users": 1, "max_branches": 1, "max_districts": 1, "reason": "Quota enforcement test"},
    )
    assert assign.status_code == 200

    # Adding 2nd district, 2nd branch, and 2nd user MUST all be blocked with 402 PLAN_LIMIT_REACHED!
    d2 = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "Dist 2", "code": "LD2"})
    assert d2.status_code == 402 and d2.get_json()["error"]["code"] == "PLAN_LIMIT_REACHED"

    b2 = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": d1["id"], "name": "Branch 2", "code": "LB2"})
    assert b2.status_code == 402 and b2.get_json()["error"]["code"] == "PLAN_LIMIT_REACHED"

    u2 = client.post("/api/v1/users", headers=auth_headers(tok), json={"full_name": "Extra User", "email": "extra.limit6@feedmill.com", "password": "UserPass123", "role_code": "accountant", "branch_ids": [b1["id"]]})
    assert u2.status_code == 402 and u2.get_json()["error"]["code"] == "PLAN_LIMIT_REACHED"

    # Usage endpoint reflects 100% utilization & upgrade recommendation
    usage = client.get("/api/v1/saas/usage", headers=auth_headers(tok)).get_json()["usage"]
    assert usage["users"]["at_limit"] is True and usage["upgrade_recommended"] is True

    # 6. Renewal & immediate cancellation -> historical data STILL readable (never deleted!)
    renew = client.post("/api/v1/saas/subscription/renew", headers=auth_headers(tok))
    assert renew.status_code == 201 and renew.get_json()["invoice"] is not None

    cancel = client.post("/api/v1/saas/subscription/cancel", headers=auth_headers(tok), json={"immediate": True, "reason": "Seasonal pause"})
    assert cancel.status_code == 200 and cancel.get_json()["subscription"]["status"] == "cancelled"
    # Historical districts & branches remain 100% readable!
    assert len(client.get("/api/v1/branches", headers=auth_headers(tok)).get_json()["branches"]) == 1
    assert len(client.get("/api/v1/saas/history", headers=auth_headers(tok)).get_json()["history"]) >= 4
