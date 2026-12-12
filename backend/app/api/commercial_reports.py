from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
from uuid import UUID

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import select

from app.api.helpers import api_error
from app.extensions import db
from app.models.commercial import (
    Customer,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    SalesDispatch,
    SalesDispatchItem,
    SalesOrder,
    SalesOrderItem,
    Supplier,
)
from app.models.entities import Branch
from app.models.inventory import InventoryProduct, Warehouse
from app.security.rbac import AuthContext, require_permission
from app.services.inventory_service import ZERO, q4

commercial_reports_bp = Blueprint(
    "commercial_reports", __name__, url_prefix="/api/v1/commercial"
)

ALL_COMMERCIAL_REPORT_TYPES = {
    "purchase-summary",
    "purchase-order-details",
    "supplier-wise-purchases",
    "purchase-receiving",
    "pending-purchase-orders",
    "partial-receiving",
    "sales-summary",
    "customer-wise-sales",
    "product-wise-sales",
    "sales-order-details",
    "pending-sales-orders",
    "sales-dispatch",
    "purchase-vs-sales-quantity",
    "branch-wise-purchase-sales",
    "date-wise-purchase-sales",
}


def _scope_branch_clause(ctx: AuthContext, branch_col):
    if ctx.scope_level == "organization":
        return None
    if ctx.scope_level == "district" and ctx.district_id:
        subq = select(Branch.id).where(
            Branch.organization_id == ctx.organization_id,
            Branch.district_id == ctx.district_id,
        )
        return branch_col.in_(subq)
    if ctx.branch_ids:
        return branch_col.in_(ctx.branch_ids)
    return branch_col.is_(None)


