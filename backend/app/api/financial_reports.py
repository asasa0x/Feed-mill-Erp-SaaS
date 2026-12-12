from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import false, func, select

from app.api.helpers import api_error, parse_uuid
from app.extensions import db
from app.models.accounting import (
    CashBankAccount,
    CashBankTransaction,
    ChartOfAccount,
    CustomerCreditNote,
    CustomerInvoice,
    CustomerPayment,
    Expense,
    ExpenseCategory,
    FiscalYear,
    JournalEntry,
    JournalEntryLine,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierPayment,
    TaxRate,
)
from app.models.commercial import Customer, Supplier
from app.models.entities import Branch
from app.security.rbac import AuthContext, require_any_permission
from app.services.accounting_service import ZERO, q4
from app.services.finance_service import effective_invoice_status
from app.services.inventory_service import InventoryError, ensure_branch_authorized
from app.services.pdf_service import generate_order_pdf

financial_reports_bp = Blueprint("financial_reports", __name__, url_prefix="/api/v1/finance/reports")

VALID_FINANCIAL_REPORTS = {
    "trial-balance",
    "general-ledger",
    "balance-sheet",
    "profit-and-loss",
    "cash-flow",
    "cash-book",
    "bank-book",
    "accounts-payable",
    "accounts-receivable",
    "supplier-ledger",
    "customer-ledger",
    "journal-register",
    "expense-summary",
    "revenue-summary",
    "branch-financial-summary",
    "account-transactions",
    "tax-summary",
    "outstanding-overdue",
}


def _safe_csv_cell(val) -> str:
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{s}"
    return s


def _csv_response(filename: str, rows: list[dict]) -> Response:
    buf = io.StringIO()
    if rows:
        fieldnames = list(rows[0].keys())
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: _safe_csv_cell(v) for k, v in r.items()})
    else:
        buf.write("message\nNo records found\n")
    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _pdf_response(filename: str, title: str, subtitle: str, rows: list[dict], summary: dict | None = None) -> Response:
    if rows:
        all_keys = [k for k in rows[0].keys() if not k.endswith("_id") and k != "id"]
        preferred = [
            "account_code", "account_name", "opening_balance", "period_debit", "period_credit", "closing_balance",
            "closing_debit", "closing_credit", "date", "journal_number", "invoice_number", "party", "supplier",
            "customer", "branch_name", "status", "total_amount", "paid_amount", "balance_due", "debit", "credit",
            "revenue", "cogs", "expenses", "net_profit",
        ]
        ordered = [k for k in preferred if k in all_keys] + [k for k in all_keys if k not in preferred]
        headers = ordered[:6]
    else:
        headers = ["Info"]
    table_rows = (
        [[str(r.get(h, ""))[:18] for h in headers] for r in rows[:38]]
        if rows
        else [["No posted records found for selected filters"]]
    )
    footer = []
    if summary:
        footer.append(" | ".join(f"{k}: {v}" for k, v in list(summary.items())[:5]))
    footer.append("Generated from Posted General Ledger — FeedMill ERP")
    pdf_bytes = generate_order_pdf(
        title=title,
        header_lines=[subtitle, f"Total Rows: {len(rows)}"],
        table_headers=[h.replace("_", " ").title()[:16] for h in headers],
        rows=table_rows,
        footer_lines=footer,
    )
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val)
    except ValueError:
        return None


def _resolve_date_bounds(ctx: AuthContext) -> tuple[date | None, date | None]:
    d_from = _parse_date(request.args.get("date_from"))
    d_to = _parse_date(request.args.get("date_to"))
    fy_id = request.args.get("fiscal_year_id")
    if fy_id:
        try:
            fy = db.session.execute(
                select(FiscalYear).where(FiscalYear.id == UUID(fy_id), FiscalYear.organization_id == ctx.organization_id)
            ).scalar_one_or_none()
            if fy:
                d_from = d_from or fy.start_date
                d_to = d_to or fy.end_date
        except ValueError:
            pass
    return d_from, d_to


