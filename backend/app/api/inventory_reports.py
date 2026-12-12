from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func, or_, select

from app.api.helpers import api_error
from app.extensions import db
from app.models.entities import Branch, District, UserProfile
from app.models.inventory import (
    InventoryAlert,
    InventoryBalance,
    InventoryProduct,
    ProductCategory,
    StockAdjustment,
    StockTransaction,
    StockTransactionItem,
    StockTransfer,
    StockTransferItem,
    Warehouse,
    dec_str,
)
from app.security.rbac import AuthContext, require_permission
from app.services.audit_service import record_audit_event
from app.services.inventory_service import ZERO, q4

inventory_reports_bp = Blueprint(
    "inventory_reports", __name__, url_prefix="/api/v1/inventory"
)


def _branch_scope_filter(ctx: AuthContext, branch_col):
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


def _parse_iso_dt(raw: str | None, *, end_of_day: bool = False) -> datetime | None:
    if not raw:
        return None
    try:
        val = raw.strip()
        if len(val) == 10:
            suffix = "T23:59:59.999999+00:00" if end_of_day else "T00:00:00+00:00"
            return datetime.fromisoformat(f"{val}{suffix}")
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# ============================================================================
# INVENTORY DASHBOARD (LIVE KPIs — ZERO HARDCODED NUMBERS)
# ============================================================================

