from __future__ import annotations

from tests.conftest import auth_headers, register_org


def test_branch_to_branch_transfer_lifecycle_partial_damage_cancel_and_cross_org_block(client):
    org_a = register_org(client, org_name="Transfer Mill A", owner_email="owner.trfa@feedmill.com")
    org_b = register_org(client, org_name="Transfer Mill B", owner_email="owner.trfb@feedmill.com")
    tok_a = org_a["access_token"]
    tok_b = org_b["access_token"]

    # Org A: District -> Sargodha Branch (WH1) & Faisalabad Branch (WH2)
    dist_a = client.post("/api/v1/districts", headers=auth_headers(tok_a), json={"name": "Punjab", "code": "PNJ"}).get_json()["district"]
    br_sgd = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": dist_a["id"], "name": "Sargodha Branch", "code": "SGD"}).get_json()["branch"]
    br_fsd = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": dist_a["id"], "name": "Faisalabad Branch", "code": "FSD"}).get_json()["branch"]
    wh_sgd = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_a), json={"branch_id": br_sgd["id"], "code": "WH-SGD", "name": "Sargodha Feed WH", "warehouse_type": "finished_feed"}).get_json()["warehouse"]
    wh_fsd = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_a), json={"branch_id": br_fsd["id"], "code": "WH-FSD", "name": "Faisalabad Feed WH", "warehouse_type": "finished_feed"}).get_json()["warehouse"]

    # Org B branch & warehouse (must NEVER be transferrable from Org A!)
    dist_b = client.post("/api/v1/districts", headers=auth_headers(tok_b), json={"name": "Sindh", "code": "SND"}).get_json()["district"]
    br_b = client.post("/api/v1/branches", headers=auth_headers(tok_b), json={"district_id": dist_b["id"], "name": "Karachi Branch", "code": "KHI"}).get_json()["branch"]
    wh_b = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_b), json={"branch_id": br_b["id"], "code": "WH-KHI", "name": "Karachi WH", "warehouse_type": "finished_feed"}).get_json()["warehouse"]

    # Product with 50 KG bag packaging
    cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_a), json={"name": "Cattle Feed", "code": "CTL", "product_type": "finished_product"}).get_json()["category"]
    prod = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok_a),
        json={"category_id": cat["id"], "product_type": "finished_product", "name": "Dairy Mix", "default_unit_code": "BAG", "default_bag_weight_kg": 50},
    ).get_json()["product"]
    pkg50_id = prod["packagings"][0]["id"]

    # Seed 40 x 50 KG bags = 2,000 KG at Sargodha
    assert client.post(
        "/api/v1/inventory/opening-stock",
        headers=auth_headers(tok_a),
        json={
            "branch_id": br_sgd["id"],
            "warehouse_id": wh_sgd["id"],
            "product_id": prod["id"],
            "input_unit": "BAG",
            "quantity": 40,
            "packaging_id": pkg50_id,
            "opening_date": "2026-12-01",
            "reference_number": "OPN-TRF-001",
        },
    ).status_code == 201

    # 1. Cross-organization transfer MUST be rejected
    cross_trf = client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(tok_a),
        json={
            "source_branch_id": br_sgd["id"],
            "source_warehouse_id": wh_sgd["id"],
            "destination_branch_id": br_b["id"],
            "destination_warehouse_id": wh_b["id"],
            "transfer_reference": "TRF-CROSS-BAD",
            "items": [{"product_id": prod["id"], "input_unit": "BAG", "quantity": 5, "packaging_id": pkg50_id}],
        },
    )
    assert cross_trf.status_code == 404

    # 2. Create Transfer #1: 20 x 50 KG bags (1,000 KG) Sargodha -> Faisalabad
    t1 = client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(tok_a),
        json={
            "source_branch_id": br_sgd["id"],
            "source_warehouse_id": wh_sgd["id"],
            "destination_branch_id": br_fsd["id"],
            "destination_warehouse_id": wh_fsd["id"],
            "transfer_reference": "TRF-001",
            "items": [{"product_id": prod["id"], "input_unit": "BAG", "quantity": 20, "packaging_id": pkg50_id}],
        },
    )
    assert t1.status_code == 201
    t1_data = t1.get_json()["transfer"]
    t1_id = t1_data["id"]
    t1_item_id = t1_data["items"][0]["id"]

    # Dispatch -> Sargodha available drops 2,000 -> 1,000 KG, in_transit_out_kg = 1,000 KG; Faisalabad still 0!
    disp = client.post(f"/api/v1/inventory/transfers/{t1_id}/dispatch", headers=auth_headers(tok_a))
    assert disp.status_code == 200
    assert disp.get_json()["transfer"]["status"] == "in_transit"

    # Duplicate dispatch rejected (409)
    assert client.post(f"/api/v1/inventory/transfers/{t1_id}/dispatch", headers=auth_headers(tok_a)).status_code == 409

    sgd_mid = client.get(f"/api/v1/inventory/balances?warehouse_id={wh_sgd['id']}", headers=auth_headers(tok_a)).get_json()["balances"][0]
    assert sgd_mid["available_kg"] == "1000"
    assert sgd_mid["in_transit_out_kg"] == "1000"
    assert client.get(f"/api/v1/inventory/balances?warehouse_id={wh_fsd['id']}", headers=auth_headers(tok_a)).get_json()["balances"] == []

    # Partial receipt: 12 bags (600 KG) good -> status = partially_received, in_transit_out = 400 KG
    rcv1 = client.post(
        f"/api/v1/inventory/transfers/{t1_id}/receive",
        headers=auth_headers(tok_a),
        json={"items": [{"transfer_item_id": t1_item_id, "received_quantity": 12, "damaged_kg": 0, "shortage_kg": 0}]},
    )
    assert rcv1.status_code == 200
    assert rcv1.get_json()["transfer"]["status"] == "partially_received"

    # Over-receipt beyond remaining 400 KG rejected (400)
    rcv_over = client.post(
        f"/api/v1/inventory/transfers/{t1_id}/receive",
        headers=auth_headers(tok_a),
        json={"items": [{"transfer_item_id": t1_item_id, "received_quantity": 10}]},
    )
    assert rcv_over.status_code == 400

    # Final receipt: 6 bags (300 KG) good + 50 KG damaged + 50 KG shortage = 400 KG remaining -> status = received
    rcv2 = client.post(
        f"/api/v1/inventory/transfers/{t1_id}/receive",
        headers=auth_headers(tok_a),
        json={"items": [{"transfer_item_id": t1_item_id, "received_quantity": 6, "damaged_kg": 50, "shortage_kg": 50}]},
    )
    assert rcv2.status_code == 200
    assert rcv2.get_json()["transfer"]["status"] == "received"

    # Duplicate receipt after fully received rejected (409)
    assert (
        client.post(
            f"/api/v1/inventory/transfers/{t1_id}/receive",
            headers=auth_headers(tok_a),
            json={"items": [{"transfer_item_id": t1_item_id, "received_quantity": 1}]},
        ).status_code
        == 409
    )

    # Verify Faisalabad received ONLY good stock (600 + 300 = 900 KG = 18 bags) and Sargodha in-transit = 0!
    fsd_bal = client.get(f"/api/v1/inventory/balances?warehouse_id={wh_fsd['id']}", headers=auth_headers(tok_a)).get_json()["balances"][0]
    sgd_bal = client.get(f"/api/v1/inventory/balances?warehouse_id={wh_sgd['id']}", headers=auth_headers(tok_a)).get_json()["balances"][0]
    assert fsd_bal["available_kg"] == "900"
    assert fsd_bal["physical_bag_count"] == "18"
    assert sgd_bal["available_kg"] == "1000"
    assert sgd_bal["in_transit_out_kg"] == "0"

    # 3. Cancelled in-transit transfer returns stock cleanly to source warehouse!
    t2 = client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(tok_a),
        json={
            "source_branch_id": br_sgd["id"],
            "source_warehouse_id": wh_sgd["id"],
            "destination_branch_id": br_fsd["id"],
            "destination_warehouse_id": wh_fsd["id"],
            "transfer_reference": "TRF-002-CANCEL",
            "items": [{"product_id": prod["id"], "input_unit": "BAG", "quantity": 4, "packaging_id": pkg50_id}],
        },
    ).get_json()["transfer"]
    assert client.post(f"/api/v1/inventory/transfers/{t2['id']}/dispatch", headers=auth_headers(tok_a)).status_code == 200
    assert client.post(f"/api/v1/inventory/transfers/{t2['id']}/cancel", headers=auth_headers(tok_a)).status_code == 200

    sgd_after_cancel = client.get(f"/api/v1/inventory/balances?warehouse_id={wh_sgd['id']}", headers=auth_headers(tok_a)).get_json()["balances"][0]
    assert sgd_after_cancel["available_kg"] == "1000"
    assert sgd_after_cancel["in_transit_out_kg"] == "0"

    # Verify full ledger-to-balance reconciliation across both branches
    rec = client.get("/api/v1/inventory/reconcile", headers=auth_headers(tok_a)).get_json()
    assert rec["reconciled"] is True
