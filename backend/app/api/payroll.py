from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import false, select

from app.api.financial_reports import _csv_response, _pdf_response
from app.api.helpers import api_error, parse_json_payload, parse_uuid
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
from app.models.entities import Branch
from app.schemas.accounting import (
    EmployeeCreateSchema,
    EmployeeUpdateSchema,
    PayrollPaymentCreateSchema,
    PayrollRunCreateSchema,
    SalaryComponentCreateSchema,
    SalaryStructureCreateSchema,
)
from app.security.rbac import AuthContext, require_any_permission
from app.services.accounting_service import ZERO, AccountingError, next_doc_number, q4
from app.services.audit_service import record_audit_event
from app.services.inventory_service import InventoryError, ensure_branch_authorized
from app.services.payroll_service import (
    create_and_calculate_payroll_run,
    create_salary_structure,
    post_payroll_run_to_gl,
    record_payroll_payment,
)
from app.services.pdf_service import generate_order_pdf
from app.services.subscription_service import SubscriptionError, enforce_feature_access

payroll_bp = Blueprint("payroll", __name__, url_prefix="/api/v1/payroll")


def _can_view_salaries(ctx: AuthContext) -> bool:
    return ctx.has_permission("payroll.salaries.view") or ctx.has_permission("accountant.payroll.salaries.view")


def _hydrate_runs(ctx: AuthContext, runs: list[PayrollRun], *, include_items: bool = True) -> list[dict]:
    if not runs:
        return []
    bmap = {b.id: b.name for b in db.session.execute(select(Branch).where(Branch.organization_id == ctx.organization_id)).scalars().all()}
    if not include_items:
        return [r.to_dict(branch_name=bmap.get(r.branch_id)) for r in runs]
    run_ids = [r.id for r in runs]
    items = db.session.execute(
        select(PayrollRunItem).where(
            PayrollRunItem.organization_id == ctx.organization_id,
            PayrollRunItem.payroll_run_id.in_(run_ids),
        )
    ).scalars().all()
    emp_map = {e.id: e for e in db.session.execute(select(Employee).where(Employee.organization_id == ctx.organization_id)).scalars().all()}
    by_run: dict[UUID, list[dict]] = {r.id: [] for r in runs}
    for it in items:
        e = emp_map.get(it.employee_id)
        by_run[it.payroll_run_id].append(
            it.to_dict(
                employee_name=e.full_name if e else None,
                employee_code=e.employee_code if e else None,
                department=e.department if e else None,
                designation=e.designation if e else None,
            )
        )
    return [r.to_dict(items=by_run.get(r.id, []), branch_name=bmap.get(r.branch_id)) for r in runs]


# ============================================================================
# 1. EMPLOYEES
# ============================================================================


def _apply_payroll_branch_scope(stmt, branch_col, ctx: AuthContext):
    if ctx.scope_level == "district" and ctx.district_id:
        dist_branches = select(Branch.id).where(
            Branch.organization_id == ctx.organization_id,
            Branch.district_id == ctx.district_id,
        )
        return stmt.where(branch_col.in_(dist_branches))
    if ctx.scope_level == "branch":
        return stmt.where(branch_col.in_(ctx.branch_ids) if ctx.branch_ids else false())
    return stmt


@payroll_bp.get("/employees")
@require_any_permission("payroll.employees.view", "payroll.employees.manage", "accountant.payroll.manage")
def list_employees():
    ctx: AuthContext = g.auth
    stmt = _apply_payroll_branch_scope(
        select(Employee).where(Employee.organization_id == ctx.organization_id),
        Employee.branch_id,
        ctx,
    )
    branch_id_str = request.args.get("branch_id")
    if branch_id_str:
        bid = parse_uuid(branch_id_str)
        if bid is None:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
        try:
            ensure_branch_authorized(ctx, bid)
        except InventoryError as exc:
            return api_error(exc.code, exc.message, exc.status_code)
        stmt = stmt.where(Employee.branch_id == bid)
    status = (request.args.get("status") or "").strip().lower()
    if status:
        stmt = stmt.where(Employee.employment_status == status)
    rows = db.session.execute(stmt.order_by(Employee.employee_code.asc())).scalars().all()
    q = (request.args.get("q") or "").strip().lower()
    if q:
        rows = [e for e in rows if q in e.full_name.lower() or q in e.employee_code.lower() or q in e.department.lower()]
    bmap = {b.id: b.name for b in db.session.execute(select(Branch).where(Branch.organization_id == ctx.organization_id)).scalars().all()}
    inc_bank = _can_view_salaries(ctx)
    return jsonify({"employees": [e.to_dict(branch_name=bmap.get(e.branch_id), include_bank=inc_bank) for e in rows], "count": len(rows)}), 200