@inventory_reports_bp.get("/dashboard")
@require_permission("inventory.view", module="admin")
def inventory_dashboard():
    ctx: AuthContext = g.auth
    bal_stmt = (
        select(InventoryBalance, InventoryProduct.product_type)
        .join(
            InventoryProduct,
            (InventoryProduct.id == InventoryBalance.product_id)
            & (InventoryProduct.organization_id == InventoryBalance.organization_id),
        )
        .where(InventoryBalance.organization_id == ctx.organization_id)
    )
    scope_clause = _branch_scope_filter(ctx, InventoryBalance.branch_id)
    if scope_clause is not None:
        bal_stmt = bal_stmt.where(scope_clause)
    bal_rows = db.session.execute(bal_stmt).all()

    raw_kg = ZERO
    finished_kg = ZERO
    physical_bags = ZERO
    in_transit_kg = ZERO
    for bal, ptype in bal_rows:
        avail = q4(bal.available_kg or ZERO)
        if ptype == "raw_material":
            raw_kg = q4(raw_kg + avail)
        else:
            finished_kg = q4(finished_kg + avail)
        physical_bags = q4(physical_bags + q4(bal.physical_bag_count or ZERO))
        in_transit_kg = q4(in_transit_kg + q4(bal.in_transit_out_kg or ZERO))

    wh_stmt = select(func.count(Warehouse.id)).where(
        Warehouse.organization_id == ctx.organization_id,
        Warehouse.is_active.is_(True),
    )
    wh_scope = _branch_scope_filter(ctx, Warehouse.branch_id)
    if wh_scope is not None:
        wh_stmt = wh_stmt.where(wh_scope)
    total_warehouses = int(db.session.execute(wh_stmt).scalar_one())

    alert_stmt = select(func.count(InventoryAlert.id)).where(
        InventoryAlert.organization_id == ctx.organization_id,
        InventoryAlert.status.in_(("active", "acknowledged")),
    )
    alert_scope = _branch_scope_filter(ctx, InventoryAlert.branch_id)
    if alert_scope is not None:
        alert_stmt = alert_stmt.where(alert_scope)
    low_stock_count = int(db.session.execute(alert_stmt).scalar_one())

    transfer_stmt = select(func.count(StockTransfer.id)).where(
        StockTransfer.organization_id == ctx.organization_id,
        StockTransfer.status.in_(("draft", "dispatched", "in_transit", "partially_received")),
    )
    src_scope = _branch_scope_filter(ctx, StockTransfer.source_branch_id)
    dst_scope = _branch_scope_filter(ctx, StockTransfer.destination_branch_id)
    if src_scope is not None and dst_scope is not None:
        transfer_stmt = transfer_stmt.where(src_scope | dst_scope)
    pending_transfers = int(db.session.execute(transfer_stmt).scalar_one())

    # Recent posted stock movements
    mov_stmt = (
        select(
            StockTransactionItem,
            StockTransaction,
            InventoryProduct.name,
            InventoryProduct.sku,
            Branch.name,
            Warehouse.name,
        )
        .join(
            StockTransaction,
            (StockTransaction.id == StockTransactionItem.transaction_id)
            & (StockTransaction.organization_id == StockTransactionItem.organization_id),
        )
        .join(
            InventoryProduct,
            (InventoryProduct.id == StockTransactionItem.product_id)
            & (InventoryProduct.organization_id == StockTransactionItem.organization_id),
        )
        .join(
            Branch,
            (Branch.id == StockTransactionItem.branch_id)
            & (Branch.organization_id == StockTransactionItem.organization_id),
        )
        .join(
            Warehouse,
            (Warehouse.id == StockTransactionItem.warehouse_id)
            & (Warehouse.organization_id == StockTransactionItem.organization_id),
        )
        .where(
            StockTransactionItem.organization_id == ctx.organization_id,
            StockTransaction.status == "posted",
        )
    )
    mov_scope = _branch_scope_filter(ctx, StockTransactionItem.branch_id)
    if mov_scope is not None:
        mov_stmt = mov_stmt.where(mov_scope)
    recent_rows = db.session.execute(
        mov_stmt.order_by(StockTransaction.transaction_date.desc(), StockTransactionItem.created_at.desc()).limit(10)
    ).all()

    recent_movements = [
        {
            "id": str(it.id),
            "transaction_date": tx.transaction_date.isoformat() if tx.transaction_date else None,
            "reference_number": tx.reference_number,
            "transaction_type": tx.transaction_type,
            "product_name": p_name,
            "product_sku": p_sku,
            "branch_name": b_name,
            "warehouse_name": w_name,
            "signed_quantity_kg": dec_str(it.signed_quantity_kg),
            "bag_quantity": dec_str(it.bag_quantity),
            "packaging_label": it.packaging_label_snapshot,
            "balance_after_kg": dec_str(it.balance_after_kg),
        }
        for it, tx, p_name, p_sku, b_name, w_name in recent_rows
    ]

    return jsonify(
        {
            "metrics": {
                "total_raw_material_kg": dec_str(raw_kg),
                "total_finished_product_kg": dec_str(finished_kg),
                "total_stock_kg": dec_str(q4(raw_kg + finished_kg)),
                "physical_bag_count": dec_str(physical_bags),
                "in_transit_kg": dec_str(in_transit_kg),
                "total_warehouses": total_warehouses,
                "low_stock_items": low_stock_count,
                "pending_transfers": pending_transfers,
            },
            "recent_movements": recent_movements,
        }
    ), 200


# ============================================================================
# STOCK LEDGER (PAGINATED, FILTERABLE, RECONCILED)
# ============================================================================

