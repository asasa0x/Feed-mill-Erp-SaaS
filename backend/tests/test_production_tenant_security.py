from __future__ import annotations

from tests.conftest import auth_headers, login_user, register_org


def test_production_tenant_branch_role_and_accountant_security_isolation(client):
    org_a = register_org(client, org_name="Prod Sec Org A", owner_email="owner.psa@feedmill.com")
    org_b = register_org(client, org_name="Prod Sec Org B", owner_email="owner.psb@feedmill.com")
    tok_a = org_a["access_token"]
    tok_b = org_b["access_token"]

    # Org A: District -> Branch A1 & Branch A2 -> Warehouses & Products & Formula & Batches
    da = client.post("/api/v1/districts", headers=auth_headers(tok_a), json={"name": "Dist A", "code": "DSA"}).get_json()["district"]
    ba1 = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": da["id"], "name": "Branch A1", "code": "BA1"}).get_json()["branch"]
    ba2 = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": da["id"], "name": "Branch A2", "code": "BA2"}).get_json()["branch"]
    wha1 = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_a), json={"branch_id": ba1["id"], "code": "WA1", "name": "WH A1", "warehouse_type": "finished_feed"}).get_json()["warehouse"]
    wha2 = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_a), json={"branch_id": ba2["id"], "code": "WA2", "name": "WH A2", "warehouse_type": "finished_feed"}).get_json()["warehouse"]

    rm_cat_a = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_a), json={"name": "RMA", "code": "RMA", "product_type": "raw_material"}).get_json()["category"]
    fp_cat_a = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_a), json={"name": "FPA", "code": "FPA", "product_type": "finished_product"}).get_json()["category"]
    rm_a = client.post("/api/v1/inventory/products", headers=auth_headers(tok_a), json={"category_id": rm_cat_a["id"], "product_type": "raw_material", "name": "Maize A"}).get_json()["product"]
    fp_a = client.post("/api/v1/inventory/products", headers=auth_headers(tok_a), json={"category_id": fp_cat_a["id"], "product_type": "finished_product", "name": "Feed A"}).get_json()["product"]
    frm_a = client.post("/api/v1/production/formulas", headers=auth_headers(tok_a), json={"finished_product_id": fp_a["id"], "name": "Form A", "status": "active", "items": [{"raw_material_id": rm_a["id"], "quantity_kg": 100}]}).get_json()["formula"]

    batch_a1 = client.post("/api/v1/production/batches", headers=auth_headers(tok_a), json={"branch_id": ba1["id"], "production_warehouse_id": wha1["id"], "finished_product_id": fp_a["id"], "formula_id": frm_a["id"], "planned_quantity_kg": 100}).get_json()["batch"]
    batch_a2 = client.post("/api/v1/production/batches", headers=auth_headers(tok_a), json={"branch_id": ba2["id"], "production_warehouse_id": wha2["id"], "finished_product_id": fp_a["id"], "formula_id": frm_a["id"], "planned_quantity_kg": 100}).get_json()["batch"]

    # Org B setup
    db_dist = client.post("/api/v1/districts", headers=auth_headers(tok_b), json={"name": "Dist B", "code": "DSB"}).get_json()["district"]
    bb1 = client.post("/api/v1/branches", headers=auth_headers(tok_b), json={"district_id": db_dist["id"], "name": "Branch B1", "code": "BB1"}).get_json()["branch"]
    whb1 = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_b), json={"branch_id": bb1["id"], "code": "WB1", "name": "WH B1", "warehouse_type": "finished_feed"}).get_json()["warehouse"]
    rm_cat_b = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_b), json={"name": "RMB", "code": "RMB", "product_type": "raw_material"}).get_json()["category"]
    fp_cat_b = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_b), json={"name": "FPB", "code": "FPB", "product_type": "finished_product"}).get_json()["category"]
    rm_b = client.post("/api/v1/inventory/products", headers=auth_headers(tok_b), json={"category_id": rm_cat_b["id"], "product_type": "raw_material", "name": "Maize B"}).get_json()["product"]
    fp_b = client.post("/api/v1/inventory/products", headers=auth_headers(tok_b), json={"category_id": fp_cat_b["id"], "product_type": "finished_product", "name": "Feed B"}).get_json()["product"]
    frm_b = client.post("/api/v1/production/formulas", headers=auth_headers(tok_b), json={"finished_product_id": fp_b["id"], "name": "Form B", "status": "active", "items": [{"raw_material_id": rm_b["id"], "quantity_kg": 100}]}).get_json()["formula"]
    batch_b1 = client.post("/api/v1/production/batches", headers=auth_headers(tok_b), json={"branch_id": bb1["id"], "production_warehouse_id": whb1["id"], "finished_product_id": fp_b["id"], "formula_id": frm_b["id"], "planned_quantity_kg": 100}).get_json()["batch"]

    # 1. Cross-tenant isolation: Org A CANNOT see or mutate Org B formulas or batches
    assert client.get(f"/api/v1/production/formulas/{frm_b['id']}", headers=auth_headers(tok_a)).status_code == 404
    assert client.get(f"/api/v1/production/batches/{batch_b1['id']}", headers=auth_headers(tok_a)).status_code == 404
    assert client.post(f"/api/v1/production/batches/{batch_b1['id']}/approve", headers=auth_headers(tok_a)).status_code == 404
    a_batches = [b["id"] for b in client.get("/api/v1/production/batches", headers=auth_headers(tok_a)).get_json()["batches"]]
    assert batch_b1["id"] not in a_batches

    # 2. Branch-level isolation: Branch A1 manager sees ONLY batch_a1, blocked from batch_a2!
    client.post("/api/v1/users", headers=auth_headers(tok_a), json={"full_name": "BM A1", "email": "bm.a1@prodsec.com", "password": "UserPass123", "role_code": "branch_manager", "branch_ids": [ba1["id"]]})
    bm_tok = login_user(client, "bm.a1@prodsec.com", "UserPass123").get_json()["access_token"]
    bm_batches = [b["id"] for b in client.get("/api/v1/production/batches", headers=auth_headers(bm_tok)).get_json()["batches"]]
    assert bm_batches == [batch_a1["id"]]
    assert client.get(f"/api/v1/production/batches/{batch_a2['id']}", headers=auth_headers(bm_tok)).status_code in (403, 404)
    assert client.post(f"/api/v1/production/batches/{batch_a2['id']}/approve", headers=auth_headers(bm_tok)).status_code in (403, 404)

    # 3. Operator role restrictions: cannot manage formulas, create plans, approve QC, or complete batches
    client.post("/api/v1/users", headers=auth_headers(tok_a), json={"full_name": "Op A1", "email": "op.a1@prodsec.com", "password": "UserPass123", "role_code": "data_entry_operator", "branch_ids": [ba1["id"]]})
    op_tok = login_user(client, "op.a1@prodsec.com", "UserPass123").get_json()["access_token"]
    assert client.post("/api/v1/production/formulas", headers=auth_headers(op_tok), json={}).status_code == 403
    assert client.post("/api/v1/production/plans", headers=auth_headers(op_tok), json={}).status_code == 403
    assert client.post(f"/api/v1/production/batches/{batch_a1['id']}/complete", headers=auth_headers(op_tok)).status_code == 403

    # 4. Accountant strictly denied all manufacturing operations; read-only /accountant/production only if explicitly granted
    client.post("/api/v1/users", headers=auth_headers(tok_a), json={"full_name": "Acc A1", "email": "acc.a1@prodsec.com", "password": "UserPass123", "role_code": "accountant", "branch_ids": [ba1["id"]]})
    acc_tok = login_user(client, "acc.a1@prodsec.com", "UserPass123").get_json()["access_token"]
    assert client.get("/api/v1/production/batches", headers=auth_headers(acc_tok)).status_code == 403
    assert client.post("/api/v1/production/batches", headers=auth_headers(acc_tok), json={}).status_code == 403
    assert client.get("/api/v1/accountant/production", headers=auth_headers(acc_tok)).status_code == 403

    # Grant accountant.production.view -> sees ONLY Branch A1 batch read-only; STILL denied all admin writes
    roles = client.get("/api/v1/roles", headers=auth_headers(tok_a)).get_json()["roles"]
    acc_role = next(r for r in roles if r["code"] == "accountant")
    assert (
        client.put(
            f"/api/v1/roles/{acc_role['id']}/permissions",
            headers=auth_headers(tok_a),
            json={"permission_codes": ["accountant.dashboard.read", "accountant.org.read", "accountant.branch.read", "accountant.production.view"]},
        ).status_code
        == 200
    )
    acc_prod = client.get("/api/v1/accountant/production", headers=auth_headers(acc_tok))
    assert acc_prod.status_code == 200
    assert [b["id"] for b in acc_prod.get_json()["batches"]] == [batch_a1["id"]]
    assert client.post(f"/api/v1/production/batches/{batch_a1['id']}/approve", headers=auth_headers(acc_tok)).status_code == 403