@payroll_bp.post("/employees")
@require_any_permission("payroll.employees.manage", "accountant.payroll.manage")
def create_employee():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(EmployeeCreateSchema)
    if err:
        return err
    try:
        ensure_branch_authorized(ctx, payload.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    code = (payload.employee_code or "").strip().upper() or next_doc_number("EMP", Employee, Employee.employee_code, ctx.organization_id)
    dup = db.session.execute(select(Employee.id).where(Employee.organization_id == ctx.organization_id, Employee.employee_code == code)).scalar_one_or_none()
    if dup is not None:
        return api_error("DUPLICATE_EMPLOYEE_CODE", f"Employee code '{code}' already exists.", 409)

    emp = Employee(
        organization_id=ctx.organization_id,
        branch_id=payload.branch_id,
        employee_code=code,
        full_name=payload.full_name.strip(),
        email=(payload.email or "").strip() or None,
        phone=(payload.phone or "").strip() or None,
        national_id=(payload.national_id or "").strip() or None,
        address=(payload.address or "").strip() or None,
        department=payload.department.strip(),
        designation=payload.designation.strip(),
        joining_date=payload.joining_date,
        employment_status=payload.employment_status,
        bank_name=(payload.bank_name or "").strip() or None,
        bank_account_number=(payload.bank_account_number or "").strip() or None,
        notes=(payload.notes or "").strip() or None,
        created_by=ctx.user_id,
    )
    db.session.add(emp)
    db.session.flush()
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=emp.branch_id,
        action="payroll.employee_created",
        resource_type="employee",
        resource_id=emp.id,
        details={"employee_code": emp.employee_code, "full_name": emp.full_name},
    )
    db.session.commit()
    return jsonify({"employee": emp.to_dict(include_bank=_can_view_salaries(ctx))}), 201


