"""Step 3 automated tests for Khata REST APIs, RBAC, Accountant branch isolation,
cross-tenant IDOR prevention, PDF exports, and payload validation.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from tests.conftest import auth_headers, login_user, register_org


def _provision_khata_api_org(client, org_name: str, email: str) -> dict:
    reg = register_org(client, org_name=org_name, owner_email=email)
    h = auth_headers(reg["access_token"])

    assert client.post("/api/v1/accounting/accounts/seed-template", headers=h, json={}).status_code == 201
    accts = {a["code"]: a for a in client.get("/api/v1/accounting/accounts", headers=h).get_json()["accounts"]}

    d = client.post("/api/v1/districts", headers=h, json={"code": "KD1", "name": "Khata Dist"}).get_json()["district"]
    b1 = client.post("/api/v1/branches", headers=h, json={"district_id": d["id"], "code": "KB1", "name": "Branch 1"}).get_json()["branch"]
    b2 = client.post("/api/v1/branches", headers=h, json={"district_id": d["id"], "code": "KB2", "name": "Branch 2"}).get_json()["branch"]
    wh1 = client.post("/api/v1/inventory/warehouses", headers=h, json={"branch_id": b1["id"], "code": "KWH1", "name": "WH 1", "warehouse_type": "general"}).get_json()["warehouse"]

    rm_cat = client.post("/api/v1/inventory/categories", headers=h, json={"code": "KRM", "name": "Raw Mat", "product_type": "raw_material"}).get_json()["category"]
    fp_cat = client.post("/api/v1/inventory/categories", headers=h, json={"code": "KFP", "name": "Fin Feed", "product_type": "finished_product"}).get_json()["category"]
    rm = client.post("/api/v1/inventory/products", headers=h, json={"category_id": rm_cat["id"], "product_type": "raw_material", "name": "Maize"}).get_json()["product"]
    fp = client.post("/api/v1/inventory/products", headers=h, json={"category_id": fp_cat["id"], "product_type": "finished_product", "name": "Layer Feed"}).get_json()["product"]

    cba = client.post(
        "/api/v1/finance/cash-bank/accounts",
        headers=h,
        json={"branch_id": b1["id"], "code": "KBANK1", "name": "Meezan Bank", "account_type": "bank", "gl_account_id": accts["1020"]["id"], "opening_balance": "500000"},
    ).get_json()["account"]

    sup = client.post("/api/v1/suppliers", headers=h, json={"company_name": "Punjab Agro Suppliers", "branch_id": b1["id"]}).get_json()["supplier"]
    cust = client.post("/api/v1/customers", headers=h, json={"business_name": "Multan Poultry Traders", "branch_id": b1["id"]}).get_json()["customer"]

    return {
        "headers": h,
        "b1": b1["id"],
        "b2": b2["id"],
        "wh1": wh1["id"],
        "rm": rm["id"],
        "fp": fp["id"],
        "cba": cba["id"],
        "sup": sup["id"],
        "cust": cust["id"],
    }


def test_khata_rest_apis_rbac_branch_isolation_idor_and_validation(client):
    org_a = _provision_khata_api_org(client, "Khata API Org A", "owner-api-a@feedmill.com")
    org_b = _provision_khata_api_org(client, "Khata API Org B", "owner-api-b@feedmill.com")
    h_a = org_a["headers"]
    h_b = org_b["headers"]
    today = date.today()
    past = today - timedelta(days=10)

    # 8. Unauthenticated requests MUST be rejected (401)
    for method, path in [
        ("GET", "/api/v1/finance/khata/suppliers"),
        ("GET", f"/api/v1/finance/khata/suppliers/{org_a['sup']}"),
        ("GET", f"/api/v1/finance/khata/suppliers/{org_a['sup']}/pdf"),
        ("POST", f"/api/v1/finance/khata/suppliers/{org_a['sup']}/opening-balance"),
        ("POST", f"/api/v1/finance/khata/suppliers/{org_a['sup']}/payments"),
        ("POST", f"/api/v1/finance/khata/suppliers/{org_a['sup']}/allocate-advance"),
        ("GET", "/api/v1/finance/khata/customers"),
        ("GET", f"/api/v1/finance/khata/customers/{org_a['cust']}/pdf"),
    ]:
        resp = client.open(path, method=method, json={})
        assert resp.status_code == 401, f"Expected 401 for {method} {path}, got {resp.status_code}"

    # Create Accountant assigned to Branch 2 ONLY, and Data Entry Operator on Branch 1
    assert client.post(
        "/api/v1/users",
        headers=h_a,
        json={"full_name": "Branch2 Accountant", "email": "acc-b2@feedmill.com", "password": "UserPass123", "role_code": "accountant", "branch_ids": [org_a["b2"]]},
    ).status_code == 201
    assert client.post(
        "/api/v1/users",
        headers=h_a,
        json={"full_name": "Branch1 Accountant", "email": "acc-b1@feedmill.com", "password": "UserPass123", "role_code": "accountant", "branch_ids": [org_a["b1"]]},
    ).status_code == 201
    assert client.post(
        "/api/v1/users",
        headers=h_a,
        json={"full_name": "DEO User", "email": "deo-k@feedmill.com", "password": "UserPass123", "role_code": "data_entry_operator", "branch_ids": [org_a["b1"]]},
    ).status_code == 201

    h_acc_b2 = auth_headers(login_user(client, "acc-b2@feedmill.com", "UserPass123").get_json()["access_token"])
    h_acc_b1 = auth_headers(login_user(client, "acc-b1@feedmill.com", "UserPass123").get_json()["access_token"])
    h_deo = auth_headers(login_user(client, "deo-k@feedmill.com", "UserPass123").get_json()["access_token"])

    # 9. Unauthorized role rejection (403): Data Entry Operator blocked; Accountant blocked from opening balance
    assert client.get("/api/v1/finance/khata/suppliers", headers=h_deo).status_code == 403
    assert client.get("/api/v1/finance/khata/customers", headers=h_deo).status_code == 403
    assert client.post(
        f"/api/v1/finance/khata/suppliers/{org_a['sup']}/opening-balance",
        headers=h_acc_b1,
        json={"amount": "5000", "balance_type": "payable", "as_of_date": past.isoformat()},
    ).status_code == 403
    assert client.post(
        f"/api/v1/finance/khata/customers/{org_a['cust']}/opening-balance",
        headers=h_acc_b1,
        json={"amount": "5000", "balance_type": "receivable", "as_of_date": past.isoformat()},
    ).status_code == 403

    # 4 & 12. Admin sets Supplier & Customer Opening Balances + validation & duplicate guard
    assert client.post(
        f"/api/v1/finance/khata/suppliers/{org_a['sup']}/opening-balance",
        headers=h_a,
        json={"amount": "-100", "balance_type": "payable"},
    ).status_code == 422
    assert client.post(
        f"/api/v1/finance/khata/suppliers/{org_a['sup']}/opening-balance",
        headers=h_a,
        json={"amount": "1000", "balance_type": "payable", "organization_id": "forged"},
    ).status_code == 422

    ob_s = client.post(
        f"/api/v1/finance/khata/suppliers/{org_a['sup']}/opening-balance",
        headers=h_a,
        json={"amount": "10000", "balance_type": "payable", "as_of_date": past.isoformat(), "branch_id": org_a["b1"]},
    )
    assert ob_s.status_code == 200 and ob_s.get_json()["journal_entry_id"] is not None
    # Duplicate opening balance blocked (409)
    assert client.post(
        f"/api/v1/finance/khata/suppliers/{org_a['sup']}/opening-balance",
        headers=h_a,
        json={"amount": "2000", "balance_type": "payable"},
    ).status_code == 409

    ob_c = client.post(
        f"/api/v1/finance/khata/customers/{org_a['cust']}/opening-balance",
        headers=h_a,
        json={"amount": "15000", "balance_type": "receivable", "as_of_date": past.isoformat(), "branch_id": org_a["b1"]},
    )
    assert ob_c.status_code == 200 and ob_c.get_json()["journal_entry_id"] is not None

    # Create posted Supplier Invoice (40,000) and Customer Invoice (50,000)
    sinv = client.post(
        "/api/v1/finance/ap/invoices",
        headers=h_a,
        json={
            "branch_id": org_a["b1"],
            "supplier_id": org_a["sup"],
            "invoice_date": today.isoformat(),
            "due_date": today.isoformat(),
            "items": [{"product_id": org_a["rm"], "description": "Maize Lot", "quantity": "1000", "unit_price": "40"}],
        },
    ).get_json()["invoice"]
    cinv = client.post(
        "/api/v1/finance/ar/invoices",
        headers=h_a,
        json={
            "branch_id": org_a["b1"],
            "customer_id": org_a["cust"],
            "invoice_date": today.isoformat(),
            "due_date": today.isoformat(),
            "items": [{"product_id": org_a["fp"], "description": "Layer Feed Lot", "quantity": "500", "unit_price": "100"}],
        },
    ).get_json()["invoice"]

    # 5 & 6. Accountant on Branch 1 records Supplier Advance (12,000) & Customer Advance (20,000), then allocates!
    sup_adv = client.post(
        f"/api/v1/finance/khata/suppliers/{org_a['sup']}/payments",
        headers=h_acc_b1,
        json={
            "branch_id": org_a["b1"],
            "cash_bank_account_id": org_a["cba"],
            "payment_date": today.isoformat(),
            "amount": "12000",
            "payment_method": "bank_transfer",
            "reference_number": "ADV-S-01",
            "idempotency_key": "khata-api-sadv-1",
        },
    )
    assert sup_adv.status_code == 201 and sup_adv.get_json()["payment"]["is_advance"] is True
    # Duplicate idempotency_key blocked (409)
    assert client.post(
        f"/api/v1/finance/khata/suppliers/{org_a['sup']}/payments",
        headers=h_acc_b1,
        json={
            "branch_id": org_a["b1"],
            "cash_bank_account_id": org_a["cba"],
            "payment_date": today.isoformat(),
            "amount": "12000",
            "payment_method": "bank_transfer",
            "idempotency_key": "khata-api-sadv-1",
        },
    ).status_code == 409

    cust_adv = client.post(
        f"/api/v1/finance/khata/customers/{org_a['cust']}/payments",
        headers=h_acc_b1,
        json={
            "branch_id": org_a["b1"],
            "cash_bank_account_id": org_a["cba"],
            "payment_date": today.isoformat(),
            "amount": "20000",
            "payment_method": "cash",
            "reference_number": "ADV-C-01",
        },
    )
    assert cust_adv.status_code == 201 and cust_adv.get_json()["payment"]["is_advance"] is True

    # Check Cash/Bank balance before & after advance allocations (must remain identical!)
    cba_before = Decimal(
        next(a for a in client.get("/api/v1/finance/cash-bank/accounts", headers=h_a).get_json()["accounts"] if a["id"] == org_a["cba"])["current_balance"]
    )
    alloc_s = client.post(
        f"/api/v1/finance/khata/suppliers/{org_a['sup']}/allocate-advance",
        headers=h_acc_b1,
        json={"payment_id": sup_adv.get_json()["payment"]["id"], "invoice_id": sinv["id"], "amount": "10000", "allocation_date": today.isoformat()},
    )
    assert alloc_s.status_code == 201, alloc_s.get_json()
    alloc_c = client.post(
        f"/api/v1/finance/khata/customers/{org_a['cust']}/allocate-advance",
        headers=h_acc_b1,
        json={"payment_id": cust_adv.get_json()["payment"]["id"], "invoice_id": cinv["id"], "amount": "15000", "allocation_date": today.isoformat()},
    )
    assert alloc_c.status_code == 201, alloc_c.get_json()
    cba_after = Decimal(
        next(a for a in client.get("/api/v1/finance/cash-bank/accounts", headers=h_a).get_json()["accounts"] if a["id"] == org_a["cba"])["current_balance"]
    )
    assert cba_after == cba_before

    # 1, 2 & 3. Directories (with pagination), Statements, Date-Range Brought-Forward & GL Reconciliation
    s_dir = client.get("/api/v1/finance/khata/suppliers?page=1&per_page=10&status=payable", headers=h_a)
    assert s_dir.status_code == 200
    assert Decimal(s_dir.get_json()["summary"]["total_payable"]) == Decimal("38000.0000")  # 10k + 40k - 12k
    assert s_dir.get_json()["pagination"]["total"] == 1

    c_dir = client.get("/api/v1/finance/khata/customers?page=1&per_page=10&status=receivable", headers=h_a)
    assert c_dir.status_code == 200
    assert Decimal(c_dir.get_json()["summary"]["total_receivable"]) == Decimal("45000.0000")  # 15k + 50k - 20k

    s_st = client.get(f"/api/v1/finance/khata/suppliers/{org_a['sup']}?date_from={today.isoformat()}&date_to={today.isoformat()}", headers=h_acc_b1)
    assert s_st.status_code == 200
    s_data = s_st.get_json()
    assert Decimal(s_data["brought_forward"]) == Decimal("10000.0000")
    assert Decimal(s_data["closing_balance"]) == Decimal("38000.0000")
    assert Decimal(s_data["advance_balance"]) == Decimal("2000.0000")
    assert s_data["gl_reconciliation"]["is_reconciled"] is True

    c_st = client.get(f"/api/v1/finance/khata/customers/{org_a['cust']}?date_from={today.isoformat()}&date_to={today.isoformat()}", headers=h_acc_b1)
    assert c_st.status_code == 200
    c_data = c_st.get_json()
    assert Decimal(c_data["brought_forward"]) == Decimal("15000.0000")
    assert Decimal(c_data["closing_balance"]) == Decimal("45000.0000")
    assert Decimal(c_data["advance_balance"]) == Decimal("5000.0000")
    assert c_data["gl_reconciliation"]["is_reconciled"] is True

    # 7. PDF Statement generation & headers
    s_pdf = client.get(f"/api/v1/finance/khata/suppliers/{org_a['sup']}/pdf", headers=h_acc_b1)
    assert s_pdf.status_code == 200 and s_pdf.mimetype == "application/pdf" and s_pdf.data.startswith(b"%PDF-1.4")
    c_pdf = client.get(f"/api/v1/finance/khata/customers/{org_a['cust']}/pdf", headers=h_acc_b1)
    assert c_pdf.status_code == 200 and c_pdf.mimetype == "application/pdf" and c_pdf.data.startswith(b"%PDF-1.4")

    # 10. Accountant Branch Isolation: Branch-2 Accountant MUST be blocked from Branch-1 Khata & PDF
    # (403 on unauthorized branch_id filter; 404 via PostgreSQL FORCE RLS hiding Branch-1-only party records)
    assert client.get(f"/api/v1/finance/khata/suppliers?branch_id={org_a['b1']}", headers=h_acc_b2).status_code == 403
    assert client.get(f"/api/v1/finance/khata/customers?branch_id={org_a['b1']}", headers=h_acc_b2).status_code == 403
    assert client.get(f"/api/v1/finance/khata/suppliers/{org_a['sup']}?branch_id={org_a['b1']}", headers=h_acc_b2).status_code in (403, 404)
    assert client.get(f"/api/v1/finance/khata/suppliers/{org_a['sup']}/pdf?branch_id={org_a['b1']}", headers=h_acc_b2).status_code in (403, 404)
    assert client.get(f"/api/v1/finance/khata/customers/{org_a['cust']}?branch_id={org_a['b1']}", headers=h_acc_b2).status_code in (403, 404)

    # 11. Cross-Tenant IDOR Prevention: Org B cannot access Org A's Khata, PDF, or Opening Balance (404)
    assert client.get(f"/api/v1/finance/khata/suppliers/{org_a['sup']}", headers=h_b).status_code == 404
    assert client.get(f"/api/v1/finance/khata/suppliers/{org_a['sup']}/pdf", headers=h_b).status_code == 404
    assert client.get(f"/api/v1/finance/khata/customers/{org_a['cust']}", headers=h_b).status_code == 404
    assert client.post(
        f"/api/v1/finance/khata/suppliers/{org_a['sup']}/opening-balance",
        headers=h_b,
        json={"amount": "100", "balance_type": "payable"},
    ).status_code == 404

    # 13. Invalid IDs & malformed query parameters
    assert client.get("/api/v1/finance/khata/suppliers/not-a-uuid", headers=h_a).status_code == 404
    assert client.get("/api/v1/finance/khata/suppliers?branch_id=bad-uuid", headers=h_a).status_code == 400
    assert client.get("/api/v1/finance/khata/suppliers?status=invalid_state", headers=h_a).status_code == 400
    assert client.get(f"/api/v1/finance/khata/suppliers/{org_a['sup']}?date_from=2026-12-20&date_to=2026-12-01", headers=h_a).status_code == 400
    assert client.get(f"/api/v1/finance/khata/suppliers/{org_a['sup']}?date_from=bad-date", headers=h_a).status_code == 400
