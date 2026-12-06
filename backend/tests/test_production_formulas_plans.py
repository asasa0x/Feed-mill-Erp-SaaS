from __future__ import annotations

from tests.conftest import auth_headers, login_user, register_org


def _bootstrap_mill(client, org_name: str, email: str):
    reg = register_org(client, org_name=org_name, owner_email=email)
    tok = reg["access_token"]
    dist = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "Central", "code": "CTR"}).get_json()["district"]
    b1 = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": dist["id"], "name": "Mill 1", "code": "ML1"}).get_json()["branch"]
    b2 = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": dist["id"], "name": "Mill 2", "code": "ML2"}).get_json()["branch"]
    wh_rm = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": b1["id"], "code": "WHRM", "name": "Raw Store", "warehouse_type": "raw_material"}).get_json()["warehouse"]
    wh_fg = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": b1["id"], "code": "WHFG", "name": "Finished Store", "warehouse_type": "finished_feed"}).get_json()["warehouse"]
    wh_b2 = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": b2["id"], "code": "WHB2", "name": "Mill 2 Store", "warehouse_type": "finished_feed"}).get_json()["warehouse"]

    rm_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Grains", "code": "GRN", "product_type": "raw_material"}).get_json()["category"]
    fp_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Poultry", "code": "PLT", "product_type": "finished_product"}).get_json()["category"]

    maize = client.post("/api/v1/inventory/products", headers=auth_headers(tok), json={"category_id": rm_cat["id"], "product_type": "raw_material", "name": "Yellow Maize", "default_unit_code": "KG"}).get_json()["product"]
    soy = client.post("/api/v1/inventory/products", headers=auth_headers(tok), json={"category_id": rm_cat["id"], "product_type": "raw_material", "name": "Soybean Meal", "default_unit_code": "KG"}).get_json()["product"]
    feed = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok),
        json={
            "category_id": fp_cat["id"],
            "product_type": "finished_product",
            "name": "Broiler Starter",
            "default_unit_code": "BAG",
            "default_bag_weight_kg": 50,
            "packagings": [{"label": "50 KG Bag", "kg_per_bag": 50, "is_default": True}],
        },
    ).get_json()["product"]

    # Stock 600 KG Maize (cost 80/KG) and 150 KG Soybean Meal (cost 160/KG) -> Soy will be short for 1,000 KG plan (needs 400 KG)
    client.post("/api/v1/inventory/opening-stock", headers=auth_headers(tok), json={"branch_id": b1["id"], "warehouse_id": wh_rm["id"], "product_id": maize["id"], "input_unit": "KG", "quantity": 600, "opening_date": "2026-12-01", "reference_number": "OPN-MZ", "unit_cost_per_kg": "80"})
    client.post("/api/v1/inventory/opening-stock", headers=auth_headers(tok), json={"branch_id": b1["id"], "warehouse_id": wh_rm["id"], "product_id": soy["id"], "input_unit": "KG", "quantity": 150, "opening_date": "2026-12-01", "reference_number": "OPN-SY", "unit_cost_per_kg": "160"})
    return tok, b1, b2, wh_rm, wh_fg, wh_b2, maize, soy, feed


