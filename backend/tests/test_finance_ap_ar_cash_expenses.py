from __future__ import annotations

from decimal import Decimal

from tests.conftest import auth_headers, register_org


def test_ap_ar_cash_bank_expenses_integrations_and_all_18_reports(client):
    org = register_org(client, org_name="Fin Ops Mill", owner_email="owner.finops@feedmill.com")
    tok = org["access_token"]

    # Setup COA + mappings + branch + warehouse + products + supplier + customer
    assert client.post("/api/v1/accounting/accounts/seed-template", headers=auth_headers(tok)).status_code == 201
    accts = {a["code"]: a for a in client.get("/api/v1/accounting/accounts", headers=auth_headers(tok)).get_json()["accounts"]}

    d1 = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "Fin Dist", "code": "FD1"}).get_json()["district"]
    b1 = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": d1["id"], "name": "Fin Branch", "code": "FB1"}).get_json()["branch"]
    wh1 = client.post("/api/v1/inventory/warehouses", headers=auth_headers(tok), json={"branch_id": b1["id"], "code": "FWH1", "name": "Main WH", "warehouse_type": "general"}).get_json()["warehouse"]

    rm_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Grains", "code": "GRN", "product_type": "raw_material"}).get_json()["category"]
    fp_cat = client.post("/api/v1/inventory/categories", headers=auth_headers(tok), json={"name": "Poultry Feed", "code": "PFD", "product_type": "finished_product"}).get_json()["category"]
    maize = client.post("/api/v1/inventory/products", headers=auth_headers(tok), json={"category_id": rm_cat["id"], "product_type": "raw_material", "name": "Yellow Maize"}).get_json()["product"]
    feed = client.post("/api/v1/inventory/products", headers=auth_headers(tok), json={"category_id": fp_cat["id"], "product_type": "finished_product", "name": "Broiler Feed"}).get_json()["product"]

    # Opening finished stock WITH unit cost (for verified COGS integration)
    opn = client.post(
        "/api/v1/inventory/opening-stock",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "warehouse_id": wh1["id"], "product_id": feed["id"], "input_unit": "KG", "quantity": 500, "unit_cost_per_kg": 100, "opening_date": "2026-12-01", "reference_number": "OPN-FIN1"},
    )
    assert opn.status_code == 201
    opn_tx_id = opn.get_json()["opening_balance"]["transaction_id"]

    # Tax rate (GST 10%)
    tax = client.post(
        "/api/v1/accounting/tax-rates",
        headers=auth_headers(tok),
        json={
            "code": "GST10",
            "name": "General Sales Tax 10%",
            "tax_type": "gst",
            "rate_percent": "10",
            "output_account_id": accts["2100"]["id"],
            "input_account_id": accts["1300"]["id"],
        },
    ).get_json()["tax_rate"]

    # Cash & Bank accounts
    cash_acc = client.post(
        "/api/v1/finance/cash-bank/accounts",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "gl_account_id": accts["1010"]["id"], "account_type": "cash", "code": "CASH-FB1", "name": "Branch Cash Box", "opening_balance": "0"},
    ).get_json()["account"]
    bank_acc = client.post(
        "/api/v1/finance/cash-bank/accounts",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "gl_account_id": accts["1020"]["id"], "account_type": "bank", "code": "BANK-FB1", "name": "HBL Mill Account", "bank_name": "HBL", "account_number": "12345678", "opening_balance": "0"},
    ).get_json()["account"]

    # Capital injection into bank via bank receipt + internal transfer to cash + bank reconciliation
    cb_in = client.post(
        "/api/v1/finance/cash-bank/transactions",
        headers=auth_headers(tok),
        json={
            "branch_id": b1["id"],
            "cash_bank_account_id": bank_acc["id"],
            "counter_gl_account_id": accts["3010"]["id"],
            "transaction_type": "bank_receipt",
            "transaction_date": "2026-12-01",
            "amount": "500000",
            "payment_method": "bank_transfer",
            "reference_number": "CAP-001",
            "description": "Owner capital deposit",
        },
    )
    assert cb_in.status_code == 201
    cb_tx_id = cb_in.get_json()["transaction"]["id"]

    trf = client.post(
        "/api/v1/finance/cash-bank/transactions",
        headers=auth_headers(tok),
        json={
            "branch_id": b1["id"],
            "cash_bank_account_id": bank_acc["id"],
            "counter_cash_bank_account_id": cash_acc["id"],
            "transaction_type": "internal_transfer",
            "transaction_date": "2026-12-01",
            "amount": "50000",
            "payment_method": "bank_transfer",
            "description": "Petty cash replenishment",
        },
    )
    assert trf.status_code == 201
    rec = client.post(f"/api/v1/finance/cash-bank/transactions/{cb_tx_id}/reconcile", headers=auth_headers(tok), json={"statement_reference": "STMT-DEC-01"})
    assert rec.status_code == 200 and rec.get_json()["transaction"]["is_reconciled"] is True

    # Phase 4 Purchase Order & Receipt -> Phase 5 Supplier Invoice (AP) -> Partial Payments + Credit Note + Duplicate Guard
    sup = client.post("/api/v1/suppliers", headers=auth_headers(tok), json={"company_name": "Punjab Grains"}).get_json()["supplier"]
    po = client.post("/api/v1/purchases/orders", headers=auth_headers(tok), json={"branch_id": b1["id"], "supplier_id": sup["id"], "items": [{"product_id": maize["id"], "input_unit": "KG", "quantity": 1000, "unit_price_per_kg": 80}]}).get_json()["purchase_order"]
    client.post(f"/api/v1/purchases/orders/{po['id']}/approve", headers=auth_headers(tok))
    rcpt = client.post(f"/api/v1/purchases/orders/{po['id']}/receive", headers=auth_headers(tok), json={"warehouse_id": wh1["id"], "items": [{"purchase_order_item_id": po["items"][0]["id"], "input_unit": "KG", "quantity": 1000}]}).get_json()["receipt"]

    sinv = client.post(
        "/api/v1/finance/ap/invoices",
        headers=auth_headers(tok),
        json={
            "branch_id": b1["id"],
            "supplier_id": sup["id"],
            "purchase_order_id": po["id"],
            "purchase_receipt_id": rcpt["id"],
            "supplier_bill_number": "PG-991",
            "invoice_date": "2026-11-01",
            "due_date": "2026-11-15",  # Overdue relative to 2026-12-06
            "items": [{"product_id": maize["id"], "description": "Yellow Maize 1000kg", "quantity": "1000", "unit": "KG", "unit_price": "80", "tax_rate_id": tax["id"]}],
        },
    ).get_json()["invoice"]
    assert Decimal(sinv["total_amount"]) == Decimal("88000")
    assert sinv["status"] == "overdue"  # Computed overdue automatically!

    # Partial payment #1 (30,000) with idempotency key
    p1 = client.post(
        "/api/v1/finance/ap/payments",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "supplier_id": sup["id"], "supplier_invoice_id": sinv["id"], "cash_bank_account_id": bank_acc["id"], "payment_date": "2026-12-02", "amount": "30000", "idempotency_key": "ap-pay-1"},
    )
    assert p1.status_code == 201
    # Duplicate idempotency key blocked!
    assert client.post(
        "/api/v1/finance/ap/payments",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "supplier_id": sup["id"], "supplier_invoice_id": sinv["id"], "cash_bank_account_id": bank_acc["id"], "payment_date": "2026-12-02", "amount": "30000", "idempotency_key": "ap-pay-1"},
    ).status_code == 409

    # Supplier Credit Note (8,000 + 10% tax = 8,800 -> balance becomes 49,200)
    scn = client.post(
        "/api/v1/finance/ap/credit-notes",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "supplier_id": sup["id"], "supplier_invoice_id": sinv["id"], "credit_date": "2026-12-03", "reason": "Damaged bags return", "subtotal": "8000", "tax_rate_id": tax["id"]},
    )
    assert scn.status_code == 201

    # Partial payment #2 (49,200 -> invoice becomes paid)
    p2 = client.post(
        "/api/v1/finance/ap/payments",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "supplier_id": sup["id"], "supplier_invoice_id": sinv["id"], "cash_bank_account_id": bank_acc["id"], "payment_date": "2026-12-04", "amount": "49200"},
    )
    assert p2.status_code == 201
    stmt = client.get(f"/api/v1/finance/ap/suppliers/{sup['id']}/statement", headers=auth_headers(tok)).get_json()
    assert stmt["outstanding_balance"] == "0.0000"

    # Phase 4 Sales Order & Dispatch -> Phase 5 Customer Invoice (AR) + Partial Payment + Credit Note + COGS GL Integration
    cust = client.post("/api/v1/customers", headers=auth_headers(tok), json={"business_name": "Alpha Poultry"}).get_json()["customer"]
    so = client.post("/api/v1/sales/orders", headers=auth_headers(tok), json={"branch_id": b1["id"], "customer_id": cust["id"], "items": [{"product_id": feed["id"], "input_unit": "KG", "quantity": 200, "unit_price_per_kg": 150}]}).get_json()["sales_order"]
    client.post(f"/api/v1/sales/orders/{so['id']}/confirm", headers=auth_headers(tok))
    disp = client.post(f"/api/v1/sales/orders/{so['id']}/dispatch", headers=auth_headers(tok), json={"warehouse_id": wh1["id"], "items": [{"sales_order_item_id": so["items"][0]["id"], "input_unit": "KG", "quantity": 200}]}).get_json()["dispatch"]

    cinv = client.post(
        "/api/v1/finance/ar/invoices",
        headers=auth_headers(tok),
        json={
            "branch_id": b1["id"],
            "customer_id": cust["id"],
            "sales_order_id": so["id"],
            "sales_dispatch_id": disp["id"],
            "invoice_date": "2026-12-02",
            "due_date": "2026-12-20",
            "items": [{"product_id": feed["id"], "description": "Broiler Feed 200kg", "quantity": "200", "unit": "KG", "unit_price": "150", "tax_rate_id": tax["id"]}],
        },
    ).get_json()["invoice"]
    assert Decimal(cinv["total_amount"]) == Decimal("33000")

    assert client.post(
        "/api/v1/finance/ar/payments",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "customer_id": cust["id"], "customer_invoice_id": cinv["id"], "cash_bank_account_id": bank_acc["id"], "payment_date": "2026-12-04", "amount": "15000"},
    ).status_code == 201
    assert client.post(
        "/api/v1/finance/ar/credit-notes",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "customer_id": cust["id"], "customer_invoice_id": cinv["id"], "credit_date": "2026-12-05", "reason": "Bag weight adjustment", "subtotal": "1000", "tax_rate_id": tax["id"]},
    ).status_code == 201
    c_stmt = client.get(f"/api/v1/finance/ar/customers/{cust['id']}/statement", headers=auth_headers(tok)).get_json()
    assert c_stmt["outstanding_balance"] == "16900.0000"

    # Inventory & Sales Dispatch Cost Accounting GL Integrations (+ duplicate posting protection!)
    assert client.post(f"/api/v1/accounting/integrations/inventory/{opn_tx_id}/post", headers=auth_headers(tok)).status_code == 201
    assert client.post(f"/api/v1/accounting/integrations/inventory/{opn_tx_id}/post", headers=auth_headers(tok)).status_code == 409
    cogs_post = client.post(f"/api/v1/accounting/integrations/sales-dispatch/{disp['id']}/post-cogs", headers=auth_headers(tok))
    assert cogs_post.status_code == 201
    assert Decimal(cogs_post.get_json()["journal"]["total_debit"]) == Decimal("20000")  # 200 KG * 100 WAC

    # Phase 3 Production Batch verified cost -> GL integration
    frm = client.post(
        "/api/v1/production/formulas",
        headers=auth_headers(tok),
        json={
            "finished_product_id": feed["id"],
            "name": "Fin Starter",
            "status": "active",
            "items": [{"raw_material_id": maize["id"], "quantity_kg": 100}],
        },
    ).get_json()["formula"]
    batch = client.post(
        "/api/v1/production/batches",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "production_warehouse_id": wh1["id"], "finished_product_id": feed["id"], "formula_id": frm["id"], "batch_number": "FIN-BTH-001", "planned_quantity_kg": 100},
    ).get_json()["batch"]
    assert client.post(f"/api/v1/production/batches/{batch['id']}/approve", headers=auth_headers(tok)).status_code == 200
    assert client.post(f"/api/v1/production/batches/{batch['id']}/start", headers=auth_headers(tok)).status_code == 200
    assert client.post(
        f"/api/v1/production/batches/{batch['id']}/material-issues",
        headers=auth_headers(tok),
        json={"warehouse_id": wh1["id"], "items": [{"raw_material_id": maize["id"], "input_unit": "KG", "quantity": 100}]},
    ).status_code == 201
    assert client.post(
        f"/api/v1/production/batches/{batch['id']}/outputs",
        headers=auth_headers(tok),
        json={"warehouse_id": wh1["id"], "loose_kg": 100},
    ).status_code == 201
    assert client.post(f"/api/v1/production/batches/{batch['id']}/complete", headers=auth_headers(tok)).status_code == 200
    prod_gl = client.post(f"/api/v1/accounting/integrations/production/{batch['id']}/post", headers=auth_headers(tok))
    assert prod_gl.status_code == 201
    assert Decimal(prod_gl.get_json()["journal"]["total_debit"]) == Decimal("8000")  # 100 KG * 80 maize WAC

    # Expense Management: category -> create -> approve -> post
    ecat = client.post("/api/v1/finance/expense-categories", headers=auth_headers(tok), json={"code": "UTIL", "name": "Electricity & Utilities", "default_gl_account_id": accts["6030"]["id"]}).get_json()["category"]
    exp = client.post(
        "/api/v1/finance/expenses",
        headers=auth_headers(tok),
        json={"branch_id": b1["id"], "expense_category_id": ecat["id"], "cash_bank_account_id": cash_acc["id"], "expense_date": "2026-12-05", "amount": "12000", "payment_method": "cash", "description": "Mill transformer maintenance"},
    ).get_json()["expense"]
    assert client.post(f"/api/v1/finance/expenses/{exp['id']}/approve", headers=auth_headers(tok)).status_code == 200
    assert client.post(f"/api/v1/finance/expenses/{exp['id']}/post", headers=auth_headers(tok), json={}).status_code == 200

    # All 18 Financial Reports return 200 + Trial Balance & Balance Sheet balanced + CSV & PDF exports
    all_18 = (
        "trial-balance", "general-ledger", "balance-sheet", "profit-and-loss", "cash-flow",
        "cash-book", "bank-book", "accounts-payable", "accounts-receivable", "supplier-ledger",
        "customer-ledger", "journal-register", "expense-summary", "revenue-summary",
        "branch-financial-summary", "account-transactions", "tax-summary", "outstanding-overdue",
    )
    for rtype in all_18:
        r = client.get(f"/api/v1/finance/reports/{rtype}", headers=auth_headers(tok))
        assert r.status_code == 200, f"Financial report {rtype} failed: {r.get_data(as_text=True)}"
        body = r.get_json()
        if rtype == "trial-balance":
            assert body["summary"]["is_balanced"] is True
        if rtype == "balance-sheet":
            assert body["summary"]["is_balanced"] is True

    csv_r = client.get("/api/v1/finance/reports/trial-balance?format=csv", headers=auth_headers(tok))
    assert csv_r.status_code == 200 and "text/csv" in csv_r.content_type
    pdf_r = client.get("/api/v1/finance/reports/profit-and-loss?format=pdf", headers=auth_headers(tok))
    assert pdf_r.status_code == 200 and pdf_r.data.startswith(b"%PDF-1.4")
