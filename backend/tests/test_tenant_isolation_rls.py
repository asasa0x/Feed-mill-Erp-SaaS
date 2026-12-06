from __future__ import annotations

from sqlalchemy import text

from app.extensions import db
from tests.conftest import auth_headers, login_user, register_org


def test_strict_cross_tenant_and_branch_isolation_end_to_end(client, app):
    # Provision Organization A: District A1, Branch A1 (and A2)
    org_a = register_org(
        client, org_name="Organization A Feeds", owner_email="owner.a@iso.feedmill.com"
    )
    tok_a = org_a["access_token"]
    dist_a1 = client.post(
        "/api/v1/districts",
        headers=auth_headers(tok_a),
        json={"name": "District A1", "code": "DA1"},
    ).get_json()["district"]
    branch_a1 = client.post(
        "/api/v1/branches",
        headers=auth_headers(tok_a),
        json={"district_id": dist_a1["id"], "name": "Branch A1", "code": "BA1"},
    ).get_json()["branch"]
    branch_a2 = client.post(
        "/api/v1/branches",
        headers=auth_headers(tok_a),
        json={"district_id": dist_a1["id"], "name": "Branch A2", "code": "BA2"},
    ).get_json()["branch"]

    # Provision Organization B: District B1, Branch B1
    org_b = register_org(
        client, org_name="Organization B Feeds", owner_email="owner.b@iso.feedmill.com"
    )
    tok_b = org_b["access_token"]
    dist_b1 = client.post(
        "/api/v1/districts",
        headers=auth_headers(tok_b),
        json={"name": "District B1", "code": "DB1"},
    ).get_json()["district"]
    branch_b1 = client.post(
        "/api/v1/branches",
        headers=auth_headers(tok_b),
        json={"district_id": dist_b1["id"], "name": "Branch B1", "code": "BB1"},
    ).get_json()["branch"]

    user_b_resp = client.post(
        "/api/v1/users",
        headers=auth_headers(tok_b),
        json={
            "full_name": "Branch B1 Manager",
            "email": "bm.b1@iso.feedmill.com",
            "password": "UserPass123",
            "role_code": "branch_manager",
            "branch_ids": [branch_b1["id"]],
        },
    )
    assert user_b_resp.status_code == 201
    user_b = user_b_resp.get_json()["user"]

    bm_a1_resp = client.post(
        "/api/v1/users",
        headers=auth_headers(tok_a),
        json={
            "full_name": "Branch A1 Manager",
            "email": "bm.a1@iso.feedmill.com",
            "password": "UserPass123",
            "role_code": "branch_manager",
            "branch_ids": [branch_a1["id"]],
        },
    )
    assert bm_a1_resp.status_code == 201
    bm_a1_tok = login_user(client, "bm.a1@iso.feedmill.com", "UserPass123").get_json()["access_token"]

    # --- 1. Organization A CANNOT READ Organization B data ---
    a_dists = client.get("/api/v1/districts", headers=auth_headers(tok_a)).get_json()["districts"]
    assert dist_b1["id"] not in [d["id"] for d in a_dists]
    assert client.get(f"/api/v1/districts/{dist_b1['id']}", headers=auth_headers(tok_a)).status_code == 404

    a_branches = client.get("/api/v1/branches", headers=auth_headers(tok_a)).get_json()["branches"]
    assert branch_b1["id"] not in [b["id"] for b in a_branches]
    assert client.get(f"/api/v1/branches/{branch_b1['id']}", headers=auth_headers(tok_a)).status_code == 404

    a_users = client.get("/api/v1/users", headers=auth_headers(tok_a)).get_json()["users"]
    assert user_b["id"] not in [u["id"] for u in a_users]
    assert client.get(f"/api/v1/users/{user_b['id']}", headers=auth_headers(tok_a)).status_code == 404

    assert client.get(f"/api/v1/organizations/{org_b['organization']['id']}", headers=auth_headers(tok_a)).status_code == 403

    # --- 2. Organization A CANNOT MODIFY Organization B data ---
    assert client.patch(f"/api/v1/districts/{dist_b1['id']}", headers=auth_headers(tok_a), json={"name": "Tampered"}).status_code == 404
    assert client.patch(f"/api/v1/branches/{branch_b1['id']}", headers=auth_headers(tok_a), json={"name": "Tampered"}).status_code == 404
    assert client.patch(f"/api/v1/users/{user_b['id']}", headers=auth_headers(tok_a), json={"full_name": "Tampered"}).status_code == 404
    assert client.put(f"/api/v1/users/{user_b['id']}/branches", headers=auth_headers(tok_a), json={"branch_ids": [branch_a1["id"]]}).status_code == 404
    assert client.put(f"/api/v1/users/{bm_a1_resp.get_json()['user']['id']}/branches", headers=auth_headers(tok_a), json={"branch_ids": [branch_b1["id"]]}).status_code == 400
    assert client.patch(f"/api/v1/organizations/{org_b['organization']['id']}", headers=auth_headers(tok_a), json={"name": "Tampered"}).status_code == 403

    # --- 3. Organization A CANNOT DELETE / DEACTIVATE Organization B data ---
    assert client.delete(f"/api/v1/districts/{dist_b1['id']}", headers=auth_headers(tok_a)).status_code == 404
    assert client.post(f"/api/v1/districts/{dist_b1['id']}/deactivate", headers=auth_headers(tok_a)).status_code == 404
    assert client.post(f"/api/v1/branches/{branch_b1['id']}/deactivate", headers=auth_headers(tok_a)).status_code == 404
    assert client.post(f"/api/v1/users/{user_b['id']}/deactivate", headers=auth_headers(tok_a)).status_code == 404

    # Verify Org B records remain completely untouched
    b_check = client.get(f"/api/v1/branches/{branch_b1['id']}", headers=auth_headers(tok_b)).get_json()["branch"]
    assert b_check["name"] == "Branch B1"
    assert b_check["is_active"] is True

    # --- 4. Branch A1 CANNOT ACCESS Branch A2 OR Branch B1 ---
    bm_a1_branches = client.get("/api/v1/branches", headers=auth_headers(bm_a1_tok)).get_json()["branches"]
    assert [b["id"] for b in bm_a1_branches] == [branch_a1["id"]]
    assert client.get(f"/api/v1/branches/{branch_a2['id']}", headers=auth_headers(bm_a1_tok)).status_code == 404
    assert client.get(f"/api/v1/branches/{branch_b1['id']}", headers=auth_headers(bm_a1_tok)).status_code == 404

    # --- 5. Direct PostgreSQL RLS verification via SQLAlchemy live DB engine ---
    with app.app_context():
        with db.engine.begin() as conn:
            conn.execute(text("SET LOCAL ROLE erp_app_user"))
            conn.execute(text("SET LOCAL app.system_bootstrap = 'false'"))
            conn.execute(
                text("SELECT set_config('app.current_organization_id', :oid, true)"),
                {"oid": org_a["organization"]["id"]},
            )
            conn.execute(text("SET LOCAL app.current_scope_level = 'organization'"))
            rows = conn.execute(text("SELECT id::text FROM branches")).scalars().all()
            assert branch_a1["id"] in rows
            assert branch_b1["id"] not in rows