def test_formulas_validation_versioning_snapshots_and_planning(client):
    tok, b1, b2, wh_rm, wh_fg, wh_b2, maize, soy, feed = _bootstrap_mill(
        client, "Formula Plan Mill", "owner.fp@feedmill.com"
    )

    # 1. Invalid formula: percentages not summing to 100% -> 400
    bad_pct = client.post(
        "/api/v1/production/formulas",
        headers=auth_headers(tok),
        json={
            "finished_product_id": feed["id"],
            "name": "Bad Pct",
            "batch_size_kg": 1000,
            "items": [
                {"raw_material_id": maize["id"], "percentage": 50},
                {"raw_material_id": soy["id"], "percentage": 30},
            ],
        },
    )
    assert bad_pct.status_code == 400
    assert bad_pct.get_json()["error"]["code"] == "FORMULA_PERCENTAGE_INVALID"

    # 2. Invalid ingredient: finished product passed as raw material -> 400
    bad_ing = client.post(
        "/api/v1/production/formulas",
        headers=auth_headers(tok),
        json={
            "finished_product_id": feed["id"],
            "name": "Bad Ingredient",
            "items": [{"raw_material_id": feed["id"], "quantity_kg": 1000}],
        },
    )
    assert bad_ing.status_code == 400
    assert bad_ing.get_json()["error"]["code"] == "INVALID_RAW_MATERIAL"

    # 3. Create valid Draft formula (600 KG Maize + 400 KG Soy = 1,000 KG), edit draft, then activate
    f_resp = client.post(
        "/api/v1/production/formulas",
        headers=auth_headers(tok),
        json={
            "finished_product_id": feed["id"],
            "formula_code": "BR-ST",
            "name": "Broiler Starter v1",
            "status": "draft",
            "items": [
                {"raw_material_id": maize["id"], "quantity_kg": 700},
                {"raw_material_id": soy["id"], "quantity_kg": 300},
            ],
        },
    )
    assert f_resp.status_code == 201
    f1 = f_resp.get_json()["formula"]
    assert f1["batch_size_kg"] == "1000"

    # Edit draft formula to 600 / 400
    upd = client.patch(
        f"/api/v1/production/formulas/{f1['id']}",
        headers=auth_headers(tok),
        json={
            "items": [
                {"raw_material_id": maize["id"], "quantity_kg": 600},
                {"raw_material_id": soy["id"], "quantity_kg": 400},
            ]
        },
    )
    assert upd.status_code == 200
    assert upd.get_json()["formula"]["items"][0]["percentage"] == "60"

    # Activate v1 -> direct edit on active formula must be blocked (409 FORMULA_IMMUTABLE)
    assert client.post(f"/api/v1/production/formulas/{f1['id']}/activate", headers=auth_headers(tok)).status_code == 200
    assert client.patch(f"/api/v1/production/formulas/{f1['id']}", headers=auth_headers(tok), json={"name": "Mutated"}).status_code == 409

    # 4. Material requirements preview detects Soybean Meal shortage (needs 400 KG, has 150 KG -> shortage 250 KG)
    prev = client.post(
        "/api/v1/production/requirements/preview",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "formula_id": f1["id"], "planned_quantity_kg": 1000},
    )
    assert prev.status_code == 200
    req_data = prev.get_json()["requirements"]
    assert req_data["has_shortage"] is True
    soy_req = next(i for i in req_data["items"] if i["raw_material_id"] == soy["id"])
    assert soy_req["shortage_kg"] == "250.0000"

    # 5. Create production plan -> MUST NOT deduct or reserve inventory!
    plan_resp = client.post(
        "/api/v1/production/plans",
        headers=auth_headers(tok),
        json={
            "branch_id": b1["id"],
            "production_warehouse_id": wh_fg["id"],
            "source_warehouse_id": wh_rm["id"],
            "finished_product_id": feed["id"],
            "formula_id": f1["id"],
            "planned_quantity_kg": 1000,
            "priority": "high",
            "scheduled_date": "2026-12-05",
        },
    )
    assert plan_resp.status_code == 201
    plan = plan_resp.get_json()["plan"]
    assert plan["status"] == "planned"
    assert plan["has_shortage"] is True

    # Verify raw material balances are 100% untouched (still 600 KG & 150 KG)
    bals = client.get(f"/api/v1/inventory/balances?warehouse_id={wh_rm['id']}", headers=auth_headers(tok)).get_json()["balances"]
    bal_map = {b["product_id"]: b["available_kg"] for b in bals}
    assert bal_map[maize["id"]] == "600"
    assert bal_map[soy["id"]] == "150"

    # 6. Branch Manager cannot approve plan by default (403); Owner approves -> 200
    client.post(
        "/api/v1/users",
        headers=auth_headers(tok),
        json={"full_name": "BM1", "email": "bm1.fp@feedmill.com", "password": "UserPass123", "role_code": "branch_manager", "branch_ids": [b1["id"]]},
    )
    bm_tok = login_user(client, "bm1.fp@feedmill.com", "UserPass123").get_json()["access_token"]
    assert client.post(f"/api/v1/production/plans/{plan['id']}/approve", headers=auth_headers(bm_tok)).status_code == 403
    assert client.post(f"/api/v1/production/plans/{plan['id']}/approve", headers=auth_headers(tok)).status_code == 200

    # 7. Create batch from approved plan, then create formula v2 (800/200) -> batch MUST preserve v1 snapshot (600/400)!
    b_resp = client.post("/api/v1/production/batches", headers=auth_headers(tok), json={"plan_id": plan["id"]})
    assert b_resp.status_code == 201
    batch = b_resp.get_json()["batch"]

    v2_resp = client.post(
        f"/api/v1/production/formulas/{f1['id']}/versions",
        headers=auth_headers(tok),
        json={
            "name": "Broiler Starter v2",
            "status": "active",
            "items": [
                {"raw_material_id": maize["id"], "quantity_kg": 800},
                {"raw_material_id": soy["id"], "quantity_kg": 200},
            ],
        },
    )
    assert v2_resp.status_code == 201
    v2 = v2_resp.get_json()["formula"]
    assert v2["version_number"] == 2

    # Verify version history contains both v2 and v1
    hist = client.get(f"/api/v1/production/formulas/{v2['id']}", headers=auth_headers(tok)).get_json()["versions"]
    assert [v["version_number"] for v in hist] == [2, 1]

    # Verify batch snapshot still preserves v1 (600/400), untouched by v2!
    b_detail = client.get(f"/api/v1/production/batches/{batch['id']}", headers=auth_headers(tok)).get_json()["batch"]
    assert b_detail["formula_version_snapshot"] == 1
    snap_qtys = {i["raw_material_id"]: i["quantity_kg"] for i in b_detail["formula_snapshot"]["items"]}
    assert snap_qtys[maize["id"]] == "600.0000"
    assert snap_qtys[soy["id"]] == "400.0000"
