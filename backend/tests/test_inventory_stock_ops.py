from __future__ import annotations

from tests.conftest import auth_headers, register_org


def _bootstrap_warehouse_and_product(client, email: str, org_name: str):
    reg = register_org(client, org_name=org_name, owner_email=email)
    tok = reg["access_token"]
    dist = client.post(
        "/api/v1/districts",
        headers=auth_headers(tok),
        json={"name": "Central", "code": "CTR1"},
    ).get_json()["district"]
    branch = client.post(
        "/api/v1/branches",
        headers=auth_headers(tok),
        json={"district_id": dist["id"], "name": "Mill Branch 1", "code": "MB01"},
    ).get_json()["branch"]
    wh = client.post(
        "/api/v1/inventory/warehouses",
        headers=auth_headers(tok),
        json={"branch_id": branch["id"], "code": "WH01", "name": "Raw WH", "warehouse_type": "raw_material"},
    ).get_json()["warehouse"]
    cat = client.post(
        "/api/v1/inventory/categories",
        headers=auth_headers(tok),
        json={"name": "Protein Meals", "code": "PRM", "product_type": "raw_material"},
    ).get_json()["category"]
    prod = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok),
        json={
            "category_id": cat["id"],
            "product_type": "raw_material",
            "name": "Soybean Meal",
            "default_unit_code": "BAG",
            "default_bag_weight_kg": 50,
            "reorder_level_kg": 600,
        },
    ).get_json()["product"]
    return tok, branch, wh, prod


