from __future__ import annotations

from tests.conftest import auth_headers, login_user, register_org


def test_commercial_15_reports_csv_accountant_readonly_and_tenant_branch_isolation(client):
    org_a = register_org(client, org_name="Comm Sec Org A", owner_email="owner.csa@feedmill.com")
    org_b = register_org(client, org_name="Comm Sec Org B", owner_email="owner.csb@feedmill.com")
    tok_a = org_a["access_token"]
    tok_b = org_b["access_token"]

    # Org A: Branch A1 & Branch A2
    da = client.post("/api/v1/districts", headers=auth_headers(tok_a), json={"name": "Dist A", "code": "DA"}).get_json()["district"]
    ba1 = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": da["id"], "name": "Branch A1", "code": "BA1"}).get_json()["branch"]
    ba2 = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": da["id"], "name": "Branch A2", "code": "BA2"}).get_json()["branch"]
    wha1 = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok_a), json={"branch_id": ba1["id"], "code": "WA1", "name": "WH A1", "warehouse_type": "general"}).get_json()["warehouse"]

    cat_a = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_a), json={"name": "RM A", "code": "RMA", "product_type": "raw_material"}).get_json()["category"]
    fp_cat_a = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_a), json={"name": "FP A", "code": "FPA", "product_type": "finished_product"}).get_json()["category"]
    rm_a = client.post("/api/v1/inventory/products", headers=auth_headers(tok_a), json={"category_id": cat_a["id"], "product_type": "raw_material", "name": "Maize A"}).get_json()["product"]
    fp_a = client.post("/api/v1/inventory/products", headers=auth_headers(tok_a), json={"category_id": fp_cat_a["id"], "product_type": "finished_product", "name": "Feed A"}).get_json()["product"]

    client.post("/api/v1/inventory/opening-stock", headers=auth_headers(tok_a), json={"branch_id": ba1["id"], "warehouse_id": wha1["id"], "product_id": fp_a["id"], "input_unit": "KG", "quantity": 500, "opening_date": "2026-12-01", "reference_number": "OPN-CA1"})

    sup_a = client.post("/api/v1/suppliers", headers=auth_headers(tok_a), json={"company_name": "Sup A"}).get_json()["supplier"]
    cust_a = client.post("/api/v1/customers", headers=auth_headers(tok_a), json={"business_name": "Cust A"}).get_json()["customer"]

    # Create & partially receive PO on Branch A1 + PO on Branch A2
    po_a1 = client.post("/api/v1/purchases/orders", headers=auth_headers(tok_a), json={"branch_id": ba1["id"], "supplier_id": sup_a["id"], "items": [{"product_id": rm_a["id"], "input_unit": "KG", "quantity": 400, "unit_price_per_kg": 90}]}).get_json()["purchase_order"]
    client.post(f"/api/v1/purchases/orders/{po_a1['id']}/approve", headers=auth_headers(tok_a))
    client.post(f"/api/v1/purchases/orders/{po_a1['id']}/receive", headers=auth_headers(tok_a), json={"warehouse_id": wha1["id"], "items": [{"purchase_order_item_id": po_a1["items"][0]["id"], "input_unit": "KG", "quantity": 150}]})
    po_a2 = client.post("/api/v1/purchases/orders", headers=auth_headers(tok_a), json={"branch_id": ba2["id"], "supplier_id": sup_a["id"], "items": [{"product_id": rm_a["id"], "input_unit": "KG", "quantity": 200, "unit_price_per_kg": 95}]}).get_json()["purchase_order"]

    # Create & dispatch SO on Branch A1 + SO on Branch A2
    so_a1 = client.post("/api/v1/sales/orders", headers=auth_headers(tok_a), json={"branch_id": ba1["id"], "customer_id": cust_a["id"], "items": [{"product_id": fp_a["id"], "input_unit": "KG", "quantity": 200, "unit_price_per_kg": 140}]}).get_json()["sales_order"]
    client.post(f"/api/v1/sales/orders/{so_a1['id']}/confirm", headers=auth_headers(tok_a))
    client.post(f"/api/v1/sales/orders/{so_a1['id']}/dispatch", headers=auth_headers(tok_a), json={"warehouse_id": wha1["id"], "items": [{"sales_order_item_id": so_a1["items"][0]["id"], "input_unit": "KG", "quantity": 100}]})
    so_a2 = client.post("/api/v1/sales/orders", headers=auth_headers(tok_a), json={"branch_id": ba2["id"], "customer_id": cust_a["id"], "items": [{"product_id": fp_a["id"], "input_unit": "KG", "quantity": 100, "unit_price_per_kg": 140}]}).get_json()["sales_order"]

    # Org B setup
    db_dist = client.post("/api/v1/districts", headers=auth_headers(tok_b), json={"name": "Dist B", "code": "DB"}).get_json()["district"]
    bb1 = client.post("/api/v1/branches", headers=auth_headers(tok_b), json={"district_id": db_dist["id"], "name": "Branch B1", "code": "BB1"}).get_json()["branch"]
    cat_b = client.post("/api/v1/inventory/categories", headers=auth_headers(tok_b), json={"name": "RM B", "code": "RMB", "product_type": "raw_material"}).get_json()["category"]
    rm_b = client.post("/api/v1/inventory/products", headers=auth_headers(tok_b), json={"category_id": cat_b["id"], "product_type": "raw_material", "name": "Maize B"}).get_json()["product"]
    sup_b = client.post("/api/v1/suppliers", headers=auth_headers(tok_b), json={"company_name": "Sup B"}).get_json()["supplier"]
    po_b1 = client.post("/api/v1/purchases/orders", headers=auth_headers(tok_b), json={"branch_id": bb1["id"], "supplier_id": sup_b["id"], "items": [{"product_id": rm_b["id"], "input_unit": "KG", "quantity": 100, "unit_price_per_kg": 50}]}).get_json()["purchase_order"]

    # 1. All 15 Commercial Reports return HTTP 200 + CSV export works!
    for rtype in (
        "purchase-summary",
        "purchase-order-details",
        "supplier-wise-purchases",
        "purchase-receiving",
        "pending-purchase-orders",
        "partial-receiving",
        "sales-summary",
        "customer-wise-sales",
        "product-wise-sales",
        "sales-order-details",
        "pending-sales-orders",
        "sales-dispatch",
        "purchase-vs-sales-quantity",
        "branch-wise-purchase-sales",
        "date-wise-purchase-sales",
    ):
        resp = client.get(f"/api/v1/commercial/reports/{rtype}", headers=auth_headers(tok_a))
        assert resp.status_code == 200, f"Report {rtype} failed"
        assert resp.get_json()["count"] >= 1

    csv_r = client.get("/api/v1/commercial/reports/supplier-wise-purchases?format=csv", headers=auth_headers(tok_a))
    assert csv_r.status_code == 200 and "text/csv" in csv_r.content_type and "Sup A" in csv_r.get_data(as_text=True)

    # 2. Cross-tenant isolation: Org A CANNOT access Org B suppliers or POs
    assert client.get(f"/api/v1/suppliers/{sup_b['id']}", headers=auth_headers(tok_a)).status_code == 404
    assert client.get(f"/api/v1/purchases/orders/{po_b1['id']}", headers=auth_headers(tok_a)).status_code == 404
    assert client.get(f"/api/v1/purchases/orders/{po_b1['id']}/document", headers=auth_headers(tok_a)).status_code == 404

    # 3. Accountant assigned ONLY to Branch A1:
    #    - HAS read-only access to Branch A1 POs, receipts, SOs, dispatches, suppliers, customers & reports
    #    - CANNOT see Branch A2 POs/SOs or Org B records
    #    - CANNOT create, edit, approve, cancel, receive, or dispatch (403!)
    client.post("/api/v1/users", headers=auth_headers(tok_a), json={"full_name": "Acc A1", "email": "acc.a1@commsec.com", "password": "UserPass123", "role_code": "accountant", "branch_ids": [ba1["id"]]})
    acc_tok = login_user(client, "acc.a1@commsec.com", "UserPass123").get_json()["access_token"]

    acc_pos = client.get("/api/v1/accountant/purchases", headers=auth_headers(acc_tok)).get_json()
    assert [p["id"] for p in acc_pos["purchase_orders"]] == [po_a1["id"]]
    assert len(acc_pos["receipts"]) == 1

    acc_sos = client.get("/api/v1/accountant/sales", headers=auth_headers(acc_tok)).get_json()
    assert [s["id"] for s in acc_sos["sales_orders"]] == [so_a1["id"]]
    assert len(acc_sos["dispatches"]) == 1

    assert len(client.get("/api/v1/accountant/suppliers", headers=auth_headers(acc_tok)).get_json()["suppliers"]) == 1
    assert len(client.get("/api/v1/accountant/customers", headers=auth_headers(acc_tok)).get_json()["customers"]) == 1
    assert client.get("/api/v1/accountant/commercial-reports/purchase-summary", headers=auth_headers(acc_tok)).status_code == 200

    # Strict write prohibition on Accountant!
    assert client.post("/api/v1/suppliers", headers=auth_headers(acc_tok), json={"company_name": "Hack"}).status_code == 403
    assert client.post("/api/v1/purchases/orders", headers=auth_headers(acc_tok), json={}).status_code == 403
    assert client.post(f"/api/v1/purchases/orders/{po_a1['id']}/approve", headers=auth_headers(acc_tok)).status_code == 403
    assert client.post("/api/v1/sales/orders", headers=auth_headers(acc_tok), json={}).status_code == 403
    assert client.post(f"/api/v1/sales/orders/{so_a1['id']}/dispatch", headers=auth_headers(acc_tok), json={}).status_code == 403
