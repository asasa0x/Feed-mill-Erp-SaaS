from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Branch, UserProfile
from app.models.inventory import (
    InventoryBalance,
    InventoryProduct,
    ProductPackaging,
    StockAdjustment,
    StockOpeningBalance,
    StockTransaction,
    StockTransactionItem,
    Warehouse,
)
from app.schemas.inventory import (
    CreateAdjustmentSchema,
    CreateOpeningStockSchema,
    CreateStockTransactionSchema,
    ReverseAdjustmentSchema,
)
from app.security.rbac import AuthContext, require_permission
from app.services.audit_service import record_audit_event
from app.services.inventory_service import (
    ConversionResult,
    InventoryError,
    apply_stock_movement,
    convert_quantity,
    ensure_warehouse_authorized,
    get_organization_allow_negative,
    lock_or_create_balance,
    q4,
    reconcile_warehouse_product,
    resolve_product,
)

inventory_stock_bp = Blueprint(
    "inventory_stock", __name__, url_prefix="/api/v1/inventory"
)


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


def _hydrate_transactions(ctx: AuthContext, txs: list[StockTransaction]) -> list[dict]:
    if not txs:
        return []
    tx_ids = [t.id for t in txs]
    branches = {
        b.id: b.name
        for b in db.session.execute(
            select(Branch).where(Branch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    warehouses = {
        w.id: w.name
        for w in db.session.execute(
            select(Warehouse).where(Warehouse.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    products = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id
            )
        ).scalars().all()
    }
    item_rows = db.session.execute(
        select(StockTransactionItem).where(
            StockTransactionItem.organization_id == ctx.organization_id,
            StockTransactionItem.transaction_id.in_(tx_ids),
        )
    ).scalars().all()
    by_tx: dict[UUID, list[dict]] = {tid: [] for tid in tx_ids}
    for it in item_rows:
        p_name, p_sku = products.get(it.product_id, (None, None))
        by_tx[it.transaction_id].append(it.to_dict(product_name=p_name, product_sku=p_sku))

    return [
        t.to_dict(
            items=by_tx.get(t.id, []),
            branch_name=branches.get(t.branch_id),
            warehouse_name=warehouses.get(t.warehouse_id),
            created_by_name=users.get(t.created_by),
        )
        for t in txs
    ]


# ============================================================================
# INVENTORY BALANCES & RECONCILIATION
# ============================================================================

@inventory_stock_bp.get("/balances")
@require_permission("inventory.view", module="admin")
def list_balances():
    ctx: AuthContext = g.auth
    branch_id = request.args.get("branch_id")
    warehouse_id = request.args.get("warehouse_id")
    product_id = request.args.get("product_id")
    product_type = request.args.get("product_type")
    search = (request.args.get("search") or "").strip()
    low_stock_only = request.args.get("low_stock_only", "false").lower() == "true"
    page = max(int(request.args.get("page", "1")), 1)
    per_page = min(max(int(request.args.get("per_page", "50")), 1), 200)

    stmt = (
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
        .where(InventoryBalance.organization_id == ctx.organization_id)
    )

    scope_clause = _scope_branch_clause(ctx, InventoryBalance.branch_id)
    if scope_clause is not None:
        stmt = stmt.where(scope_clause)
    if branch_id:
        try:
            stmt = stmt.where(InventoryBalance.branch_id == UUID(branch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
    if warehouse_id:
        try:
            stmt = stmt.where(InventoryBalance.warehouse_id == UUID(warehouse_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid warehouse_id.", 400)
    if product_id:
        try:
            stmt = stmt.where(InventoryBalance.product_id == UUID(product_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid product_id.", 400)
    if product_type in {"raw_material", "finished_product"}:
        stmt = stmt.where(InventoryProduct.product_type == product_type)
    if low_stock_only:
        stmt = stmt.where(
            InventoryProduct.reorder_level_kg > 0,
            InventoryBalance.available_kg < InventoryProduct.reorder_level_kg,
        )
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(
                InventoryProduct.name.ilike(like),
                InventoryProduct.sku.ilike(like),
                Warehouse.name.ilike(like),
            )
        )

    total = int(
        db.session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    )
    rows = db.session.execute(
        stmt.order_by(InventoryProduct.name.asc(), Warehouse.name.asc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()

    prod_ids = list({prod.id for _, prod, _, _ in rows})
    pkg_map: dict[UUID, list[dict]] = {}
    if prod_ids:
        pkgs = db.session.execute(
            select(ProductPackaging).where(
                ProductPackaging.organization_id == ctx.organization_id,
                ProductPackaging.product_id.in_(prod_ids),
                ProductPackaging.is_active.is_(True),
            )
        ).scalars().all()
        for pk in pkgs:
            pkg_map.setdefault(pk.product_id, []).append(pk.to_dict())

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
                    packagings=pkg_map.get(prod.id, []),
                )
                for bal, prod, b_name, w_name in rows
            ],
            "pagination": {"page": page, "per_page": per_page, "total": total},
        }
    ), 200


@inventory_stock_bp.get("/reconcile")
@require_permission("inventory.reports", module="admin")
def reconcile_inventory():
    ctx: AuthContext = g.auth
    stmt = select(InventoryBalance).where(
        InventoryBalance.organization_id == ctx.organization_id
    )
    scope_clause = _scope_branch_clause(ctx, InventoryBalance.branch_id)
    if scope_clause is not None:
        stmt = stmt.where(scope_clause)
    balances = db.session.execute(stmt).scalars().all()
    results = [
        reconcile_warehouse_product(ctx.organization_id, b.warehouse_id, b.product_id)
        for b in balances
    ]
    all_ok = all(r["reconciled"] for r in results)
    return jsonify({"reconciled": all_ok, "checked_count": len(results), "items": results}), 200


# ============================================================================
# OPENING STOCK
# ============================================================================

@inventory_stock_bp.get("/opening-stock")
@require_permission("inventory.view", module="admin")
def list_opening_stock():
    ctx: AuthContext = g.auth
    stmt = (
        select(
            StockOpeningBalance,
            InventoryProduct.name,
            InventoryProduct.sku,
            Branch.name,
            Warehouse.name,
            UserProfile.full_name,
        )
        .join(
            InventoryProduct,
            (InventoryProduct.id == StockOpeningBalance.product_id)
            & (InventoryProduct.organization_id == StockOpeningBalance.organization_id),
        )
        .join(
            Branch,
            (Branch.id == StockOpeningBalance.branch_id)
            & (Branch.organization_id == StockOpeningBalance.organization_id),
        )
        .join(
            Warehouse,
            (Warehouse.id == StockOpeningBalance.warehouse_id)
            & (Warehouse.organization_id == StockOpeningBalance.organization_id),
        )
        .join(
            UserProfile,
            (UserProfile.id == StockOpeningBalance.created_by)
            & (UserProfile.organization_id == StockOpeningBalance.organization_id),
        )
        .where(StockOpeningBalance.organization_id == ctx.organization_id)
    )
    scope_clause = _scope_branch_clause(ctx, StockOpeningBalance.branch_id)
    if scope_clause is not None:
        stmt = stmt.where(scope_clause)

    rows = db.session.execute(stmt.order_by(StockOpeningBalance.created_at.desc())).all()
    return jsonify(
        {
            "opening_balances": [
                ob.to_dict(
                    product_name=p_name,
                    product_sku=p_sku,
                    branch_name=b_name,
                    warehouse_name=w_name,
                    created_by_name=u_name,
                )
                for ob, p_name, p_sku, b_name, w_name, u_name in rows
            ]
        }
    ), 200


@inventory_stock_bp.post("/opening-stock")
@require_permission("inventory.opening_stock", module="admin")
def create_opening_stock():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateOpeningStockSchema)
    if err is not None:
        return err

    try:
        wh = ensure_warehouse_authorized(ctx, payload.warehouse_id, payload.branch_id)
        product = resolve_product(ctx.organization_id, payload.product_id)
        conv = convert_quantity(
            ctx.organization_id,
            product,
            payload.input_unit,
            payload.quantity,
            payload.packaging_id,
        )
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    # Prevent duplicate opening stock for the same warehouse + product
    dup = db.session.execute(
        select(StockOpeningBalance.id).where(
            StockOpeningBalance.organization_id == ctx.organization_id,
            StockOpeningBalance.warehouse_id == wh.id,
            StockOpeningBalance.product_id == product.id,
        )
    ).scalar_one_or_none()
    if dup is not None:
        return api_error(
            "OPENING_STOCK_EXISTS",
            "Opening stock has already been recorded for this product and warehouse. Use a stock adjustment for corrections.",
            409,
        )

    now = datetime.now(timezone.utc)
    tx_dt = datetime(
        payload.opening_date.year,
        payload.opening_date.month,
        payload.opening_date.day,
        tzinfo=timezone.utc,
    )
    tx = StockTransaction(
        organization_id=ctx.organization_id,
        branch_id=wh.branch_id,
        warehouse_id=wh.id,
        transaction_type="opening_stock",
        status="posted",
        reference_number=payload.reference_number,
        transaction_date=tx_dt,
        notes=payload.notes,
        created_by=ctx.user_id,
        posted_by=ctx.user_id,
        posted_at=now,
    )
    db.session.add(tx)
    try:
        db.session.flush()
        bal = lock_or_create_balance(ctx.organization_id, wh.branch_id, wh.id, product.id)
        new_avail = apply_stock_movement(
            balance=bal,
            product=product,
            signed_kg=conv.quantity_kg,
            conv=conv,
            allow_negative=False,
            unit_cost_per_kg=payload.unit_cost_per_kg,
        )

        unit_cost = q4(payload.unit_cost_per_kg) if payload.unit_cost_per_kg is not None else None
        total_cost = q4(conv.quantity_kg * unit_cost) if unit_cost is not None else None

        db.session.add(
            StockTransactionItem(
                organization_id=ctx.organization_id,
                transaction_id=tx.id,
                branch_id=wh.branch_id,
                warehouse_id=wh.id,
                product_id=product.id,
                input_unit=conv.input_unit,
                input_quantity=conv.input_quantity,
                packaging_id=conv.packaging_id,
                packaging_label_snapshot=conv.packaging_label,
                kg_per_bag_snapshot=conv.kg_per_bag,
                bag_quantity=conv.bag_quantity,
                quantity_kg=conv.quantity_kg,
                signed_quantity_kg=conv.quantity_kg,
                balance_after_kg=new_avail,
                unit_cost_per_kg=unit_cost,
                total_cost=total_cost,
            )
        )

        ob = StockOpeningBalance(
            organization_id=ctx.organization_id,
            branch_id=wh.branch_id,
            warehouse_id=wh.id,
            product_id=product.id,
            transaction_id=tx.id,
            opening_date=payload.opening_date,
            reference_number=payload.reference_number,
            input_unit=conv.input_unit,
            input_quantity=conv.input_quantity,
            packaging_id=conv.packaging_id,
            kg_per_bag_snapshot=conv.kg_per_bag,
            bag_quantity=conv.bag_quantity,
            opening_kg=conv.quantity_kg,
            unit_cost_per_kg=unit_cost,
            created_by=ctx.user_id,
        )
        db.session.add(ob)
        db.session.flush()

        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=wh.branch_id,
            action="inventory.opening_stock_posted",
            resource_type="stock_opening_balance",
            resource_id=ob.id,
            details={
                "reference_number": ob.reference_number,
                "product_id": str(product.id),
                "opening_kg": str(conv.quantity_kg),
            },
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error(
            "OPENING_STOCK_DUPLICATE",
            "Duplicate reference number or opening stock entry already exists.",
            409,
        )

    return jsonify({"opening_balance": ob.to_dict(product_name=product.name, product_sku=product.sku)}), 201


# ============================================================================
# STOCK IN & STOCK OUT (DRAFT + POSTED + IDEMPOTENCY + CONCURRENCY LOCKING)
# ============================================================================

def _create_stock_tx(ctx: AuthContext, tx_type: str):
    payload, err = parse_json_payload(CreateStockTransactionSchema)
    if err is not None:
        return err

    # Idempotency guard: prevent duplicate posting on retry
    if payload.idempotency_key:
        existing = db.session.execute(
            select(StockTransaction).where(
                StockTransaction.organization_id == ctx.organization_id,
                StockTransaction.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return api_error(
                "DUPLICATE_TRANSACTION",
                f"Transaction with idempotency key '{payload.idempotency_key}' was already submitted.",
                409,
            )

    try:
        wh = ensure_warehouse_authorized(ctx, payload.warehouse_id, payload.branch_id)
        prepared: list[tuple[InventoryProduct, ConversionResult, Decimal | None]] = []
        for item in payload.items:
            prod = resolve_product(ctx.organization_id, item.product_id)
            conv = convert_quantity(
                ctx.organization_id, prod, item.input_unit, item.quantity, item.packaging_id
            )
            cost = q4(item.unit_cost_per_kg) if item.unit_cost_per_kg is not None else None
            prepared.append((prod, conv, cost))
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    now = datetime.now(timezone.utc)
    allow_negative = get_organization_allow_negative(ctx.organization_id)
    is_outflow = tx_type == "stock_out"

    tx = StockTransaction(
        organization_id=ctx.organization_id,
        branch_id=wh.branch_id,
        warehouse_id=wh.id,
        transaction_type=tx_type,
        status=payload.status,
        reference_number=payload.reference_number,
        idempotency_key=payload.idempotency_key,
        transaction_date=payload.transaction_date or now,
        supplier_reference=payload.supplier_reference,
        reason=payload.reason,
        notes=payload.notes,
        created_by=ctx.user_id,
        posted_by=ctx.user_id if payload.status == "posted" else None,
        posted_at=now if payload.status == "posted" else None,
    )
    db.session.add(tx)
    try:
        db.session.flush()
        for prod, conv, unit_cost in prepared:
            signed_kg = -conv.quantity_kg if is_outflow else conv.quantity_kg
            balance_after: Decimal | None = None
            if payload.status == "posted":
                bal = lock_or_create_balance(ctx.organization_id, wh.branch_id, wh.id, prod.id)
                balance_after = apply_stock_movement(
                    balance=bal,
                    product=prod,
                    signed_kg=signed_kg,
                    conv=conv,
                    allow_negative=allow_negative,
                    unit_cost_per_kg=unit_cost if not is_outflow else None,
                )
            total_cost = q4(conv.quantity_kg * unit_cost) if unit_cost is not None else None
            db.session.add(
                StockTransactionItem(
                    organization_id=ctx.organization_id,
                    transaction_id=tx.id,
                    branch_id=wh.branch_id,
                    warehouse_id=wh.id,
                    product_id=prod.id,
                    input_unit=conv.input_unit,
                    input_quantity=conv.input_quantity,
                    packaging_id=conv.packaging_id,
                    packaging_label_snapshot=conv.packaging_label,
                    kg_per_bag_snapshot=conv.kg_per_bag,
                    bag_quantity=conv.bag_quantity,
                    quantity_kg=conv.quantity_kg,
                    signed_quantity_kg=signed_kg,
                    balance_after_kg=balance_after,
                    unit_cost_per_kg=unit_cost,
                    total_cost=total_cost,
                )
            )

        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=wh.branch_id,
            action=f"inventory.{tx_type}_{payload.status}",
            resource_type="stock_transaction",
            resource_id=tx.id,
            details={"reference_number": tx.reference_number, "item_count": len(prepared)},
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error(
            "DUPLICATE_REFERENCE",
            "A stock transaction with this reference number or idempotency key already exists.",
            409,
        )

    return jsonify({"transaction": _hydrate_transactions(ctx, [tx])[0]}), 201


def _post_draft_tx(ctx: AuthContext, tx_id: UUID, expected_type: str):
    tx = db.session.execute(
        select(StockTransaction)
        .where(
            StockTransaction.id == tx_id,
            StockTransaction.organization_id == ctx.organization_id,
            StockTransaction.transaction_type == expected_type,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if tx is None:
        return api_error("TRANSACTION_NOT_FOUND", "Stock transaction not found.", 404)
    if tx.status == "posted":
        return api_error("ALREADY_POSTED", "This transaction has already been posted.", 409)
    if tx.status != "draft":
        return api_error("INVALID_STATUS", f"Cannot post transaction in status '{tx.status}'.", 400)

    try:
        ensure_warehouse_authorized(ctx, tx.warehouse_id, tx.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    items = db.session.execute(
        select(StockTransactionItem).where(
            StockTransactionItem.organization_id == ctx.organization_id,
            StockTransactionItem.transaction_id == tx.id,
        )
    ).scalars().all()
    allow_negative = get_organization_allow_negative(ctx.organization_id)
    is_outflow = expected_type == "stock_out"

    try:
        for it in items:
            prod = resolve_product(ctx.organization_id, it.product_id, require_active=False)
            conv = ConversionResult(
                input_unit=it.input_unit,
                input_quantity=q4(it.input_quantity),
                quantity_kg=q4(it.quantity_kg),
                bag_quantity=q4(it.bag_quantity) if it.bag_quantity is not None else None,
                packaging_id=it.packaging_id,
                packaging_label=it.packaging_label_snapshot,
                kg_per_bag=q4(it.kg_per_bag_snapshot) if it.kg_per_bag_snapshot is not None else None,
            )
            bal = lock_or_create_balance(ctx.organization_id, tx.branch_id, tx.warehouse_id, prod.id)
            new_avail = apply_stock_movement(
                balance=bal,
                product=prod,
                signed_kg=q4(it.signed_quantity_kg),
                conv=conv,
                allow_negative=allow_negative,
                unit_cost_per_kg=q4(it.unit_cost_per_kg) if (it.unit_cost_per_kg is not None and not is_outflow) else None,
            )
            it.balance_after_kg = new_avail

        now = datetime.now(timezone.utc)
        tx.status = "posted"
        tx.posted_by = ctx.user_id
        tx.posted_at = now
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=tx.branch_id,
            action=f"inventory.{expected_type}_posted",
            resource_type="stock_transaction",
            resource_id=tx.id,
            details={"reference_number": tx.reference_number},
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"transaction": _hydrate_transactions(ctx, [tx])[0]}), 200


def _list_stock_txs(ctx: AuthContext, tx_type: str):
    status = request.args.get("status")
    page = max(int(request.args.get("page", "1")), 1)
    per_page = min(max(int(request.args.get("per_page", "30")), 1), 100)

    stmt = select(StockTransaction).where(
        StockTransaction.organization_id == ctx.organization_id,
        StockTransaction.transaction_type == tx_type,
    )
    scope_clause = _scope_branch_clause(ctx, StockTransaction.branch_id)
    if scope_clause is not None:
        stmt = stmt.where(scope_clause)
    if status in {"draft", "posted", "reversed", "cancelled"}:
        stmt = stmt.where(StockTransaction.status == status)

    total = int(db.session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    txs = (
        db.session.execute(
            stmt.order_by(StockTransaction.created_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
        )
        .scalars()
        .all()
    )
    return jsonify(
        {
            "transactions": _hydrate_transactions(ctx, list(txs)),
            "pagination": {"page": page, "per_page": per_page, "total": total},
        }
    ), 200


@inventory_stock_bp.get("/stock-in")
@require_permission("inventory.view", module="admin")
def list_stock_in():
    return _list_stock_txs(g.auth, "stock_in")


@inventory_stock_bp.post("/stock-in")
@require_permission("inventory.stock_in", module="admin")
def create_stock_in():
    return _create_stock_tx(g.auth, "stock_in")


@inventory_stock_bp.post("/stock-in/<uuid:tx_id>/post")
@require_permission("inventory.stock_in", module="admin")
def post_stock_in(tx_id: UUID):
    return _post_draft_tx(g.auth, tx_id, "stock_in")


@inventory_stock_bp.get("/stock-out")
@require_permission("inventory.view", module="admin")
def list_stock_out():
    return _list_stock_txs(g.auth, "stock_out")


@inventory_stock_bp.post("/stock-out")
@require_permission("inventory.stock_out", module="admin")
def create_stock_out():
    return _create_stock_tx(g.auth, "stock_out")


@inventory_stock_bp.post("/stock-out/<uuid:tx_id>/post")
@require_permission("inventory.stock_out", module="admin")
def post_stock_out(tx_id: UUID):
    return _post_draft_tx(g.auth, tx_id, "stock_out")


@inventory_stock_bp.delete("/transactions/<uuid:tx_id>")
@require_permission("inventory.view", module="admin")
def delete_transaction_forbidden(tx_id: UUID):
    ctx: AuthContext = g.auth
    tx = db.session.execute(
        select(StockTransaction).where(
            StockTransaction.id == tx_id,
            StockTransaction.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if tx is None:
        return api_error("TRANSACTION_NOT_FOUND", "Stock transaction not found.", 404)
    return api_error(
        "IMMUTABLE_TRANSACTION",
        "Stock transactions are immutable and cannot be deleted. Use a reversal adjustment.",
        405,
    )


# ============================================================================
# STOCK ADJUSTMENTS (APPROVAL & REVERSAL — NEVER DELETED)
# ============================================================================

def _hydrate_adjustments(ctx: AuthContext, adjs: list[StockAdjustment]) -> list[dict]:
    if not adjs:
        return []
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id
            )
        ).scalars().all()
    }
    branches = {
        b.id: b.name
        for b in db.session.execute(
            select(Branch).where(Branch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    whs = {
        w.id: w.name
        for w in db.session.execute(
            select(Warehouse).where(Warehouse.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    return [
        a.to_dict(
            product_name=prods.get(a.product_id, (None, None))[0],
            product_sku=prods.get(a.product_id, (None, None))[1],
            branch_name=branches.get(a.branch_id),
            warehouse_name=whs.get(a.warehouse_id),
            created_by_name=users.get(a.created_by),
        )
        for a in adjs
    ]


@inventory_stock_bp.get("/adjustments")
@require_permission("inventory.view", module="admin")
def list_adjustments():
    ctx: AuthContext = g.auth
    stmt = select(StockAdjustment).where(
        StockAdjustment.organization_id == ctx.organization_id
    )
    scope_clause = _scope_branch_clause(ctx, StockAdjustment.branch_id)
    if scope_clause is not None:
        stmt = stmt.where(scope_clause)
    adjs = db.session.execute(stmt.order_by(StockAdjustment.created_at.desc())).scalars().all()
    return jsonify({"adjustments": _hydrate_adjustments(ctx, list(adjs))}), 200


@inventory_stock_bp.post("/adjustments")
@require_permission("inventory.adjust", module="admin")
def create_adjustment():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateAdjustmentSchema)
    if err is not None:
        return err

    try:
        wh = ensure_warehouse_authorized(ctx, payload.warehouse_id, payload.branch_id)
        product = resolve_product(ctx.organization_id, payload.product_id)
        conv = convert_quantity(
            ctx.organization_id,
            product,
            payload.input_unit,
            payload.quantity,
            payload.packaging_id,
        )
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    signed_kg = conv.quantity_kg if payload.adjustment_type == "increase" else -conv.quantity_kg
    allow_negative = get_organization_allow_negative(ctx.organization_id)
    now = datetime.now(timezone.utc)

    # Post immediately if approval not requested AND actor has approve or is org/district/branch manager;
    # otherwise create pending_approval for explicit approval workflow.
    post_now = not payload.require_approval

    try:
        bal = lock_or_create_balance(ctx.organization_id, wh.branch_id, wh.id, product.id)
        prev_kg = q4(bal.available_kg)
        projected_new = q4(prev_kg + signed_kg)
        if not allow_negative and projected_new < 0:
            raise InventoryError(
                "INSUFFICIENT_STOCK",
                f"Adjustment would make stock negative ({projected_new} KG). Available: {prev_kg} KG.",
                400,
            )

        tx_id: UUID | None = None
        if post_now:
            tx_type = "adjustment_in" if signed_kg > 0 else "adjustment_out"
            tx = StockTransaction(
                organization_id=ctx.organization_id,
                branch_id=wh.branch_id,
                warehouse_id=wh.id,
                transaction_type=tx_type,
                status="posted",
                reference_number=payload.reference_number,
                transaction_date=now,
                reason=payload.reason,
                notes=payload.notes,
                created_by=ctx.user_id,
                posted_by=ctx.user_id,
                posted_at=now,
            )
            db.session.add(tx)
            db.session.flush()
            tx_id = tx.id

            new_avail = apply_stock_movement(
                balance=bal,
                product=product,
                signed_kg=signed_kg,
                conv=conv,
                allow_negative=allow_negative,
            )
            db.session.add(
                StockTransactionItem(
                    organization_id=ctx.organization_id,
                    transaction_id=tx.id,
                    branch_id=wh.branch_id,
                    warehouse_id=wh.id,
                    product_id=product.id,
                    input_unit=conv.input_unit,
                    input_quantity=conv.input_quantity,
                    packaging_id=conv.packaging_id,
                    packaging_label_snapshot=conv.packaging_label,
                    kg_per_bag_snapshot=conv.kg_per_bag,
                    bag_quantity=conv.bag_quantity,
                    quantity_kg=conv.quantity_kg,
                    signed_quantity_kg=signed_kg,
                    balance_after_kg=new_avail,
                )
            )
        else:
            new_avail = projected_new

        adj = StockAdjustment(
            organization_id=ctx.organization_id,
            branch_id=wh.branch_id,
            warehouse_id=wh.id,
            product_id=product.id,
            transaction_id=tx_id,
            reference_number=payload.reference_number,
            adjustment_type=payload.adjustment_type,
            reason=payload.reason,
            notes=payload.notes,
            input_unit=conv.input_unit,
            input_quantity=conv.input_quantity,
            packaging_id=conv.packaging_id,
            kg_per_bag_snapshot=conv.kg_per_bag,
            bag_quantity=conv.bag_quantity,
            previous_stock_kg=prev_kg,
            adjustment_kg=signed_kg,
            new_stock_kg=new_avail,
            status="posted" if post_now else "pending_approval",
            created_by=ctx.user_id,
            approved_by=ctx.user_id if post_now else None,
            approved_at=now if post_now else None,
        )
        db.session.add(adj)
        db.session.flush()

        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=wh.branch_id,
            action=f"inventory.adjustment_{adj.status}",
            resource_type="stock_adjustment",
            resource_id=adj.id,
            details={"reference_number": adj.reference_number, "adjustment_kg": str(signed_kg), "reason": adj.reason},
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("DUPLICATE_REFERENCE", "Adjustment reference number already exists.", 409)

    return jsonify({"adjustment": _hydrate_adjustments(ctx, [adj])[0]}), 201


@inventory_stock_bp.post("/adjustments/<uuid:adj_id>/approve")
@require_permission("inventory.approve", module="admin")
def approve_adjustment(adj_id: UUID):
    ctx: AuthContext = g.auth
    adj = db.session.execute(
        select(StockAdjustment)
        .where(
            StockAdjustment.id == adj_id,
            StockAdjustment.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if adj is None:
        return api_error("ADJUSTMENT_NOT_FOUND", "Adjustment not found.", 404)
    if adj.status != "pending_approval":
        return api_error("INVALID_STATUS", f"Adjustment is already '{adj.status}'.", 409)

    try:
        ensure_warehouse_authorized(ctx, adj.warehouse_id, adj.branch_id)
        prod = resolve_product(ctx.organization_id, adj.product_id, require_active=False)
        bal = lock_or_create_balance(ctx.organization_id, adj.branch_id, adj.warehouse_id, prod.id)
        allow_negative = get_organization_allow_negative(ctx.organization_id)
        signed_kg = q4(adj.adjustment_kg)
        conv = ConversionResult(
            input_unit=adj.input_unit,
            input_quantity=q4(adj.input_quantity),
            quantity_kg=abs(signed_kg),
            bag_quantity=q4(adj.bag_quantity) if adj.bag_quantity is not None else None,
            packaging_id=adj.packaging_id,
            packaging_label=None,
            kg_per_bag=q4(adj.kg_per_bag_snapshot) if adj.kg_per_bag_snapshot is not None else None,
        )
        now = datetime.now(timezone.utc)
        adj.previous_stock_kg = q4(bal.available_kg)
        new_avail = apply_stock_movement(
            balance=bal,
            product=prod,
            signed_kg=signed_kg,
            conv=conv,
            allow_negative=allow_negative,
        )
        tx = StockTransaction(
            organization_id=ctx.organization_id,
            branch_id=adj.branch_id,
            warehouse_id=adj.warehouse_id,
            transaction_type="adjustment_in" if signed_kg > 0 else "adjustment_out",
            status="posted",
            reference_number=adj.reference_number,
            transaction_date=now,
            reason=adj.reason,
            notes=adj.notes,
            created_by=adj.created_by,
            posted_by=ctx.user_id,
            posted_at=now,
        )
        db.session.add(tx)
        db.session.flush()
        db.session.add(
            StockTransactionItem(
                organization_id=ctx.organization_id,
                transaction_id=tx.id,
                branch_id=adj.branch_id,
                warehouse_id=adj.warehouse_id,
                product_id=prod.id,
                input_unit=conv.input_unit,
                input_quantity=conv.input_quantity,
                packaging_id=conv.packaging_id,
                packaging_label_snapshot=conv.packaging_label,
                kg_per_bag_snapshot=conv.kg_per_bag,
                bag_quantity=conv.bag_quantity,
                quantity_kg=conv.quantity_kg,
                signed_quantity_kg=signed_kg,
                balance_after_kg=new_avail,
            )
        )
        adj.transaction_id = tx.id
        adj.new_stock_kg = new_avail
        adj.status = "posted"
        adj.approved_by = ctx.user_id
        adj.approved_at = now
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=adj.branch_id,
            action="inventory.adjustment_approved",
            resource_type="stock_adjustment",
            resource_id=adj.id,
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"adjustment": _hydrate_adjustments(ctx, [adj])[0]}), 200


@inventory_stock_bp.post("/adjustments/<uuid:adj_id>/reverse")
@require_permission("inventory.approve", module="admin")
def reverse_adjustment(adj_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(ReverseAdjustmentSchema)
    if err is not None:
        return err

    adj = db.session.execute(
        select(StockAdjustment)
        .where(
            StockAdjustment.id == adj_id,
            StockAdjustment.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if adj is None:
        return api_error("ADJUSTMENT_NOT_FOUND", "Adjustment not found.", 404)
    if adj.status == "reversed":
        return api_error("ALREADY_REVERSED", "This adjustment has already been reversed.", 409)
    if adj.status != "posted":
        return api_error("INVALID_STATUS", "Only posted adjustments can be reversed.", 400)

    try:
        ensure_warehouse_authorized(ctx, adj.warehouse_id, adj.branch_id)
        prod = resolve_product(ctx.organization_id, adj.product_id, require_active=False)
        bal = lock_or_create_balance(ctx.organization_id, adj.branch_id, adj.warehouse_id, prod.id)
        allow_negative = get_organization_allow_negative(ctx.organization_id)
        reverse_signed_kg = -q4(adj.adjustment_kg)
        conv = ConversionResult(
            input_unit=adj.input_unit,
            input_quantity=q4(adj.input_quantity),
            quantity_kg=abs(reverse_signed_kg),
            bag_quantity=q4(adj.bag_quantity) if adj.bag_quantity is not None else None,
            packaging_id=adj.packaging_id,
            packaging_label=None,
            kg_per_bag=q4(adj.kg_per_bag_snapshot) if adj.kg_per_bag_snapshot is not None else None,
        )
        now = datetime.now(timezone.utc)
        new_avail = apply_stock_movement(
            balance=bal,
            product=prod,
            signed_kg=reverse_signed_kg,
            conv=conv,
            allow_negative=allow_negative,
        )
        rev_tx = StockTransaction(
            organization_id=ctx.organization_id,
            branch_id=adj.branch_id,
            warehouse_id=adj.warehouse_id,
            transaction_type="adjustment_reversal",
            status="posted",
            reference_number=f"{adj.reference_number}-REV",
            transaction_date=now,
            reason=payload.reason,
            reversed_transaction_id=adj.transaction_id,
            created_by=ctx.user_id,
            posted_by=ctx.user_id,
            posted_at=now,
        )
        db.session.add(rev_tx)
        db.session.flush()
        db.session.add(
            StockTransactionItem(
                organization_id=ctx.organization_id,
                transaction_id=rev_tx.id,
                branch_id=adj.branch_id,
                warehouse_id=adj.warehouse_id,
                product_id=prod.id,
                input_unit=conv.input_unit,
                input_quantity=conv.input_quantity,
                packaging_id=conv.packaging_id,
                packaging_label_snapshot=conv.packaging_label,
                kg_per_bag_snapshot=conv.kg_per_bag,
                bag_quantity=conv.bag_quantity,
                quantity_kg=conv.quantity_kg,
                signed_quantity_kg=reverse_signed_kg,
                balance_after_kg=new_avail,
            )
        )
        adj.status = "reversed"
        adj.reversal_transaction_id = rev_tx.id
        adj.reversed_by = ctx.user_id
        adj.reversed_at = now
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=adj.branch_id,
            action="inventory.adjustment_reversed",
            resource_type="stock_adjustment",
            resource_id=adj.id,
            details={"reversal_ref": rev_tx.reference_number, "reason": payload.reason},
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"adjustment": _hydrate_adjustments(ctx, [adj])[0]}), 200


@inventory_stock_bp.delete("/adjustments/<uuid:adj_id>")
@require_permission("inventory.adjust", module="admin")
def delete_adjustment_forbidden(adj_id: UUID):
    ctx: AuthContext = g.auth
    adj = db.session.execute(
        select(StockAdjustment).where(
            StockAdjustment.id == adj_id,
            StockAdjustment.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if adj is None:
        return api_error("ADJUSTMENT_NOT_FOUND", "Adjustment not found.", 404)
    return api_error(
        "ADJUSTMENT_IMMUTABLE",
        "Posted adjustments cannot be deleted. Use POST /adjustments/<id>/reverse to create a compensating reversal.",
        405,
    )