@inventory_reports_bp.get("/ledger")
@require_permission("inventory.view", module="admin")
def stock_ledger():
    ctx: AuthContext = g.auth
    date_from = _parse_iso_dt(request.args.get("date_from"))
    date_to = _parse_iso_dt(request.args.get("date_to"), end_of_day=True)
    branch_id = request.args.get("branch_id")
    warehouse_id = request.args.get("warehouse_id")
    product_id = request.args.get("product_id")
    tx_type = request.args.get("transaction_type")
    search = (request.args.get("search") or "").strip()
    page = max(int(request.args.get("page", "1")), 1)
    per_page = min(max(int(request.args.get("per_page", "50")), 1), 200)

    stmt = (
        select(
            StockTransactionItem,
            StockTransaction,
            InventoryProduct.name,
            InventoryProduct.sku,
            Branch.name,
            Warehouse.name,
            UserProfile.full_name,
        )
        .join(
            StockTransaction,
            (StockTransaction.id == StockTransactionItem.transaction_id)
            & (StockTransaction.organization_id == StockTransactionItem.organization_id),
        )
        .join(
            InventoryProduct,
            (InventoryProduct.id == StockTransactionItem.product_id)
            & (InventoryProduct.organization_id == StockTransactionItem.organization_id),
        )
        .join(
            Branch,
            (Branch.id == StockTransactionItem.branch_id)
            & (Branch.organization_id == StockTransactionItem.organization_id),
        )
        .join(
            Warehouse,
            (Warehouse.id == StockTransactionItem.warehouse_id)
            & (Warehouse.organization_id == StockTransactionItem.organization_id),
        )
        .join(
            UserProfile,
            (UserProfile.id == StockTransaction.created_by)
            & (UserProfile.organization_id == StockTransaction.organization_id),
        )
        .where(
            StockTransactionItem.organization_id == ctx.organization_id,
            StockTransaction.status == "posted",
        )
    )

    scope_clause = _branch_scope_filter(ctx, StockTransactionItem.branch_id)
    if scope_clause is not None:
        stmt = stmt.where(scope_clause)
    if date_from:
        stmt = stmt.where(StockTransaction.transaction_date >= date_from)
    if date_to:
        stmt = stmt.where(StockTransaction.transaction_date <= date_to)
    if branch_id:
        try:
            stmt = stmt.where(StockTransactionItem.branch_id == UUID(branch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
    if warehouse_id:
        try:
            stmt = stmt.where(StockTransactionItem.warehouse_id == UUID(warehouse_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid warehouse_id.", 400)
    if product_id:
        try:
            stmt = stmt.where(StockTransactionItem.product_id == UUID(product_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid product_id.", 400)
    if tx_type:
        stmt = stmt.where(StockTransaction.transaction_type == tx_type)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(
                StockTransaction.reference_number.ilike(like),
                InventoryProduct.name.ilike(like),
                InventoryProduct.sku.ilike(like),
                Warehouse.name.ilike(like),
            )
        )

    total = int(
        db.session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    )
    rows = db.session.execute(
        stmt.order_by(
            StockTransaction.transaction_date.desc(),
            StockTransactionItem.created_at.desc(),
        )
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()

    entries = []
    for it, tx, p_name, p_sku, b_name, w_name, u_name in rows:
        signed = q4(it.signed_quantity_kg)
        entries.append(
            {
                "id": str(it.id),
                "transaction_id": str(tx.id),
                "transaction_date": tx.transaction_date.isoformat() if tx.transaction_date else None,
                "reference_number": tx.reference_number,
                "transaction_type": tx.transaction_type,
                "product_id": str(it.product_id),
                "product_name": p_name,
                "product_sku": p_sku,
                "branch_id": str(it.branch_id),
                "branch_name": b_name,
                "warehouse_id": str(it.warehouse_id),
                "warehouse_name": w_name,
                "incoming_kg": dec_str(signed) if signed > ZERO else "0",
                "outgoing_kg": dec_str(abs(signed)) if signed < ZERO else "0",
                "signed_quantity_kg": dec_str(signed),
                "running_balance_kg": dec_str(it.balance_after_kg),
                "input_unit": it.input_unit,
                "bag_quantity": dec_str(it.bag_quantity),
                "packaging_label": it.packaging_label_snapshot,
                "kg_per_bag": dec_str(it.kg_per_bag_snapshot),
                "unit_cost_per_kg": dec_str(it.unit_cost_per_kg),
                "total_cost": dec_str(it.total_cost),
                "responsible_user": u_name,
            }
        )

    return jsonify(
        {
            "entries": entries,
            "pagination": {"page": page, "per_page": per_page, "total": total},
        }
    ), 200


# ============================================================================
# INVENTORY REPORTS (10 STRUCTURED REPORTS — NO INVENTED FIGURES)
# ============================================================================

@inventory_reports_bp.get("/reports/<string:report_type>")
@require_permission("inventory.reports", module="admin")
def get_inventory_report(report_type: str):
    ctx: AuthContext = g.auth
    date_from = _parse_iso_dt(request.args.get("date_from"))
    date_to = _parse_iso_dt(request.args.get("date_to"), end_of_day=True)
    district_id = request.args.get("district_id")
    branch_id = request.args.get("branch_id")
    warehouse_id = request.args.get("warehouse_id")
    category_id = request.args.get("category_id")
    search = (request.args.get("search") or "").strip()

    def _base_balance_stmt():
        stmt = (
            select(
                InventoryBalance,
                InventoryProduct,
                ProductCategory.name,
                Branch.name,
                District.name,
                Warehouse.name,
            )
            .join(
                InventoryProduct,
                (InventoryProduct.id == InventoryBalance.product_id)
                & (InventoryProduct.organization_id == InventoryBalance.organization_id),
            )
            .join(
                ProductCategory,
                (ProductCategory.id == InventoryProduct.category_id)
                & (ProductCategory.organization_id == InventoryProduct.organization_id),
            )
            .join(
                Branch,
                (Branch.id == InventoryBalance.branch_id)
                & (Branch.organization_id == InventoryBalance.organization_id),
            )
            .join(
                District,
                (District.id == Branch.district_id)
                & (District.organization_id == Branch.organization_id),
            )
            .join(
                Warehouse,
                (Warehouse.id == InventoryBalance.warehouse_id)
                & (Warehouse.organization_id == InventoryBalance.organization_id),
            )
            .where(InventoryBalance.organization_id == ctx.organization_id)
        )
        sc = _branch_scope_filter(ctx, InventoryBalance.branch_id)
        if sc is not None:
            stmt = stmt.where(sc)
        if district_id:
            stmt = stmt.where(Branch.district_id == UUID(district_id))
        if branch_id:
            stmt = stmt.where(InventoryBalance.branch_id == UUID(branch_id))
        if warehouse_id:
            stmt = stmt.where(InventoryBalance.warehouse_id == UUID(warehouse_id))
        if category_id:
            stmt = stmt.where(InventoryProduct.category_id == UUID(category_id))
        if search:
            like = f"%{search}%"
            stmt = stmt.where(
                or_(InventoryProduct.name.ilike(like), InventoryProduct.sku.ilike(like))
            )
        return stmt

    if report_type in {"current_stock", "raw_materials", "finished_products", "low_stock"}:
        stmt = _base_balance_stmt()
        if report_type == "raw_materials":
            stmt = stmt.where(InventoryProduct.product_type == "raw_material")
        elif report_type == "finished_products":
            stmt = stmt.where(InventoryProduct.product_type == "finished_product")
        elif report_type == "low_stock":
            stmt = stmt.where(
                InventoryProduct.reorder_level_kg > 0,
                InventoryBalance.available_kg < InventoryProduct.reorder_level_kg,
            )
        rows = db.session.execute(stmt.order_by(InventoryProduct.name.asc())).all()
        total_kg = ZERO
        total_bags = ZERO
        items = []
        for bal, prod, c_name, b_name, d_name, w_name in rows:
            avail = q4(bal.available_kg)
            total_kg = q4(total_kg + avail)
            total_bags = q4(total_bags + q4(bal.physical_bag_count))
            items.append(
                {
                    "product_id": str(prod.id),
                    "sku": prod.sku,
                    "product_name": prod.name,
                    "product_type": prod.product_type,
                    "category_name": c_name,
                    "district_name": d_name,
                    "branch_name": b_name,
                    "warehouse_name": w_name,
                    "available_kg": dec_str(avail),
                    "loose_kg": dec_str(bal.loose_kg),
                    "physical_bag_count": dec_str(bal.physical_bag_count),
                    "in_transit_out_kg": dec_str(bal.in_transit_out_kg),
                    "reorder_level_kg": dec_str(prod.reorder_level_kg),
                    "shortage_kg": (
                        dec_str(q4(Decimal(prod.reorder_level_kg) - avail))
                        if avail < Decimal(prod.reorder_level_kg)
                        else "0"
                    ),
                }
            )
        return jsonify(
            {
                "report_type": report_type,
                "summary": {
                    "row_count": len(items),
                    "total_available_kg": dec_str(total_kg),
                    "total_physical_bags": dec_str(total_bags),
                },
                "rows": items,
            }
        ), 200

    if report_type in {"branch_wise", "warehouse_wise"}:
        rows = db.session.execute(_base_balance_stmt()).all()
        grouped: dict[str, dict] = {}
        for bal, prod, _c, b_name, d_name, w_name in rows:
            key = str(bal.branch_id) if report_type == "branch_wise" else str(bal.warehouse_id)
            bucket = grouped.setdefault(
                key,
                {
                    "id": key,
                    "district_name": d_name,
                    "branch_name": b_name,
                    "warehouse_name": w_name if report_type == "warehouse_wise" else None,
                    "raw_material_kg": ZERO,
                    "finished_product_kg": ZERO,
                    "total_kg": ZERO,
                    "physical_bag_count": ZERO,
                    "sku_count": 0,
                },
            )
            avail = q4(bal.available_kg)
            if prod.product_type == "raw_material":
                bucket["raw_material_kg"] = q4(bucket["raw_material_kg"] + avail)
            else:
                bucket["finished_product_kg"] = q4(bucket["finished_product_kg"] + avail)
            bucket["total_kg"] = q4(bucket["total_kg"] + avail)
            bucket["physical_bag_count"] = q4(bucket["physical_bag_count"] + q4(bal.physical_bag_count))
            bucket["sku_count"] += 1
        out = [
            {
                **{k: v for k, v in g_item.items() if k not in {"raw_material_kg", "finished_product_kg", "total_kg", "physical_bag_count"}},
                "raw_material_kg": dec_str(g_item["raw_material_kg"]),
                "finished_product_kg": dec_str(g_item["finished_product_kg"]),
                "total_kg": dec_str(g_item["total_kg"]),
                "physical_bag_count": dec_str(g_item["physical_bag_count"]),
            }
            for g_item in grouped.values()
        ]
        return jsonify({"report_type": report_type, "summary": {"group_count": len(out)}, "rows": out}), 200

    if report_type == "stock_movement":
        stmt = (
            select(
                StockTransactionItem,
                StockTransaction,
                InventoryProduct.name,
                InventoryProduct.sku,
                Branch.name,
                Warehouse.name,
            )
            .join(
                StockTransaction,
                (StockTransaction.id == StockTransactionItem.transaction_id)
                & (StockTransaction.organization_id == StockTransactionItem.organization_id),
            )
            .join(
                InventoryProduct,
                (InventoryProduct.id == StockTransactionItem.product_id)
                & (InventoryProduct.organization_id == StockTransactionItem.organization_id),
            )
            .join(
                Branch,
                (Branch.id == StockTransactionItem.branch_id)
                & (Branch.organization_id == StockTransactionItem.organization_id),
            )
            .join(
                Warehouse,
                (Warehouse.id == StockTransactionItem.warehouse_id)
                & (Warehouse.organization_id == StockTransactionItem.organization_id),
            )
            .where(
                StockTransactionItem.organization_id == ctx.organization_id,
                StockTransaction.status == "posted",
            )
        )
        sc = _branch_scope_filter(ctx, StockTransactionItem.branch_id)
        if sc is not None:
            stmt = stmt.where(sc)
        if date_from:
            stmt = stmt.where(StockTransaction.transaction_date >= date_from)
        if date_to:
            stmt = stmt.where(StockTransaction.transaction_date <= date_to)
        if branch_id:
            stmt = stmt.where(StockTransactionItem.branch_id == UUID(branch_id))
        if warehouse_id:
            stmt = stmt.where(StockTransactionItem.warehouse_id == UUID(warehouse_id))

        rows = db.session.execute(stmt.order_by(StockTransaction.transaction_date.desc()).limit(500)).all()
        total_in = ZERO
        total_out = ZERO
        out = []
        for it, tx, p_name, p_sku, b_name, w_name in rows:
            signed = q4(it.signed_quantity_kg)
            if signed > ZERO:
                total_in = q4(total_in + signed)
            else:
                total_out = q4(total_out + abs(signed))
            out.append(
                {
                    "date": tx.transaction_date.isoformat() if tx.transaction_date else None,
                    "reference_number": tx.reference_number,
                    "transaction_type": tx.transaction_type,
                    "sku": p_sku,
                    "product_name": p_name,
                    "branch_name": b_name,
                    "warehouse_name": w_name,
                    "incoming_kg": dec_str(signed) if signed > ZERO else "0",
                    "outgoing_kg": dec_str(abs(signed)) if signed < ZERO else "0",
                    "balance_after_kg": dec_str(it.balance_after_kg),
                }
            )
        return jsonify(
            {
                "report_type": report_type,
                "summary": {
                    "row_count": len(out),
                    "total_incoming_kg": dec_str(total_in),
                    "total_outgoing_kg": dec_str(total_out),
                    "net_movement_kg": dec_str(q4(total_in - total_out)),
                },
                "rows": out,
            }
        ), 200

    if report_type == "stock_adjustments":
        stmt = (
            select(StockAdjustment, InventoryProduct.name, InventoryProduct.sku, Branch.name, Warehouse.name)
            .join(InventoryProduct, (InventoryProduct.id == StockAdjustment.product_id) & (InventoryProduct.organization_id == StockAdjustment.organization_id))
            .join(Branch, (Branch.id == StockAdjustment.branch_id) & (Branch.organization_id == StockAdjustment.organization_id))
            .join(Warehouse, (Warehouse.id == StockAdjustment.warehouse_id) & (Warehouse.organization_id == StockAdjustment.organization_id))
            .where(StockAdjustment.organization_id == ctx.organization_id)
        )
        sc = _branch_scope_filter(ctx, StockAdjustment.branch_id)
        if sc is not None:
            stmt = stmt.where(sc)
        if date_from:
            stmt = stmt.where(StockAdjustment.created_at >= date_from)
        if date_to:
            stmt = stmt.where(StockAdjustment.created_at <= date_to)
        rows = db.session.execute(stmt.order_by(StockAdjustment.created_at.desc())).all()
        return jsonify(
            {
                "report_type": report_type,
                "summary": {"row_count": len(rows)},
                "rows": [
                    a.to_dict(product_name=pn, product_sku=ps, branch_name=bn, warehouse_name=wn)
                    for a, pn, ps, bn, wn in rows
                ],
            }
        ), 200

    if report_type == "stock_transfers":
        stmt = select(StockTransfer).where(StockTransfer.organization_id == ctx.organization_id)
        src_scope = _branch_scope_filter(ctx, StockTransfer.source_branch_id)
        dst_scope = _branch_scope_filter(ctx, StockTransfer.destination_branch_id)
        if src_scope is not None and dst_scope is not None:
            stmt = stmt.where(src_scope | dst_scope)
        if date_from:
            stmt = stmt.where(StockTransfer.created_at >= date_from)
        if date_to:
            stmt = stmt.where(StockTransfer.created_at <= date_to)
        transfers = db.session.execute(stmt.order_by(StockTransfer.created_at.desc())).scalars().all()
        from app.api.inventory_transfers import _hydrate_transfers
        hydrated = _hydrate_transfers(ctx, list(transfers))
        return jsonify(
            {"report_type": report_type, "summary": {"row_count": len(hydrated)}, "rows": hydrated}
        ), 200

    if report_type == "stock_valuation":
        rows = db.session.execute(_base_balance_stmt().order_by(InventoryProduct.name.asc())).all()
        valued_rows = []
        unvalued_count = 0
        total_verified_value = ZERO
        for bal, prod, c_name, b_name, d_name, w_name in rows:
            avail = q4(bal.available_kg)
            if bal.weighted_avg_cost_per_kg is not None:
                wac = q4(bal.weighted_avg_cost_per_kg)
                val = q4(avail * wac)
                total_verified_value = q4(total_verified_value + val)
                valued_rows.append(
                    {
                        "sku": prod.sku,
                        "product_name": prod.name,
                        "branch_name": b_name,
                        "warehouse_name": w_name,
                        "available_kg": dec_str(avail),
                        "weighted_avg_cost_per_kg": dec_str(wac),
                        "verified_stock_value": dec_str(val),
                        "costing_status": "verified_wac",
                    }
                )
            else:
                unvalued_count += 1
                valued_rows.append(
                    {
                        "sku": prod.sku,
                        "product_name": prod.name,
                        "branch_name": b_name,
                        "warehouse_name": w_name,
                        "available_kg": dec_str(avail),
                        "weighted_avg_cost_per_kg": None,
                        "verified_stock_value": None,
                        "costing_status": "cost_not_recorded",
                    }
                )
        return jsonify(
            {
                "report_type": "stock_valuation",
                "costing_method": "weighted_average_cost_verified_only",
                "summary": {
                    "row_count": len(valued_rows),
                    "unvalued_items_count": unvalued_count,
                    "total_verified_value": dec_str(total_verified_value),
                },
                "rows": valued_rows,
            }
        ), 200

    return api_error("UNKNOWN_REPORT_TYPE", f"Unsupported report type '{report_type}'.", 400)


# ============================================================================
# LOW STOCK ALERTS
# ============================================================================

@inventory_reports_bp.get("/alerts")
@require_permission("inventory.view", module="admin")
def list_alerts():
    ctx: AuthContext = g.auth
    status = request.args.get("status", "open")

    stmt = (
        select(
            InventoryAlert,
            InventoryProduct.name,
            InventoryProduct.sku,
            Branch.name,
            Warehouse.name,
        )
        .join(
            InventoryProduct,
            (InventoryProduct.id == InventoryAlert.product_id)
            & (InventoryProduct.organization_id == InventoryAlert.organization_id),
        )
        .join(
            Branch,
            (Branch.id == InventoryAlert.branch_id)
            & (Branch.organization_id == InventoryAlert.organization_id),
        )
        .join(
            Warehouse,
            (Warehouse.id == InventoryAlert.warehouse_id)
            & (Warehouse.organization_id == InventoryAlert.organization_id),
        )
        .where(InventoryAlert.organization_id == ctx.organization_id)
    )
    sc = _branch_scope_filter(ctx, InventoryAlert.branch_id)
    if sc is not None:
        stmt = stmt.where(sc)
    if status == "open":
        stmt = stmt.where(InventoryAlert.status.in_(("active", "acknowledged")))
    elif status in {"active", "acknowledged", "resolved"}:
        stmt = stmt.where(InventoryAlert.status == status)

    rows = db.session.execute(stmt.order_by(InventoryAlert.shortage_kg.desc())).all()
    return jsonify(
        {
            "alerts": [
                al.to_dict(
                    product_name=pn, product_sku=ps, branch_name=bn, warehouse_name=wn
                )
                for al, pn, ps, bn, wn in rows
            ]
        }
    ), 200


@inventory_reports_bp.post("/alerts/<uuid:alert_id>/acknowledge")
@require_permission("inventory.update", module="admin")
def acknowledge_alert(alert_id: UUID):
    ctx: AuthContext = g.auth
    alert = db.session.execute(
        select(InventoryAlert).where(
            InventoryAlert.id == alert_id,
            InventoryAlert.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if alert is None:
        return api_error("ALERT_NOT_FOUND", "Inventory alert not found.", 404)
    if alert.status == "resolved":
        return api_error("ALERT_RESOLVED", "Alert is already resolved.", 409)

    alert.status = "acknowledged"
    alert.acknowledged_by = ctx.user_id
    alert.acknowledged_at = datetime.now(timezone.utc)
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=alert.branch_id,
        action="inventory.alert_acknowledged",
        resource_type="inventory_alert",
        resource_id=alert.id,
    )
    db.session.commit()
    return jsonify({"alert": alert.to_dict()}), 200
