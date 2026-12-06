from __future__ import annotations

from tests.conftest import auth_headers, register_org


def test_ledger_filters_reports_valuation_and_low_stock_alerts(client):
    reg = register_org(client, org_name="Reports Alert Mill", owner_email="owner.rep@feedmill.com")
    tok = reg["access_token"]

    dist = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "North", "code": "NTH1"}).get_json()["district"]
    branch = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": dist["id"], "name": "Multan Branch", "code": "MLT"}).get_json()["branch"]
    wh = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": branch["id"], "code": "WH-M1", "name": "Main Store", "warehouse_type": "general"}).get_json()["warehouse"]

    rm_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Minerals", "code": "MNR", "product_type": "raw_material"}).get_json()["category"]
    fp_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Layer Feed", "code": "LYR", "product_type": "finished_product"}).get_json()["category"]

    # Product 1: with cost & reorder threshold 500 KG
    p_costed = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok),
        json={"category_id": rm_cat["id"], "product_type": "raw_material", "name": "Limestone", "reorder_level_kg": 500},
    ).get_json()["product"]

    # Product 2: without cost recorded (valuation MUST NOT invent cost!)
    p_uncosted = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok),
        json={"category_id": fp_cat["id"], "product_type": "finished_product", "name": "Layer Mash", "default_unit_code": "BAG", "default_bag_weight_kg": 40, "reorder_level_kg": 200},
    ).get_json()["product"]
    pkg40_id = p_uncosted["packagings"][0]["id"]

    # Stock In: 600 KG Limestone @ 25/KG -> above reorder level (0 alerts)
    client.post(
        "/api/v1/inventory/stock-in",
        headers=auth_headers(tok),
        json={"branch_id": branch["id"], "warehouse_id": wh["id"], "reference_number": "GRN-R1", "items": [{"product_id": p_costed["id"], "input_unit": "KG", "quantity": 600, "unit_cost_per_kg": 25}]},
    )
    # Stock In: 10 x 40 KG = 400 KG Layer Mash with NO cost
    client.post(
        "/api/v1/inventory/stock-in",
        headers=auth_headers(tok),
        json={"branch_id": branch["id"], "warehouse_id": wh["id"], "reference_number": "GRN-R2", "items": [{"product_id": p_uncosted["id"], "input_unit": "BAG", "quantity": 10, "packaging_id": pkg40_id}]},
    )

    # Issue 200 KG Limestone -> drops to 400 KG (< 500 KG reorder) -> triggers 1 active low-stock alert (shortage = 100 KG)
    client.post(
        "/api/v1/inventory/stock-out",
        headers=auth_headers(tok),
        json={"branch_id": branch["id"], "warehouse_id": wh["id"], "reference_number": "ISS-R1", "items": [{"product_id": p_costed["id"], "input_unit": "KG", "quantity": 200}]},
    )
    # Issue another 50 KG -> drops to 350 KG -> updates existing alert (NO duplicate active alert!), shortage = 150 KG
    client.post(
        "/api/v1/inventory/stock-out",
        headers=auth_headers(tok),
        json={"branch_id": branch["id"], "warehouse_id": wh["id"], "reference_number": "ISS-R2", "items": [{"product_id": p_costed["id"], "input_unit": "KG", "quantity": 50}]},
    )

    alerts = client.get("/api/v1/inventory/alerts?status=open", headers=auth_headers(tok)).get_json()["alerts"]
    assert len(alerts) == 1
    assert alerts[0]["product_name"] == "Limestone"
    assert alerts[0]["current_stock_kg"] == "350"
    assert alerts[0]["shortage_kg"] == "150"

    # Acknowledge alert
    ack = client.post(f"/api/v1/inventory/alerts/{alerts[0]['id']}/acknowledge", headers=auth_headers(tok))
    assert ack.status_code == 200
    assert ack.get_json()["alert"]["status"] == "acknowledged"

    # Verify Ledger filters & running balances (600 -> 400 -> 350)
    ledger = client.get(
        f"/api/v1/inventory/ledger?warehouse_id={wh['id']}&product_id={p_costed['id']}",
        headers=auth_headers(tok),
    ).get_json()["entries"]
    assert [e["running_balance_kg"] for e in ledger] == ["350", "400", "600"]

    # Verify ALL 10 report types
    for rep_type in (
        "current_stock",
        "raw_materials",
        "finished_products",
        "branch_wise",
        "warehouse_wise",
        "low_stock",
        "stock_movement",
        "stock_adjustments",
        "stock_transfers",
        "stock_valuation",
    ):
        r = client.get(f"/api/v1/inventory/reports/{rep_type}", headers=auth_headers(tok))
        assert r.status_code == 200, f"Report {rep_type} failed: {r.get_json()}"

    # Verify Valuation report uses verified WAC (350 * 25 = 8750) and NEVER invents cost for Layer Mash
    val_rep = client.get("/api/v1/inventory/reports/stock_valuation", headers=auth_headers(tok)).get_json()
    assert val_rep["summary"]["total_verified_value"] == "8750"
    assert val_rep["summary"]["unvalued_items_count"] == 1
    layer_row = next(r for r in val_rep["rows"] if r["product_name"] == "Layer Mash")
    assert layer_row["costing_status"] == "cost_not_recorded"
    assert layer_row["verified_stock_value"] is None

    # Replenish Limestone +300 KG -> stock becomes 650 KG (>= 500) -> alert auto-resolves!
    client.post(
        "/api/v1/inventory/stock-in",
        headers=auth_headers(tok),
        json={"branch_id": branch["id"], "warehouse_id": wh["id"], "reference_number": "GRN-R3", "items": [{"product_id": p_costed["id"], "input_unit": "KG", "quantity": 300}]},
    )
    assert client.get("/api/v1/inventory/alerts?status=open", headers=auth_headers(tok)).get_json()["alerts"] == []
    resolved = client.get("/api/v1/inventory/alerts?status=resolved", headers=auth_headers(tok)).get_json()["alerts"]
    assert len(resolved) == 1

    # Inventory dashboard & reconciliation check
    dash = client.get("/api/v1/inventory/dashboard", headers=auth_headers(tok)).get_json()
    assert dash["metrics"]["total_raw_material_kg"] == "650"
    assert dash["metrics"]["total_finished_product_kg"] == "400"
    assert dash["metrics"]["physical_bag_count"] == "10"

    rec = client.get("/api/v1/inventory/reconcile", headers=auth_headers(tok)).get_json()
    assert rec["reconciled"] is True
