from __future__ import annotations

from datetime import date
from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import false, func, select

from app.api.commercial_reports import _csv_response, build_commercial_report
from app.api.financial_reports import _posted_account_aggregates
from app.api.helpers import api_error
from app.api.purchases import _hydrate_pos, _hydrate_receipts
from app.api.sales import _hydrate_dispatches, _hydrate_sos
from app.extensions import db
from app.models.accounting import (
    CashBankAccount,
    CustomerInvoice,
    Expense,
    JournalEntry,
    PayrollRun,
    SupplierInvoice,
)
from app.models.commercial import (
    Customer,
    PurchaseOrder,
    PurchaseReceipt,
    SalesDispatch,
    SalesOrder,
    Supplier,
)
from app.models.entities import Branch, District, Organization, Subscription
from app.models.inventory import InventoryBalance, InventoryProduct, Warehouse
from app.models.production import ProductionBatch
from app.security.rbac import AuthContext, require_permission
from app.services.accounting_service import ZERO, q4
from app.services.finance_service import effective_invoice_status
from app.services.production_service import compute_batch_costs

accountant_bp = Blueprint("accountant", __name__, url_prefix="/api/v1/accountant")


def _accountant_authorized_branches(ctx: AuthContext):
    if not ctx.branch_ids:
        return []
    rows = db.session.execute(
        select(Branch, District.name)
        .join(
            District,
            (District.id == Branch.district_id)
            & (District.organization_id == Branch.organization_id),
        )
        .where(
            Branch.organization_id == ctx.organization_id,
            Branch.id.in_(ctx.branch_ids),
        )
        .order_by(Branch.name.asc())
    ).all()
    return [b.to_dict(district_name=d_name) for b, d_name in rows]


