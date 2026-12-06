from __future__ import annotations

from tests.conftest import auth_headers, login_user, register_org


def _setup_full_hierarchy(client, prefix: str):
    org = register_org(
        client,
        org_name=f"{prefix} Feed Mills",
        owner_email=f"owner.{prefix}@rbac.feedmill.com",
    )
    owner_tok = org["access_token"]

    d1 = client.post(
        "/api/v1/districts",
        headers=auth_headers(owner_tok),
        json={"name": f"{prefix} District 1", "code": f"{prefix[:3].upper()}D1"},
    ).get_json()["district"]
    d2 = client.post(
        "/api/v1/districts",
        headers=auth_headers(owner_tok),
        json={"name": f"{prefix} District 2", "code": f"{prefix[:3].upper()}D2"},
    ).get_json()["district"]

    b1 = client.post(
        "/api/v1/branches",
        headers=auth_headers(owner_tok),
        json={"district_id": d1["id"], "name": f"{prefix} Branch 1", "code": f"{prefix[:3].upper()}B1"},
    ).get_json()["branch"]
    b2 = client.post(
        "/api/v1/branches",
        headers=auth_headers(owner_tok),
        json={"district_id": d2["id"], "name": f"{prefix} Branch 2", "code": f"{prefix[:3].upper()}B2"},
    ).get_json()["branch"]

    # Create District Manager (District 1)
    dm_res = client.post(
        "/api/v1/users",
        headers=auth_headers(owner_tok),
        json={
            "full_name": "District Mgr 1",
            "email": f"dm.{prefix}@rbac.feedmill.com",
            "password": "UserPass123",
            "role_code": "district_manager",
            "district_id": d1["id"],
        },
    )
    assert dm_res.status_code == 201
    dm_tok = login_user(client, f"dm.{prefix}@rbac.feedmill.com", "UserPass123").get_json()["access_token"]

    # Create Branch Manager (Branch 1)
    bm_res = client.post(
        "/api/v1/users",
        headers=auth_headers(owner_tok),
        json={
            "full_name": "Branch Mgr 1",
            "email": f"bm.{prefix}@rbac.feedmill.com",
            "password": "UserPass123",
            "role_code": "branch_manager",
            "branch_ids": [b1["id"]],
        },
    )
    assert bm_res.status_code == 201
    bm_tok = login_user(client, f"bm.{prefix}@rbac.feedmill.com", "UserPass123").get_json()["access_token"]

    # Create Data Entry Operator (Branch 1)
    op_res = client.post(
        "/api/v1/users",
        headers=auth_headers(owner_tok),
        json={
            "full_name": "Operator 1",
            "email": f"op.{prefix}@rbac.feedmill.com",
            "password": "UserPass123",
            "role_code": "data_entry_operator",
            "branch_ids": [b1["id"]],
        },
    )
    assert op_res.status_code == 201
    op_tok = login_user(client, f"op.{prefix}@rbac.feedmill.com", "UserPass123").get_json()["access_token"]

    # Create Accountant (Branch 1)
    acc_res = client.post(
        "/api/v1/users",
        headers=auth_headers(owner_tok),
        json={
            "full_name": "Accountant 1",
            "email": f"acc.{prefix}@rbac.feedmill.com",
            "password": "UserPass123",
            "role_code": "accountant",
            "branch_ids": [b1["id"]],
        },
    )
    assert acc_res.status_code == 201
    acc_tok = login_user(client, f"acc.{prefix}@rbac.feedmill.com", "UserPass123").get_json()["access_token"]

    return {
        "org": org["organization"],
        "d1": d1,
        "d2": d2,
        "b1": b1,
        "b2": b2,
        "owner_tok": owner_tok,
        "dm_tok": dm_tok,
        "bm_tok": bm_tok,
        "op_tok": op_tok,
        "acc_tok": acc_tok,
    }


