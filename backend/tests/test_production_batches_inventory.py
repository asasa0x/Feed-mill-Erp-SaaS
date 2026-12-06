from __future__ import annotations

from tests.conftest import auth_headers, register_org


def test_batch_lifecycle_inventory_integration_returns_reversals_and_reconciliation(client):
    reg = register_org(client, org_name="Batch Ops Mill", owner_email="owner.batch@feedmill.com")
    tok = reg["access_token"]

    dist = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "North", "code": "NTH"}).get_json()["district"]
    branch = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": dist["id"], "name": "Plant 1", "code": "PL1"}).get_json()["branch"]
    wh_rm = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": branch["id"], "code": "WH-RM", "name": "RM Godown", "warehouse_type": "raw_material"}).get_json()["warehouse"]
    wh_fg = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": branch["id"], "code": "WH-FG", "name": "FG Godown", "warehouse_type": "finished_feed"}).get_json()["warehouse"]

    rm_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Ingredients", "code": "ING", "product_type": "raw_material"}).get_json()["category"]
    fp_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Feeds", "code": "FDS", "product_type": "finished_product"}).get_json()["category"]

    maize = client.post("/api/v1/inventory/products", headers=auth_headers(tok), json={"category_id": rm_cat["id"], "product_type": "raw_material", "name": "Maize"}).get_json()["product"]
    soy = client.post("/api/v1/inventory/products", headers=auth_headers(tok), json={"category_id": rm_cat["id"], "product_type": "raw_material", "name": "Soy Meal"}).get_json()["product"]
    feed = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok),
        json={
            "category_id": fp_cat["id"],
            "product_type": "finished_product",
            "name": "Layer Mash",
            "default_unit_code": "BAG",
            "default_bag_weight_kg": 50,
            "packagings": [{"label": "50 KG Bag", "kg_per_bag": 50, "is_default": True}],
        },
    ).get_json()["product"]
    pkg50 = feed["packagings"][0]["id"]

    # Seed Opening Stock: 1000 KG Maize (@ 90/KG) + 500 KG Soy (@ 180/KG)
    client.post("/api/v1/inventory/opening-stock", headers=auth_headers(tok), json={"branch_id": branch["id"], "warehouse_id": wh_rm["id"], "product_id": maize["id"], "input_unit": "KG", "quantity": 1000, "opening_date": "2026-12-01", "reference_number": "OPN-M1", "unit_cost_per_kg": "90"})
    client.post("/api/v1/inventory/opening-stock", headers=auth_headers(tok), json={"branch_id": branch["id"], "warehouse_id": wh_rm["id"], "product_id": soy["id"], "input_unit": "KG", "quantity": 500, "opening_date": "2026-12-01", "reference_number": "OPN-S1", "unit_cost_per_kg": "180"})

    # Active formula: 700 KG Maize + 300 KG Soy = 1000 KG
    formula = client.post(
        "/api/v1/production/formulas",
        headers=auth_headers(tok),
        json={
            "finished_product_id": feed["id"],
            "name": "Layer Mash Std",
            "status": "active",
            "items": [
                {"raw_material_id": maize["id"], "quantity_kg": 700},
                {"raw_material_id": soy["id"], "quantity_kg": 300},
            ],
        },
    ).get_json()["formula"]

    # Create batch with explicit unique batch_number & idempotency_key
    b_res = client.post(
        "/api/v1/production/batches",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "production_warehouse_id": wh_fg["id"],
            "finished_product_id": feed["id"],
            "formula_id": formula["id"],
            "batch_number": "BTH-LM-001",
            "planned_quantity_kg": 1000,
            "idempotency_key": "batch-idem-1",
        },
    )
    assert b_res.status_code == 201
    batch = b_res.get_json()["batch"]
    assert batch["status"] == "draft"

    # Duplicate idempotency key & duplicate batch number blocked (409)
    assert client.post("/api/v1/production/batches", headers=auth_headers(tok), json={"branch_id": branch["id"], "production_warehouse_id": wh_fg["id"], "finished_product_id": feed["id"], "formula_id": formula["id"], "batch_number": "BTH-LM-999", "planned_quantity_kg": 1000, "idempotency_key": "batch-idem-1"}).status_code == 409
    assert client.post("/api/v1/production/batches", headers=auth_headers(tok), json={"branch_id": branch["id"], "production_warehouse_id": wh_fg["id"], "finished_product_id": feed["id"], "formula_id": formula["id"], "batch_number": "BTH-LM-001", "planned_quantity_kg": 1000}).status_code == 409

    # Lifecycle: draft -> approved -> in_progress -> paused -> in_progress
    assert client.post(f"/api/v1/production/batches/{batch['id']}/approve", headers=auth_headers(tok)).status_code == 200
    assert client.post(f"/api/v1/production/batches/{batch['id']}/start", headers=auth_headers(tok)).status_code == 200
    assert client.post(f"/api/v1/production/batches/{batch['id']}/pause", headers=auth_headers(tok)).status_code == 200
    assert client.post(f"/api/v1/production/batches/{batch['id']}/start", headers=auth_headers(tok)).status_code == 200

    # Issue 750 KG Maize & 300 KG Soy -> deducts exact warehouse balances (Maize: 250 KG, Soy: 200 KG)
    iss_resp = client.post(
        f"/api/v1/production/batches/{batch['id']}/material-issues",
        headers=auth_headers(tok),
        json={
            "warehouse_id": wh_rm["id"],
            "idempotency_key": "iss-idem-1",
            "items": [
                {"raw_material_id": maize["id"], "input_unit": "KG", "quantity": 750},
                {"raw_material_id": soy["id"], "input_unit": "KG", "quantity": 300},
            ],
        },
    )
    assert iss_resp.status_code == 201
    issue_1 = iss_resp.get_json()["material_issue"]

    # Duplicate idempotency key on material issue blocked (409)
    assert (
        client.post(
            f"/api/v1/production/batches/{batch['id']}/material-issues",
            headers=auth_headers(tok),
            json={
                "warehouse_id": wh_rm["id"],
                "idempotency_key": "iss-idem-1",
                "items": [{"raw_material_id": maize["id"], "input_unit": "KG", "quantity": 10}],
            },
        ).status_code
        == 409
    )

    # Atomic negative-stock failure: trying to issue 100 KG Maize (ok) + 500 KG Soy (exceeds 200 KG) MUST roll back BOTH!
    fail_iss = client.post(
        f"/api/v1/production/batches/{batch['id']}/material-issues",
        headers=auth_headers(tok),
        json={
            "warehouse_id": wh_rm["id"],
            "items": [
                {"raw_material_id": maize["id"], "input_unit": "KG", "quantity": 100},
                {"raw_material_id": soy["id"], "input_unit": "KG", "quantity": 500},
            ],
        },
    )
    assert fail_iss.status_code == 400
    assert fail_iss.get_json()["error"]["code"] == "INSUFFICIENT_STOCK"

    # Verify rollback preserved Maize=250 KG and Soy=200 KG
    bals = {
        b["product_id"]: b["available_kg"]
        for b in client.get(f"/api/v1/inventory/balances?warehouse_id={wh_rm['id']}", headers=auth_headers(tok)).get_json()["balances"]
    }
    assert bals[maize["id"]] == "250"
    assert bals[soy["id"]] == "200"

    # Return 50 KG unused Maize -> restores Maize balance to 300 KG; returning 999 KG rejected
    assert (
        client.post(
            f"/api/v1/production/batches/{batch['id']}/material-returns",
            headers=auth_headers(tok),
            json={"warehouse_id": wh_rm["id"], "items": [{"raw_material_id": maize["id"], "input_unit": "KG", "quantity": 999}]},
        ).status_code
        == 400
    )
    ret = client.post(
        f"/api/v1/production/batches/{batch['id']}/material-returns",
        headers=auth_headers(tok),
        json={"warehouse_id": wh_rm["id"], "items": [{"raw_material_id": maize["id"], "input_unit": "KG", "quantity": 50}]},
    )
    assert ret.status_code == 201

    # Issue erroneous extra 10 KG Maize, verify DELETE returns 405, then REVERSE -> balance restored to 300 KG!
    extra = client.post(
        f"/api/v1/production/batches/{batch['id']}/material-issues",
        headers=auth_headers(tok),
        json={"warehouse_id": wh_rm["id"], "movement_type": "additional_issue", "items": [{"raw_material_id": maize["id"], "input_unit": "KG", "quantity": 10}]},
    ).get_json()["material_issue"]
    assert client.delete(f"/api/v1/production/batches/{batch['id']}/material-issues/{extra['id']}", headers=auth_headers(tok)).status_code == 405
    assert client.post(f"/api/v1/production/batches/{batch['id']}/material-issues/{extra['id']}/reverse", headers=auth_headers(tok), json={"reason": "Entered by mistake"}).status_code == 200

    # Record finished output: 18 x 50 KG bags (900 KG) + 50 KG loose + 20 KG rejected -> 950 KG added to FG warehouse!
    out_resp = client.post(
        f"/api/v1/production/batches/{batch['id']}/outputs",
        headers=auth_headers(tok),
        json={
            "warehouse_id": wh_fg["id"],
            "input_unit": "BAG",
            "quantity": 18,
            "packaging_id": pkg50,
            "loose_kg": 50,
            "rejected_quantity_kg": 20,
            "idempotency_key": "pout-idem-1",
        },
    )
    assert out_resp.status_code == 201
    # Duplicate output idempotency blocked
    assert (
        client.post(
            f"/api/v1/production/batches/{batch['id']}/outputs",
            headers=auth_headers(tok),
            json={"warehouse_id": wh_fg["id"], "input_unit": "KG", "quantity": 10, "idempotency_key": "pout-idem-1"},
        ).status_code
        == 409
    )

    fg_bal = client.get(f"/api/v1/inventory/balances?warehouse_id={wh_fg['id']}", headers=auth_headers(tok)).get_json()["balances"][0]
    assert fg_bal["available_kg"] == "950"
    assert fg_bal["physical_bag_count"] == "18"
    assert fg_bal["loose_kg"] == "50"

    # Complete batch -> succeeds; second complete returns 409
    comp = client.post(f"/api/v1/production/batches/{batch['id']}/complete", headers=auth_headers(tok))
    assert comp.status_code == 200
    assert comp.get_json()["batch"]["status"] == "completed"
    assert client.post(f"/api/v1/production/batches/{batch['id']}/complete", headers=auth_headers(tok)).status_code == 409

    # Phase 2 Ledger Reconciliation MUST be 100% reconciled across all warehouses!
    rec = client.get("/api/v1/inventory/reconcile", headers=auth_headers(tok)).get_json()
    assert rec["reconciled"] is True
    assert issue_1["stock_transaction_id"] is not None
