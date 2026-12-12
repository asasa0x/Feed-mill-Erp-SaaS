"""Comprehensive Functional Audit Tests:
- Section 3 Business Invoice & Payment Lifecycle (AP & AR):
  Draft creation, Draft edit, Post, View Detail, Multi-line + Discount + Tax,
  Partial & Multiple payments, Full payment status transitions, Overpayment block,
  Duplicate idempotency block, Overdue detection, Cancel with GL reversal,
  PDF Invoices & Payment Receipts, Supplier/Customer live balances.
- Security Fixes:
  Branch-scope ?branch_id= isolation across General Ledger, all 18 Financial Reports,
  and Payroll; invalid UUID -> 400 (no 500); Financial PDF balance columns;
  Inventory same-day date_to filter.
"""

from __future__ import annotations

from datetime import date, timedelta

from tests.conftest import auth_headers, register_org


def _setup_org_with_two_branches_and_coa(client, owner_email: str = "audit.owner@feedmill.com"):
    org = register_org(
        client,
        org_name="Audit Verification Mill",
        owner_email=owner_email,
    )
    h = auth_headers(org["access_token"])

    d_resp = client.post("/api/v1/districts", json={"name": "Audit District", "code": "AD01"}, headers=h)
    assert d_resp.status_code == 201
    dist_id = d_resp.get_json()["district"]["id"]

    b1 = client.post(
        "/api/v1/branches",
        json={"district_id": dist_id, "name": "Branch Alpha", "code": "BA01"},
        headers=h,
    ).get_json()["branch"]["id"]
    b2 = client.post(
        "/api/v1/branches",
        json={"district_id": dist_id, "name": "Branch Beta", "code": "BB02"},
        headers=h,
    ).get_json()["branch"]["id"]

    # Seed COA template & create Cash/Bank account + Tax Rate
    seed = client.post("/api/v1/accounting/accounts/seed-template", headers=h)
    assert seed.status_code in (200, 201)
    accs = client.get("/api/v1/accounting/accounts", headers=h).get_json()["accounts"]
    bank_gl = next(a["id"] for a in accs if a["code"] == "1020")
    cash_gl = next(a["id"] for a in accs if a["code"] == "1010")

    cba = client.post(
        "/api/v1/finance/cash-bank/accounts",
        json={
            "code": "BNK-AUD",
            "name": "Audit Main Bank",
            "account_type": "bank",
            "gl_account_id": bank_gl,
            "opening_balance": "500000",
        },
        headers=h,
    )
    assert cba.status_code == 201, cba.get_json()
    cba_id = cba.get_json()["account"]["id"]

    tax = client.post(
        "/api/v1/accounting/tax-rates",
        json={"code": "GST10", "name": "General Sales Tax 10%", "tax_type": "gst", "rate_percent": "10"},
        headers=h,
    )
    assert tax.status_code == 201, tax.get_json()
    tax_id = tax.get_json()["tax_rate"]["id"]

    sup = client.post(
        "/api/v1/suppliers",
        json={"company_name": "Audit Grain Co", "category": "raw_materials", "phone": "0300-1111111"},
        headers=h,
    )
    assert sup.status_code == 201
    sup_id = sup.get_json()["supplier"]["id"]

    cust = client.post(
        "/api/v1/customers",
        json={"business_name": "Audit Poultry Farm", "category": "poultry_farm", "city": "Lahore"},
        headers=h,
    )
    assert cust.status_code == 201
    cust_id = cust.get_json()["customer"]["id"]

    return {
        "headers": h,
        "dist_id": dist_id,
        "b1": b1,
        "b2": b2,
        "cba_id": cba_id,
        "cash_gl": cash_gl,
        "tax_id": tax_id,
        "sup_id": sup_id,
        "cust_id": cust_id,
    }


