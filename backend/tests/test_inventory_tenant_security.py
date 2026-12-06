from __future__ import annotations

from tests.conftest import auth_headers, login_user, register_org


def test_inventory_cross_tenant_branch_and_role_security_isolation(client):
    org_a = register_org(client, org_name="Sec Inv Org A", owner_email="owner.seca@feedmill.com")
    org_b = register_org(client, org_name="Sec Inv Org B", owner_email="owner.secb@feedmill.com")
    tok_a = org_a["access_token"]
    tok_b = org_b["access_token"]

    # Provision Org A: District A1 -> Branch A1 (WH A1) & Branch A2 (WH A2)
    da = client.post("/api/v1/districts", headers=auth_headers(tok_a), json={"name": "Dist A", "code": "DSA"}).get_json()["district"]
    ba1 = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": da["id"], "name": "Branch A1", "code": "BA1"}).get_json()["branch"]
    ba2 = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": da["id"], "name": "Branch A2", "code": "BA2"}).get_json()["branch"]
    wha1 = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_a), json={"branch_id": ba1["id"], "code": "WHA1", "name": "WH A1", "warehouse_type": "raw_material"}).get_json()["warehouse"]
    wha2 = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_a), json={"branch_id": ba2["id"], "code": "WHA2", "name": "WH A2", "warehouse_type": "raw_material"}).get_json()["warehouse"]
    cat_a = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_a), json={"name": "Grains A", "code": "GRA", "product_type": "raw_material"}).get_json()["category"]
    prod_a = client.post("/api/v1/inventory/products", headers=auth_headers(tok_a), json={"category_id": cat_a["id"], "product_type": "raw_material", "name": "Maize A", "reorder_level_kg": 100}).get_json()["product"]

    client.post("/api/v1/inventory/opening-stock", headers=auth_headers(tok_a), json={"branch_id": ba1["id"], "warehouse_id": wha1["id"], "product_id": prod_a["id"], "input_unit": "KG", "quantity": 500, "opening_date": "2026-12-01", "reference_number": "OPN-A1"})
    client.post("/api/v1/inventory/opening-stock", headers=auth_headers(tok_a), json={"branch_id": ba2["id"], "warehouse_id": wha2["id"], "product_id": prod_a["id"], "input_unit": "KG", "quantity": 800, "opening_date": "2026-12-01", "reference_number": "OPN-A2"})

    # Provision Org B: District B1 -> Branch B1 (WH B1) + Product B + Stock B
    db_dist = client.post("/api/v1/districts", headers=auth_headers(tok_b), json={"name": "Dist B", "code": "DSB"}).get_json()["district"]
    bb1 = client.post("/api/v1/branches", headers=auth_headers(tok_b), json={"district_id": db_dist["id"], "name": "Branch B1", "code": "BB1"}).get_json()["branch"]
    whb1 = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_b), json={"branch_id": bb1["id"], "code": "WHB1", "name": "WH B1", "warehouse_type": "raw_material"}).get_json()["warehouse"]
    cat_b = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_b), json={"name": "Grains B", "code": "GRB", "product_type": "raw_material"}).get_json()["category"]
    prod_b = client.post("/api/v1/inventory/products", headers=auth_headers(tok_b), json={"category_id": cat_b["id"], "product_type": "raw_material", "name": "Maize B"}).get_json()["product"]
    tx_b = client.post("/api/v1/inventory/stock-in", headers=auth_headers(tok_b), json={"branch_id": bb1["id"], "warehouse_id": whb1["id"], "reference_number": "GRN-B1", "items": [{"product_id": prod_b["id"], "input_unit": "KG", "quantity": 999}]}).get_json()["transaction"]

    # --- 1. Cross-tenant isolation: Org A CANNOT read, update, or delete Org B inventory ---
    a_prods = client.get("/api/v1/inventory/products", headers=auth_headers(tok_a)).get_json()["products"]
    assert prod_b["id"] not in [p["id"] for p in a_prods]
    assert client.get(f"/api/v1/inventory/products/{prod_b['id']}", headers=auth_headers(tok_a)).status_code == 404
    assert client.patch(f"/api/v1/inventory/products/{prod_b['id']}", headers=auth_headers(tok_a), json={"name": "Hacked"}).status_code == 404
    assert client.patch(f"/api/v1/inventory/warehouses/{whb1['id']}", headers=auth_headers(tok_a), json={"name": "Hacked"}).status_code == 404
    assert client.delete(f"/api/v1/inventory/transactions/{tx_b['id']}", headers=auth_headers(tok_a)).status_code == 404

    a_bals = client.get("/api/v1/inventory/balances", headers=auth_headers(tok_a)).get_json()["balances"]
    assert whb1["id"] not in [b["warehouse_id"] for b in a_bals]

    # Org A cannot post stock into Org B's warehouse
    assert (
        client.post(
            "/api/v1/inventory/stock-in",
            headers=auth_headers(tok_a),
            json={"branch_id": bb1["id"], "warehouse_id": whb1["id"], "reference_number": "X-HACK", "items": [{"product_id": prod_a["id"], "input_unit": "KG", "quantity": 10}]},
        ).status_code
        == 404
    )

    # --- 2. Branch-level isolation: Branch A1 manager cannot access Branch A2 stock ---
    client.post(
        "/api/v1/users",
        headers=auth_headers(tok_a),
        json={"full_name": "BM A1", "email": "bm.a1@secinv.com", "password": "UserPass123", "role_code": "branch_manager", "branch_ids": [ba1["id"]]},
    )
    bm_tok = login_user(client, "bm.a1@secinv.com", "UserPass123").get_json()["access_token"]
    bm_bals = client.get("/api/v1/inventory/balances", headers=auth_headers(bm_tok)).get_json()["balances"]
    assert [b["warehouse_id"] for b in bm_bals] == [wha1["id"]]
    # Branch A1 manager CANNOT post stock-out on Branch A2
    assert (
        client.post(
            "/api/v1/inventory/stock-out",
            headers=auth_headers(tok_a if False else bm_tok),
            json={"branch_id": ba2["id"], "warehouse_id": wha2["id"], "reference_number": "BM-CROSS", "items": [{"product_id": prod_a["id"], "input_unit": "KG", "quantity": 10}]},
        ).status_code
        == 403
    )

    # --- 3. Operator & Accountant role restrictions ---
    client.post(
        "/api/v1/users",
        headers=auth_headers(tok_a),
        json={"full_name": "Op A1", "email": "op.a1@secinv.com", "password": "UserPass123", "role_code": "data_entry_operator", "branch_ids": [ba1["id"]]},
    )
    op_tok = login_user(client, "op.a1@secinv.com", "UserPass123").get_json()["access_token"]
    # Operator cannot create products, create warehouses, or post adjustments
    assert client.post("/api/v1/inventory/products", headers=auth_headers(op_tok), json={"category_id": cat_a["id"], "product_type": "raw_material", "name": "Unauth"}).status_code == 403
    assert client.post("/api/v1/inventory/adjustments", headers=auth_headers(op_tok), json={"branch_id": ba1["id"], "warehouse_id": wha1["id"], "product_id": prod_a["id"], "reference_number": "ADJ-UNAUTH", "adjustment_type": "increase", "reason": "counting_difference", "input_unit": "KG", "quantity": 5}).status_code == 403

    client.post(
        "/api/v1/users",
        headers=auth_headers(tok_a),
        json={"full_name": "Acc A1", "email": "acc.a1@secinv.com", "password": "UserPass123", "role_code": "accountant", "branch_ids": [ba1["id"]]},
    )
    acc_tok = login_user(client, "acc.a1@secinv.com", "UserPass123").get_json()["access_token"]
    # Accountant is DENIED all Admin inventory endpoints AND denied /accountant/inventory until explicitly granted
    assert client.get("/api/v1/inventory/balances", headers=auth_headers(acc_tok)).status_code == 403
    assert client.post("/api/v1/inventory/stock-in", headers=auth_headers(acc_tok), json={}).status_code == 403
    assert client.get("/api/v1/accountant/inventory", headers=auth_headers(acc_tok)).status_code == 403

    # Explicitly grant accountant.inventory.view -> Accountant gains READ-ONLY Branch A1 view, STILL no writes!
    roles = client.get("/api/v1/roles", headers=auth_headers(tok_a)).get_json()["roles"]
    acc_role = next(r for r in roles if r["code"] == "accountant")
    assert (
        client.put(
            f"/api/v1/roles/{acc_role['id']}/permissions",
            headers=auth_headers(tok_a),
            json={"permission_codes": ["accountant.dashboard.read", "accountant.org.read", "accountant.branch.read", "accountant.inventory.view"]},
        ).status_code
        == 200
    )
    acc_inv = client.get("/api/v1/accountant/inventory", headers=auth_headers(acc_tok))
    assert acc_inv.status_code == 200
    assert [b["warehouse_id"] for b in acc_inv.get_json()["balances"]] == [wha1["id"]]
    assert client.post("/api/v1/inventory/stock-out", headers=auth_headers(acc_tok), json={}).status_code == 403
