from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from app.extensions import db
from app.models.accounting import (
    CashBankAccount,
    Employee,
    EmployeeSalaryStructure,
    EmployeeSalaryStructureItem,
    PayrollPayment,
    PayrollRun,
    PayrollRunItem,
    SalaryComponent,
)
from app.security.rbac import AuthContext
from app.services.accounting_service import (
    ZERO,
    AccountingError,
    create_journal_entry,
    get_mapped_account,
    next_doc_number,
    q4,
)
from app.services.audit_service import record_audit_event
from app.services.finance_service import _check_branch, _lock_cash_bank_account


def create_salary_structure(ctx: AuthContext, data: dict) -> EmployeeSalaryStructure:
    emp_id = UUID(str(data["employee_id"]))
    emp = db.session.execute(
        select(Employee).where(Employee.id == emp_id, Employee.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if emp is None:
        raise AccountingError("EMPLOYEE_NOT_FOUND", "Employee not found.", 404)
    _check_branch(ctx, emp.branch_id)

    # Deactivate prior active salary structures for this employee
    prev_rows = db.session.execute(
        select(EmployeeSalaryStructure).where(
            EmployeeSalaryStructure.organization_id == ctx.organization_id,
            EmployeeSalaryStructure.employee_id == emp.id,
            EmployeeSalaryStructure.is_active.is_(True),
        )
    ).scalars().all()
    for p in prev_rows:
        p.is_active = False

    struct = EmployeeSalaryStructure(
        organization_id=ctx.organization_id,
        branch_id=emp.branch_id,
        employee_id=emp.id,
        effective_from=data["effective_from"],
        effective_to=data.get("effective_to"),
        basic_salary=q4(data["basic_salary"]),
        overtime_hourly_rate=q4(data.get("overtime_hourly_rate", ZERO)),
        currency=(data.get("currency") or "PKR").strip().upper(),
        is_active=True,
        notes=(data.get("notes") or "").strip() or None,
        created_by=ctx.user_id,
    )
    db.session.add(struct)
    db.session.flush()

    for raw in data.get("items") or []:
        comp_id = UUID(str(raw["salary_component_id"]))
        comp = db.session.execute(
            select(SalaryComponent).where(
                SalaryComponent.id == comp_id,
                SalaryComponent.organization_id == ctx.organization_id,
                SalaryComponent.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if comp is None:
            raise AccountingError("SALARY_COMPONENT_NOT_FOUND", "Salary component not found or inactive.", 404)
        db.session.add(
            EmployeeSalaryStructureItem(
                organization_id=ctx.organization_id,
                branch_id=emp.branch_id,
                salary_structure_id=struct.id,
                salary_component_id=comp.id,
                amount=q4(raw.get("amount", comp.default_amount)),
                percentage=q4(raw.get("percentage", ZERO)),
            )
        )
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=emp.branch_id,
        action="payroll.salary_structure_created",
        resource_type="employee_salary_structure",
        resource_id=struct.id,
        details={"employee_id": str(emp.id), "basic_salary": str(struct.basic_salary)},
    )
    return struct


def create_and_calculate_payroll_run(ctx: AuthContext, data: dict) -> PayrollRun:
    branch_id = UUID(str(data["branch_id"]))
    _check_branch(ctx, branch_id)
    year = int(data["period_year"])
    month = int(data["period_month"])

    dup = db.session.execute(
        select(PayrollRun).where(
            PayrollRun.organization_id == ctx.organization_id,
            PayrollRun.branch_id == branch_id,
            PayrollRun.period_year == year,
            PayrollRun.period_month == month,
            PayrollRun.status != "cancelled",
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AccountingError(
            "DUPLICATE_PAYROLL_RUN",
            f"Payroll run '{dup.payroll_number}' already exists for {year}-{month:02d} in this branch.",
            409,
        )

    last_day = calendar.monthrange(year, month)[1]
    p_start = date(year, month, 1)
    p_end = date(year, month, last_day)

    active_emps = db.session.execute(
        select(Employee).where(
            Employee.organization_id == ctx.organization_id,
            Employee.branch_id == branch_id,
            Employee.employment_status == "active",
        ).order_by(Employee.employee_code.asc())
    ).scalars().all()
    if not active_emps:
        raise AccountingError("NO_ACTIVE_EMPLOYEES", "No active employees found in the selected branch.", 400)

    att_by_emp = {UUID(str(a["employee_id"])): a for a in (data.get("attendance") or [])}
    comp_map = {
        c.id: c
        for c in db.session.execute(select(SalaryComponent).where(SalaryComponent.organization_id == ctx.organization_id)).scalars().all()
    }

    run = PayrollRun(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        payroll_number=next_doc_number("PR", PayrollRun, PayrollRun.payroll_number, ctx.organization_id),
        period_year=year,
        period_month=month,
        period_start_date=p_start,
        period_end_date=p_end,
        status="calculated",
        notes=(data.get("notes") or "").strip() or None,
        created_by=ctx.user_id,
    )
    db.session.add(run)
    db.session.flush()

    tot_gross = ZERO
    tot_ded = ZERO
    tot_net = ZERO
    included = 0

    for emp in active_emps:
        struct = db.session.execute(
            select(EmployeeSalaryStructure).where(
                EmployeeSalaryStructure.organization_id == ctx.organization_id,
                EmployeeSalaryStructure.employee_id == emp.id,
                EmployeeSalaryStructure.is_active.is_(True),
            ).order_by(EmployeeSalaryStructure.effective_from.desc())
        ).scalars().first()
        if struct is None:
            continue

        att = att_by_emp.get(emp.id, {})
        working_days = int(att.get("working_days", last_day))
        present_days = Decimal(str(att.get("present_days", working_days)))
        if present_days > Decimal(working_days):
            present_days = Decimal(working_days)
        absent_days = Decimal(working_days) - present_days
        ot_hours = Decimal(str(att.get("overtime_hours", "0")))
        bonus = q4(att.get("bonus_amount", ZERO))

        prorate = present_days / Decimal(working_days)
        prorated_basic = q4(q4(struct.basic_salary) * prorate)
        ot_amount = q4(ot_hours * q4(struct.overtime_hourly_rate))

        s_items = db.session.execute(
            select(EmployeeSalaryStructureItem).where(
                EmployeeSalaryStructureItem.organization_id == ctx.organization_id,
                EmployeeSalaryStructureItem.salary_structure_id == struct.id,
            )
        ).scalars().all()

        allowances = ZERO
        deductions = ZERO
        earnings_list = [{"name": "Basic Salary", "amount": str(prorated_basic)}]
        deductions_list = []

        for si in s_items:
            comp = comp_map.get(si.salary_component_id)
            if comp is None:
                continue
            if comp.calculation_type == "percentage_of_basic":
                val = q4(prorated_basic * q4(si.percentage) / Decimal("100"))
            else:
                val = q4(q4(si.amount) * prorate)
            if comp.component_type == "earning":
                allowances += val
                earnings_list.append({"name": comp.name, "amount": str(val)})
            else:
                deductions += val
                deductions_list.append({"name": comp.name, "amount": str(val)})

        if ot_amount > ZERO:
            earnings_list.append({"name": f"Overtime ({ot_hours}h)", "amount": str(ot_amount)})
        if bonus > ZERO:
            earnings_list.append({"name": "Bonus", "amount": str(bonus)})

        gross = q4(prorated_basic + allowances + ot_amount + bonus)
        net = q4(gross - deductions)
        if net < ZERO:
            net = ZERO

        db.session.add(
            PayrollRunItem(
                organization_id=ctx.organization_id,
                branch_id=branch_id,
                payroll_run_id=run.id,
                employee_id=emp.id,
                salary_structure_id=struct.id,
                working_days=working_days,
                present_days=present_days,
                absent_days=absent_days,
                overtime_hours=ot_hours,
                basic_salary=prorated_basic,
                allowances_total=q4(allowances),
                overtime_amount=ot_amount,
                bonus_amount=bonus,
                gross_salary=gross,
                deductions_total=q4(deductions),
                net_salary=net,
                paid_amount=ZERO,
                payment_status="unpaid",
                breakdown={"earnings": earnings_list, "deductions": deductions_list},
            )
        )
        tot_gross += gross
        tot_ded += q4(deductions)
        tot_net += net
        included += 1

    if included == 0:
        raise AccountingError(
            "NO_SALARY_STRUCTURES",
            "None of the active employees in this branch have an active salary structure configured.",
            400,
        )

    run.total_gross = q4(tot_gross)
    run.total_deductions = q4(tot_ded)
    run.total_net = q4(tot_net)
    db.session.flush()

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=branch_id,
        action="payroll.run_calculated",
        resource_type="payroll_run",
        resource_id=run.id,
        details={"payroll_number": run.payroll_number, "employees": included, "total_net": str(run.total_net)},
    )
    return run


def post_payroll_run_to_gl(ctx: AuthContext, run: PayrollRun) -> PayrollRun:
    if run.status == "posted" or run.journal_entry_id is not None:
        raise AccountingError("ALREADY_POSTED", "Payroll run has already been posted to the General Ledger.", 409)
    if run.status != "approved":
        raise AccountingError("PAYROLL_NOT_APPROVED", "Payroll run must be approved before posting to the General Ledger.", 400)

    sal_exp = get_mapped_account(ctx.organization_id, "salary_expense")
    sal_pay = get_mapped_account(ctx.organization_id, "salary_payable")

    lines = [
        {"account_id": sal_exp.id, "branch_id": run.branch_id, "description": f"Payroll expense {run.payroll_number} ({run.period_year}-{run.period_month:02d})", "debit_amount": q4(run.total_gross), "credit_amount": ZERO},
        {"account_id": sal_pay.id, "branch_id": run.branch_id, "description": f"Net salaries payable {run.payroll_number}", "debit_amount": ZERO, "credit_amount": q4(run.total_net)},
    ]
    if q4(run.total_deductions) > ZERO:
        ded_pay = get_mapped_account(ctx.organization_id, "payroll_deduction_payable")
        lines.append({
            "account_id": ded_pay.id,
            "branch_id": run.branch_id,
            "description": f"Payroll deductions payable {run.payroll_number}",
            "debit_amount": ZERO,
            "credit_amount": q4(run.total_deductions),
        })

    je = create_journal_entry(
        ctx,
        entry_date=run.period_end_date,
        description=f"Payroll Accrual {run.payroll_number} ({run.period_year}-{run.period_month:02d})",
        lines=lines,
        branch_id=run.branch_id,
        reference_number=run.payroll_number,
        source_type="payroll_run",
        source_id=run.id,
        auto_post=True,
    )
    run.journal_entry_id = je.id
    run.status = "posted"
    run.posted_by = ctx.user_id
    run.posted_at = datetime.now(timezone.utc)
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=run.branch_id,
        action="payroll.run_posted",
        resource_type="payroll_run",
        resource_id=run.id,
        details={"payroll_number": run.payroll_number, "journal_number": je.journal_number},
    )
    return run


def record_payroll_payment(ctx: AuthContext, run: PayrollRun, data: dict) -> PayrollPayment:
    if data.get("idempotency_key"):
        dup = db.session.execute(
            select(PayrollPayment).where(
                PayrollPayment.organization_id == ctx.organization_id,
                PayrollPayment.idempotency_key == data["idempotency_key"],
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AccountingError("DUPLICATE_PAYMENT", f"Duplicate payroll payment blocked ({dup.payment_number}).", 409)

    if run.status not in ("posted", "paid"):
        raise AccountingError("PAYROLL_NOT_POSTED", "Post payroll to General Ledger before disbursing salary payments.", 400)

    cba = _lock_cash_bank_account(ctx, UUID(str(data["cash_bank_account_id"])))
    sal_pay = get_mapped_account(ctx.organization_id, "salary_payable")

    item_id = UUID(str(data["payroll_run_item_id"])) if data.get("payroll_run_item_id") else None
    if item_id is not None:
        item = db.session.execute(
            select(PayrollRunItem)
            .where(
                PayrollRunItem.id == item_id,
                PayrollRunItem.payroll_run_id == run.id,
                PayrollRunItem.organization_id == ctx.organization_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if item is None:
            raise AccountingError("PAYROLL_ITEM_NOT_FOUND", "Payroll run item not found.", 404)
        remaining = q4(q4(item.net_salary) - q4(item.paid_amount))
        if remaining <= ZERO:
            raise AccountingError("ALREADY_PAID", "This employee's salary has already been fully paid.", 409)
        pay_amount = q4(data["amount"]) if data.get("amount") is not None else remaining
        if pay_amount > remaining:
            raise AccountingError("OVERPAYMENT_NOT_ALLOWED", f"Amount ({pay_amount}) exceeds unpaid net salary ({remaining}).", 400)
        target_items = [(item, pay_amount)]
        emp_id = item.employee_id
    else:
        # Bulk pay all remaining unpaid items in this payroll run
        items = db.session.execute(
            select(PayrollRunItem)
            .where(
                PayrollRunItem.payroll_run_id == run.id,
                PayrollRunItem.organization_id == ctx.organization_id,
            )
            .with_for_update()
        ).scalars().all()
        target_items = []
        for it in items:
            rem = q4(q4(it.net_salary) - q4(it.paid_amount))
            if rem > ZERO:
                target_items.append((it, rem))
        if not target_items:
            raise AccountingError("ALREADY_PAID", "All employees in this payroll run are already paid.", 409)
        pay_amount = sum((amt for _, amt in target_items), ZERO)
        emp_id = None

    pay = PayrollPayment(
        organization_id=ctx.organization_id,
        branch_id=run.branch_id,
        payroll_run_id=run.id,
        payroll_run_item_id=item_id,
        employee_id=emp_id,
        cash_bank_account_id=cba.id,
        payment_number=next_doc_number("PR-PAY", PayrollPayment, PayrollPayment.payment_number, ctx.organization_id),
        payment_date=data["payment_date"],
        amount=q4(pay_amount),
        payment_method=data.get("payment_method", "bank_transfer"),
        reference_number=(data.get("reference_number") or "").strip() or None,
        status="completed",
        idempotency_key=data.get("idempotency_key"),
        notes=(data.get("notes") or "").strip() or None,
        created_by=ctx.user_id,
    )
    db.session.add(pay)
    db.session.flush()

    je = create_journal_entry(
        ctx,
        entry_date=pay.payment_date,
        description=f"Salary Payment {pay.payment_number} for {run.payroll_number}",
        lines=[
            {"account_id": sal_pay.id, "branch_id": run.branch_id, "description": f"Salaries paid {pay.payment_number}", "debit_amount": q4(pay_amount), "credit_amount": ZERO, "party_type": "employee" if emp_id else None, "party_id": emp_id},
            {"account_id": cba.gl_account_id, "branch_id": run.branch_id, "description": f"Disbursed via {cba.name}", "debit_amount": ZERO, "credit_amount": q4(pay_amount)},
        ],
        branch_id=run.branch_id,
        reference_number=pay.payment_number,
        source_type="payroll_payment",
        source_id=pay.id,
        auto_post=True,
    )
    pay.journal_entry_id = je.id
    cba.current_balance = q4(q4(cba.current_balance) - q4(pay_amount))

    for it, amt in target_items:
        it.paid_amount = q4(q4(it.paid_amount) + amt)
        it.payment_status = "paid" if q4(it.paid_amount) >= q4(it.net_salary) else "partially_paid"

    run.paid_amount = q4(q4(run.paid_amount) + q4(pay_amount))
    if q4(run.paid_amount) >= q4(run.total_net):
        run.status = "paid"
    db.session.flush()

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=run.branch_id,
        action="payroll.payment_disbursed",
        resource_type="payroll_payment",
        resource_id=pay.id,
        details={"payment_number": pay.payment_number, "amount": str(pay_amount), "bulk": item_id is None},
    )
    return pay