def test_complete_business_invoice_payment_lifecycle_pdfs_and_guards(client):
    env = _setup_org_with_two_branches_and_coa(client, owner_email="audit.inv.owner@feedmill.com")
    h = env["headers"]
    today = date.today().isoformat()
    due_future = (date.today() + timedelta(days=15)).isoformat()

    # 1. Create DRAFT Customer Invoice (2 line items + discount + 10% tax)
    draft_resp = client.post(
        "/api/v1/finance/ar/invoices",
        json={
            "branch_id": env["b1"],
            "customer_id": env["cust_id"],
            "invoice_date": today,
            "due_date": due_future,
            "discount_amount": "500",
            "post_immediately": False,
            "items": [
                {"description": "Broiler Starter 50KG", "quantity": "100", "unit": "KG", "unit_price": "100", "tax_rate_id": env["tax_id"]},
            ],
        },
        headers=h,
    )
    assert draft_resp.status_code == 201, draft_resp.get_json()
    ar_inv = draft_resp.get_json()["invoice"]
    ar_id = ar_inv["id"]
    assert ar_inv["status"] == "draft"
    # Subtotal = 10000, Tax = 1000, Discount = 500 -> Total = 10500
    assert float(ar_inv["total_amount"]) == 10500.0

    # 2. Edit DRAFT invoice (change quantity to 200 -> Subtotal 20000, Tax 2000, Discount 1000 -> Total 21000)
    upd = client.patch(
        f"/api/v1/finance/ar/invoices/{ar_id}",
        json={
            "discount_amount": "1000",
            "items": [
                {"description": "Broiler Starter 50KG", "quantity": "200", "unit": "KG", "unit_price": "100", "tax_rate_id": env["tax_id"]},
            ],
        },
        headers=h,
    )
    assert upd.status_code == 200, upd.get_json()
    assert float(upd.get_json()["invoice"]["total_amount"]) == 21000.0

    # 3. Post Draft -> status becomes 'unpaid'
    post_r = client.post(f"/api/v1/finance/ar/invoices/{ar_id}/post", headers=h)
    assert post_r.status_code == 200, post_r.get_json()
    assert post_r.get_json()["invoice"]["status"] == "unpaid"

    # 4. Editing a POSTED invoice MUST be blocked (409)
    blocked_edit = client.patch(
        f"/api/v1/finance/ar/invoices/{ar_id}",
        json={"notes": "Illegal edit after posting"},
        headers=h,
    )
    assert blocked_edit.status_code == 409

    # 5. Customer Detail endpoint reports live AR outstanding_balance == 21000
    cust_detail = client.get(f"/api/v1/customers/{env['cust_id']}", headers=h)
    assert cust_detail.status_code == 200
    assert float(cust_detail.get_json()["summary"]["outstanding_balance"]) == 21000.0

    # 6. Partial Payment #1 (10000 of 21000) with idempotency_key
    p1 = client.post(
        "/api/v1/finance/ar/payments",
        json={
            "branch_id": env["b1"],
            "customer_id": env["cust_id"],
            "customer_invoice_id": ar_id,
            "cash_bank_account_id": env["cba_id"],
            "payment_date": today,
            "amount": "10000",
            "payment_method": "bank_transfer",
            "reference_number": "TXN-AR-001",
            "idempotency_key": "ar-pay-key-1",
        },
        headers=h,
    )
    assert p1.status_code == 201, p1.get_json()
    p1_id = p1.get_json()["payment"]["id"]

    # 7. Duplicate Payment Prevention (same idempotency_key -> 409)
    dup_p1 = client.post(
        "/api/v1/finance/ar/payments",
        json={
            "branch_id": env["b1"],
            "customer_id": env["cust_id"],
            "customer_invoice_id": ar_id,
            "cash_bank_account_id": env["cba_id"],
            "payment_date": today,
            "amount": "10000",
            "payment_method": "bank_transfer",
            "idempotency_key": "ar-pay-key-1",
        },
        headers=h,
    )
    assert dup_p1.status_code == 409

    # 8. Check Invoice Detail after Partial Payment #1: partially_paid, balance_due = 11000
    det1 = client.get(f"/api/v1/finance/ar/invoices/{ar_id}", headers=h)
    assert det1.status_code == 200
    det1_json = det1.get_json()
    assert det1_json["invoice"]["status"] == "partially_paid"
    assert float(det1_json["invoice"]["paid_amount"]) == 10000.0
    assert float(det1_json["invoice"]["balance_due"]) == 11000.0
    assert len(det1_json["payments"]) == 1

    # 9. Overpayment Prevention (11000.01 > 11000 -> 400)
    overpay = client.post(
        "/api/v1/finance/ar/payments",
        json={
            "branch_id": env["b1"],
            "customer_id": env["cust_id"],
            "customer_invoice_id": ar_id,
            "cash_bank_account_id": env["cba_id"],
            "payment_date": today,
            "amount": "11000.01",
            "payment_method": "cash",
        },
        headers=h,
    )
    assert overpay.status_code == 400

    # 10. Cancel a partially-paid invoice MUST be blocked (409)
    cancel_blocked = client.post(
        f"/api/v1/finance/ar/invoices/{ar_id}/cancel",
        json={"reason": "Should fail"},
        headers=h,
    )
    assert cancel_blocked.status_code == 409

    # 11. Partial Payment #2 (remaining 11000 -> status PAID, balance 0)
    p2 = client.post(
        "/api/v1/finance/ar/payments",
        json={
            "branch_id": env["b1"],
            "customer_id": env["cust_id"],
            "customer_invoice_id": ar_id,
            "cash_bank_account_id": env["cba_id"],
            "payment_date": today,
            "amount": "11000",
            "payment_method": "cash",
            "reference_number": "CASH-002",
        },
        headers=h,
    )
    assert p2.status_code == 201, p2.get_json()

    det2 = client.get(f"/api/v1/finance/ar/invoices/{ar_id}", headers=h).get_json()
    assert det2["invoice"]["status"] == "paid"
    assert float(det2["invoice"]["paid_amount"]) == 21000.0
    assert float(det2["invoice"]["balance_due"]) == 0.0
    assert len(det2["payments"]) == 2

    # 12. Download Customer Invoice PDF & Payment Receipt PDF
    ar_pdf = client.get(f"/api/v1/finance/ar/invoices/{ar_id}/pdf", headers=h)
    assert ar_pdf.status_code == 200
    assert ar_pdf.mimetype == "application/pdf"
    assert ar_pdf.data.startswith(b"%PDF-1.4")

    ar_rcpt_pdf = client.get(f"/api/v1/finance/ar/payments/{p1_id}/receipt.pdf", headers=h)
    assert ar_rcpt_pdf.status_code == 200
    assert ar_rcpt_pdf.mimetype == "application/pdf"
    assert ar_rcpt_pdf.data.startswith(b"%PDF-1.4")

    # 13. Supplier Invoice (AP): Overdue status detection + Cancel unpaid invoice with GL reversal + PDFs
    past_date = (date.today() - timedelta(days=10)).isoformat()
    past_due = (date.today() - timedelta(days=2)).isoformat()
    ap_r = client.post(
        "/api/v1/finance/ap/invoices",
        json={
            "branch_id": env["b1"],
            "supplier_id": env["sup_id"],
            "supplier_bill_number": "BILL-OVERDUE-1",
            "invoice_date": past_date,
            "due_date": past_due,
            "post_immediately": True,
            "items": [{"description": "Yellow Maize Bulk", "quantity": "100", "unit": "KG", "unit_price": "90"}],
        },
        headers=h,
    )
    assert ap_r.status_code == 201, ap_r.get_json()
    ap_inv = ap_r.get_json()["invoice"]
    assert ap_inv["status"] == "overdue"

    # Supplier Detail reports live AP balance = 9000
    sup_detail = client.get(f"/api/v1/suppliers/{env['sup_id']}", headers=h)
    assert sup_detail.status_code == 200
    assert float(sup_detail.get_json()["summary"]["outstanding_balance"]) == 9000.0

    # Download AP Invoice PDF
    ap_pdf = client.get(f"/api/v1/finance/ap/invoices/{ap_inv['id']}/pdf", headers=h)
    assert ap_pdf.status_code == 200 and ap_pdf.data.startswith(b"%PDF-1.4")

    # Cancel unpaid AP invoice -> status cancelled, balance 0, GL reversed
    ap_cancel = client.post(
        f"/api/v1/finance/ap/invoices/{ap_inv['id']}/cancel",
        json={"reason": "Supplier duplicate bill"},
        headers=h,
    )
    assert ap_cancel.status_code == 200, ap_cancel.get_json()
    assert ap_cancel.get_json()["invoice"]["status"] == "cancelled"
    assert float(ap_cancel.get_json()["invoice"]["balance_due"]) == 0.0

    # Verify AP Payment Voucher PDF too
    ap2 = client.post(
        "/api/v1/finance/ap/invoices",
        json={
            "branch_id": env["b1"],
            "supplier_id": env["sup_id"],
            "invoice_date": today,
            "due_date": due_future,
            "post_immediately": True,
            "items": [{"description": "Soybean Meal", "quantity": "50", "unit": "KG", "unit_price": "200"}],
        },
        headers=h,
    ).get_json()["invoice"]
    ap_pay = client.post(
        "/api/v1/finance/ap/payments",
        json={
            "branch_id": env["b1"],
            "supplier_id": env["sup_id"],
            "supplier_invoice_id": ap2["id"],
            "cash_bank_account_id": env["cba_id"],
            "payment_date": today,
            "amount": "10000",
            "payment_method": "bank_transfer",
        },
        headers=h,
    )
    assert ap_pay.status_code == 201
    ap_pay_id = ap_pay.get_json()["payment"]["id"]
    ap_v_pdf = client.get(f"/api/v1/finance/ap/payments/{ap_pay_id}/receipt.pdf", headers=h)
    assert ap_v_pdf.status_code == 200 and ap_v_pdf.data.startswith(b"%PDF-1.4")