@accountant_bp.get("/dashboard")
@require_permission("accountant.dashboard.read", module="accountant")
def accountant_dashboard():
    ctx: AuthContext = g.auth
    org = db.session.execute(
        select(Organization).where(Organization.id == ctx.organization_id)
    ).scalar_one()
    sub = db.session.execute(
        select(Subscription).where(Subscription.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    branches = _accountant_authorized_branches(ctx)
    branch_uuids = [UUID(b["id"]) for b in branches]

    # Live Phase 5 financial KPIs strictly from authorized branches & posted records
    ar_invs = db.session.execute(
        select(CustomerInvoice).where(
            CustomerInvoice.organization_id == ctx.organization_id,
            CustomerInvoice.branch_id.in_(branch_uuids) if branch_uuids else false(),
            CustomerInvoice.status.in_(["unpaid", "partially_paid", "overdue"]),
        )
    ).scalars().all()
    ap_invs = db.session.execute(
        select(SupplierInvoice).where(
            SupplierInvoice.organization_id == ctx.organization_id,
            SupplierInvoice.branch_id.in_(branch_uuids) if branch_uuids else false(),
            SupplierInvoice.status.in_(["unpaid", "partially_paid", "overdue"]),
        )
    ).scalars().all()

    total_receivables = sum((q4(i.balance_due) for i in ar_invs), ZERO)
    total_payables = sum((q4(i.balance_due) for i in ap_invs), ZERO)
    outstanding_invoices = len(ar_invs) + len(ap_invs)
    overdue_invoices = sum(1 for i in ar_invs if effective_invoice_status(i.status, i.due_date, q4(i.balance_due)) == "overdue") + sum(
        1 for i in ap_invs if effective_invoice_status(i.status, i.due_date, q4(i.balance_due)) == "overdue"
    )

    cbas = db.session.execute(
        select(CashBankAccount).where(
            CashBankAccount.organization_id == ctx.organization_id,
            CashBankAccount.is_active.is_(True),
            CashBankAccount.branch_id.is_(None) | (CashBankAccount.branch_id.in_(branch_uuids) if branch_uuids else false()),
        )
    ).scalars().all()
    cash_balance = sum((q4(c.current_balance) for c in cbas if c.account_type == "cash"), ZERO)
    bank_balance = sum((q4(c.current_balance) for c in cbas if c.account_type == "bank"), ZERO)

    month_start = date.today().replace(day=1)
    month_aggs = _posted_account_aggregates(ctx, date_from=month_start, date_to=date.today(), include_opening=False)
    monthly_revenue = sum((q4(r["closing_balance"]) for r in month_aggs if r["category"] == "revenue"), ZERO)
    monthly_cogs = sum((q4(r["closing_balance"]) for r in month_aggs if r["category"] == "cogs"), ZERO)
    monthly_expenses = sum((q4(r["closing_balance"]) for r in month_aggs if r["category"] == "expenses"), ZERO)
    monthly_net_profit = q4(monthly_revenue - monthly_cogs - monthly_expenses)

    recent_jes = db.session.execute(
        select(JournalEntry)
        .where(
            JournalEntry.organization_id == ctx.organization_id,
            JournalEntry.branch_id.is_(None) | (JournalEntry.branch_id.in_(branch_uuids) if branch_uuids else false()),
        )
        .order_by(JournalEntry.entry_date.desc(), JournalEntry.created_at.desc())
        .limit(8)
    ).scalars().all()

    pending_journals = db.session.execute(
        select(func.count(JournalEntry.id)).where(
            JournalEntry.organization_id == ctx.organization_id,
            JournalEntry.status == "pending_approval",
            JournalEntry.branch_id.is_(None) | (JournalEntry.branch_id.in_(branch_uuids) if branch_uuids else false()),
        )
    ).scalar_one()
    pending_expenses = db.session.execute(
        select(func.count(Expense.id)).where(
            Expense.organization_id == ctx.organization_id,
            Expense.status.in_(["draft", "pending_approval"]),
            Expense.branch_id.in_(branch_uuids) if branch_uuids else false(),
        )
    ).scalar_one()
    pending_payrolls = db.session.execute(
        select(func.count(PayrollRun.id)).where(
            PayrollRun.organization_id == ctx.organization_id,
            PayrollRun.status == "pending_approval",
            PayrollRun.branch_id.in_(branch_uuids) if branch_uuids else false(),
        )
    ).scalar_one()

    branch_overview = []
    for b in branches:
        bid = UUID(b["id"])
        baggs = _posted_account_aggregates(ctx, date_from=month_start, date_to=date.today(), branch_id=bid, include_opening=False)
        brev = sum((q4(r["closing_balance"]) for r in baggs if r["category"] == "revenue"), ZERO)
        bexp = sum((q4(r["closing_balance"]) for r in baggs if r["category"] in ("cogs", "expenses")), ZERO)
        branch_overview.append({
            "branch_id": b["id"],
            "branch_name": b["name"],
            "branch_code": b["code"],
            "monthly_revenue": str(brev),
            "monthly_expenses": str(bexp),
            "monthly_net": str(q4(brev - bexp)),
            "receivables": str(sum((q4(i.balance_due) for i in ar_invs if i.branch_id == bid), ZERO)),
            "payables": str(sum((q4(i.balance_due) for i in ap_invs if i.branch_id == bid), ZERO)),
        })

    return jsonify(
        {
            "module": "accountant",
            "role": {"code": ctx.role_code, "name": ctx.role_name},
            "organization": {
                "id": str(org.id),
                "name": org.name,
                "legal_name": org.legal_name,
                "registration_number": org.registration_number,
                "tax_id": org.tax_id,
                "contact_email": org.contact_email,
                "contact_phone": org.contact_phone,
                "country": org.country,
                "currency": org.currency,
                "timezone": org.timezone,
                "status": org.status,
            },
            "subscription": {
                "plan_code": sub.plan_code,
                "status": sub.status,
            }
            if sub
            else None,
            "authorized_branches": branches,
            "metrics": {
                "authorized_branch_count": len(branches),
                "active_authorized_branches": sum(1 for b in branches if b["is_active"]),
                "total_receivables": str(total_receivables),
                "total_payables": str(total_payables),
                "outstanding_invoices": outstanding_invoices,
                "overdue_invoices": overdue_invoices,
                "cash_balance": str(cash_balance),
                "bank_balance": str(bank_balance),
                "monthly_revenue": str(monthly_revenue),
                "monthly_cogs": str(monthly_cogs),
                "monthly_expenses": str(monthly_expenses),
                "monthly_net_profit": str(monthly_net_profit),
                "pending_approvals": int(pending_journals) + int(pending_expenses) + int(pending_payrolls),
                "pending_journals": int(pending_journals),
                "pending_expenses": int(pending_expenses),
                "pending_payrolls": int(pending_payrolls),
            },
            "recent_journals": [j.to_dict() for j in recent_jes],
            "branch_financial_overview": branch_overview,
            "phase_notice": "Phase 5 Accounting, Finance & Payroll active. Operational modules remain read-only unless explicitly granted.",
        }
    ), 200


@accountant_bp.get("/organization")
@require_permission("accountant.org.read", module="accountant")
def accountant_organization():
    ctx: AuthContext = g.auth
    org = db.session.execute(
        select(Organization).where(Organization.id == ctx.organization_id)
    ).scalar_one()
    return jsonify({"organization": org.to_dict()}), 200


@accountant_bp.get("/branches")
@require_permission("accountant.branch.read", module="accountant")
def accountant_branches():
    ctx: AuthContext = g.auth
    return jsonify({"branches": _accountant_authorized_branches(ctx)}), 200


@accountant_bp.get("/branches/<uuid:branch_id>")
@require_permission("accountant.branch.read", module="accountant")
def accountant_branch_detail(branch_id: UUID):
    ctx: AuthContext = g.auth
    if branch_id not in ctx.branch_ids:
        return api_error(
            "BRANCH_NOT_AUTHORIZED",
            "You are not assigned to view this branch.",
            403,
        )
    row = db.session.execute(
        select(Branch, District.name)
        .join(
            District,
            (District.id == Branch.district_id)
            & (District.organization_id == Branch.organization_id),
        )
        .where(
            Branch.organization_id == ctx.organization_id,
            Branch.id == branch_id,
        )
    ).first()
    if row is None:
        return api_error("BRANCH_NOT_FOUND", "Branch not found.", 404)
    branch, district_name = row
    return jsonify({"branch": branch.to_dict(district_name=district_name)}), 200


@accountant_bp.get("/inventory")
@require_permission("accountant.inventory.view", module="accountant")
def accountant_inventory_readonly():
    """Optional read-only inventory balance visibility for Accountants when explicitly granted."""
    ctx: AuthContext = g.auth
    if not ctx.branch_ids:
        return jsonify({"balances": []}), 200
    rows = db.session.execute(
        select(InventoryBalance, InventoryProduct, Branch.name, Warehouse.name)
        .join(
            InventoryProduct,
            (InventoryProduct.id == InventoryBalance.product_id)
            & (InventoryProduct.organization_id == InventoryBalance.organization_id),
        )
        .join(
            Branch,
            (Branch.id == InventoryBalance.branch_id)
            & (Branch.organization_id == InventoryBalance.organization_id),
        )
        .join(
            Warehouse,
            (Warehouse.id == InventoryBalance.warehouse_id)
            & (Warehouse.organization_id == InventoryBalance.organization_id),
        )
        .where(
            InventoryBalance.organization_id == ctx.organization_id,
            InventoryBalance.branch_id.in_(ctx.branch_ids),
        )
        .order_by(InventoryProduct.name.asc())
    ).all()
    return jsonify(
        {
            "balances": [
                bal.to_dict(
                    product_name=prod.name,
                    product_sku=prod.sku,
                    product_type=prod.product_type,
                    reorder_level_kg=prod.reorder_level_kg,
                    branch_name=b_name,
                    warehouse_name=w_name,
                )
                for bal, prod, b_name, w_name in rows
            ]
        }
    ), 200


@accountant_bp.get("/production")
@require_permission("accountant.production.view", module="accountant")
def accountant_production_readonly():
    """Optional read-only production summary & verified cost view for Accountants when explicitly granted."""
    ctx: AuthContext = g.auth
    if not ctx.branch_ids:
        return jsonify({"batches": []}), 200
    rows = db.session.execute(
        select(ProductionBatch, InventoryProduct.name, Branch.name)
        .join(
            InventoryProduct,
            (InventoryProduct.id == ProductionBatch.finished_product_id)
            & (InventoryProduct.organization_id == ProductionBatch.organization_id),
        )
        .join(
            Branch,
            (Branch.id == ProductionBatch.branch_id)
            & (Branch.organization_id == ProductionBatch.organization_id),
        )
        .where(
            ProductionBatch.organization_id == ctx.organization_id,
            ProductionBatch.branch_id.in_(ctx.branch_ids),
        )
        .order_by(ProductionBatch.created_at.desc())
        .limit(200)
    ).all()
    return jsonify(
        {
            "batches": [
                {
                    **batch.to_dict(branch_name=b_name, finished_product_name=p_name),
                    "costs": compute_batch_costs(batch),
                }
                for batch, p_name, b_name in rows
            ]
        }
    ), 200


@accountant_bp.get("/suppliers")
@require_permission("accountant.parties.view", module="accountant")
def accountant_suppliers_readonly():
    ctx: AuthContext = g.auth
    stmt = select(Supplier).where(
        Supplier.organization_id == ctx.organization_id,
        Supplier.branch_id.is_(None) | Supplier.branch_id.in_(ctx.branch_ids),
    ).order_by(Supplier.company_name.asc())
    rows = db.session.execute(stmt).scalars().all()
    return jsonify({"suppliers": [s.to_dict() for s in rows]}), 200


@accountant_bp.get("/customers")
@require_permission("accountant.parties.view", module="accountant")
def accountant_customers_readonly():
    ctx: AuthContext = g.auth
    stmt = select(Customer).where(
        Customer.organization_id == ctx.organization_id,
        Customer.branch_id.is_(None) | Customer.branch_id.in_(ctx.branch_ids),
    ).order_by(Customer.business_name.asc())
    rows = db.session.execute(stmt).scalars().all()
    return jsonify({"customers": [c.to_dict() for c in rows]}), 200


@accountant_bp.get("/purchases")
@require_permission("accountant.purchases.view", module="accountant")
def accountant_purchases_readonly():
    ctx: AuthContext = g.auth
    if not ctx.branch_ids:
        return jsonify({"purchase_orders": [], "receipts": []}), 200
    pos = db.session.execute(
        select(PurchaseOrder)
        .where(
            PurchaseOrder.organization_id == ctx.organization_id,
            PurchaseOrder.branch_id.in_(ctx.branch_ids),
        )
        .order_by(PurchaseOrder.order_date.desc())
        .limit(200)
    ).scalars().all()
    receipts = db.session.execute(
        select(PurchaseReceipt)
        .where(
            PurchaseReceipt.organization_id == ctx.organization_id,
            PurchaseReceipt.branch_id.in_(ctx.branch_ids),
        )
        .order_by(PurchaseReceipt.receipt_date.desc())
        .limit(200)
    ).scalars().all()
    return jsonify(
        {
            "purchase_orders": _hydrate_pos(ctx, pos),
            "receipts": _hydrate_receipts(ctx, receipts),
        }
    ), 200


@accountant_bp.get("/sales")
@require_permission("accountant.sales.view", module="accountant")
def accountant_sales_readonly():
    ctx: AuthContext = g.auth
    if not ctx.branch_ids:
        return jsonify({"sales_orders": [], "dispatches": []}), 200
    sos = db.session.execute(
        select(SalesOrder)
        .where(
            SalesOrder.organization_id == ctx.organization_id,
            SalesOrder.branch_id.in_(ctx.branch_ids),
        )
        .order_by(SalesOrder.order_date.desc())
        .limit(200)
    ).scalars().all()
    dispatches = db.session.execute(
        select(SalesDispatch)
        .where(
            SalesDispatch.organization_id == ctx.organization_id,
            SalesDispatch.branch_id.in_(ctx.branch_ids),
        )
        .order_by(SalesDispatch.dispatch_date.desc())
        .limit(200)
    ).scalars().all()
    return jsonify(
        {
            "sales_orders": _hydrate_sos(ctx, sos),
            "dispatches": _hydrate_dispatches(ctx, dispatches),
        }
    ), 200


@accountant_bp.get("/commercial-reports/<string:report_type>")
@require_permission("accountant.commercial_reports.view", module="accountant")
def accountant_commercial_reports_readonly(report_type: str):
    ctx: AuthContext = g.auth
    rows, err = build_commercial_report(ctx, report_type)
    if err:
        return err
    if (request.args.get("format") or "json").lower() == "csv":
        return _csv_response(f"accountant-{report_type}.csv", rows)
    return jsonify({"report_type": report_type, "count": len(rows), "rows": rows}), 200