def _safe_csv_cell(val) -> str:
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _csv_response(filename: str, rows: list[dict]) -> Response:
    buf = io.StringIO()
    if rows:
        headers = list(rows[0].keys())
        writer = csv.writer(buf)
        writer.writerow(headers)
        for r in rows:
            writer.writerow([_safe_csv_cell(r.get(h)) for h in headers])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def build_commercial_report(ctx: AuthContext, report_type: str):
    if report_type not in ALL_COMMERCIAL_REPORT_TYPES:
        return None, api_error("UNKNOWN_REPORT", f"Unknown commercial report '{report_type}'.", 404)

    branch_id = request.args.get("branch_id")
    supplier_id = request.args.get("supplier_id")
    customer_id = request.args.get("customer_id")
    product_id = request.args.get("product_id")
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")
    search = (request.args.get("search") or "").strip().lower()

    # Load scoped POs
    po_stmt = select(PurchaseOrder).where(PurchaseOrder.organization_id == ctx.organization_id)
    p_clause = _scope_branch_clause(ctx, PurchaseOrder.branch_id)
    if p_clause is not None:
        po_stmt = po_stmt.where(p_clause)
    if branch_id:
        try:
            po_stmt = po_stmt.where(PurchaseOrder.branch_id == UUID(branch_id))
        except ValueError:
            return None, api_error("INVALID_UUID", "Invalid branch_id.", 400)
    if supplier_id:
        try:
            po_stmt = po_stmt.where(PurchaseOrder.supplier_id == UUID(supplier_id))
        except ValueError:
            return None, api_error("INVALID_UUID", "Invalid supplier_id.", 400)
    if date_from:
        po_stmt = po_stmt.where(PurchaseOrder.order_date >= date_from)
    if date_to:
        po_stmt = po_stmt.where(PurchaseOrder.order_date <= date_to)
    pos = db.session.execute(po_stmt.order_by(PurchaseOrder.order_date.desc())).scalars().all()
    po_by_id = {p.id: p for p in pos}

    # Load scoped SOs
    so_stmt = select(SalesOrder).where(SalesOrder.organization_id == ctx.organization_id)
    s_clause = _scope_branch_clause(ctx, SalesOrder.branch_id)
    if s_clause is not None:
        so_stmt = so_stmt.where(s_clause)
    if branch_id:
        so_stmt = so_stmt.where(SalesOrder.branch_id == UUID(branch_id))
    if customer_id:
        try:
            so_stmt = so_stmt.where(SalesOrder.customer_id == UUID(customer_id))
        except ValueError:
            return None, api_error("INVALID_UUID", "Invalid customer_id.", 400)
    if date_from:
        so_stmt = so_stmt.where(SalesOrder.order_date >= date_from)
    if date_to:
        so_stmt = so_stmt.where(SalesOrder.order_date <= date_to)
    sos = db.session.execute(so_stmt.order_by(SalesOrder.order_date.desc())).scalars().all()
    so_by_id = {s.id: s for s in sos}

    branches = {
        b.id: b.name
        for b in db.session.execute(
            select(Branch).where(Branch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    suppliers = {
        s.id: s.company_name
        for s in db.session.execute(
            select(Supplier).where(Supplier.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    customers = {
        c.id: c.business_name
        for c in db.session.execute(
            select(Customer).where(Customer.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    warehouses = {
        w.id: w.name
        for w in db.session.execute(
            select(Warehouse).where(Warehouse.organization_id == ctx.organization_id)
        ).scalars().all()
    }

    po_items = (
        db.session.execute(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.organization_id == ctx.organization_id,
                PurchaseOrderItem.purchase_order_id.in_(list(po_by_id.keys())),
            )
        ).scalars().all()
        if po_by_id
        else []
    )
    so_items = (
        db.session.execute(
            select(SalesOrderItem).where(
                SalesOrderItem.organization_id == ctx.organization_id,
                SalesOrderItem.sales_order_id.in_(list(so_by_id.keys())),
            )
        ).scalars().all()
        if so_by_id
        else []
    )
    if product_id:
        try:
            pid_u = UUID(product_id)
        except ValueError:
            return None, api_error("INVALID_UUID", "Invalid product_id.", 400)
        po_items = [i for i in po_items if i.product_id == pid_u]
        so_items = [i for i in so_items if i.product_id == pid_u]

    rows: list[dict] = []

    if report_type == "purchase-summary":
        active_pos = [p for p in pos if p.status != "cancelled"]
        ordered_kg = q4(sum((q4(i.ordered_kg) for i in po_items if po_by_id[i.purchase_order_id].status != "cancelled"), ZERO))
        received_kg = q4(sum((q4(i.received_kg) for i in po_items if po_by_id[i.purchase_order_id].status != "cancelled"), ZERO))
        rows = [
            {
                "total_orders": len(active_pos),
                "approved_or_open_orders": sum(1 for p in active_pos if p.status in ("approved", "partially_received")),
                "fully_received_orders": sum(1 for p in active_pos if p.status == "received"),
                "total_ordered_kg": str(ordered_kg),
                "total_received_kg": str(received_kg),
                "total_purchase_amount": str(q4(sum((q4(p.total_amount) for p in active_pos), ZERO))),
            }
        ]

    elif report_type == "purchase-order-details":
        for it in po_items:
            po = po_by_id[it.purchase_order_id]
            pn, ps = prods.get(it.product_id, ("Unknown", ""))
            rows.append(
                {
                    "po_number": po.po_number,
                    "order_date": po.order_date.isoformat(),
                    "branch_name": branches.get(po.branch_id),
                    "supplier_name": suppliers.get(po.supplier_id),
                    "status": po.status,
                    "product_name": pn,
                    "product_sku": ps,
                    "ordered_kg": str(q4(it.ordered_kg)),
                    "received_kg": str(q4(it.received_kg)),
                    "remaining_kg": str(q4(max(ZERO, q4(it.ordered_kg) - q4(it.received_kg)))),
                    "unit_price_per_kg": str(q4(it.unit_price_per_kg)),
                    "line_total": str(q4(it.line_total)),
                }
            )

    elif report_type == "supplier-wise-purchases":
        agg: dict[UUID, dict] = {}
        for po in pos:
            if po.status == "cancelled":
                continue
            e = agg.setdefault(
                po.supplier_id,
                {"supplier_name": suppliers.get(po.supplier_id, "Unknown"), "order_count": 0, "ordered_kg": ZERO, "received_kg": ZERO, "total_amount": ZERO},
            )
            e["order_count"] += 1
            e["total_amount"] = q4(e["total_amount"] + q4(po.total_amount))
        for it in po_items:
            po = po_by_id[it.purchase_order_id]
            if po.status == "cancelled" or po.supplier_id not in agg:
                continue
            agg[po.supplier_id]["ordered_kg"] = q4(agg[po.supplier_id]["ordered_kg"] + q4(it.ordered_kg))
            agg[po.supplier_id]["received_kg"] = q4(agg[po.supplier_id]["received_kg"] + q4(it.received_kg))
        rows = [
            {**v, "ordered_kg": str(v["ordered_kg"]), "received_kg": str(v["received_kg"]), "total_amount": str(v["total_amount"])}
            for v in agg.values()
        ]

    elif report_type == "purchase-receiving":
        rc_stmt = select(PurchaseReceipt).where(PurchaseReceipt.organization_id == ctx.organization_id)
        if p_clause is not None:
            rc_stmt = rc_stmt.where(_scope_branch_clause(ctx, PurchaseReceipt.branch_id))
        if branch_id:
            rc_stmt = rc_stmt.where(PurchaseReceipt.branch_id == UUID(branch_id))
        if supplier_id:
            rc_stmt = rc_stmt.where(PurchaseReceipt.supplier_id == UUID(supplier_id))
        if date_from:
            rc_stmt = rc_stmt.where(PurchaseReceipt.receipt_date >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00"))
        if date_to:
            rc_stmt = rc_stmt.where(PurchaseReceipt.receipt_date <= datetime.fromisoformat(f"{date_to}T23:59:59.999999+00:00"))
        receipts = db.session.execute(rc_stmt.order_by(PurchaseReceipt.receipt_date.desc())).scalars().all()
        missing_po_ids = {r.purchase_order_id for r in receipts if r.purchase_order_id not in po_by_id}
        if missing_po_ids:
            extra_pos = db.session.execute(
                select(PurchaseOrder).where(PurchaseOrder.organization_id == ctx.organization_id, PurchaseOrder.id.in_(missing_po_ids))
            ).scalars().all()
            for ep in extra_pos:
                po_by_id[ep.id] = ep
        for r in receipts:
            po = po_by_id.get(r.purchase_order_id)
            rows.append(
                {
                    "receipt_number": r.receipt_number,
                    "receipt_date": r.receipt_date.isoformat()[:10] if r.receipt_date else "",
                    "po_number": po.po_number if po else str(r.purchase_order_id),
                    "branch_name": branches.get(r.branch_id),
                    "warehouse_name": warehouses.get(r.warehouse_id),
                    "supplier_name": suppliers.get(r.supplier_id),
                    "total_received_kg": str(q4(r.total_received_kg)),
                    "total_rejected_kg": str(q4(r.total_rejected_kg)),
                }
            )

    elif report_type == "pending-purchase-orders":
        for po in pos:
            if po.status in ("draft", "pending_approval", "approved", "partially_received"):
                rows.append(
                    {
                        "po_number": po.po_number,
                        "order_date": po.order_date.isoformat(),
                        "expected_delivery_date": po.expected_delivery_date.isoformat() if po.expected_delivery_date else "",
                        "branch_name": branches.get(po.branch_id),
                        "supplier_name": suppliers.get(po.supplier_id),
                        "status": po.status,
                        "total_amount": str(q4(po.total_amount)),
                    }
                )

    elif report_type == "partial-receiving":
        for po in pos:
            if po.status == "partially_received":
                its = [i for i in po_items if i.purchase_order_id == po.id]
                ord_kg = q4(sum((q4(i.ordered_kg) for i in its), ZERO))
                rec_kg = q4(sum((q4(i.received_kg) for i in its), ZERO))
                rows.append(
                    {
                        "po_number": po.po_number,
                        "branch_name": branches.get(po.branch_id),
                        "supplier_name": suppliers.get(po.supplier_id),
                        "ordered_kg": str(ord_kg),
                        "received_kg": str(rec_kg),
                        "remaining_kg": str(q4(max(ZERO, ord_kg - rec_kg))),
                    }
                )

    elif report_type == "sales-summary":
        active_sos = [s for s in sos if s.status != "cancelled"]
        ordered_kg = q4(sum((q4(i.ordered_kg) for i in so_items if so_by_id[i.sales_order_id].status != "cancelled"), ZERO))
        dispatched_kg = q4(sum((q4(i.dispatched_kg) for i in so_items if so_by_id[i.sales_order_id].status != "cancelled"), ZERO))
        rows = [
            {
                "total_orders": len(active_sos),
                "confirmed_or_open_orders": sum(1 for s in active_sos if s.status in ("confirmed", "partially_fulfilled")),
                "fulfilled_orders": sum(1 for s in active_sos if s.status == "fulfilled"),
                "total_ordered_kg": str(ordered_kg),
                "total_dispatched_kg": str(dispatched_kg),
                "total_sales_amount": str(q4(sum((q4(s.total_amount) for s in active_sos), ZERO))),
            }
        ]

    elif report_type == "customer-wise-sales":
        agg_c: dict[UUID, dict] = {}
        for so in sos:
            if so.status == "cancelled":
                continue
            e = agg_c.setdefault(
                so.customer_id,
                {"customer_name": customers.get(so.customer_id, "Unknown"), "order_count": 0, "ordered_kg": ZERO, "dispatched_kg": ZERO, "total_amount": ZERO},
            )
            e["order_count"] += 1
            e["total_amount"] = q4(e["total_amount"] + q4(so.total_amount))
        for it in so_items:
            so = so_by_id[it.sales_order_id]
            if so.status == "cancelled" or so.customer_id not in agg_c:
                continue
            agg_c[so.customer_id]["ordered_kg"] = q4(agg_c[so.customer_id]["ordered_kg"] + q4(it.ordered_kg))
            agg_c[so.customer_id]["dispatched_kg"] = q4(agg_c[so.customer_id]["dispatched_kg"] + q4(it.dispatched_kg))
        rows = [
            {**v, "ordered_kg": str(v["ordered_kg"]), "dispatched_kg": str(v["dispatched_kg"]), "total_amount": str(v["total_amount"])}
            for v in agg_c.values()
        ]

    elif report_type == "product-wise-sales":
        agg_p: dict[UUID, dict] = {}
        for it in so_items:
            so = so_by_id[it.sales_order_id]
            if so.status == "cancelled":
                continue
            pn, ps = prods.get(it.product_id, ("Unknown", ""))
            e = agg_p.setdefault(
                it.product_id,
                {"product_name": pn, "product_sku": ps, "ordered_kg": ZERO, "dispatched_kg": ZERO, "sales_amount": ZERO},
            )
            e["ordered_kg"] = q4(e["ordered_kg"] + q4(it.ordered_kg))
            e["dispatched_kg"] = q4(e["dispatched_kg"] + q4(it.dispatched_kg))
            e["sales_amount"] = q4(e["sales_amount"] + q4(it.line_total))
        rows = [
            {**v, "ordered_kg": str(v["ordered_kg"]), "dispatched_kg": str(v["dispatched_kg"]), "sales_amount": str(v["sales_amount"])}
            for v in agg_p.values()
        ]

    elif report_type == "sales-order-details":
        for it in so_items:
            so = so_by_id[it.sales_order_id]
            pn, ps = prods.get(it.product_id, ("Unknown", ""))
            rows.append(
                {
                    "so_number": so.so_number,
                    "order_date": so.order_date.isoformat(),
                    "branch_name": branches.get(so.branch_id),
                    "customer_name": customers.get(so.customer_id),
                    "status": so.status,
                    "product_name": pn,
                    "product_sku": ps,
                    "ordered_kg": str(q4(it.ordered_kg)),
                    "dispatched_kg": str(q4(it.dispatched_kg)),
                    "remaining_kg": str(q4(max(ZERO, q4(it.ordered_kg) - q4(it.dispatched_kg)))),
                    "unit_price_per_kg": str(q4(it.unit_price_per_kg)),
                    "line_total": str(q4(it.line_total)),
                }
            )

    elif report_type == "pending-sales-orders":
        for so in sos:
            if so.status in ("draft", "pending_approval", "confirmed", "partially_fulfilled"):
                rows.append(
                    {
                        "so_number": so.so_number,
                        "order_date": so.order_date.isoformat(),
                        "expected_delivery_date": so.expected_delivery_date.isoformat() if so.expected_delivery_date else "",
                        "branch_name": branches.get(so.branch_id),
                        "customer_name": customers.get(so.customer_id),
                        "status": so.status,
                        "total_amount": str(q4(so.total_amount)),
                    }
                )

    elif report_type == "sales-dispatch":
        dsp_stmt = select(SalesDispatch).where(SalesDispatch.organization_id == ctx.organization_id)
        if s_clause is not None:
            dsp_stmt = dsp_stmt.where(_scope_branch_clause(ctx, SalesDispatch.branch_id))
        if branch_id:
            dsp_stmt = dsp_stmt.where(SalesDispatch.branch_id == UUID(branch_id))
        if customer_id:
            dsp_stmt = dsp_stmt.where(SalesDispatch.customer_id == UUID(customer_id))
        if date_from:
            dsp_stmt = dsp_stmt.where(SalesDispatch.dispatch_date >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00"))
        if date_to:
            dsp_stmt = dsp_stmt.where(SalesDispatch.dispatch_date <= datetime.fromisoformat(f"{date_to}T23:59:59.999999+00:00"))
        dispatches = db.session.execute(dsp_stmt.order_by(SalesDispatch.dispatch_date.desc())).scalars().all()
        missing_so_ids = {d.sales_order_id for d in dispatches if d.sales_order_id not in so_by_id}
        if missing_so_ids:
            extra_sos = db.session.execute(
                select(SalesOrder).where(SalesOrder.organization_id == ctx.organization_id, SalesOrder.id.in_(missing_so_ids))
            ).scalars().all()
            for es in extra_sos:
                so_by_id[es.id] = es
        for d in dispatches:
            so = so_by_id.get(d.sales_order_id)
            rows.append(
                {
                    "dispatch_number": d.dispatch_number,
                    "dispatch_date": d.dispatch_date.isoformat()[:10] if d.dispatch_date else "",
                    "so_number": so.so_number if so else str(d.sales_order_id),
                    "branch_name": branches.get(d.branch_id),
                    "warehouse_name": warehouses.get(d.warehouse_id),
                    "customer_name": customers.get(d.customer_id),
                    "delivery_status": d.delivery_status,
                    "total_dispatched_kg": str(q4(d.total_dispatched_kg)),
                }
            )

    elif report_type == "purchase-vs-sales-quantity":
        po_ord = q4(sum((q4(i.ordered_kg) for i in po_items if po_by_id[i.purchase_order_id].status != "cancelled"), ZERO))
        po_rec = q4(sum((q4(i.received_kg) for i in po_items if po_by_id[i.purchase_order_id].status != "cancelled"), ZERO))
        so_ord = q4(sum((q4(i.ordered_kg) for i in so_items if so_by_id[i.sales_order_id].status != "cancelled"), ZERO))
        so_dsp = q4(sum((q4(i.dispatched_kg) for i in so_items if so_by_id[i.sales_order_id].status != "cancelled"), ZERO))
        rows = [
            {
                "purchased_ordered_kg": str(po_ord),
                "purchased_received_kg": str(po_rec),
                "sales_ordered_kg": str(so_ord),
                "sales_dispatched_kg": str(so_dsp),
                "net_received_minus_dispatched_kg": str(q4(po_rec - so_dsp)),
            }
        ]

    elif report_type == "branch-wise-purchase-sales":
        agg_b: dict[UUID, dict] = {}
        for po in pos:
            if po.status == "cancelled":
                continue
            e = agg_b.setdefault(
                po.branch_id,
                {"branch_name": branches.get(po.branch_id, "Unknown"), "purchase_orders": 0, "purchase_amount": ZERO, "sales_orders": 0, "sales_amount": ZERO},
            )
            e["purchase_orders"] += 1
            e["purchase_amount"] = q4(e["purchase_amount"] + q4(po.total_amount))
        for so in sos:
            if so.status == "cancelled":
                continue
            e = agg_b.setdefault(
                so.branch_id,
                {"branch_name": branches.get(so.branch_id, "Unknown"), "purchase_orders": 0, "purchase_amount": ZERO, "sales_orders": 0, "sales_amount": ZERO},
            )
            e["sales_orders"] += 1
            e["sales_amount"] = q4(e["sales_amount"] + q4(so.total_amount))
        rows = [
            {**v, "purchase_amount": str(v["purchase_amount"]), "sales_amount": str(v["sales_amount"])}
            for v in agg_b.values()
        ]

    elif report_type == "date-wise-purchase-sales":
        agg_d: dict[str, dict] = {}
        for po in pos:
            if po.status == "cancelled":
                continue
            d = po.order_date.isoformat()
            e = agg_d.setdefault(d, {"date": d, "purchase_orders": 0, "purchase_amount": ZERO, "sales_orders": 0, "sales_amount": ZERO})
            e["purchase_orders"] += 1
            e["purchase_amount"] = q4(e["purchase_amount"] + q4(po.total_amount))
        for so in sos:
            if so.status == "cancelled":
                continue
            d = so.order_date.isoformat()
            e = agg_d.setdefault(d, {"date": d, "purchase_orders": 0, "purchase_amount": ZERO, "sales_orders": 0, "sales_amount": ZERO})
            e["sales_orders"] += 1
            e["sales_amount"] = q4(e["sales_amount"] + q4(so.total_amount))
        rows = [
            {**v, "purchase_amount": str(v["purchase_amount"]), "sales_amount": str(v["sales_amount"])}
            for _, v in sorted(agg_d.items(), reverse=True)
        ]

    if search:
        rows = [
            r for r in rows if any(search in str(val).lower() for val in r.values())
        ]

    return rows, None


@commercial_reports_bp.get("/reports/<string:report_type>")
@require_permission("purchases.reports", module="admin")
def admin_purchase_or_combined_report(report_type: str):
    ctx: AuthContext = g.auth
    rows, err = build_commercial_report(ctx, report_type)
    if err:
        return err
    if (request.args.get("format") or "json").lower() == "csv":
        return _csv_response(f"{report_type}.csv", rows)
    return jsonify({"report_type": report_type, "count": len(rows), "rows": rows}), 200


@commercial_reports_bp.get("/sales-reports/<string:report_type>")
@require_permission("sales.reports", module="admin")
def admin_sales_report(report_type: str):
    ctx: AuthContext = g.auth
    rows, err = build_commercial_report(ctx, report_type)
    if err:
        return err
    if (request.args.get("format") or "json").lower() == "csv":
        return _csv_response(f"{report_type}.csv", rows)
    return jsonify({"report_type": report_type, "count": len(rows), "rows": rows}), 200