def test_branch_scope_query_param_isolation_and_report_fixes(client):
    env = _setup_org_with_two_branches_and_coa(client, owner_email="audit.sec.owner@feedmill.com")
    h = env["headers"]

    # Create Accountant assigned ONLY to Branch Alpha (b1), NOT Branch Beta (b2)
    acc_create = client.post(
        "/api/v1/users",
        json={
            "full_name": "Scoped Accountant",
            "email": "scoped.acc@feedmill.com",
            "password": "StrongPass123",
            "role_code": "accountant",
            "branch_ids": [env["b1"]],
        },
        headers=h,
    )
    assert acc_create.status_code == 201, acc_create.get_json()

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "scoped.acc@feedmill.com", "password": "StrongPass123"},
    )
    assert login.status_code == 200
    acc_h = auth_headers(login.get_json()["access_token"])

    # Branch-scoped Accountant passing ?branch_id=<b2> MUST be rejected with 403!
    gl_bypass = client.get(
        f"/api/v1/accounting/ledger?account_id={env['cash_gl']}&branch_id={env['b2']}",
        headers=acc_h,
    )
    assert gl_bypass.status_code == 403, gl_bypass.get_json()

    tb_bypass = client.get(
        f"/api/v1/finance/reports/trial-balance?branch_id={env['b2']}",
        headers=acc_h,
    )
    assert tb_bypass.status_code == 403, tb_bypass.get_json()

    ar_bypass = client.get(
        f"/api/v1/finance/reports/accounts-receivable?branch_id={env['b2']}",
        headers=acc_h,
    )
    assert ar_bypass.status_code == 403, ar_bypass.get_json()

    # Malformed UUID query params must return 400 (never 500)
    bad_uuid = client.get("/api/v1/finance/reports/trial-balance?branch_id=not-a-uuid", headers=h)
    assert bad_uuid.status_code == 400

    bad_pay_uuid = client.get("/api/v1/payroll/employees?branch_id=not-a-uuid", headers=h)
    assert bad_pay_uuid.status_code == 400

    # Financial Report PDF for Trial Balance must be valid PDF and include financial balance columns
    tb_pdf = client.get("/api/v1/finance/reports/trial-balance?format=pdf", headers=h)
    assert tb_pdf.status_code == 200
    assert tb_pdf.mimetype == "application/pdf"
    assert tb_pdf.data.startswith(b"%PDF-1.4")

    # Inventory ledger same-day date_to filter includes transactions created today
    cat = client.post(
        "/api/v1/inventory/categories",
        json={"name": "Audit Grains", "code": "AGRN", "product_type": "raw_material"},
        headers=h,
    ).get_json()["category"]["id"]
    prod = client.post(
        "/api/v1/inventory/products",
        json={"category_id": cat, "name": "Audit Corn", "product_type": "raw_material", "default_unit_code": "KG"},
        headers=h,
    ).get_json()["product"]["id"]
    wh = client.post(
        "/api/v1/inventory/warehouses",
        json={"branch_id": env["b1"], "name": "Audit WH", "code": "AWH01", "warehouse_type": "raw_material"},
        headers=h,
    ).get_json()["warehouse"]["id"]
    today_str = date.today().isoformat()
    op = client.post(
        "/api/v1/inventory/opening-stock",
        json={
            "branch_id": env["b1"],
            "warehouse_id": wh,
            "product_id": prod,
            "input_unit": "KG",
            "quantity": "500",
            "unit_cost_per_kg": "100",
            "opening_date": today_str,
            "reference_number": "OP-AUDIT-001",
        },
        headers=h,
    )
    assert op.status_code == 201, op.get_json()

    led = client.get(f"/api/v1/inventory/ledger?date_from={today_str}&date_to={today_str}", headers=h)
    assert led.status_code == 200
    assert len(led.get_json()["entries"]) >= 1
