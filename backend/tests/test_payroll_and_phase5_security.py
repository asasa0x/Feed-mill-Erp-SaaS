from __future__ import annotations

from decimal import Decimal

from tests.conftest import auth_headers, login_user, register_org


def test_payroll_workflow_payslips_and_phase5_security_privacy_isolation(client):
    org_a = register_org(client, org_name="Payroll Sec Org A", owner_email="owner.pay5a@feedmill.com")
    org_b = register_org(client, org_name="Payroll Sec Org B", owner_email="owner.pay5b@feedmill.com")
    tok_a = org_a["access_token"]
    tok_b = org_b["access_token"]

    assert client.post("/api/v1/accounting/accounts/seed-template", headers=auth_headers(tok_a)).status_code == 201
    accts_a = {a["code"]: a for a in client.get("/api/v1/accounting/accounts", headers=auth_headers(tok_a)).get_json()["accounts"]}

    da = client.post("/api/v1/districts", headers=auth_headers(tok_a), json={"name": "Dist A", "code": "PDA"}).get_json()["district"]
    ba1 = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": da["id"], "name": "Branch A1", "code": "PBA1"}).get_json()["branch"]
    ba2 = client.post("/api/v1/branches", headers=auth_headers(tok_a), json={"district_id": da["id"], "name": "Branch A2", "code": "PBA2"}).get_json()["branch"]

    bank_a = client.post(
        "/api/v1/finance/cash-bank/accounts",
        headers=auth_headers(tok_a),
        json={"branch_id": ba1["id"], "gl_account_id": accts_a["1020"]["id"], "account_type": "bank", "code": "BANK-PA1", "name": "Payroll Bank A1", "opening_balance": "500000"},
    ).get_json()["account"]

    # Salary components: House Rent Allowance (20% of basic) + Income Tax Deduction (fixed 2,500)
    hra = client.post(
        "/api/v1/payroll/salary-components",
        headers=auth_headers(tok_a),
        json={"code": "HRA", "name": "House Rent Allowance", "component_type": "earning", "calculation_type": "percentage_of_basic", "default_amount": "0"},
    ).get_json()["component"]
    tax_ded = client.post(
        "/api/v1/payroll/salary-components",
        headers=auth_headers(tok_a),
        json={"code": "ITAX", "name": "Income Tax Withholding", "component_type": "deduction", "calculation_type": "fixed", "default_amount": "2500"},
    ).get_json()["component"]

    # Register employees in Branch A1 and Branch A2
    emp1 = client.post(
        "/api/v1/payroll/employees",
        headers=auth_headers(tok_a),
        json={"branch_id": ba1["id"], "full_name": "Tariq Mahmood", "department": "Production", "designation": "Plant Supervisor", "joining_date": "2026-01-15", "bank_name": "Meezan", "bank_account_number": "PK99MEZN0001"},
    ).get_json()["employee"]
    emp2 = client.post(
        "/api/v1/payroll/employees",
        headers=auth_headers(tok_a),
        json={"branch_id": ba2["id"], "full_name": "Usman Branch2", "department": "Warehouse", "designation": "Store Keeper", "joining_date": "2026-02-01"},
    ).get_json()["employee"]

    # Salary structure for emp1: Basic 50,000 + HRA 20% (10,000) + OT rate 500/hr - Tax 2,500
    struct = client.post(
        "/api/v1/payroll/salary-structures",
        headers=auth_headers(tok_a),
        json={
            "employee_id": emp1["id"],
            "effective_from": "2026-01-01",
            "basic_salary": "50000",
            "overtime_hourly_rate": "500",
            "items": [
                {"salary_component_id": hra["id"], "percentage": "20"},
                {"salary_component_id": tax_ded["id"], "amount": "2500"},
            ],
        },
    )
    assert struct.status_code == 201

    # Generate December 2026 payroll for Branch A1 with 10 hrs overtime + 5,000 bonus
    # Expected: Basic 50,000 + HRA 10,000 + OT 5,000 + Bonus 5,000 = Gross 70,000; Ded 2,500; Net 67,500
    run_res = client.post(
        "/api/v1/payroll/runs",
        headers=auth_headers(tok_a),
        json={
            "branch_id": ba1["id"],
            "period_year": 2026,
            "period_month": 12,
            "attendance": [{"employee_id": emp1["id"], "working_days": 30, "present_days": 30, "overtime_hours": 10, "bonus_amount": "5000"}],
        },
    )
    assert run_res.status_code == 201
    run = run_res.get_json()["run"]
    assert Decimal(run["total_gross"]) == Decimal("70000")
    assert Decimal(run["total_deductions"]) == Decimal("2500")
    assert Decimal(run["total_net"]) == Decimal("67500")

    # Submit -> Approve -> Post to GL (never posts twice!)
    assert client.post(f"/api/v1/payroll/runs/{run['id']}/submit", headers=auth_headers(tok_a)).status_code == 200
    assert client.post(f"/api/v1/payroll/runs/{run['id']}/approve", headers=auth_headers(tok_a)).status_code == 200
    post_run = client.post(f"/api/v1/payroll/runs/{run['id']}/post", headers=auth_headers(tok_a))
    assert post_run.status_code == 200
    assert post_run.get_json()["run"]["status"] == "posted"
    # Second GL post blocked!
    assert client.post(f"/api/v1/payroll/runs/{run['id']}/post", headers=auth_headers(tok_a)).status_code == 409

    # Bulk salary disbursement + PDF Payslip + Payroll summary report
    pay_res = client.post(
        f"/api/v1/payroll/runs/{run['id']}/payments",
        headers=auth_headers(tok_a),
        json={"cash_bank_account_id": bank_a["id"], "payment_date": "2026-12-31", "payment_method": "bank_transfer", "idempotency_key": "pr-pay-1"},
    )
    assert pay_res.status_code == 201
    assert pay_res.get_json()["run_status"] == "paid"
    # Duplicate payroll disbursement blocked!
    assert client.post(
        f"/api/v1/payroll/runs/{run['id']}/payments",
        headers=auth_headers(tok_a),
        json={"cash_bank_account_id": bank_a["id"], "payment_date": "2026-12-31", "payment_method": "bank_transfer", "idempotency_key": "pr-pay-1"},
    ).status_code == 409

    item_id = run["items"][0]["id"]
    payslip = client.get(f"/api/v1/payroll/runs/{run['id']}/items/{item_id}/payslip.pdf", headers=auth_headers(tok_a))
    assert payslip.status_code == 200 and payslip.data.startswith(b"%PDF-1.4")
    assert client.get("/api/v1/payroll/reports/summary?format=csv", headers=auth_headers(tok_a)).status_code == 200

    # --- SECURITY & PRIVACY VERIFICATION ---
    # 1. Cross-organization isolation: Org B cannot access Org A payroll run, payslip, or accounts
    assert client.get(f"/api/v1/payroll/runs/{run['id']}/items/{item_id}/payslip.pdf", headers=auth_headers(tok_b)).status_code == 404
    assert client.get("/api/v1/payroll/employees", headers=auth_headers(tok_b)).get_json()["count"] == 0

    # 2. Branch Manager (Branch A1): can view Branch A1 employees WITHOUT bank account numbers, CANNOT view salaries/payslips (403)
    client.post("/api/v1/users", headers=auth_headers(tok_a), json={"full_name": "BM A1", "email": "bm.a1@psa.com", "password": "UserPass123", "role_code": "branch_manager", "branch_ids": [ba1["id"]]})
    bm_tok = login_user(client, "bm.a1@psa.com", "UserPass123").get_json()["access_token"]
    bm_emps = client.get("/api/v1/payroll/employees", headers=auth_headers(bm_tok)).get_json()["employees"]
    assert [e["id"] for e in bm_emps] == [emp1["id"]]  # Branch A2 employee hidden!
    assert "bank_account_number" not in bm_emps[0]  # Confidential bank details masked!
    assert client.get("/api/v1/payroll/salary-structures", headers=auth_headers(bm_tok)).status_code == 403
    assert client.get(f"/api/v1/payroll/runs/{run['id']}/items/{item_id}/payslip.pdf", headers=auth_headers(bm_tok)).status_code == 403

    # 3. Default Accountant (Branch A1):
    #    - Gets upgraded Accountant Dashboard with real metrics
    #    - CAN create draft manual journals & view Trial Balance
    #    - CANNOT post journals (403 — missing accountant.journals.post by default!)
    #    - CANNOT view payroll salaries (403 — missing accountant.payroll.salaries.view!)
    #    - CANNOT write to operational modules (403 on suppliers/purchases/sales!)
    client.post("/api/v1/users", headers=auth_headers(tok_a), json={"full_name": "Acc A1", "email": "acc.a1@psa.com", "password": "UserPass123", "role_code": "accountant", "branch_ids": [ba1["id"]]})
    acc_tok = login_user(client, "acc.a1@psa.com", "UserPass123").get_json()["access_token"]

    acc_dash = client.get("/api/v1/accountant/dashboard", headers=auth_headers(acc_tok))
    assert acc_dash.status_code == 200
    metrics = acc_dash.get_json()["metrics"]
    assert "total_receivables" in metrics and "bank_balance" in metrics and "monthly_expenses" in metrics
    assert client.get("/api/v1/finance/reports/trial-balance", headers=auth_headers(acc_tok)).status_code == 200

    draft_je = client.post(
        "/api/v1/accounting/journals",
        headers=auth_headers(acc_tok),
        json={
            "branch_id": ba1["id"],
            "entry_date": "2026-12-06",
            "description": "Accountant draft entry",
            "lines": [
                {"account_id": accts_a["1010"]["id"], "debit_amount": "500", "credit_amount": "0"},
                {"account_id": accts_a["3010"]["id"], "debit_amount": "0", "credit_amount": "500"},
            ],
        },
    )
    assert draft_je.status_code == 201
    # Unauthorized journal posting blocked!
    assert client.post(f"/api/v1/accounting/journals/{draft_je.get_json()['journal']['id']}/post", headers=auth_headers(acc_tok)).status_code == 403
    # Payroll salary privacy enforced!
    assert client.get("/api/v1/payroll/salary-structures", headers=auth_headers(acc_tok)).status_code == 403
    # Operational write still forbidden!
    assert client.post("/api/v1/suppliers", headers=auth_headers(acc_tok), json={"company_name": "Forbidden"}).status_code == 403

    # Audit log integrity check
    logs = client.get("/api/v1/audit-logs", headers=auth_headers(tok_a)).get_json()["audit_logs"]
    actions = {l["action"] for l in logs}
    assert "payroll.run_posted" in actions and "payroll.payment_disbursed" in actions
