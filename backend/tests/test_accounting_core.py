from __future__ import annotations

from tests.conftest import auth_headers, register_org


def test_coa_fiscal_periods_journals_gl_reversals_and_year_end_closing(client):
    org = register_org(client, org_name="Acc Core Mill", owner_email="owner.acccore@feedmill.com")
    tok = org["access_token"]

    d1 = client.post("/api/v1/districts", headers=auth_headers(tok), json={"name": "Dist 1", "code": "D1"}).get_json()["district"]
    b1 = client.post("/api/v1/branches", headers=auth_headers(tok), json={"district_id": d1["id"], "name": "Branch 1", "code": "B1"}).get_json()["branch"]

    # 1. Apply optional Feed Mill COA template (org-initiated) + custom account CRUD
    tpl = client.post("/api/v1/accounting/accounts/seed-template", headers=auth_headers(tok))
    assert tpl.status_code == 201
    assert tpl.get_json()["created_accounts"] >= 30

    accts = client.get("/api/v1/accounting/accounts", headers=auth_headers(tok)).get_json()["accounts"]
    by_code = {a["code"]: a for a in accts}
    assert "1010" in by_code and "4010" in by_code and "3020" in by_code

    # Create child account under Cash (1010) with balanced opening credit on Owner Capital (3010)
    petty = client.post(
        "/api/v1/accounting/accounts",
        headers=auth_headers(tok),
        json={
            "code": "1015",
            "name": "Mill Petty Cash",
            "category": "assets",
            "parent_account_id": by_code["1010"]["id"],
            "opening_balance": "5000.0000",
        },
    )
    assert petty.status_code == 201
    petty_acc = petty.get_json()["account"]
    assert client.patch(
        f"/api/v1/accounting/accounts/{by_code['3010']['id']}",
        headers=auth_headers(tok),
        json={"opening_balance": "5000.0000", "opening_balance_type": "credit"},
    ).status_code == 200

    # Reject invalid parent category (expense under asset)
    bad_parent = client.post(
        "/api/v1/accounting/accounts",
        headers=auth_headers(tok),
        json={"code": "6999", "name": "Bad Child", "category": "expenses", "parent_account_id": by_code["1010"]["id"]},
    )
    assert bad_parent.status_code == 400
    assert bad_parent.get_json()["error"]["code"] == "INVALID_PARENT_CATEGORY"

    # Reject circular hierarchy (making 1010 a child of 1015)
    circ = client.patch(
        f"/api/v1/accounting/accounts/{by_code['1010']['id']}",
        headers=auth_headers(tok),
        json={"parent_account_id": petty_acc["id"]},
    )
    assert circ.status_code == 400
    assert circ.get_json()["error"]["code"] == "CIRCULAR_ACCOUNT_HIERARCHY"

    # 2. Fiscal year & accounting period lock enforcement
    fy_resp = client.post(
        "/api/v1/accounting/fiscal-years",
        headers=auth_headers(tok),
        json={"name": "FY 2026", "code": "FY2026", "start_date": "2026-01-01", "end_date": "2026-12-31"},
    )
    assert fy_resp.status_code == 201
    fy = fy_resp.get_json()["fiscal_year"]
    assert len(fy["periods"]) == 12
    dec_period = fy["periods"][-1]

    # Lock December period -> journal posting into December must fail
    assert client.post(f"/api/v1/accounting/periods/{dec_period['id']}/lock", headers=auth_headers(tok), json={}).status_code == 200
    locked_je = client.post(
        "/api/v1/accounting/journals",
        headers=auth_headers(tok),
        json={
            "branch_id": b1["id"],
            "entry_date": "2026-12-05",
            "description": "Blocked in locked period",
            "lines": [
                {"account_id": by_code["1010"]["id"], "debit_amount": "1000", "credit_amount": "0"},
                {"account_id": by_code["3010"]["id"], "debit_amount": "0", "credit_amount": "1000"},
            ],
        },
    )
    assert locked_je.status_code == 400
    assert locked_je.get_json()["error"]["code"] == "ACCOUNTING_PERIOD_LOCKED"

    # Reopen without reason rejected -> reopen WITH audited reason succeeds
    assert client.post(f"/api/v1/accounting/periods/{dec_period['id']}/reopen", headers=auth_headers(tok), json={}).status_code == 400
    assert client.post(
        f"/api/v1/accounting/periods/{dec_period['id']}/reopen",
        headers=auth_headers(tok),
        json={"reason": "Audit adjustment approved by CFO"},
    ).status_code == 200

    # 3. Unbalanced journal MUST be rejected
    unbal = client.post(
        "/api/v1/accounting/journals",
        headers=auth_headers(tok),
        json={
            "branch_id": b1["id"],
            "entry_date": "2026-12-05",
            "description": "Unbalanced entry",
            "lines": [
                {"account_id": by_code["1010"]["id"], "debit_amount": "1000", "credit_amount": "0"},
                {"account_id": by_code["4010"]["id"], "debit_amount": "0", "credit_amount": "900"},
            ],
        },
    )
    assert unbal.status_code == 400
    assert unbal.get_json()["error"]["code"] == "UNBALANCED_JOURNAL"

    # 4. Balanced manual journal: create -> submit -> approve -> post -> PDF -> immutable -> reverse
    je_res = client.post(
        "/api/v1/accounting/journals",
        headers=auth_headers(tok),
        json={
            "branch_id": b1["id"],
            "entry_date": "2026-12-05",
            "description": "Direct feed cash sale",
            "reference_number": "MAN-001",
            "lines": [
                {"account_id": by_code["1010"]["id"], "debit_amount": "25000.00", "credit_amount": "0"},
                {"account_id": by_code["4010"]["id"], "debit_amount": "0", "credit_amount": "25000.00"},
            ],
        },
    )
    assert je_res.status_code == 201
    je = je_res.get_json()["journal"]
    assert je["status"] == "draft"

    assert client.post(f"/api/v1/accounting/journals/{je['id']}/submit", headers=auth_headers(tok)).get_json()["journal"]["status"] == "pending_approval"
    assert client.post(f"/api/v1/accounting/journals/{je['id']}/approve", headers=auth_headers(tok)).get_json()["journal"]["status"] == "approved"
    posted = client.post(f"/api/v1/accounting/journals/{je['id']}/post", headers=auth_headers(tok))
    assert posted.status_code == 200
    assert posted.get_json()["journal"]["status"] == "posted"

    # Duplicate posting blocked
    assert client.post(f"/api/v1/accounting/journals/{je['id']}/post", headers=auth_headers(tok)).status_code == 409
    # Editing posted journal blocked
    assert client.patch(f"/api/v1/accounting/journals/{je['id']}", headers=auth_headers(tok), json={"description": "Tamper"}).status_code == 400
    # PDF voucher export works
    pdf = client.get(f"/api/v1/accounting/journals/{je['id']}/pdf", headers=auth_headers(tok))
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF-1.4")

    # General Ledger running balance reflects posted entry
    gl = client.get(f"/api/v1/accounting/ledger?account_id={by_code['1010']['id']}", headers=auth_headers(tok)).get_json()
    assert gl["closing_balance"] == "25000.0000"

    # Reversal entry nets out Cash back to 0
    rev = client.post(
        f"/api/v1/accounting/journals/{je['id']}/reverse",
        headers=auth_headers(tok),
        json={"reversal_date": "2026-12-06", "reason": "Duplicate manual entry"},
    )
    assert rev.status_code == 201
    assert rev.get_json()["original_journal"]["status"] == "reversed"
    assert rev.get_json()["reversal_journal"]["status"] == "posted"
    # Second reversal rejected
    assert client.post(f"/api/v1/accounting/journals/{je['id']}/reverse", headers=auth_headers(tok), json={}).status_code == 400

    # Post one revenue + one expense journal, then close FY 2026 to Retained Earnings
    je2 = client.post(
        "/api/v1/accounting/journals",
        headers=auth_headers(tok),
        json={
            "branch_id": b1["id"],
            "entry_date": "2026-12-10",
            "description": "Wholesale feed sale",
            "lines": [
                {"account_id": by_code["1010"]["id"], "debit_amount": "100000", "credit_amount": "0"},
                {"account_id": by_code["4010"]["id"], "debit_amount": "0", "credit_amount": "100000"},
            ],
        },
    ).get_json()["journal"]
    assert client.post(f"/api/v1/accounting/journals/{je2['id']}/post", headers=auth_headers(tok)).status_code == 200

    tb = client.get("/api/v1/finance/reports/trial-balance", headers=auth_headers(tok)).get_json()
    assert tb["summary"]["is_balanced"] is True

    close_res = client.post(f"/api/v1/accounting/fiscal-years/{fy['id']}/close", headers=auth_headers(tok))
    assert close_res.status_code == 200
    assert close_res.get_json()["fiscal_year"]["status"] == "closed"
    assert close_res.get_json()["closing_journal"] is not None
    # Duplicate closing prevented
    assert client.post(f"/api/v1/accounting/fiscal-years/{fy['id']}/close", headers=auth_headers(tok)).status_code == 409
