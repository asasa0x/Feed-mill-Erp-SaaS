"""Step 2 isolated tests for Backend Khata Service, GL reconciliation, auto-invoicing,
advance allocation, date-range brought-forward statements, PDF generation, and RLS isolation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models.accounting import (
    CashBankAccount,
    CustomerInvoice,
    JournalEntry,
    PartyAdvanceAllocation,
    SupplierInvoice,
)
from app.models.commercial import Customer, Supplier
from app.security.rbac import AuthContext
from app.security.rls import RLSContext, activate_tenant_rls
from app.services.accounting_service import AccountingError, seed_feedmill_coa_template
from app.services.finance_service import (
    cancel_supplier_invoice,
    create_customer_credit_note,
    create_supplier_credit_note,
    create_supplier_invoice,
    post_customer_invoice,
    post_supplier_invoice,
    record_customer_payment,
    record_supplier_payment,
)
from app.services.khata_service import (
    allocate_customer_advance,
    allocate_supplier_advance,
    auto_generate_customer_invoice_for_dispatch,
    auto_generate_supplier_invoice_for_receipt,
    get_customer_khata_directory,
    get_customer_khata_statement,
    get_supplier_khata_directory,
    get_supplier_khata_statement,
    reconcile_party_khata_with_gl,
    set_party_opening_balance,
)
from app.services.pdf_service import generate_khata_statement_pdf
from tests.conftest import auth_headers, register_org


def _make_ctx(org_id: str, user_id: str, *, scope_level: str = "organization", branch_ids: tuple[UUID, ...] = ()) -> AuthContext:
    return AuthContext(
        user_id=UUID(user_id),
        auth_user_id=UUID(user_id),
        organization_id=UUID(org_id),
        role_id=UUID(user_id),
        role_code="company_owner" if scope_level == "organization" else "branch_manager",
        role_name="Company Owner" if scope_level == "organization" else "Branch Manager",
        module="admin",
        scope_level=scope_level,
        district_id=None,
        branch_ids=branch_ids,
        permissions=frozenset(),
        email="owner@khata.feedmill.com",
        full_name="Khata Owner",
        token_jti="test-jti",
        token_exp=9999999999,
        raw_token="test-token",
        is_platform_super_admin=False,
    )


def _setup_org_env(client, org_name: str, email: str, *, seed_coa: bool = True) -> dict:
    reg = register_org(client, org_name=org_name, owner_email=email)
    tok = reg["access_token"]
    h = auth_headers(tok)

    d = client.post("/api/v1/districts", headers=h, json={"code": "KHT-D1", "name": "Khata District"}).get_json()["district"]
    b1 = client.post("/api/v1/branches", headers=h, json={"district_id": d["id"], "code": "KHT-B1", "name": "Mill Branch 1"}).get_json()["branch"]
    b2 = client.post("/api/v1/branches", headers=h, json={"district_id": d["id"], "code": "KHT-B2", "name": "Mill Branch 2"}).get_json()["branch"]
    wh_r = client.post("/api/v1/inventory/warehouses", headers=h, json={"branch_id": b1["id"], "code": "WH-K1", "name": "Main WH", "warehouse_type": "general"})
    assert wh_r.status_code == 201, wh_r.get_json()
    wh = wh_r.get_json()["warehouse"]

    cat_rm = client.post("/api/v1/inventory/categories", headers=h, json={"code": "RM-K", "name": "Raw Materials", "product_type": "raw_material"}).get_json()["category"]
    cat_fg = client.post("/api/v1/inventory/categories", headers=h, json={"code": "FG-K", "name": "Finished Feed", "product_type": "finished_product"}).get_json()["category"]
    rm = client.post("/api/v1/inventory/products", headers=h, json={"category_id": cat_rm["id"], "sku": "RM-MAIZE-K", "name": "Yellow Maize", "product_type": "raw_material", "default_unit_code": "KG"}).get_json()["product"]
    fg = client.post("/api/v1/inventory/products", headers=h, json={"category_id": cat_fg["id"], "sku": "FG-BROILER-K", "name": "Broiler Feed", "product_type": "finished_product", "default_unit_code": "KG"}).get_json()["product"]

    # Seed finished goods stock for sales dispatch
    op_r = client.post(
        "/api/v1/inventory/opening-stock",
        headers=h,
        json={
            "branch_id": b1["id"],
            "warehouse_id": wh["id"],
            "product_id": fg["id"],
            "input_unit": "KG",
            "quantity": 2000,
            "unit_cost_per_kg": 80,
            "opening_date": datetime.now(timezone.utc).date().isoformat(),
            "reference_number": "OPEN-FG-K1",
        },
    )
    assert op_r.status_code == 201, op_r.get_json()

    sup = client.post("/api/v1/suppliers", headers=h, json={"company_name": "Indus Grain Traders", "branch_id": b1["id"], "payment_terms_days": 15}).get_json()["supplier"]
    cust = client.post("/api/v1/customers", headers=h, json={"business_name": "Lahore Poultry Farms", "branch_id": b1["id"]}).get_json()["customer"]

    cba_id = None
    if seed_coa:
        r_coa = client.post("/api/v1/accounting/accounts/seed-template", headers=h, json={})
        assert r_coa.status_code in (200, 201), r_coa.get_json()
        accs = client.get("/api/v1/accounting/accounts", headers=h).get_json()["accounts"]
        bank_gl = next(a for a in accs if a["code"] == "1020")
        cba_r = client.post(
            "/api/v1/finance/cash-bank/accounts",
            headers=h,
            json={"branch_id": b1["id"], "code": "BANK-K1", "name": "HBL Main Account", "account_type": "bank", "gl_account_id": bank_gl["id"], "opening_balance": 500000},
        )
        assert cba_r.status_code == 201, cba_r.get_json()
        cba_id = cba_r.get_json()["account"]["id"]

    return {
        "org_id": reg["organization"]["id"],
        "user_id": reg["user"]["id"],
        "headers": h,
        "branch1_id": b1["id"],
        "branch2_id": b2["id"],
        "warehouse_id": wh["id"],
        "rm_id": rm["id"],
        "fg_id": fg["id"],
        "supplier_id": sup["id"],
        "customer_id": cust["id"],
        "cba_id": cba_id,
    }


def test_khata_full_lifecycle_gl_reconciliation_advances_auto_invoicing_and_isolation(app, client):
    env_a = _setup_org_env(client, "Khata Feeds Org A", "owner-a@khata-step2.feedmill.com", seed_coa=True)
    env_b = _setup_org_env(client, "Khata Feeds Org B", "owner-b@khata-step2.feedmill.com", seed_coa=True)
    h_a = env_a["headers"]

    # 6. Purchase Receipt auto-invoicing (PO -> Approve -> Receive -> auto SupplierInvoice)
    po_r = client.post(
        "/api/v1/purchases/orders",
        headers=h_a,
        json={
            "branch_id": env_a["branch1_id"],
            "supplier_id": env_a["supplier_id"],
            "submit_for_approval": True,
            "items": [{"product_id": env_a["rm_id"], "input_unit": "KG", "quantity": 1000, "unit_price_per_kg": 50, "tax_pct": 0, "discount_pct": 0}],
        },
    )
    assert po_r.status_code == 201, po_r.get_json()
    po = po_r.get_json()["purchase_order"]
    assert client.post(f"/api/v1/purchases/orders/{po['id']}/approve", headers=h_a, json={}).status_code == 200
    rec_resp = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=h_a,
        json={
            "warehouse_id": env_a["warehouse_id"],
            "items": [{"purchase_order_item_id": po["items"][0]["id"], "input_unit": "KG", "quantity": 1000}],
        },
    )
    assert rec_resp.status_code == 201, rec_resp.get_json()
    receipt_id = UUID(rec_resp.get_json()["receipt"]["id"])

    # 7. Sales Dispatch auto-invoicing (SO -> Confirm -> Dispatch -> auto CustomerInvoice)
    so_r = client.post(
        "/api/v1/sales/orders",
        headers=h_a,
        json={
            "branch_id": env_a["branch1_id"],
            "customer_id": env_a["customer_id"],
            "items": [{"product_id": env_a["fg_id"], "input_unit": "KG", "quantity": 500, "unit_price_per_kg": 120, "tax_pct": 0, "discount_pct": 0}],
        },
    )
    assert so_r.status_code == 201, so_r.get_json()
    so = so_r.get_json()["sales_order"]
    assert client.post(f"/api/v1/sales/orders/{so['id']}/confirm", headers=h_a, json={}).status_code == 200
    disp_resp = client.post(
        f"/api/v1/sales/orders/{so['id']}/dispatch",
        headers=h_a,
        json={
            "warehouse_id": env_a["warehouse_id"],
            "items": [{"sales_order_item_id": so["items"][0]["id"], "input_unit": "KG", "quantity": 500}],
        },
    )
    assert disp_resp.status_code == 201, disp_resp.get_json()
    dispatch_id = UUID(disp_resp.get_json()["dispatch"]["id"])

    with app.test_request_context("/khata-test"):
        ctx_a = _make_ctx(env_a["org_id"], env_a["user_id"])
        activate_tenant_rls(db.session, RLSContext(ctx_a.organization_id, ctx_a.user_id, "organization"))

        # 8. Duplicate auto-invoicing prevention (must return existing draft, NOT create second)
        dup_sup = auto_generate_supplier_invoice_for_receipt(ctx_a, receipt_id)
        assert dup_sup["created"] is False and dup_sup["reason"] == "already_exists"
        sup_inv = dup_sup["invoice"]
        assert sup_inv is not None and sup_inv.status == "draft" and Decimal(sup_inv.total_amount) == Decimal("50000.0000")
        today = sup_inv.invoice_date
        post_supplier_invoice(ctx_a, sup_inv)
        assert sup_inv.status == "unpaid"

        dup_cust = auto_generate_customer_invoice_for_dispatch(ctx_a, dispatch_id)
        assert dup_cust["created"] is False and dup_cust["reason"] == "already_exists"
        cust_inv = dup_cust["invoice"]
        assert cust_inv is not None and cust_inv.status == "draft" and Decimal(cust_inv.total_amount) == Decimal("60000.0000")
        post_customer_invoice(ctx_a, cust_inv)
        assert cust_inv.status == "unpaid"

        # 1. Supplier opening payable balance (10,000) & duplicate block
        ob_sup = set_party_opening_balance(
            ctx_a,
            party_type="supplier",
            party_id=UUID(env_a["supplier_id"]),
            amount=Decimal("10000"),
            balance_type="payable",
            as_of_date=today - timedelta(days=10),
            branch_id=UUID(env_a["branch1_id"]),
        )
        assert ob_sup["journal_entry_id"] is not None
        with pytest.raises(AccountingError) as exc_dup_ob:
            set_party_opening_balance(
                ctx_a,
                party_type="supplier",
                party_id=UUID(env_a["supplier_id"]),
                amount=Decimal("5000"),
                balance_type="payable",
            )
        assert exc_dup_ob.value.code == "OPENING_BALANCE_ALREADY_POSTED"

        # 2. Customer opening receivable balance (15,000)
        ob_cust = set_party_opening_balance(
            ctx_a,
            party_type="customer",
            party_id=UUID(env_a["customer_id"]),
            amount=Decimal("15000"),
            balance_type="receivable",
            as_of_date=today - timedelta(days=10),
            branch_id=UUID(env_a["branch1_id"]),
        )
        assert ob_cust["journal_entry_id"] is not None

        # 3 & 4. Partial invoice payment + Advance payment (Supplier & Customer)
        sup_part_pay = record_supplier_payment(
            ctx_a,
            {
                "branch_id": env_a["branch1_id"],
                "supplier_id": env_a["supplier_id"],
                "supplier_invoice_id": str(sup_inv.id),
                "cash_bank_account_id": env_a["cba_id"],
                "payment_date": today,
                "amount": Decimal("20000"),
                "payment_method": "bank_transfer",
                "reference_number": "UTR-SUP-1",
                "idempotency_key": "khata-sup-pay-1",
            },
        )
        assert sup_part_pay.is_advance is False and Decimal(sup_part_pay.unallocated_amount) == Decimal("0")

        sup_adv_pay = record_supplier_payment(
            ctx_a,
            {
                "branch_id": env_a["branch1_id"],
                "supplier_id": env_a["supplier_id"],
                "cash_bank_account_id": env_a["cba_id"],
                "payment_date": today,
                "amount": Decimal("12000"),
                "payment_method": "cash",
                "reference_number": "ADV-SUP-1",
            },
        )
        assert sup_adv_pay.is_advance is True and Decimal(sup_adv_pay.unallocated_amount) == Decimal("12000.0000")

        cust_adv_pay = record_customer_payment(
            ctx_a,
            {
                "branch_id": env_a["branch1_id"],
                "customer_id": env_a["customer_id"],
                "cash_bank_account_id": env_a["cba_id"],
                "payment_date": today,
                "amount": Decimal("25000"),
                "payment_method": "bank_transfer",
                "reference_number": "ADV-CUST-1",
            },
        )
        assert cust_adv_pay.is_advance is True and Decimal(cust_adv_pay.unallocated_amount) == Decimal("25000.0000")

        # 5. Advance Allocation — MUST NOT change Cash/Bank balance or add second GL entry
        cba_before = Decimal(db.session.get(CashBankAccount, UUID(env_a["cba_id"])).current_balance)
        je_count_before = db.session.execute(select(JournalEntry).where(JournalEntry.organization_id == ctx_a.organization_id)).scalars().all()

        alloc_s = allocate_supplier_advance(
            ctx_a,
            supplier_id=UUID(env_a["supplier_id"]),
            payment_id=sup_adv_pay.id,
            invoice_id=sup_inv.id,
            amount=Decimal("10000"),
            allocation_date=today,
            notes="Apply advance to maize bill",
        )
        alloc_c = allocate_customer_advance(
            ctx_a,
            customer_id=UUID(env_a["customer_id"]),
            payment_id=cust_adv_pay.id,
            invoice_id=cust_inv.id,
            amount=Decimal("20000"),
            allocation_date=today,
            notes="Apply customer advance",
        )
        cba_after = Decimal(db.session.get(CashBankAccount, UUID(env_a["cba_id"])).current_balance)
        je_count_after = db.session.execute(select(JournalEntry).where(JournalEntry.organization_id == ctx_a.organization_id)).scalars().all()
        assert cba_after == cba_before, "Advance allocation MUST NOT modify Cash/Bank balance!"
        assert len(je_count_after) == len(je_count_before), "Advance allocation MUST NOT create duplicate GL journal!"
        assert Decimal(sup_adv_pay.unallocated_amount) == Decimal("2000.0000")
        assert Decimal(sup_inv.balance_due) == Decimal("20000.0000")  # 50k - 20k pay - 10k alloc
        assert Decimal(cust_adv_pay.unallocated_amount) == Decimal("5000.0000")
        assert Decimal(cust_inv.balance_due) == Decimal("40000.0000")  # 60k - 20k alloc

        # 10. Credit notes & cancelled/draft invoices excluded
        create_supplier_credit_note(
            ctx_a,
            {
                "branch_id": env_a["branch1_id"],
                "supplier_id": env_a["supplier_id"],
                "supplier_invoice_id": str(sup_inv.id),
                "credit_date": today,
                "reason": "Weight shortage adjustment",
                "subtotal": Decimal("5000"),
                "tax_amount": Decimal("0"),
            },
        )
        create_customer_credit_note(
            ctx_a,
            {
                "branch_id": env_a["branch1_id"],
                "customer_id": env_a["customer_id"],
                "customer_invoice_id": str(cust_inv.id),
                "credit_date": today,
                "reason": "Damaged bags return",
                "subtotal": Decimal("5000"),
                "tax_amount": Decimal("0"),
            },
        )
        draft_inv = create_supplier_invoice(
            ctx_a,
            {
                "branch_id": env_a["branch1_id"],
                "supplier_id": env_a["supplier_id"],
                "invoice_date": today,
                "due_date": today,
                "items": [{"description": "Draft cancelled bill", "quantity": 1, "unit_price": 9999}],
                "post_immediately": False,
            },
        )
        cancel_supplier_invoice(ctx_a, draft_inv, "Test cancel")

        # 9. Verify exact Khata balances & 100% GL Reconciliation
        # Supplier: 10,000 opening + 50,000 invoice - 20,000 payment - 12,000 advance - 5,000 CN = 23,000 payable
        sup_st = get_supplier_khata_statement(ctx_a, UUID(env_a["supplier_id"]))
        assert Decimal(sup_st["outstanding_balance"]) == Decimal("23000.0000")
        assert Decimal(sup_st["advance_balance"]) == Decimal("2000.0000")
        assert sup_st["balance_side"] == "payable"

        # Date-range brought-forward check: from today -> B/F = 10,000 opening, closing = 23,000
        sup_range = get_supplier_khata_statement(ctx_a, UUID(env_a["supplier_id"]), date_from=today, date_to=today)
        assert Decimal(sup_range["brought_forward"]) == Decimal("10000.0000")
        assert Decimal(sup_range["closing_balance"]) == Decimal("23000.0000")

        # Customer: 15,000 opening + 60,000 invoice - 25,000 advance - 5,000 CN = 45,000 receivable
        cust_st = get_customer_khata_statement(ctx_a, UUID(env_a["customer_id"]))
        assert Decimal(cust_st["outstanding_balance"]) == Decimal("45000.0000")
        assert Decimal(cust_st["advance_balance"]) == Decimal("5000.0000")
        assert cust_st["balance_side"] == "receivable"

        rec_s = reconcile_party_khata_with_gl(ctx_a, party_type="supplier", party_id=UUID(env_a["supplier_id"]))
        rec_c = reconcile_party_khata_with_gl(ctx_a, party_type="customer", party_id=UUID(env_a["customer_id"]))
        assert rec_s["is_reconciled"] is True and Decimal(rec_s["difference"]) == Decimal("0.0000"), rec_s
        assert rec_c["is_reconciled"] is True and Decimal(rec_c["difference"]) == Decimal("0.0000"), rec_c

        # Directories & PDF Statement generation
        sup_dir = get_supplier_khata_directory(ctx_a)
        cust_dir = get_customer_khata_directory(ctx_a)
        assert Decimal(sup_dir["summary"]["total_payable"]) == Decimal("23000.0000")
        assert Decimal(cust_dir["summary"]["total_receivable"]) == Decimal("45000.0000")

        pdf_bytes = generate_khata_statement_pdf(
            org_name="Khata Feeds Org A",
            party_type="supplier",
            party_name="Indus Grain Traders",
            party_code="SUP-K1",
            opening_balance=sup_st["opening_balance"],
            total_debits=sup_st["period_debits"],
            total_credits=sup_st["period_credits"],
            advance_balance=sup_st["advance_balance"],
            closing_balance=sup_st["closing_balance"],
            balance_side=sup_st["balance_side"],
            statement_lines=sup_st["statement_lines"],
        )
        assert pdf_bytes.startswith(b"%PDF-1.4") and len(pdf_bytes) > 500

        # 12a. Branch isolation: Branch-2 scoped user cannot query Branch-1 Khata
        ctx_b2 = _make_ctx(env_a["org_id"], env_a["user_id"], scope_level="branch", branch_ids=(UUID(env_a["branch2_id"]),))
        with pytest.raises(AccountingError) as exc_br:
            get_supplier_khata_statement(ctx_b2, UUID(env_a["supplier_id"]), branch_id=UUID(env_a["branch1_id"]))
        assert exc_br.value.code == "BRANCH_SCOPE_DENIED"
        db.session.commit()

        # 12b. Cross-tenant isolation: Org B cannot access Org A's supplier Khata
        ctx_b = _make_ctx(env_b["org_id"], env_b["user_id"])
        activate_tenant_rls(db.session, RLSContext(ctx_b.organization_id, ctx_b.user_id, "organization"))
        with pytest.raises(AccountingError) as exc_tenant:
            get_supplier_khata_statement(ctx_b, UUID(env_a["supplier_id"]))
        assert exc_tenant.value.code == "SUPPLIER_NOT_FOUND"


def test_khata_missing_coa_never_blocks_receiving_or_dispatch(app, client):
    """11. Missing COA configuration must NEVER fail PO receiving or SO dispatch; creates safe draft invoice."""
    env = _setup_org_env(client, "No COA Feeds", "nocoa@khata-step2.feedmill.com", seed_coa=False)
    h = env["headers"]

    # Receive PO without COA seeded -> MUST succeed (201) and create safe DRAFT invoice
    po_r = client.post(
        "/api/v1/purchases/orders",
        headers=h,
        json={
            "branch_id": env["branch1_id"],
            "supplier_id": env["supplier_id"],
            "submit_for_approval": True,
            "items": [{"product_id": env["rm_id"], "input_unit": "KG", "quantity": 200, "unit_price_per_kg": 40}],
        },
    )
    assert po_r.status_code == 201, po_r.get_json()
    po = po_r.get_json()["purchase_order"]
    assert client.post(f"/api/v1/purchases/orders/{po['id']}/approve", headers=h, json={}).status_code == 200
    rec = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=h,
        json={
            "warehouse_id": env["warehouse_id"],
            "items": [{"purchase_order_item_id": po["items"][0]["id"], "input_unit": "KG", "quantity": 200}],
        },
    )
    assert rec.status_code == 201, rec.get_json()

    # Dispatch SO without COA seeded -> MUST succeed (201) and create safe DRAFT invoice
    so_r = client.post(
        "/api/v1/sales/orders",
        headers=h,
        json={
            "branch_id": env["branch1_id"],
            "customer_id": env["customer_id"],
            "items": [{"product_id": env["fg_id"], "input_unit": "KG", "quantity": 100, "unit_price_per_kg": 110}],
        },
    )
    assert so_r.status_code == 201, so_r.get_json()
    so = so_r.get_json()["sales_order"]
    assert client.post(f"/api/v1/sales/orders/{so['id']}/confirm", headers=h, json={}).status_code == 200
    disp = client.post(
        f"/api/v1/sales/orders/{so['id']}/dispatch",
        headers=h,
        json={
            "warehouse_id": env["warehouse_id"],
            "items": [{"sales_order_item_id": so["items"][0]["id"], "input_unit": "KG", "quantity": 100}],
        },
    )
    assert disp.status_code == 201, disp.get_json()

    with app.test_request_context("/khata-nocoa"):
        ctx = _make_ctx(env["org_id"], env["user_id"])
        activate_tenant_rls(db.session, RLSContext(ctx.organization_id, ctx.user_id, "organization"))
        # Without COA mappings, receiving & dispatch succeeded (201) without crashing,
        # and no broken/incomplete posted invoices or journals were created.
        posted_sinvs = db.session.execute(
            select(SupplierInvoice).where(SupplierInvoice.organization_id == ctx.organization_id, SupplierInvoice.status != "draft")
        ).scalars().all()
        posted_cinvs = db.session.execute(
            select(CustomerInvoice).where(CustomerInvoice.organization_id == ctx.organization_id, CustomerInvoice.status != "draft")
        ).scalars().all()
        assert len(posted_sinvs) == 0 and len(posted_cinvs) == 0
        assert Decimal(get_supplier_khata_statement(ctx, UUID(env["supplier_id"]))["outstanding_balance"]) == Decimal("0.0000")
        assert Decimal(get_customer_khata_statement(ctx, UUID(env["customer_id"]))["outstanding_balance"]) == Decimal("0.0000")