@payroll_bp.patch("/employees/<uuid:employee_id>")
@require_any_permission("payroll.employees.manage", "accountant.payroll.manage")
def update_employee(employee_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(EmployeeUpdateSchema)
    if err:
        return err
    emp = db.session.execute(select(Employee).where(Employee.id == employee_id, Employee.organization_id == ctx.organization_id)).scalar_one_or_none()
    if emp is None:
        return api_error("EMPLOYEE_NOT_FOUND", "Employee not found.", 404)
    try:
        ensure_branch_authorized(ctx, emp.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if payload.branch_id is not None:
        try:
            ensure_branch_authorized(ctx, payload.branch_id)
        except InventoryError as exc:
            return api_error(exc.code, exc.message, exc.status_code)
        emp.branch_id = payload.branch_id
    for fld in ("full_name", "email", "phone", "department", "designation", "employment_status", "bank_name", "bank_account_number", "notes"):
        val = getattr(payload, fld)
        if val is not None:
            setattr(emp, fld, val.strip() if isinstance(val, str) else val)
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=emp.branch_id,
        action="payroll.employee_updated",
        resource_type="employee",
        resource_id=emp.id,
        details={"employee_code": emp.employee_code, "employment_status": emp.employment_status},
    )
    db.session.commit()
    return jsonify({"employee": emp.to_dict(include_bank=_can_view_salaries(ctx))}), 200


@payroll_bp.post("/employees/<uuid:employee_id>/deactivate")
@require_any_permission("payroll.employees.manage", "accountant.payroll.manage")
def deactivate_employee(employee_id: UUID):
    ctx: AuthContext = g.auth
    emp = db.session.execute(
        select(Employee).where(Employee.id == employee_id, Employee.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if emp is None:
        return api_error("EMPLOYEE_NOT_FOUND", "Employee not found.", 404)
    try:
        ensure_branch_authorized(ctx, emp.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    emp.employment_status = "terminated"
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=emp.branch_id,
        action="payroll.employee_deactivated",
        resource_type="employee",
        resource_id=emp.id,
        details={"employee_code": emp.employee_code, "full_name": emp.full_name},
    )
    db.session.commit()
    return jsonify({"employee": emp.to_dict(include_bank=_can_view_salaries(ctx))}), 200


@payroll_bp.post("/employees/<uuid:employee_id>/activate")
@require_any_permission("payroll.employees.manage", "accountant.payroll.manage")
def activate_employee(employee_id: UUID):
    ctx: AuthContext = g.auth
    emp = db.session.execute(
        select(Employee).where(Employee.id == employee_id, Employee.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if emp is None:
        return api_error("EMPLOYEE_NOT_FOUND", "Employee not found.", 404)
    try:
        ensure_branch_authorized(ctx, emp.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    emp.employment_status = "active"
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=emp.branch_id,
        action="payroll.employee_activated",
        resource_type="employee",
        resource_id=emp.id,
        details={"employee_code": emp.employee_code, "full_name": emp.full_name},
    )
    db.session.commit()
    return jsonify({"employee": emp.to_dict(include_bank=_can_view_salaries(ctx))}), 200


@payroll_bp.delete("/employees/<uuid:employee_id>")
@require_any_permission("payroll.employees.manage", "accountant.payroll.manage")
def delete_employee(employee_id: UUID):
    ctx: AuthContext = g.auth
    emp = db.session.execute(
        select(Employee).where(Employee.id == employee_id, Employee.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if emp is None:
        return api_error("EMPLOYEE_NOT_FOUND", "Employee not found.", 404)
    try:
        ensure_branch_authorized(ctx, emp.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    has_run_item = db.session.execute(
        select(PayrollRunItem.id)
        .where(
            PayrollRunItem.organization_id == ctx.organization_id,
            PayrollRunItem.employee_id == emp.id,
        )
        .limit(1)
    ).scalar_one_or_none()
    has_payment = db.session.execute(
        select(PayrollPayment.id)
        .where(
            PayrollPayment.organization_id == ctx.organization_id,
            PayrollPayment.employee_id == emp.id,
        )
        .limit(1)
    ).scalar_one_or_none()
    if has_run_item is not None or has_payment is not None:
        return api_error(
            "EMPLOYEE_HAS_PAYROLL_HISTORY",
            "Cannot delete an employee with existing payroll runs or payments. Deactivate the employee instead to preserve financial audit records.",
            409,
        )

    structures = db.session.execute(
        select(EmployeeSalaryStructure).where(
            EmployeeSalaryStructure.organization_id == ctx.organization_id,
            EmployeeSalaryStructure.employee_id == emp.id,
        )
    ).scalars().all()
    for st in structures:
        st_items = db.session.execute(
            select(EmployeeSalaryStructureItem).where(
                EmployeeSalaryStructureItem.organization_id == ctx.organization_id,
                EmployeeSalaryStructureItem.salary_structure_id == st.id,
            )
        ).scalars().all()
        for sit in st_items:
            db.session.delete(sit)
        db.session.delete(st)

    emp_code = emp.employee_code
    emp_name = emp.full_name
    emp_branch_id = emp.branch_id
    db.session.delete(emp)
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=emp_branch_id,
        action="payroll.employee_deleted",
        resource_type="employee",
        resource_id=employee_id,
        details={"employee_code": emp_code, "full_name": emp_name},
    )
    db.session.commit()
    return jsonify({"deleted": True, "employee_id": str(employee_id)}), 200


# ============================================================================
# 2. SALARY COMPONENTS & STRUCTURES (Strictly Guarded by Salary Privacy Permission)
# ============================================================================


@payroll_bp.get("/salary-components")
@require_any_permission("payroll.salaries.view", "payroll.runs.manage", "accountant.payroll.salaries.view", "accountant.payroll.manage")
def list_salary_components():
    ctx: AuthContext = g.auth
    rows = db.session.execute(
        select(SalaryComponent).where(SalaryComponent.organization_id == ctx.organization_id).order_by(SalaryComponent.component_type.asc(), SalaryComponent.code.asc())
    ).scalars().all()
    return jsonify({"components": [c.to_dict() for c in rows]}), 200


@payroll_bp.post("/salary-components")
@require_any_permission("payroll.runs.manage", "accountant.payroll.manage")
def create_salary_component():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(SalaryComponentCreateSchema)
    if err:
        return err
    code = payload.code.strip().upper()
    dup = db.session.execute(select(SalaryComponent.id).where(SalaryComponent.organization_id == ctx.organization_id, SalaryComponent.code == code)).scalar_one_or_none()
    if dup is not None:
        return api_error("DUPLICATE_COMPONENT_CODE", f"Salary component code '{code}' already exists.", 409)
    comp = SalaryComponent(
        organization_id=ctx.organization_id,
        code=code,
        name=payload.name.strip(),
        component_type=payload.component_type,
        calculation_type=payload.calculation_type,
        default_amount=q4(payload.default_amount),
        is_taxable=payload.is_taxable,
    )
    db.session.add(comp)
    db.session.commit()
    return jsonify({"component": comp.to_dict()}), 201


@payroll_bp.get("/salary-structures")
@require_any_permission("payroll.salaries.view", "accountant.payroll.salaries.view")
def list_salary_structures():
    ctx: AuthContext = g.auth
    stmt = _apply_payroll_branch_scope(
        select(EmployeeSalaryStructure).where(EmployeeSalaryStructure.organization_id == ctx.organization_id),
        EmployeeSalaryStructure.branch_id,
        ctx,
    )
    emp_id_str = request.args.get("employee_id")
    if emp_id_str:
        eid = parse_uuid(emp_id_str)
        if eid is None:
            return api_error("INVALID_UUID", "Invalid employee_id.", 400)
        stmt = stmt.where(EmployeeSalaryStructure.employee_id == eid)
    rows = db.session.execute(stmt.order_by(EmployeeSalaryStructure.effective_from.desc())).scalars().all()
    emp_map = {e.id: e for e in db.session.execute(select(Employee).where(Employee.organization_id == ctx.organization_id)).scalars().all()}
    comp_map = {c.id: c for c in db.session.execute(select(SalaryComponent).where(SalaryComponent.organization_id == ctx.organization_id)).scalars().all()}
    s_ids = [r.id for r in rows]
    items = db.session.execute(
        select(EmployeeSalaryStructureItem).where(
            EmployeeSalaryStructureItem.organization_id == ctx.organization_id,
            EmployeeSalaryStructureItem.salary_structure_id.in_(s_ids) if s_ids else false(),
        )
    ).scalars().all()
    by_s: dict[UUID, list[dict]] = {r.id: [] for r in rows}
    for it in items:
        c = comp_map.get(it.salary_component_id)
        by_s[it.salary_structure_id].append(
            it.to_dict(component_name=c.name if c else None, component_type=c.component_type if c else None, calculation_type=c.calculation_type if c else None)
        )
    return jsonify({
        "structures": [
            r.to_dict(
                items=by_s.get(r.id, []),
                employee_name=emp_map[r.employee_id].full_name if r.employee_id in emp_map else None,
                employee_code=emp_map[r.employee_id].employee_code if r.employee_id in emp_map else None,
            )
            for r in rows
        ]
    }), 200


@payroll_bp.post("/salary-structures")
@require_any_permission("payroll.runs.manage", "accountant.payroll.manage")
def api_create_salary_structure():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(SalaryStructureCreateSchema)
    if err:
        return err
    try:
        struct = create_salary_structure(ctx, payload.model_dump())
        db.session.commit()
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"structure": struct.to_dict()}), 201


# ============================================================================
# 3. PAYROLL RUNS, APPROVAL, POSTING, PAYMENTS & PDF PAYSLIPS
# ============================================================================


@payroll_bp.get("/runs")
@require_any_permission("payroll.salaries.view", "payroll.runs.manage", "payroll.runs.approve", "accountant.payroll.salaries.view", "accountant.payroll.manage", "accountant.payroll.approve")
def list_payroll_runs():
    ctx: AuthContext = g.auth
    stmt = _apply_payroll_branch_scope(
        select(PayrollRun).where(PayrollRun.organization_id == ctx.organization_id),
        PayrollRun.branch_id,
        ctx,
    )
    branch_id_str = request.args.get("branch_id")
    if branch_id_str:
        bid = parse_uuid(branch_id_str)
        if bid is None:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
        try:
            ensure_branch_authorized(ctx, bid)
        except InventoryError as exc:
            return api_error(exc.code, exc.message, exc.status_code)
        stmt = stmt.where(PayrollRun.branch_id == bid)
    runs = db.session.execute(stmt.order_by(PayrollRun.period_year.desc(), PayrollRun.period_month.desc())).scalars().all()
    return jsonify({"runs": _hydrate_runs(ctx, runs, include_items=_can_view_salaries(ctx))}), 200


@payroll_bp.post("/runs")
@require_any_permission("payroll.runs.manage", "accountant.payroll.manage")
def api_create_payroll_run():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(PayrollRunCreateSchema)
    if err:
        return err
    try:
        enforce_feature_access(ctx.organization_id, "payroll")
        run = create_and_calculate_payroll_run(ctx, payload.model_dump())
        db.session.commit()
    except SubscriptionError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"run": _hydrate_runs(ctx, [run], include_items=True)[0]}), 201


@payroll_bp.post("/runs/<uuid:run_id>/submit")
@require_any_permission("payroll.runs.manage", "accountant.payroll.manage")
def submit_payroll_run(run_id: UUID):
    ctx: AuthContext = g.auth
    run = db.session.execute(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.organization_id == ctx.organization_id)).scalar_one_or_none()
    if run is None:
        return api_error("PAYROLL_RUN_NOT_FOUND", "Payroll run not found.", 404)
    try:
        ensure_branch_authorized(ctx, run.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if run.status not in ("draft", "calculated"):
        return api_error("INVALID_STATUS", "Only draft or calculated payroll runs can be submitted for approval.", 400)
    run.status = "pending_approval"
    db.session.commit()
    return jsonify({"run": _hydrate_runs(ctx, [run], include_items=_can_view_salaries(ctx))[0]}), 200


@payroll_bp.post("/runs/<uuid:run_id>/approve")
@require_any_permission("payroll.runs.approve", "accountant.payroll.approve")
def approve_payroll_run(run_id: UUID):
    ctx: AuthContext = g.auth
    run = db.session.execute(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.organization_id == ctx.organization_id)).scalar_one_or_none()
    if run is None:
        return api_error("PAYROLL_RUN_NOT_FOUND", "Payroll run not found.", 404)
    try:
        ensure_branch_authorized(ctx, run.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if run.status not in ("calculated", "pending_approval"):
        return api_error("INVALID_STATUS", f"Cannot approve payroll run in '{run.status}' status.", 400)
    run.status = "approved"
    run.approved_by = ctx.user_id
    run.approved_at = datetime.now(timezone.utc)
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=run.branch_id,
        action="payroll.run_approved",
        resource_type="payroll_run",
        resource_id=run.id,
        details={"payroll_number": run.payroll_number},
    )
    db.session.commit()
    return jsonify({"run": _hydrate_runs(ctx, [run], include_items=_can_view_salaries(ctx))[0]}), 200


@payroll_bp.post("/runs/<uuid:run_id>/post")
@require_any_permission("payroll.runs.post", "accountant.payroll.manage")
def api_post_payroll_run(run_id: UUID):
    ctx: AuthContext = g.auth
    run = db.session.execute(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.organization_id == ctx.organization_id)).scalar_one_or_none()
    if run is None:
        return api_error("PAYROLL_RUN_NOT_FOUND", "Payroll run not found.", 404)
    try:
        ensure_branch_authorized(ctx, run.branch_id)
        post_payroll_run_to_gl(ctx, run)
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"run": _hydrate_runs(ctx, [run], include_items=_can_view_salaries(ctx))[0]}), 200