def test_role_based_restrictions_across_all_five_roles(client):
    env = _setup_full_hierarchy(client, "rbac1")

    # 1. Company Owner: full Admin access, NOT accountant module
    assert client.get("/api/v1/dashboard/admin", headers=auth_headers(env["owner_tok"])).status_code == 200
    assert client.get("/api/v1/permissions", headers=auth_headers(env["owner_tok"])).status_code == 200
    assert client.get("/api/v1/audit-logs", headers=auth_headers(env["owner_tok"])).status_code == 200
    assert client.get("/api/v1/accountant/dashboard", headers=auth_headers(env["owner_tok"])).status_code == 403

    # 2. District Manager restrictions
    dm_branches = client.get("/api/v1/branches", headers=auth_headers(env["dm_tok"])).get_json()["branches"]
    assert [b["id"] for b in dm_branches] == [env["b1"]["id"]]
    # Can create branch inside District 1
    dm_create_ok = client.post(
        "/api/v1/branches",
        headers=auth_headers(env["dm_tok"]),
        json={"district_id": env["d1"]["id"], "name": "DM Added Branch", "code": "DMBR1"},
    )
    assert dm_create_ok.status_code == 201
    # Cannot create branch inside District 2
    dm_create_bad = client.post(
        "/api/v1/branches",
        headers=auth_headers(env["dm_tok"]),
        json={"district_id": env["d2"]["id"], "name": "Illegal D2 Branch", "code": "DMBR2"},
    )
    assert dm_create_bad.status_code == 403
    # Cannot create districts, update org settings, or edit permissions
    assert client.post("/api/v1/districts", headers=auth_headers(env["dm_tok"]), json={"name": "Nope", "code": "NO1"}).status_code == 403
    assert client.patch("/api/v1/organizations/current", headers=auth_headers(env["dm_tok"]), json={"name": "Nope"}).status_code == 403
    assert client.get("/api/v1/permissions", headers=auth_headers(env["dm_tok"])).status_code == 403

    # 3. Branch Manager restrictions
    bm_branches = client.get("/api/v1/branches", headers=auth_headers(env["bm_tok"])).get_json()["branches"]
    assert [b["id"] for b in bm_branches] == [env["b1"]["id"]]
    # Cannot create branch or district
    assert client.post("/api/v1/branches", headers=auth_headers(env["bm_tok"]), json={"district_id": env["d1"]["id"], "name": "BM Br", "code": "BMB1"}).status_code == 403
    # Can create Data Entry Operator in Branch 1
    bm_create_op = client.post(
        "/api/v1/users",
        headers=auth_headers(env["bm_tok"]),
        json={
            "full_name": "BM Created Operator",
            "email": "bm.op@rbac.feedmill.com",
            "password": "UserPass123",
            "role_code": "data_entry_operator",
            "branch_ids": [env["b1"]["id"]],
        },
    )
    assert bm_create_op.status_code == 201
    # Cannot escalate role (cannot create branch_manager or company_owner)
    bm_escalate = client.post(
        "/api/v1/users",
        headers=auth_headers(env["bm_tok"]),
        json={
            "full_name": "Escalate",
            "email": "esc@rbac.feedmill.com",
            "password": "UserPass123",
            "role_code": "company_owner",
            "branch_ids": [env["b1"]["id"]],
        },
    )
    assert bm_escalate.status_code == 403
    # Cannot assign operator to unassigned Branch 2
    bm_other_branch = client.post(
        "/api/v1/users",
        headers=auth_headers(env["bm_tok"]),
        json={
            "full_name": "Wrong Branch Op",
            "email": "wrongbr@rbac.feedmill.com",
            "password": "UserPass123",
            "role_code": "data_entry_operator",
            "branch_ids": [env["b2"]["id"]],
        },
    )
    assert bm_other_branch.status_code in (400, 403)

    # 4. Data Entry Operator restrictions
    assert client.get("/api/v1/dashboard/admin", headers=auth_headers(env["op_tok"])).status_code == 200
    op_branches = client.get("/api/v1/branches", headers=auth_headers(env["op_tok"])).get_json()["branches"]
    assert [b["id"] for b in op_branches] == [env["b1"]["id"]]
    assert client.get("/api/v1/districts", headers=auth_headers(env["op_tok"])).status_code == 403
    assert client.get("/api/v1/users", headers=auth_headers(env["op_tok"])).status_code == 403
    assert client.patch("/api/v1/organizations/current", headers=auth_headers(env["op_tok"]), json={"name": "Hack"}).status_code == 403
    assert client.get("/api/v1/accountant/dashboard", headers=auth_headers(env["op_tok"])).status_code == 403

    # 5. Accountant module strict isolation
    acc_dash = client.get("/api/v1/accountant/dashboard", headers=auth_headers(env["acc_tok"]))
    assert acc_dash.status_code == 200
    dash_json = acc_dash.get_json()
    assert dash_json["organization"]["id"] == env["org"]["id"]
    assert [b["id"] for b in dash_json["authorized_branches"]] == [env["b1"]["id"]]

    # Accountant cannot view unauthorized Branch 2
    assert client.get(f"/api/v1/accountant/branches/{env['b2']['id']}", headers=auth_headers(env["acc_tok"])).status_code == 403
    # Accountant can view authorized Branch 1
    assert client.get(f"/api/v1/accountant/branches/{env['b1']['id']}", headers=auth_headers(env["acc_tok"])).status_code == 200

    # Accountant CANNOT access ANY Admin endpoint
    for method, path in (
        ("GET", "/api/v1/dashboard/admin"),
        ("GET", "/api/v1/districts"),
        ("GET", "/api/v1/branches"),
        ("GET", "/api/v1/users"),
        ("GET", "/api/v1/roles"),
        ("GET", "/api/v1/permissions"),
        ("GET", "/api/v1/audit-logs"),
        ("GET", "/api/v1/organizations/current"),
        ("PATCH", "/api/v1/organizations/current"),
    ):
        resp = client.open(path, method=method, headers=auth_headers(env["acc_tok"]), json={})
        assert resp.status_code == 403, f"Accountant must be denied {method} {path}"


