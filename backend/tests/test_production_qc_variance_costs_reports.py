from __future__ import annotations

from tests.conftest import auth_headers, login_user, register_org


def test_qc_gate_reinspection_variance_costs_dashboard_and_reports(client):
    reg = register_org(client, org_name="QC Cost Mill", owner_email="owner.qc@feedmill.com")
    tok = reg["access_token"]

    dist = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "South", "code": "STH"}).get_json()["district"]
    branch = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": dist["id"], "name": "QC Plant", "code": "QCP"}).get_json()["branch"]
    wh_rm = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": branch["id"], "code": "QRM", "name": "RM Store", "warehouse_type": "raw_material"}).get_json()["warehouse"]
    wh_fg = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": branch["id"], "code": "QFG", "name": "FG Store", "warehouse_type": "finished_feed"}).get_json()["warehouse"]

    rm_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "RM", "code": "RMC", "product_type": "raw_material"}).get_json()["category"]
    fp_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "FP", "code": "FPC", "product_type": "finished_product"}).get_json()["category"]

    maize = client.post("/api/v1/inventory/products", headers=auth_headers(tok), json={"category_id": rm_cat["id"], "product_type": "raw_material", "name": "Maize"}).get_json()["product"]
    feed = client.post("/api/v1/inventory/products", headers=auth_headers(tok), json={"category_id": fp_cat["id"], "product_type": "finished_product", "name": "Calf Pellet"}).get_json()["product"]

    # Stock 1000 KG Maize with verified unit cost = 100/KG
    client.post("/api/v1/inventory/opening-stock", headers=auth_headers(tok), json={"branch_id": branch["id"], "warehouse_id": wh_rm["id"], "product_id": maize["id"], "input_unit": "KG", "quantity": 1000, "opening_date": "2026-12-01", "reference_number": "OPN-Q1", "unit_cost_per_kg": "100"})

    # Configure QC parameter on finished product
    qp = client.post(
        "/api/v1/production/quality-parameters",
        headers=auth_headers(tok),
        json={"finished_product_id": feed["id"], "parameter_code": "MOIST", "parameter_name": "Moisture", "unit": "%", "min_value": 8, "max_value": 12},
    )
    assert qp.status_code == 201

    # Formula requires QC + tight 2% acceptable variance
    formula = client.post(
        "/api/v1/production/formulas",
        headers=auth_headers(tok),
        json={
            "finished_product_id": feed["id"],
            "name": "Calf Pellet QC Formula",
            "status": "active",
            "requires_qc": True,
            "acceptable_variance_pct": 2,
            "items": [{"raw_material_id": maize["id"], "quantity_kg": 500}],
        },
    ).get_json()["formula"]

    batch = client.post(
        "/api/v1/production/batches",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "production_warehouse_id": wh_fg["id"],
            "finished_product_id": feed["id"],
            "formula_id": formula["id"],
            "planned_quantity_kg": 500,
        },
    ).get_json()["batch"]
    assert batch["requires_qc"] is True
    assert batch["qc_status"] == "pending"

    client.post(f"/api/v1/production/batches/{batch['id']}/approve", headers=auth_headers(tok))
    client.post(f"/api/v1/production/batches/{batch['id']}/start", headers=auth_headers(tok))
    client.post(f"/api/v1/production/batches/{batch['id']}/material-issues", headers=auth_headers(tok), json={"warehouse_id": wh_rm["id"], "items": [{"raw_material_id": maize["id"], "input_unit": "KG", "quantity": 500}]})
    # Output only 450 KG (-10% variance -> exceeds 2% limit -> variance_flagged=True!)
    client.post(f"/api/v1/production/batches/{batch['id']}/outputs", headers=auth_headers(tok), json={"warehouse_id": wh_fg["id"], "input_unit": "KG", "quantity": 450})
    client.post(f"/api/v1/production/batches/{batch['id']}/wastage", headers=auth_headers(tok), json={"product_id": maize["id"], "wastage_stage": "processing", "wastage_kg": 15, "reason": "Moisture evaporation"})

    # Add direct labor expense = 4000 -> total actual cost = 50,000 (500*100) + 4,000 = 54,000; cost/kg = 54000 / 450 = 120
    cost_add = client.post(f"/api/v1/production/batches/{batch['id']}/costs", headers=auth_headers(tok), json={"cost_type": "labor", "description": "Shift crew", "amount": 4000})
    assert cost_add.status_code == 201
    costs = cost_add.get_json()["costs"]
    assert costs["actual_material_cost_verified"] is True
    assert costs["actual_material_cost"] == "50000.0000"
    assert costs["total_actual_cost"] == "54000.0000"
    assert costs["actual_cost_per_kg"] == "120.0000"

    # Attempt to complete batch BEFORE QC passes -> MUST be blocked (400 QC_APPROVAL_REQUIRED)!
    blocked = client.post(f"/api/v1/production/batches/{batch['id']}/complete", headers=auth_headers(tok))
    assert blocked.status_code == 400
    assert blocked.get_json()["error"]["code"] == "QC_APPROVAL_REQUIRED"

    # Branch manager can log inspection, CANNOT approve QC (403)!
    client.post("/api/v1/users", headers=auth_headers(tok), json={"full_name": "BM QC", "email": "bm.qc@feedmill.com", "password": "UserPass123", "role_code": "branch_manager", "branch_ids": [branch["id"]]})
    bm_tok = login_user(client, "bm.qc@feedmill.com", "UserPass123").get_json()["access_token"]

    qc1 = client.post(f"/api/v1/production/batches/{batch['id']}/quality-checks", headers=auth_headers(bm_tok), json={"moisture_pct": 14.5, "protein_pct": 18.0, "remarks": "Moisture too high"}).get_json()["quality_check"]
    assert qc1["status"] == "pending"
    assert qc1["inspection_round"] == 1
    assert client.post(f"/api/v1/production/quality-checks/{qc1['id']}/decision", headers=auth_headers(bm_tok), json={"decision": "passed"}).status_code == 403

    # Owner fails Round 1 -> completion still blocked!
    assert client.post(f"/api/v1/production/quality-checks/{qc1['id']}/decision", headers=auth_headers(tok), json={"decision": "failed", "remarks": "Re-dry batch"}).status_code == 200
    assert client.post(f"/api/v1/production/batches/{batch['id']}/complete", headers=auth_headers(tok)).status_code == 400

    # Round 2 reinspection passes -> batch completion now SUCCEEDS!
    qc2 = client.post(f"/api/v1/production/batches/{batch['id']}/quality-checks", headers=auth_headers(bm_tok), json={"moisture_pct": 11.2, "protein_pct": 18.4, "remarks": "Re-tested OK"}).get_json()["quality_check"]
    assert qc2["inspection_round"] == 2
    assert client.post(f"/api/v1/production/quality-checks/{qc2['id']}/decision", headers=auth_headers(tok), json={"decision": "passed"}).status_code == 200

    done = client.post(f"/api/v1/production/batches/{batch['id']}/complete", headers=auth_headers(tok))
    assert done.status_code == 200
    assert done.get_json()["batch"]["variance_flagged"] is True
    assert done.get_json()["variance"]["yield_pct"] == "90.00"

    # Dashboard & all 11 Reports + CSV export
    dash = client.get("/api/v1/production/dashboard", headers=auth_headers(tok)).get_json()
    assert dash["metrics"]["flagged_variance_batches"] == 1
    assert dash["metrics"]["total_wastage_kg"] == "15.0000"

    for rtype in (
        "daily",
        "monthly",
        "by-product",
        "by-branch",
        "batch-history",
        "raw-material-consumption",
        "variance",
        "wastage",
        "yield-efficiency",
        "quality-control",
        "costs",
    ):
        rr = client.get(f"/api/v1/production/reports/{rtype}", headers=auth_headers(tok))
        assert rr.status_code == 200, f"Report {rtype} failed"
        assert rr.get_json()["count"] >= 1

    csv_resp = client.get("/api/v1/production/reports/batch-history?format=csv", headers=auth_headers(tok))
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.content_type
    assert "Calf Pellet" in csv_resp.get_data(as_text=True)