def test_opening_stock_in_out_adjustments_reversal_and_concurrency_guards(client):
    tok, branch, wh, prod = _bootstrap_warehouse_and_product(
        client, "owner.stockops@feedmill.com", "Stock Ops Mill"
    )
    pkg50_id = prod["packagings"][0]["id"]

    # 1. Opening stock (10 x 50 KG = 500 KG)
    op1 = client.post(
        "/api/v1/inventory/opening-stock",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "warehouse_id": wh["id"],
            "product_id": prod["id"],
            "input_unit": "BAG",
            "quantity": 10,
            "packaging_id": pkg50_id,
            "opening_date": "2026-12-01",
            "reference_number": "OPN-SOY-001",
            "unit_cost_per_kg": "120.00",
        },
    )
    assert op1.status_code == 201
    assert op1.get_json()["opening_balance"]["opening_kg"] == "500"

    # Duplicate opening stock for same warehouse + product MUST be rejected (409)
    op_dup = client.post(
        "/api/v1/inventory/opening-stock",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "warehouse_id": wh["id"],
            "product_id": prod["id"],
            "input_unit": "KG",
            "quantity": 100,
            "opening_date": "2026-12-01",
            "reference_number": "OPN-SOY-002",
        },
    )
    assert op_dup.status_code == 409
    assert op_dup.get_json()["error"]["code"] == "OPENING_STOCK_EXISTS"

    # 2. Stock In as DRAFT -> does NOT change balance yet; then POST -> increases balance; double POST -> 409
    draft_in = client.post(
        "/api/v1/inventory/stock-in",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "warehouse_id": wh["id"],
            "reference_number": "GRN-001",
            "status": "draft",
            "idempotency_key": "idem-grn-001",
            "supplier_reference": "SUP-INV-88",
            "items": [
                {
                    "product_id": prod["id"],
                    "input_unit": "BAG",
                    "quantity": 10,
                    "packaging_id": pkg50_id,
                    "unit_cost_per_kg": "140.00",
                }
            ],
        },
    )
    assert draft_in.status_code == 201
    tx_id = draft_in.get_json()["transaction"]["id"]

    # Duplicate submission with same idempotency_key rejected (409)
    dup_idem = client.post(
        "/api/v1/inventory/stock-in",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "warehouse_id": wh["id"],
            "reference_number": "GRN-001-RETRY",
            "idempotency_key": "idem-grn-001",
            "items": [{"product_id": prod["id"], "input_unit": "KG", "quantity": 50}],
        },
    )
    assert dup_idem.status_code == 409

    # Balance still 500 KG while draft
    bal_before = client.get(
        f"/api/v1/inventory/balances?warehouse_id={wh['id']}", headers=auth_headers(tok)
    ).get_json()["balances"][0]
    assert bal_before["available_kg"] == "500"

    # Post draft -> balance becomes 1,000 KG and WAC = (500*120 + 500*140)/1000 = 130
    post_ok = client.post(f"/api/v1/inventory/stock-in/{tx_id}/post", headers=auth_headers(tok))
    assert post_ok.status_code == 200
    assert (
        client.post(f"/api/v1/inventory/stock-in/{tx_id}/post", headers=auth_headers(tok)).status_code
        == 409
    )

    bal_after_in = client.get(
        f"/api/v1/inventory/balances?warehouse_id={wh['id']}", headers=auth_headers(tok)
    ).get_json()["balances"][0]
    assert bal_after_in["available_kg"] == "1000"
    assert bal_after_in["weighted_avg_cost_per_kg"] == "130"

    # 3. Stock Out: valid issue (600 KG) leaves 400 KG; attempting to issue 500 KG rejected (negative prohibited!)
    out_ok = client.post(
        "/api/v1/inventory/stock-out",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "warehouse_id": wh["id"],
            "reference_number": "ISS-001",
            "reason": "Feed batch consumption",
            "items": [{"product_id": prod["id"], "input_unit": "BAG", "quantity": 12, "packaging_id": pkg50_id}],
        },
    )
    assert out_ok.status_code == 201

    # Simulated race / competing issues on same remaining 400 KG:
    # (a) single over-issue rejected (450 > 400)
    out_over = client.post(
        "/api/v1/inventory/stock-out",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "warehouse_id": wh["id"],
            "reference_number": "ISS-002",
            "items": [{"product_id": prod["id"], "input_unit": "KG", "quantity": 450}],
        },
    )
    assert out_over.status_code == 400
    assert out_over.get_json()["error"]["code"] == "INSUFFICIENT_STOCK"

    # (b) atomic multi-line issue exceeding remaining stock (250 + 200 = 450 > 400) rolls back completely
    out_atomic_fail = client.post(
        "/api/v1/inventory/stock-out",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "warehouse_id": wh["id"],
            "reference_number": "ISS-002-ATOMIC",
            "items": [
                {"product_id": prod["id"], "input_unit": "KG", "quantity": 250},
                {"product_id": prod["id"], "input_unit": "KG", "quantity": 200},
            ],
        },
    )
    assert out_atomic_fail.status_code == 400
    assert out_atomic_fail.get_json()["error"]["code"] == "INSUFFICIENT_STOCK"
    # Verify rollback preserved full 400 KG (no partial 250 KG deduction leaked!)
    bal_after_rollback = client.get(
        f"/api/v1/inventory/balances?warehouse_id={wh['id']}", headers=auth_headers(tok)
    ).get_json()["balances"][0]
    assert bal_after_rollback["available_kg"] == "400"

    # Immutable transaction cannot be deleted (405)
    assert client.delete(f"/api/v1/inventory/transactions/{tx_id}", headers=auth_headers(tok)).status_code == 405

    # 4. Controlled Stock Adjustment (pending approval -> approve -> reverse) & delete blocked (405)
    adj_req = client.post(
        "/api/v1/inventory/adjustments",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "warehouse_id": wh["id"],
            "product_id": prod["id"],
            "reference_number": "ADJ-001",
            "adjustment_type": "decrease",
            "reason": "damaged_goods",
            "input_unit": "KG",
            "quantity": 50,
            "require_approval": True,
        },
    )
    assert adj_req.status_code == 201
    adj = adj_req.get_json()["adjustment"]
    assert adj["status"] == "pending_approval"

    # Approve -> balance drops 400 -> 350 KG
    app_resp = client.post(
        f"/api/v1/inventory/adjustments/{adj['id']}/approve", headers=auth_headers(tok)
    )
    assert app_resp.status_code == 200
    assert app_resp.get_json()["adjustment"]["new_stock_kg"] == "350"

    # Deleting posted adjustment is forbidden (405)
    assert (
        client.delete(f"/api/v1/inventory/adjustments/{adj['id']}", headers=auth_headers(tok)).status_code
        == 405
    )

    # Reversing posted adjustment creates compensating +50 KG -> back to 400 KG; double reverse -> 409
    rev = client.post(
        f"/api/v1/inventory/adjustments/{adj['id']}/reverse",
        headers=auth_headers(tok),
        json={"reason": "Damaged bags were actually salvageable"},
    )
    assert rev.status_code == 200
    assert rev.get_json()["adjustment"]["status"] == "reversed"
    assert (
        client.post(
            f"/api/v1/inventory/adjustments/{adj['id']}/reverse",
            headers=auth_headers(tok),
            json={"reason": "Second reverse"},
        ).status_code
        == 409
    )

    bal_final = client.get(
        f"/api/v1/inventory/balances?warehouse_id={wh['id']}", headers=auth_headers(tok)
    ).get_json()["balances"][0]
    assert bal_final["available_kg"] == "400"

    # Full reconciliation check
    rec = client.get("/api/v1/inventory/reconcile", headers=auth_headers(tok)).get_json()
    assert rec["reconciled"] is True