def _posted_account_aggregates(
    ctx: AuthContext,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    branch_id: UUID | None = None,
    include_opening: bool = True,
) -> list[dict]:
    accounts = db.session.execute(
        select(ChartOfAccount)
        .where(ChartOfAccount.organization_id == ctx.organization_id)
        .order_by(ChartOfAccount.code.asc())
    ).scalars().all()

    filters = [
        JournalEntryLine.organization_id == ctx.organization_id,
        JournalEntry.status == "posted",
    ]
    if branch_id:
        filters.append(JournalEntryLine.branch_id == branch_id)
    elif ctx.scope_level == "branch":
        filters.append(JournalEntryLine.branch_id.is_(None) | JournalEntryLine.branch_id.in_(ctx.branch_ids))

    # Prior movement before date_from (for opening balance)
    prior_map: dict[UUID, tuple[Decimal, Decimal]] = {}
    if date_from and include_opening:
        prior_rows = db.session.execute(
            select(
                JournalEntryLine.account_id,
                func.coalesce(func.sum(JournalEntryLine.debit_amount), 0),
                func.coalesce(func.sum(JournalEntryLine.credit_amount), 0),
            )
            .join(JournalEntry, (JournalEntry.id == JournalEntryLine.journal_entry_id) & (JournalEntry.organization_id == JournalEntryLine.organization_id))
            .where(*filters, JournalEntry.entry_date < date_from)
            .group_by(JournalEntryLine.account_id)
        ).all()
        prior_map = {aid: (q4(d), q4(c)) for aid, d, c in prior_rows}

    period_filters = list(filters)
    if date_from:
        period_filters.append(JournalEntry.entry_date >= date_from)
    if date_to:
        period_filters.append(JournalEntry.entry_date <= date_to)

    period_rows = db.session.execute(
        select(
            JournalEntryLine.account_id,
            func.coalesce(func.sum(JournalEntryLine.debit_amount), 0),
            func.coalesce(func.sum(JournalEntryLine.credit_amount), 0),
        )
        .join(JournalEntry, (JournalEntry.id == JournalEntryLine.journal_entry_id) & (JournalEntry.organization_id == JournalEntryLine.organization_id))
        .where(*period_filters)
        .group_by(JournalEntryLine.account_id)
    ).all()
    period_map = {aid: (q4(d), q4(c)) for aid, d, c in period_rows}

    out = []
    for a in accounts:
        p_dr, p_cr = prior_map.get(a.id, (ZERO, ZERO))
        m_dr, m_cr = period_map.get(a.id, (ZERO, ZERO))
        open_dr = (q4(a.opening_balance) if (include_opening and a.opening_balance_type == "debit") else ZERO) + p_dr
        open_cr = (q4(a.opening_balance) if (include_opening and a.opening_balance_type == "credit") else ZERO) + p_cr
        tot_dr = q4(open_dr + m_dr)
        tot_cr = q4(open_cr + m_cr)
        if tot_dr == ZERO and tot_cr == ZERO and m_dr == ZERO and m_cr == ZERO:
            continue
        net_dr = q4(tot_dr - tot_cr) if tot_dr >= tot_cr else ZERO
        net_cr = q4(tot_cr - tot_dr) if tot_cr > tot_dr else ZERO
        normal_net = q4(tot_dr - tot_cr) if a.normal_balance == "debit" else q4(tot_cr - tot_dr)
        out.append({
            "account_id": str(a.id),
            "account_code": a.code,
            "account_name": a.name,
            "category": a.category,
            "normal_balance": a.normal_balance,
            "opening_balance": str(q4(open_dr - open_cr) if a.normal_balance == "debit" else q4(open_cr - open_dr)),
            "period_debit": str(m_dr),
            "period_credit": str(m_cr),
            "closing_debit": str(net_dr),
            "closing_credit": str(net_cr),
            "closing_balance": str(normal_net),
        })
    return out


