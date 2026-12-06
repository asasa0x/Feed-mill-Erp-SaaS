from __future__ import annotations

from tests.conftest import auth_headers, login_user, register_org


def test_suppliers_requisitions_po_lifecycle_partial_receiving_pdf_and_inventory(client):
    reg = register_org(client, org_name="Purchase Mill", owner_email="owner.po@feedmill.com")
    tok = reg["access_token"]

    dist = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "East", "code": "EST"}).get_json()["district"]
    branch = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": dist["id"], "name": "Mill East", "code": "MLE"}).get_json()["branch"]
    wh_rm = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": branch["id"], "code": "WHRM", "name": "RM Warehouse", "warehouse_type": "raw_material"}).get_json()["warehouse"]
    rm_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Grains", "code": "GRN", "product_type": "raw_material"}).get_json()["category"]
    maize = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok),
        json={
            "category_id": rm_cat["id"],
            "product_type": "raw_material",
            "name": "Yellow Maize",
            "default_unit_code": "BAG",
            "default_bag_weight_kg": 50,
            "packagings": [{"label": "50 KG Bag", "kg_per_bag": 50, "is_default": True}],
        },
    ).get_json()["product"]
    pkg50 = maize["packagings"][0]["id"]

    # 1. Supplier CRUD + search + details
    sup_r = client.post(
        "/api/v1/suppliers",
        headers=auth_headers(tok),
        json={
            "company_name": "Indus Grain Co",
            "contact_person": "Salman",
            "phone": "03001234567",
            "ntn_number": "NTN-998877",
            "category": "raw_materials",
            "payment_terms_days": 15,
        },
    )
    assert sup_r.status_code == 201
    sup = sup_r.get_json()["supplier"]
    assert client.get("/api/v1/suppliers?search=Indus", headers=auth_headers(tok)).get_json()["suppliers"][0]["id"] == sup["id"]

    # 2. Purchase Requisition -> approve
    prq = client.post(
        "/api/v1/purchases/requisitions",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "required_date": "2026-12-10",
            "priority": "high",
            "items": [{"product_id": maize["id"], "input_unit": "BAG", "quantity": 20, "packaging_id": pkg50}],
        },
    ).get_json()["requisition"]
    assert client.post(f"/api/v1/purchases/requisitions/{prq['id']}/approve", headers=auth_headers(tok)).status_code == 200

    # 3. Purchase Order: 20 x 50 KG bags = 1000 KG @ 100/KG, 5% disc -> 95,000, +10% tax -> 104,500
    po_r = client.post(
        "/api/v1/purchases/orders",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "supplier_id": sup["id"],
            "requisition_id": prq["id"],
            "idempotency_key": "po-idem-1",
            "submit_for_approval": True,
            "items": [
                {
                    "product_id": maize["id"],
                    "input_unit": "BAG",
                    "quantity": 20,
                    "packaging_id": pkg50,
                    "unit_price_per_kg": 100,
                    "discount_pct": 5,
                    "tax_pct": 10,
                }
            ],
        },
    )
    assert po_r.status_code == 201
    po = po_r.get_json()["purchase_order"]
    assert po["status"] == "pending_approval"
    assert po["total_amount"] == "104500"
    poi_id = po["items"][0]["id"]

    # Duplicate PO idempotency blocked (409)
    assert (
        client.post(
            "/api/v1/purchases/orders",
            headers=auth_headers(tok),
            json={
                "branch_id": branch["id"],
                "supplier_id": sup["id"],
                "idempotency_key": "po-idem-1",
                "items": [{"product_id": maize["id"], "input_unit": "KG", "quantity": 10, "unit_price_per_kg": 100}],
            },
        ).status_code
        == 409
    )

    # 4. Approval permission check: Branch Manager cannot approve PO (403); Owner approves (200)
    client.post("/api/v1/users", headers=auth_headers(tok), json={"full_name": "BM PO", "email": "bm.po@feedmill.com", "password": "UserPass123", "role_code": "branch_manager", "branch_ids": [branch["id"]]})
    bm_tok = login_user(client, "bm.po@feedmill.com", "UserPass123").get_json()["access_token"]
    assert client.post(f"/api/v1/purchases/orders/{po['id']}/approve", headers=auth_headers(bm_tok)).status_code == 403
    assert client.post(f"/api/v1/purchases/orders/{po['id']}/approve", headers=auth_headers(tok)).status_code == 200

    # 5. PO PDF document generation
    pdf_resp = client.get(f"/api/v1/purchases/orders/{po['id']}/document", headers=auth_headers(tok))
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert pdf_resp.data.startswith(b"%PDF-1.4")

    # 6. Partial Goods Receiving #1: 12 x 50 KG = 600 KG received + 25 KG rejected -> PO becomes partially_received
    rec1 = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=auth_headers(tok),
        json={
            "warehouse_id": wh_rm["id"],
            "idempotency_key": "grn-idem-1",
            "supplier_invoice_ref": "INV-101",
            "items": [
                {
                    "purchase_order_item_id": poi_id,
                    "input_unit": "BAG",
                    "quantity": 12,
                    "packaging_id": pkg50,
                    "rejected_kg": 25,
                    "rejection_reason": "Moisture damage on 1 torn bag",
                }
            ],
        },
    )
    assert rec1.status_code == 201
    assert rec1.get_json()["purchase_order"]["status"] == "partially_received"
    assert rec1.get_json()["purchase_order"]["items"][0]["remaining_kg"] == "400"

    # Duplicate receipt idempotency blocked (409) & over-receiving (> 400 KG) rejected (400)
    assert (
        client.post(
            f"/api/v1/purchases/orders/{po['id']}/receive",
            headers=auth_headers(tok),
            json={"warehouse_id": wh_rm["id"], "idempotency_key": "grn-idem-1", "items": [{"purchase_order_item_id": poi_id, "input_unit": "KG", "quantity": 50}]},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/purchases/orders/{po['id']}/receive",
            headers=auth_headers(tok),
            json={"warehouse_id": wh_rm["id"], "items": [{"purchase_order_item_id": poi_id, "input_unit": "KG", "quantity": 500}]},
        ).status_code
        == 400
    )

    # 7. Partial Goods Receiving #2: remaining 8 x 50 KG = 400 KG -> PO becomes 'received', total stock = 1000 KG (20 physical bags)!
    rec2 = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=auth_headers(tok),
        json={"warehouse_id": wh_rm["id"], "items": [{"purchase_order_item_id": poi_id, "input_unit": "BAG", "quantity": 8, "packaging_id": pkg50}]},
    )
    assert rec2.status_code == 201
    assert rec2.get_json()["purchase_order"]["status"] == "received"

    # Cannot cancel received PO (409)
    assert client.post(f"/api/v1/purchases/orders/{po['id']}/cancel", headers=auth_headers(tok), json={"reason": "Too late"}).status_code == 409

    # Verify Phase 2 Inventory balance & reconciliation!
    bal = client.get(f"/api/v1/inventory/balances?warehouse_id={wh_rm['id']}", headers=auth_headers(tok)).get_json()["balances"][0]
    assert bal["available_kg"] == "1000"
    assert bal["physical_bag_count"] == "20"
    assert bal["weighted_avg_cost_per_kg"] == "100"
    assert client.get("/api/v1/inventory/reconcile", headers=auth_headers(tok)).get_json()["reconciled"] is True

    # Supplier detail reflects full PO & receipt totals
    sup_det = client.get(f"/api/v1/suppliers/{sup['id']}", headers=auth_headers(tok)).get_json()
    assert sup_det["summary"]["order_count"] == 1
    assert sup_det["summary"]["total_received_kg"] == "1000.0000"