def test_configurable_permissions_and_module_boundary(client):
    env_a = _setup_full_hierarchy(client, "permA")
    env_b = _setup_full_hierarchy(client, "permB")

    roles_a = client.get("/api/v1/roles", headers=auth_headers(env_a["owner_tok"])).get_json()["roles"]
    op_role_a = next(r for r in roles_a if r["code"] == "data_entry_operator")
    acc_role_a = next(r for r in roles_a if r["code"] == "accountant")
    owner_role_a = next(r for r in roles_a if r["code"] == "company_owner")

    # Grant district.read to data_entry_operator ONLY in Org A
    grant = client.put(
        f"/api/v1/roles/{op_role_a['id']}/permissions",
        headers=auth_headers(env_a["owner_tok"]),
        json={"permission_codes": ["admin.dashboard.read", "org.read", "branch.read", "district.read"]},
    )
    assert grant.status_code == 200

    # Operator A now has district.read; Operator B STILL does NOT!
    assert client.get("/api/v1/districts", headers=auth_headers(env_a["op_tok"])).status_code == 200
    assert client.get("/api/v1/districts", headers=auth_headers(env_b["op_tok"])).status_code == 403

    # Module boundary: cannot grant Admin permissions to Accountant role
    cross_mod = client.put(
        f"/api/v1/roles/{acc_role_a['id']}/permissions",
        headers=auth_headers(env_a["owner_tok"]),
        json={"permission_codes": ["accountant.dashboard.read", "user.create"]},
    )
    assert cross_mod.status_code == 400
    assert cross_mod.get_json()["error"]["code"] == "MODULE_BOUNDARY_VIOLATION"

    # Owner lockout guard: cannot strip permission.manage from company_owner
    lockout = client.put(
        f"/api/v1/roles/{owner_role_a['id']}/permissions",
        headers=auth_headers(env_a["owner_tok"]),
        json={"permission_codes": ["org.read"]},
    )
    assert lockout.status_code == 400
    assert lockout.get_json()["error"]["code"] == "PROTECTED_PERMISSIONS_REQUIRED"
