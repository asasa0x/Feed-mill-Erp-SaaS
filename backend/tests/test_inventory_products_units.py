from __future__ import annotations

from tests.conftest import auth_headers, register_org


def test_raw_materials_finished_products_packaging_and_unit_conversions(client):
    reg = register_org(
        client,
        org_name="Catalog Conversion Mill",
        owner_email="owner.cat@feedmill.com",
    )
    tok = reg["access_token"]

    # Create Raw Material and Finished Product categories
    rm_cat = client.post(
        "/api/v1/inventory/categories",
        headers=auth_headers(tok),
        json={"name": "Grains", "code": "GRN", "product_type": "raw_material"},
    )
    assert rm_cat.status_code == 201
    rm_cat_id = rm_cat.get_json()["category"]["id"]

    fp_cat = client.post(
        "/api/v1/inventory/categories",
        headers=auth_headers(tok),
        json={"name": "Poultry Feed", "code": "PLT", "product_type": "finished_product"},
    )
    assert fp_cat.status_code == 201
    fp_cat_id = fp_cat.get_json()["category"]["id"]

    # Create Raw Material (Maize) & update it
    rm_resp = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok),
        json={
            "category_id": rm_cat_id,
            "product_type": "raw_material",
            "name": "Yellow Maize",
            "default_unit_code": "KG",
            "default_bag_weight_kg": 50,
            "min_stock_kg": 100,
            "max_stock_kg": 50000,
            "reorder_level_kg": 500,
        },
    )
    assert rm_resp.status_code == 201
    maize = rm_resp.get_json()["product"]
    assert maize["sku"].startswith("RM-")

    rm_upd = client.patch(
        f"/api/v1/inventory/products/{maize['id']}",
        headers=auth_headers(tok),
        json={"name": "Yellow Maize Grade A", "reorder_level_kg": 750},
    )
    assert rm_upd.status_code == 200
    assert rm_upd.get_json()["product"]["name"] == "Yellow Maize Grade A"

    # Create Finished Product (Broiler Feed) with 25 KG and 50 KG bag packaging
    fp_resp = client.post(
        "/api/v1/inventory/products",
        headers=auth_headers(tok),
        json={
            "category_id": fp_cat_id,
            "product_type": "finished_product",
            "name": "Broiler Starter Feed",
            "feed_type": "Broiler Starter",
            "default_unit_code": "BAG",
            "default_bag_weight_kg": 50,
            "reorder_level_kg": 1000,
            "packagings": [
                {"label": "50 KG Bag", "kg_per_bag": 50, "is_default": True},
                {"label": "25 KG Bag", "kg_per_bag": 25, "is_default": False},
            ],
        },
    )
    assert fp_resp.status_code == 201
    feed = fp_resp.get_json()["product"]
    assert len(feed["packagings"]) == 2
    pkg50 = next(p for p in feed["packagings"] if p["kg_per_bag"] == "50")
    pkg25 = next(p for p in feed["packagings"] if p["kg_per_bag"] == "25")

    # Reject invalid packaging: zero/negative weight (422) and duplicate weight (409)
    assert (
        client.post(
            f"/api/v1/inventory/products/{feed['id']}/packagings",
            headers=auth_headers(tok),
            json={"label": "Zero Bag", "kg_per_bag": 0},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/inventory/products/{feed['id']}/packagings",
            headers=auth_headers(tok),
            json={"label": "Dup 50", "kg_per_bag": 50},
        ).status_code
        == 409
    )

    # Unit conversion: 20 x 50 KG = 1000 KG
    c1 = client.post(
        "/api/v1/inventory/convert",
        headers=auth_headers(tok),
        json={"packaging_id": pkg50["id"], "direction": "bags_to_kg", "quantity": 20},
    ).get_json()
    assert c1["total_kg"] == "1000"

    # Unit conversion: 40 x 25 KG = 1000 KG
    c2 = client.post(
        "/api/v1/inventory/convert",
        headers=auth_headers(tok),
        json={"packaging_id": pkg25["id"], "direction": "bags_to_kg", "quantity": 40},
    ).get_json()
    assert c2["total_kg"] == "1000"

    # KG -> Bags with remainder loose KG & decimal precision (1012.5 KG / 50 KG = 20 whole + 12.5 KG)
    c3 = client.post(
        "/api/v1/inventory/convert",
        headers=auth_headers(tok),
        json={"packaging_id": pkg50["id"], "direction": "kg_to_bags", "quantity": "1012.5"},
    ).get_json()
    assert c3["whole_bags"] == 20
    assert c3["remainder_loose_kg"] == "12.5"
    assert c3["exact_bags"] == "20.25"

    # Multi-packaging + loose KG balance accuracy + historical packaging preservation
    dist = client.post(
        "/api/v1/districts",
        headers=auth_headers(tok),
        json={"name": "Main District", "code": "MD01"},
    ).get_json()["district"]
    branch = client.post(
        "/api/v1/branches",
        headers=auth_headers(tok),
        json={"district_id": dist["id"], "name": "Sargodha Branch", "code": "SGD01"},
    ).get_json()["branch"]
    wh = client.post(
        "/api/v1/inventory/warehouses",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "code": "WH-FP1",
            "name": "Finished Feed Warehouse",
            "warehouse_type": "finished_feed",
        },
    ).get_json()["warehouse"]

    # Receive 20 x 50 KG bags (1,000 KG) + 10 x 25 KG bags (250 KG) + 37.5 KG loose = 1,287.5 KG
    r1 = client.post(
        "/api/v1/inventory/stock-in",
        headers=auth_headers(tok),
        json={
            "branch_id": branch["id"],
            "warehouse_id": wh["id"],
            "reference_number": "GRN-CONV-001",
            "items": [
                {"product_id": feed["id"], "input_unit": "BAG", "quantity": 20, "packaging_id": pkg50["id"]},
                {"product_id": feed["id"], "input_unit": "BAG", "quantity": 10, "packaging_id": pkg25["id"]},
                {"product_id": feed["id"], "input_unit": "KG", "quantity": "37.5"},
            ],
        },
    )
    assert r1.status_code == 201

    bal = client.get(
        f"/api/v1/inventory/balances?warehouse_id={wh['id']}&product_id={feed['id']}",
        headers=auth_headers(tok),
    ).get_json()["balances"][0]
    assert bal["available_kg"] == "1287.5"
    assert bal["loose_kg"] == "37.5"
    assert bal["packaged_kg"] == "1250"
    assert bal["physical_bag_count"] == "30"
    assert len(bal["equivalent_bags_by_packaging"]) == 2

    # Edit packaging label/weight later -> historical transaction snapshot MUST remain unchanged!
    upd_pkg = client.patch(
        f"/api/v1/inventory/packagings/{pkg50['id']}",
        headers=auth_headers(tok),
        json={"label": "50 KG Export Sack", "kg_per_bag": 45},
    )
    assert upd_pkg.status_code == 200

    ledger = client.get(
        f"/api/v1/inventory/ledger?product_id={feed['id']}",
        headers=auth_headers(tok),
    ).get_json()["entries"]
    bag50_line = next(e for e in ledger if e["bag_quantity"] == "20")
    assert bag50_line["packaging_label"] == "50 KG Bag"
    assert bag50_line["kg_per_bag"] == "50"
    assert bag50_line["incoming_kg"] == "1000"
