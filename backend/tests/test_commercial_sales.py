from __future__ import annotations

from tests.conftest import auth_headers, register_org


def test_customers_quotations_so_lifecycle_partial_dispatch_pdf_and_negative_stock_block(client):
    reg = register_org(client, org_name="Sales Mill", owner_email="owner.so@feedmill.com")
    tok = reg["access_token"]

    dist = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "West", "code": "WST"}).get_json()["district"]
    branch = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": dist["id"], "name": "Mill West", "code": "MLW"}).get_json()["branch"]
    wh_fg = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": branch["id"], "code": "WHFG", "name": "FG Store", "warehouse_type": "finished_feed"}).get_json()["warehouse"]
    fp_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Poultry", "code": "PLF", "product_type": "finished_product"}).get_json()["category"]
    feed = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok),
        json={
            "category_id": fp_cat["id"],
            "product_type": "finished_product",
            "name": "Broiler Finisher",
            "default_unit_code": "BAG",
            "default_bag_weight_kg": 50,
            "packagings": [{"label": "50 KG Bag", "kg_per_bag": 50, "is_default": True}],
        },
    ).get_json()["product"]
    pkg50 = feed["packagings"][0]["id"]

    # Seed 15 x 50 KG = 750 KG Finished Feed into warehouse
    client.post(
        "/api/v1/inventory/opening-stock",
        headers=auth_headers(tok),
        json={"branch_id": branch["id"], "warehouse_id": wh_fg["id"], "product_id": feed["id"], "input_unit": "BAG", "quantity": 15, "packaging_id": pkg50, "opening_date": "2026-12-01", "reference_number": "OPN-FG1"},
    )

    # 1. Customer CRUD
    cust = client.post(
        "/api/v1/customers",
        headers=auth_headers(tok),
        json={"business_name": "Green Valley Poultry", "contact_person": "Bilal", "city": "Multan", "delivery_address": "Chak 12, Multan", "category": "poultry_farm"},
    ).get_json()["customer"]

    # 2. Quotation -> Sales Order (10 x 50 KG = 500 KG @ 150/KG = 75,000)
    qtn = client.post(
        "/api/v1/sales/quotations",
        headers=auth_headers(tok),
        json={"branch_id": branch["id"], "customer_id": cust["id"], "items": [{"product_id": feed["id"], "input_unit": "BAG", "quantity": 10, "packaging_id": pkg50, "unit_price_per_kg": 150}]},
    ).get_json()["quotation"]

    so_r = client.post(
        "/api/v1/sales/orders",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "customer_id": cust["id"],
            "quotation_id": qtn["id"],
            "idempotency_key": "so-idem-1",
            "items": [{"product_id": feed["id"], "input_unit": "BAG", "quantity": 10, "packaging_id": pkg50, "unit_price_per_kg": 150}],
        },
    )
    assert so_r.status_code == 201
    so = so_r.get_json()["sales_order"]
    soi_id = so["items"][0]["id"]
    assert so["total_amount"] == "75000"

    # Cannot dispatch before confirmation (409)
    assert (
        client.post(
            f"/api/v1/sales/orders/{so['id']}/dispatch",
            headers=auth_headers(tok),
            json={"warehouse_id": wh_fg["id"], "items": [{"sales_order_item_id": soi_id, "input_unit": "BAG", "quantity": 5, "packaging_id": pkg50}]},
        ).status_code
        == 409
    )

    # Confirm SO & verify SO PDF generation
    assert client.post(f"/api/v1/sales/orders/{so['id']}/confirm", headers=auth_headers(tok)).status_code == 200
    pdf = client.get(f"/api/v1/sales/orders/{so['id']}/document", headers=auth_headers(tok))
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF-1.4")

    # 3. Partial Dispatch #1: 6 x 50 KG = 300 KG -> leaves 450 KG in warehouse & 200 KG remaining on SO
    d1 = client.post(
        f"/api/v1/sales/orders/{so['id']}/dispatch",
        headers=auth_headers(tok),
        json={
            "warehouse_id": wh_fg["id"],
            "idempotency_key": "dsp-idem-1",
            "vehicle_number": "LEA-2026",
            "items": [{"sales_order_item_id": soi_id, "input_unit": "BAG", "quantity": 6, "packaging_id": pkg50}],
        },
    )
    assert d1.status_code == 201
    assert d1.get_json()["sales_order"]["status"] == "partially_fulfilled"
    dsp_id = d1.get_json()["dispatch"]["id"]

    # Update delivery status -> delivered
    assert client.patch(f"/api/v1/sales/dispatches/{dsp_id}/status", headers=auth_headers(tok), json={"delivery_status": "delivered"}).status_code == 200

    # Duplicate dispatch idempotency blocked (409)
    assert (
        client.post(
            f"/api/v1/sales/orders/{so['id']}/dispatch",
            headers=auth_headers(tok),
            json={"warehouse_id": wh_fg["id"], "idempotency_key": "dsp-idem-1", "items": [{"sales_order_item_id": soi_id, "input_unit": "BAG", "quantity": 1, "packaging_id": pkg50}]},
        ).status_code
        == 409
    )

    # 4. Partial Dispatch #2: remaining 4 x 50 KG = 200 KG -> SO becomes fulfilled; warehouse stock = 250 KG (5 bags)
    d2 = client.post(
        f"/api/v1/sales/orders/{so['id']}/dispatch",
        headers=auth_headers(tok),
        json={"warehouse_id": wh_fg["id"], "items": [{"sales_order_item_id": soi_id, "input_unit": "BAG", "quantity": 4, "packaging_id": pkg50}]},
    )
    assert d2.status_code == 201
    assert d2.get_json()["sales_order"]["status"] == "fulfilled"

    # 5. Negative stock prevention: create second SO for 10 bags (500 KG) when only 5 bags (250 KG) exist -> dispatch MUST fail (400 INSUFFICIENT_STOCK) and roll back cleanly!
    so2 = client.post(
        "/api/v1/sales/orders",
        headers=auth_headers(tok),
        json={"branch_id": branch["id"], "customer_id": cust["id"], "items": [{"product_id": feed["id"], "input_unit": "BAG", "quantity": 10, "packaging_id": pkg50, "unit_price_per_kg": 150}]},
    ).get_json()["sales_order"]
    client.post(f"/api/v1/sales/orders/{so2['id']}/confirm", headers=auth_headers(tok))
    fail_dsp = client.post(
        f"/api/v1/sales/orders/{so2['id']}/dispatch",
        headers=auth_headers(tok),
        json={"warehouse_id": wh_fg["id"], "items": [{"sales_order_item_id": so2["items"][0]["id"], "input_unit": "BAG", "quantity": 10, "packaging_id": pkg50}]},
    )
    assert fail_dsp.status_code == 400
    assert fail_dsp.get_json()["error"]["code"] == "INSUFFICIENT_STOCK"

    bal = client.get(f"/api/v1/inventory/balances?warehouse_id={wh_fg['id']}", headers=auth_headers(tok)).get_json()["balances"][0]
    assert bal["available_kg"] == "250"
    assert bal["physical_bag_count"] == "5"
    assert client.get("/api/v1/inventory/reconcile", headers=auth_headers(tok)).get_json()["reconciled"] is True