def build_financial_report(ctx: AuthContext, report_type: str) -> tuple[dict | None, tuple | None]:
    if report_type not in VALID_FINANCIAL_REPORTS:
        return None, api_error("INVALID_REPORT_TYPE", f"Unsupported financial report '{report_type}'.", 400)

    d_from, d_to = _resolve_date_bounds(ctx)
    branch_str = request.args.get("branch_id")
    branch_id = None
    if branch_str:
        branch_id = parse_uuid(branch_str)
        if branch_id is None:
            return None, api_error("INVALID_UUID", "Invalid branch_id.", 400)
        try:
            ensure_branch_authorized(ctx, branch_id)
        except InventoryError as exc:
            return None, api_error(exc.code, exc.message, exc.status_code)
    account_str = request.args.get("account_id")
    account_id = parse_uuid(account_str) if account_str else None
    if account_str and account_id is None:
        return None, api_error("INVALID_UUID", "Invalid account_id.", 400)
    supplier_str = request.args.get("supplier_id")
    supplier_id = parse_uuid(supplier_str) if supplier_str else None
    if supplier_str and supplier_id is None:
        return None, api_error("INVALID_UUID", "Invalid supplier_id.", 400)
    customer_str = request.args.get("customer_id")
    customer_id = parse_uuid(customer_str) if customer_str else None
    if customer_str and customer_id is None:
        return None, api_error("INVALID_UUID", "Invalid customer_id.", 400)
    q = (request.args.get("q") or "").strip().lower()

    rows: list[dict] = []
    summary: dict = {}

    if report_type == "trial-balance":
        rows = _posted_account_aggregates(ctx, date_from=d_from, date_to=d_to, branch_id=branch_id, include_opening=True)
        tot_dr = sum((q4(r["closing_debit"]) for r in rows), ZERO)
        tot_cr = sum((q4(r["closing_credit"]) for r in rows), ZERO)
        summary = {"total_debit": str(tot_dr), "total_credit": str(tot_cr), "is_balanced": tot_dr == tot_cr}

    elif report_type == "general-ledger":
        rows = _posted_account_aggregates(ctx, date_from=d_from, date_to=d_to, branch_id=branch_id, include_opening=True)
        if account_id:
            rows = [r for r in rows if r["account_id"] == str(account_id)]
        summary = {
            "account_count": len(rows),
            "total_period_debit": str(sum((q4(r["period_debit"]) for r in rows), ZERO)),
            "total_period_credit": str(sum((q4(r["period_credit"]) for r in rows), ZERO)),
        }

    elif report_type == "profit-and-loss":
        all_rows = _posted_account_aggregates(ctx, date_from=d_from, date_to=d_to, branch_id=branch_id, include_opening=False)
        rows = [r for r in all_rows if r["category"] in ("revenue", "cogs", "expenses")]
        revenue = sum((q4(r["closing_balance"]) for r in rows if r["category"] == "revenue"), ZERO)
        cogs = sum((q4(r["closing_balance"]) for r in rows if r["category"] == "cogs"), ZERO)
        expenses = sum((q4(r["closing_balance"]) for r in rows if r["category"] == "expenses"), ZERO)
        gross_profit = q4(revenue - cogs)
        net_profit = q4(gross_profit - expenses)
        summary = {
            "total_revenue": str(revenue),
            "total_cogs": str(cogs),
            "gross_profit": str(gross_profit),
            "total_expenses": str(expenses),
            "net_profit": str(net_profit),
        }

    elif report_type == "balance-sheet":
        all_rows = _posted_account_aggregates(ctx, date_from=None, date_to=d_to, branch_id=branch_id, include_opening=True)
        bs_rows = [r for r in all_rows if r["category"] in ("assets", "liabilities", "equity")]
        # Current-period net earnings (unclosed P&L) flows into Equity so Assets == Liabilities + Equity
        rev = sum((q4(r["closing_balance"]) for r in all_rows if r["category"] == "revenue"), ZERO)
        cogs = sum((q4(r["closing_balance"]) for r in all_rows if r["category"] == "cogs"), ZERO)
        exp = sum((q4(r["closing_balance"]) for r in all_rows if r["category"] == "expenses"), ZERO)
        current_earnings = q4(rev - cogs - exp)
        rows = bs_rows
        if current_earnings != ZERO:
            rows.append({
                "account_id": "current_earnings",
                "account_code": "3999",
                "account_name": "Current Period Net Earnings (Unclosed)",
                "category": "equity",
                "normal_balance": "credit",
                "opening_balance": "0.0000",
                "period_debit": "0.0000",
                "period_credit": "0.0000",
                "closing_debit": "0.0000",
                "closing_credit": str(current_earnings if current_earnings > ZERO else ZERO),
                "closing_balance": str(current_earnings),
            })
        tot_assets = sum((q4(r["closing_balance"]) for r in rows if r["category"] == "assets"), ZERO)
        tot_liab = sum((q4(r["closing_balance"]) for r in rows if r["category"] == "liabilities"), ZERO)
        tot_eq = sum((q4(r["closing_balance"]) for r in rows if r["category"] == "equity"), ZERO)
        summary = {
            "total_assets": str(tot_assets),
            "total_liabilities": str(tot_liab),
            "total_equity": str(tot_eq),
            "liabilities_plus_equity": str(q4(tot_liab + tot_eq)),
            "is_balanced": tot_assets == q4(tot_liab + tot_eq),
        }

    elif report_type == "cash-flow":
        cbas = db.session.execute(select(CashBankAccount).where(CashBankAccount.organization_id == ctx.organization_id)).scalars().all()
        cb_gl_ids = {c.gl_account_id for c in cbas}
        filters = [
            JournalEntryLine.organization_id == ctx.organization_id,
            JournalEntry.status == "posted",
            JournalEntryLine.account_id.in_(cb_gl_ids) if cb_gl_ids else false(),
        ]
        if d_from:
            filters.append(JournalEntry.entry_date >= d_from)
        if d_to:
            filters.append(JournalEntry.entry_date <= d_to)
        if branch_id:
            filters.append(JournalEntryLine.branch_id == branch_id)
        elif ctx.scope_level == "branch":
            filters.append(JournalEntryLine.branch_id.is_(None) | JournalEntryLine.branch_id.in_(ctx.branch_ids))

        jrows = db.session.execute(
            select(JournalEntryLine, JournalEntry)
            .join(JournalEntry, (JournalEntry.id == JournalEntryLine.journal_entry_id) & (JournalEntry.organization_id == JournalEntryLine.organization_id))
            .where(*filters)
            .order_by(JournalEntry.entry_date.asc())
        ).all()
        inflows = ZERO
        outflows = ZERO
        for ln, je in jrows:
            dr = q4(ln.debit_amount)
            cr = q4(ln.credit_amount)
            inflows += dr
            outflows += cr
            rows.append({
                "date": je.entry_date.isoformat(),
                "journal_number": je.journal_number,
                "source_type": je.source_type,
                "description": ln.description or je.description,
                "cash_inflow": str(dr),
                "cash_outflow": str(cr),
                "net_cash_movement": str(q4(dr - cr)),
            })
        summary = {"total_inflows": str(inflows), "total_outflows": str(outflows), "net_cash_flow": str(q4(inflows - outflows))}

    elif report_type in ("cash-book", "bank-book"):
        want_type = "cash" if report_type == "cash-book" else "bank"
        cbas = db.session.execute(
            select(CashBankAccount).where(CashBankAccount.organization_id == ctx.organization_id, CashBankAccount.account_type == want_type)
        ).scalars().all()
        cba_map = {c.id: c for c in cbas}
        cba_ids = list(cba_map.keys())
        stmt = select(CashBankTransaction).where(
            CashBankTransaction.organization_id == ctx.organization_id,
            CashBankTransaction.cash_bank_account_id.in_(cba_ids) if cba_ids else false(),
            CashBankTransaction.status == "completed",
        )
        if d_from:
            stmt = stmt.where(CashBankTransaction.transaction_date >= d_from)
        if d_to:
            stmt = stmt.where(CashBankTransaction.transaction_date <= d_to)
        if branch_id:
            stmt = stmt.where(CashBankTransaction.branch_id == branch_id)
        elif ctx.scope_level == "branch":
            stmt = stmt.where(CashBankTransaction.branch_id.in_(ctx.branch_ids))
        txs = db.session.execute(stmt.order_by(CashBankTransaction.transaction_date.asc())).scalars().all()
        tot_in = ZERO
        tot_out = ZERO
        for t in txs:
            is_in = t.transaction_type in ("cash_receipt", "bank_receipt")
            amt = q4(t.amount)
            if is_in:
                tot_in += amt
            else:
                tot_out += amt
            rows.append({
                "date": t.transaction_date.isoformat(),
                "transaction_number": t.transaction_number,
                "account": cba_map[t.cash_bank_account_id].name,
                "type": t.transaction_type,
                "payment_method": t.payment_method,
                "reference": t.reference_number or t.cheque_number or "",
                "receipt": str(amt if is_in else ZERO),
                "payment": str(amt if not is_in else ZERO),
                "reconciled": "Yes" if t.is_reconciled else "No",
            })
        summary = {
            "opening_balance": str(sum((q4(c.opening_balance) for c in cbas), ZERO)),
            "total_receipts": str(tot_in),
            "total_payments": str(tot_out),
            "closing_balance": str(sum((q4(c.current_balance) for c in cbas), ZERO)),
        }

    elif report_type == "accounts-payable":
        stmt = select(SupplierInvoice).where(SupplierInvoice.organization_id == ctx.organization_id, SupplierInvoice.status != "cancelled")
        if d_from:
            stmt = stmt.where(SupplierInvoice.invoice_date >= d_from)
        if d_to:
            stmt = stmt.where(SupplierInvoice.invoice_date <= d_to)
        if branch_id:
            stmt = stmt.where(SupplierInvoice.branch_id == branch_id)
        elif ctx.scope_level == "branch":
            stmt = stmt.where(SupplierInvoice.branch_id.in_(ctx.branch_ids))
        if supplier_id:
            stmt = stmt.where(SupplierInvoice.supplier_id == supplier_id)
        invs = db.session.execute(stmt.order_by(SupplierInvoice.due_date.asc())).scalars().all()
        sup_map = {s.id: s.company_name for s in db.session.execute(select(Supplier).where(Supplier.organization_id == ctx.organization_id)).scalars().all()}
        for i in invs:
            eff = effective_invoice_status(i.status, i.due_date, q4(i.balance_due))
            rows.append({
                "invoice_number": i.invoice_number,
                "supplier": sup_map.get(i.supplier_id, ""),
                "invoice_date": i.invoice_date.isoformat(),
                "due_date": i.due_date.isoformat(),
                "total_amount": str(q4(i.total_amount)),
                "paid_amount": str(q4(i.paid_amount)),
                "balance_due": str(q4(i.balance_due)),
                "status": eff,
            })
        summary = {"total_invoiced": str(sum((q4(r["total_amount"]) for r in rows), ZERO)), "total_payable": str(sum((q4(r["balance_due"]) for r in rows), ZERO))}

    elif report_type == "accounts-receivable":
        stmt = select(CustomerInvoice).where(CustomerInvoice.organization_id == ctx.organization_id, CustomerInvoice.status != "cancelled")
        if d_from:
            stmt = stmt.where(CustomerInvoice.invoice_date >= d_from)
        if d_to:
            stmt = stmt.where(CustomerInvoice.invoice_date <= d_to)
        if branch_id:
            stmt = stmt.where(CustomerInvoice.branch_id == branch_id)
        elif ctx.scope_level == "branch":
            stmt = stmt.where(CustomerInvoice.branch_id.in_(ctx.branch_ids))
        if customer_id:
            stmt = stmt.where(CustomerInvoice.customer_id == customer_id)
        invs = db.session.execute(stmt.order_by(CustomerInvoice.due_date.asc())).scalars().all()
        cust_map = {c.id: c.business_name for c in db.session.execute(select(Customer).where(Customer.organization_id == ctx.organization_id)).scalars().all()}
        for i in invs:
            eff = effective_invoice_status(i.status, i.due_date, q4(i.balance_due))
            rows.append({
                "invoice_number": i.invoice_number,
                "customer": cust_map.get(i.customer_id, ""),
                "invoice_date": i.invoice_date.isoformat(),
                "due_date": i.due_date.isoformat(),
                "total_amount": str(q4(i.total_amount)),
                "paid_amount": str(q4(i.paid_amount)),
                "balance_due": str(q4(i.balance_due)),
                "status": eff,
            })
        summary = {"total_invoiced": str(sum((q4(r["total_amount"]) for r in rows), ZERO)), "total_receivable": str(sum((q4(r["balance_due"]) for r in rows), ZERO))}

    elif report_type in ("supplier-ledger", "customer-ledger"):
        ptype = "supplier" if report_type == "supplier-ledger" else "customer"
        party_id = supplier_id if ptype == "supplier" else customer_id
        filters = [
            JournalEntryLine.organization_id == ctx.organization_id,
            JournalEntry.status == "posted",
            JournalEntryLine.party_type == ptype,
        ]
        if party_id:
            filters.append(JournalEntryLine.party_id == party_id)
        if d_from:
            filters.append(JournalEntry.entry_date >= d_from)
        if d_to:
            filters.append(JournalEntry.entry_date <= d_to)
        if branch_id:
            filters.append(JournalEntryLine.branch_id == branch_id)
        elif ctx.scope_level == "branch":
            filters.append(JournalEntryLine.branch_id.is_(None) | JournalEntryLine.branch_id.in_(ctx.branch_ids))

        jrows = db.session.execute(
            select(JournalEntryLine, JournalEntry, ChartOfAccount)
            .join(JournalEntry, (JournalEntry.id == JournalEntryLine.journal_entry_id) & (JournalEntry.organization_id == JournalEntryLine.organization_id))
            .join(ChartOfAccount, (ChartOfAccount.id == JournalEntryLine.account_id) & (ChartOfAccount.organization_id == JournalEntryLine.organization_id))
            .where(*filters)
            .order_by(JournalEntry.entry_date.asc(), JournalEntry.created_at.asc())
        ).all()
        party_names = (
            {s.id: s.company_name for s in db.session.execute(select(Supplier).where(Supplier.organization_id == ctx.organization_id)).scalars().all()}
            if ptype == "supplier"
            else {c.id: c.business_name for c in db.session.execute(select(Customer).where(Customer.organization_id == ctx.organization_id)).scalars().all()}
        )
        for ln, je, acc in jrows:
            rows.append({
                "date": je.entry_date.isoformat(),
                "party": party_names.get(ln.party_id, ""),
                "journal_number": je.journal_number,
                "account": f"{acc.code} - {acc.name}",
                "description": ln.description or je.description,
                "debit": str(q4(ln.debit_amount)),
                "credit": str(q4(ln.credit_amount)),
            })
        summary = {"total_debit": str(sum((q4(r["debit"]) for r in rows), ZERO)), "total_credit": str(sum((q4(r["credit"]) for r in rows), ZERO))}

    elif report_type == "journal-register":
        stmt = select(JournalEntry).where(JournalEntry.organization_id == ctx.organization_id)
        if d_from:
            stmt = stmt.where(JournalEntry.entry_date >= d_from)
        if d_to:
            stmt = stmt.where(JournalEntry.entry_date <= d_to)
        if branch_id:
            stmt = stmt.where(JournalEntry.branch_id == branch_id)
        elif ctx.scope_level == "branch":
            stmt = stmt.where(JournalEntry.branch_id.is_(None) | JournalEntry.branch_id.in_(ctx.branch_ids))
        jes = db.session.execute(stmt.order_by(JournalEntry.entry_date.desc())).scalars().all()
        for j in jes:
            rows.append({
                "journal_number": j.journal_number,
                "entry_date": j.entry_date.isoformat(),
                "source_type": j.source_type,
                "reference": j.reference_number or "",
                "description": j.description,
                "total_debit": str(q4(j.total_debit)),
                "total_credit": str(q4(j.total_credit)),
                "status": j.status,
            })
        summary = {"journal_count": len(rows), "posted_count": sum(1 for r in rows if r["status"] == "posted")}

    elif report_type == "expense-summary":
        all_rows = _posted_account_aggregates(ctx, date_from=d_from, date_to=d_to, branch_id=branch_id, include_opening=False)
        rows = [r for r in all_rows if r["category"] == "expenses"]
        summary = {"total_expenses": str(sum((q4(r["closing_balance"]) for r in rows), ZERO))}

    elif report_type == "revenue-summary":
        all_rows = _posted_account_aggregates(ctx, date_from=d_from, date_to=d_to, branch_id=branch_id, include_opening=False)
        rows = [r for r in all_rows if r["category"] == "revenue"]
        summary = {"total_revenue": str(sum((q4(r["closing_balance"]) for r in rows), ZERO))}

    elif report_type == "branch-financial-summary":
        b_stmt = select(Branch).where(Branch.organization_id == ctx.organization_id)
        if branch_id:
            b_stmt = b_stmt.where(Branch.id == branch_id)
        elif ctx.scope_level == "district" and ctx.district_id:
            b_stmt = b_stmt.where(Branch.district_id == ctx.district_id)
        elif ctx.scope_level == "branch":
            b_stmt = b_stmt.where(Branch.id.in_(ctx.branch_ids))
        branches = db.session.execute(b_stmt.order_by(Branch.name.asc())).scalars().all()
        for b in branches:
            aggs = _posted_account_aggregates(ctx, date_from=d_from, date_to=d_to, branch_id=b.id, include_opening=False)
            rev = sum((q4(r["closing_balance"]) for r in aggs if r["category"] == "revenue"), ZERO)
            cogs = sum((q4(r["closing_balance"]) for r in aggs if r["category"] == "cogs"), ZERO)
            exp = sum((q4(r["closing_balance"]) for r in aggs if r["category"] == "expenses"), ZERO)
            rows.append({
                "branch_code": b.code,
                "branch_name": b.name,
                "revenue": str(rev),
                "cogs": str(cogs),
                "expenses": str(exp),
                "net_profit": str(q4(rev - cogs - exp)),
            })
        summary = {"branch_count": len(rows), "total_net_profit": str(sum((q4(r["net_profit"]) for r in rows), ZERO))}

    elif report_type == "account-transactions":
        filters = [JournalEntryLine.organization_id == ctx.organization_id, JournalEntry.status == "posted"]
        if account_id:
            filters.append(JournalEntryLine.account_id == account_id)
        if d_from:
            filters.append(JournalEntry.entry_date >= d_from)
        if d_to:
            filters.append(JournalEntry.entry_date <= d_to)
        if branch_id:
            filters.append(JournalEntryLine.branch_id == branch_id)
        elif ctx.scope_level == "branch":
            filters.append(JournalEntryLine.branch_id.is_(None) | JournalEntryLine.branch_id.in_(ctx.branch_ids))
        jrows = db.session.execute(
            select(JournalEntryLine, JournalEntry, ChartOfAccount)
            .join(JournalEntry, (JournalEntry.id == JournalEntryLine.journal_entry_id) & (JournalEntry.organization_id == JournalEntryLine.organization_id))
            .join(ChartOfAccount, (ChartOfAccount.id == JournalEntryLine.account_id) & (ChartOfAccount.organization_id == JournalEntryLine.organization_id))
            .where(*filters)
            .order_by(JournalEntry.entry_date.desc(), JournalEntry.created_at.desc())
            .limit(300)
        ).all()
        for ln, je, acc in jrows:
            rows.append({
                "date": je.entry_date.isoformat(),
                "journal_number": je.journal_number,
                "account_code": acc.code,
                "account_name": acc.name,
                "description": ln.description or je.description,
                "debit": str(q4(ln.debit_amount)),
                "credit": str(q4(ln.credit_amount)),
            })
        summary = {"transaction_count": len(rows)}

    elif report_type == "tax-summary":
        trs = db.session.execute(select(TaxRate).where(TaxRate.organization_id == ctx.organization_id)).scalars().all()
        tr_map = {t.id: t for t in trs}
        filters = [
            JournalEntryLine.organization_id == ctx.organization_id,
            JournalEntry.status == "posted",
            JournalEntryLine.tax_rate_id.is_not(None),
        ]
        if d_from:
            filters.append(JournalEntry.entry_date >= d_from)
        if d_to:
            filters.append(JournalEntry.entry_date <= d_to)
        if branch_id:
            filters.append(JournalEntryLine.branch_id == branch_id)
        elif ctx.scope_level == "branch":
            filters.append(JournalEntryLine.branch_id.is_(None) | JournalEntryLine.branch_id.in_(ctx.branch_ids))
        trows = db.session.execute(
            select(
                JournalEntryLine.tax_rate_id,
                func.coalesce(func.sum(JournalEntryLine.debit_amount), 0),
                func.coalesce(func.sum(JournalEntryLine.credit_amount), 0),
            )
            .join(JournalEntry, (JournalEntry.id == JournalEntryLine.journal_entry_id) & (JournalEntry.organization_id == JournalEntryLine.organization_id))
            .where(*filters)
            .group_by(JournalEntryLine.tax_rate_id)
        ).all()
        for tid, dr, cr in trows:
            tr = tr_map.get(tid)
            input_tax = q4(dr)
            output_tax = q4(cr)
            rows.append({
                "tax_code": tr.code if tr else "",
                "tax_name": tr.name if tr else "Unknown",
                "tax_type": tr.tax_type if tr else "",
                "rate_percent": str(q4(tr.rate_percent)) if tr else "0",
                "input_tax": str(input_tax),
                "output_tax": str(output_tax),
                "net_tax_payable": str(q4(output_tax - input_tax)),
            })
        summary = {"total_net_tax_payable": str(sum((q4(r["net_tax_payable"]) for r in rows), ZERO))}

    elif report_type == "outstanding-overdue":
        sup_map = {s.id: s.company_name for s in db.session.execute(select(Supplier).where(Supplier.organization_id == ctx.organization_id)).scalars().all()}
        cust_map = {c.id: c.business_name for c in db.session.execute(select(Customer).where(Customer.organization_id == ctx.organization_id)).scalars().all()}
        ap_stmt = select(SupplierInvoice).where(SupplierInvoice.organization_id == ctx.organization_id, SupplierInvoice.balance_due > 0, SupplierInvoice.status.in_(["unpaid", "partially_paid", "overdue"]))
        ar_stmt = select(CustomerInvoice).where(CustomerInvoice.organization_id == ctx.organization_id, CustomerInvoice.balance_due > 0, CustomerInvoice.status.in_(["unpaid", "partially_paid", "overdue"]))
        if branch_id:
            ap_stmt = ap_stmt.where(SupplierInvoice.branch_id == branch_id)
            ar_stmt = ar_stmt.where(CustomerInvoice.branch_id == branch_id)
        elif ctx.scope_level == "branch":
            ap_stmt = ap_stmt.where(SupplierInvoice.branch_id.in_(ctx.branch_ids))
            ar_stmt = ar_stmt.where(CustomerInvoice.branch_id.in_(ctx.branch_ids))
        for i in db.session.execute(ap_stmt).scalars().all():
            eff = effective_invoice_status(i.status, i.due_date, q4(i.balance_due))
            rows.append({"ledger": "AP", "invoice_number": i.invoice_number, "party": sup_map.get(i.supplier_id, ""), "due_date": i.due_date.isoformat(), "balance_due": str(q4(i.balance_due)), "status": eff, "overdue_days": max(0, (date.today() - i.due_date).days)})
        for i in db.session.execute(ar_stmt).scalars().all():
            eff = effective_invoice_status(i.status, i.due_date, q4(i.balance_due))
            rows.append({"ledger": "AR", "invoice_number": i.invoice_number, "party": cust_map.get(i.customer_id, ""), "due_date": i.due_date.isoformat(), "balance_due": str(q4(i.balance_due)), "status": eff, "overdue_days": max(0, (date.today() - i.due_date).days)})
        rows.sort(key=lambda r: r["due_date"])
        summary = {
            "total_ap_outstanding": str(sum((q4(r["balance_due"]) for r in rows if r["ledger"] == "AP"), ZERO)),
            "total_ar_outstanding": str(sum((q4(r["balance_due"]) for r in rows if r["ledger"] == "AR"), ZERO)),
            "overdue_count": sum(1 for r in rows if r["status"] == "overdue"),
        }

    if q:
        rows = [r for r in rows if any(q in str(v).lower() for v in r.values())]

    return {"report_type": report_type, "count": len(rows), "summary": summary, "rows": rows}, None


@financial_reports_bp.get("/<string:report_type>")
@require_any_permission("finance.reports.view", "accountant.reports.view")
def get_financial_report(report_type: str):
    ctx: AuthContext = g.auth
    result, err = build_financial_report(ctx, report_type)
    if err:
        return err

    fmt = (request.args.get("format") or "json").strip().lower()
    if fmt == "csv":
        return _csv_response(f"{report_type}.csv", result["rows"])
    if fmt == "pdf":
        title = report_type.replace("-", " ").upper()
        subtitle = f"Date From: {request.args.get('date_from') or 'Start'}  |  Date To: {request.args.get('date_to') or 'Today'}"
        return _pdf_response(f"{report_type}.pdf", title, subtitle, result["rows"], result.get("summary"))

    # Pagination for JSON
    page = max(1, int(request.args.get("page") or 1))
    page_size = min(200, max(1, int(request.args.get("page_size") or 100)))
    start = (page - 1) * page_size
    paged = result["rows"][start : start + page_size]
    return jsonify({**result, "page": page, "page_size": page_size, "rows": paged}), 200