@payroll_bp.post("/runs/<uuid:run_id>/payments")
@require_any_permission("payroll.payments.manage", "accountant.payroll.manage")
def api_pay_payroll_run(run_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(PayrollPaymentCreateSchema)
    if err:
        return err
    run = db.session.execute(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.organization_id == ctx.organization_id)).scalar_one_or_none()
    if run is None:
        return api_error("PAYROLL_RUN_NOT_FOUND", "Payroll run not found.", 404)
    try:
        ensure_branch_authorized(ctx, run.branch_id)
        pay = record_payroll_payment(ctx, run, payload.model_dump())
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except AccountingError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"payment": pay.to_dict(), "run_status": run.status}), 201


@payroll_bp.get("/payments")
@require_any_permission("payroll.salaries.view", "payroll.payments.manage", "accountant.payroll.salaries.view", "accountant.payroll.manage")
def list_payroll_payments():
    ctx: AuthContext = g.auth
    stmt = _apply_payroll_branch_scope(
        select(PayrollPayment).where(PayrollPayment.organization_id == ctx.organization_id),
        PayrollPayment.branch_id,
        ctx,
    )
    rows = db.session.execute(stmt.order_by(PayrollPayment.payment_date.desc()).limit(200)).scalars().all()
    emp_map = {e.id: e.full_name for e in db.session.execute(select(Employee).where(Employee.organization_id == ctx.organization_id)).scalars().all()}
    cba_map = {c.id: c.name for c in db.session.execute(select(CashBankAccount).where(CashBankAccount.organization_id == ctx.organization_id)).scalars().all()}
    return jsonify({
        "payments": [
            p.to_dict(
                employee_name=emp_map.get(p.employee_id) if p.employee_id else "Bulk Run Payment",
                account_name=cba_map.get(p.cash_bank_account_id),
            )
            for p in rows
        ]
    }), 200


@payroll_bp.get("/runs/<uuid:run_id>/items/<uuid:item_id>/payslip.pdf")
@require_any_permission("payroll.salaries.view", "accountant.payroll.salaries.view")
def download_payslip_pdf(run_id: UUID, item_id: UUID):
    ctx: AuthContext = g.auth
    run = db.session.execute(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.organization_id == ctx.organization_id)).scalar_one_or_none()
    item = db.session.execute(
        select(PayrollRunItem).where(PayrollRunItem.id == item_id, PayrollRunItem.payroll_run_id == run_id, PayrollRunItem.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if run is None or item is None:
        return api_error("PAYSLIP_NOT_FOUND", "Payslip record not found.", 404)
    try:
        ensure_branch_authorized(ctx, run.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    emp = db.session.execute(select(Employee).where(Employee.id == item.employee_id)).scalar_one()

    bk = item.breakdown or {}
    rows = []
    for e in bk.get("earnings", []):
        rows.append(["Earning", e.get("name", ""), e.get("amount", "0"), "0.0000"])
    for d in bk.get("deductions", []):
        rows.append(["Deduction", d.get("name", ""), "0.0000", d.get("amount", "0")])

    pdf_bytes = generate_order_pdf(
        title=f"EMPLOYEE PAYSLIP — {run.period_year}-{run.period_month:02d}",
        header_lines=[
            f"Employee: {emp.full_name} ({emp.employee_code})   Dept: {emp.department} / {emp.designation}",
            f"Payroll Run: {run.payroll_number}   Period: {run.period_start_date} to {run.period_end_date}",
            f"Attendance: {item.present_days}/{item.working_days} days   Overtime: {item.overtime_hours} hrs   Status: {item.payment_status.upper()}",
        ],
        table_headers=["Type", "Component", "Earning", "Deduction"],
        rows=rows,
        footer_lines=[
            f"GROSS SALARY: {q4(item.gross_salary)}   |   DEDUCTIONS: {q4(item.deductions_total)}   |   NET PAY: {q4(item.net_salary)}",
            "Confidential Payroll Document — FeedMill ERP",
        ],
    )
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="payslip-{emp.employee_code}-{run.period_year}-{run.period_month:02d}.pdf"'},
    )


@payroll_bp.get("/reports/summary")
@require_any_permission("payroll.salaries.view", "accountant.payroll.salaries.view")
def payroll_summary_report():
    ctx: AuthContext = g.auth
    stmt = _apply_payroll_branch_scope(
        select(PayrollRun).where(PayrollRun.organization_id == ctx.organization_id, PayrollRun.status != "cancelled"),
        PayrollRun.branch_id,
        ctx,
    )
    runs = db.session.execute(stmt.order_by(PayrollRun.period_year.desc(), PayrollRun.period_month.desc())).scalars().all()
    bmap = {b.id: b.name for b in db.session.execute(select(Branch).where(Branch.organization_id == ctx.organization_id)).scalars().all()}
    rows = [
        {
            "payroll_number": r.payroll_number,
            "branch": bmap.get(r.branch_id, ""),
            "period": f"{r.period_year}-{r.period_month:02d}",
            "status": r.status,
            "total_gross": str(q4(r.total_gross)),
            "total_deductions": str(q4(r.total_deductions)),
            "total_net": str(q4(r.total_net)),
            "paid_amount": str(q4(r.paid_amount)),
        }
        for r in runs
    ]
    summary = {
        "run_count": len(rows),
        "total_gross": str(sum((q4(r["total_gross"]) for r in rows), ZERO)),
        "total_net": str(sum((q4(r["total_net"]) for r in rows), ZERO)),
        "total_paid": str(sum((q4(r["paid_amount"]) for r in rows), ZERO)),
    }
    fmt = (request.args.get("format") or "json").lower()
    if fmt == "csv":
        return _csv_response("payroll-summary.csv", rows)
    if fmt == "pdf":
        return _pdf_response("payroll-summary.pdf", "PAYROLL SUMMARY REPORT", "Authorized Payroll Runs", rows, summary)
    return jsonify({"summary": summary, "rows": rows, "count": len(rows)}), 200
