from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Branch
from app.models.inventory import (
    InventoryProduct,
    StockTransaction,
    StockTransactionItem,
    StockTransfer,
    StockTransferItem,
    Warehouse,
)
from app.schemas.inventory import CreateTransferSchema, ReceiveTransferSchema
from app.security.rbac import AuthContext, require_permission
from app.services.audit_service import record_audit_event
from app.services.inventory_service import (
    ConversionResult,
    InventoryError,
    ZERO,
    apply_stock_movement,
    convert_quantity,
    ensure_warehouse_authorized,
    lock_or_create_balance,
    q4,
    resolve_product,
)

inventory_transfers_bp = Blueprint(
    "inventory_transfers", __name__, url_prefix="/api/v1/inventory/transfers"
)


def _hydrate_transfers(ctx: AuthContext, transfers: list[StockTransfer]) -> list[dict]:
    if not transfers:
        return []
    t_ids = [t.id for t in transfers]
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
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id
            )
        ).scalars().all()
    }
    item_rows = db.session.execute(
        select(StockTransferItem).where(
            StockTransferItem.organization_id == ctx.organization_id,
            StockTransferItem.transfer_id.in_(t_ids),
        )
    ).scalars().all()
    by_t: dict[UUID, list[dict]] = {tid: [] for tid in t_ids}
    for it in item_rows:
        p_name, p_sku = prods.get(it.product_id, (None, None))
        by_t[it.transfer_id].append(it.to_dict(product_name=p_name, product_sku=p_sku))

    return [
        t.to_dict(
            items=by_t.get(t.id, []),
            source_branch_name=branches.get(t.source_branch_id),
            source_warehouse_name=whs.get(t.source_warehouse_id),
            destination_branch_name=branches.get(t.destination_branch_id),
            destination_warehouse_name=whs.get(t.destination_warehouse_id),
        )
        for t in transfers
    ]


@inventory_transfers_bp.get("")
@require_permission("inventory.view", module="admin")
def list_transfers():
    ctx: AuthContext = g.auth
    status = request.args.get("status")

    stmt = select(StockTransfer).where(
        StockTransfer.organization_id == ctx.organization_id
    )
    if ctx.scope_level == "district" and ctx.district_id:
        dist_branches = select(Branch.id).where(
            Branch.organization_id == ctx.organization_id,
            Branch.district_id == ctx.district_id,
        )
        stmt = stmt.where(
            or_(
                StockTransfer.source_branch_id.in_(dist_branches),
                StockTransfer.destination_branch_id.in_(dist_branches),
            )
        )
    elif ctx.scope_level == "branch":
        if ctx.branch_ids:
            stmt = stmt.where(
                or_(
                    StockTransfer.source_branch_id.in_(ctx.branch_ids),
                    StockTransfer.destination_branch_id.in_(ctx.branch_ids),
                )
            )
        else:
            stmt = stmt.where(StockTransfer.id.is_(None))

    if status in {"draft", "dispatched", "in_transit", "partially_received", "received", "cancelled"}:
        stmt = stmt.where(StockTransfer.status == status)

    rows = db.session.execute(stmt.order_by(StockTransfer.created_at.desc())).scalars().all()
    return jsonify({"transfers": _hydrate_transfers(ctx, list(rows))}), 200


@inventory_transfers_bp.post("")
@require_permission("inventory.transfer", module="admin")
def create_transfer():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateTransferSchema)
    if err is not None:
        return err

    try:
        # Source warehouse must be authorized for actor; destination warehouse must be in SAME org
        src_wh = ensure_warehouse_authorized(
            ctx, payload.source_warehouse_id, payload.source_branch_id, require_branch_auth=True
        )
        dst_wh = ensure_warehouse_authorized(
            ctx,
            payload.destination_warehouse_id,
            payload.destination_branch_id,
            require_branch_auth=False,
        )
        prepared: list[tuple[InventoryProduct, ConversionResult]] = []
        for item in payload.items:
            prod = resolve_product(ctx.organization_id, item.product_id)
            conv = convert_quantity(
                ctx.organization_id, prod, item.input_unit, item.quantity, item.packaging_id
            )
            prepared.append((prod, conv))
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    transfer = StockTransfer(
        organization_id=ctx.organization_id,
        source_branch_id=src_wh.branch_id,
        source_warehouse_id=src_wh.id,
        destination_branch_id=dst_wh.branch_id,
        destination_warehouse_id=dst_wh.id,
        transfer_reference=payload.transfer_reference,
        status="draft",
        notes=payload.notes,
        created_by=ctx.user_id,
    )
    db.session.add(transfer)
    try:
        db.session.flush()
        for prod, conv in prepared:
            db.session.add(
                StockTransferItem(
                    organization_id=ctx.organization_id,
                    transfer_id=transfer.id,
                    product_id=prod.id,
                    input_unit=conv.input_unit,
                    packaging_id=conv.packaging_id,
                    packaging_label_snapshot=conv.packaging_label,
                    kg_per_bag_snapshot=conv.kg_per_bag,
                    requested_quantity=conv.input_quantity,
                    requested_kg=conv.quantity_kg,
                    dispatched_kg=ZERO,
                    received_kg=ZERO,
                    damaged_kg=ZERO,
                    shortage_kg=ZERO,
                )
            )
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=src_wh.branch_id,
            action="inventory.transfer_created",
            resource_type="stock_transfer",
            resource_id=transfer.id,
            details={"reference": transfer.transfer_reference},
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error(
            "TRANSFER_DUPLICATE",
            "A transfer with this reference already exists.",
            409,
        )

    return jsonify({"transfer": _hydrate_transfers(ctx, [transfer])[0]}), 201


@inventory_transfers_bp.get("/<uuid:transfer_id>")
@require_permission("inventory.view", module="admin")
def get_transfer(transfer_id: UUID):
    ctx: AuthContext = g.auth
    transfer = db.session.execute(
        select(StockTransfer).where(
            StockTransfer.id == transfer_id,
            StockTransfer.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if transfer is None:
        return api_error("TRANSFER_NOT_FOUND", "Stock transfer not found.", 404)
    return jsonify({"transfer": _hydrate_transfers(ctx, [transfer])[0]}), 200


@inventory_transfers_bp.post("/<uuid:transfer_id>/dispatch")
@require_permission("inventory.transfer", module="admin")
def dispatch_transfer(transfer_id: UUID):
    ctx: AuthContext = g.auth
    transfer = db.session.execute(
        select(StockTransfer)
        .where(
            StockTransfer.id == transfer_id,
            StockTransfer.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if transfer is None:
        return api_error("TRANSFER_NOT_FOUND", "Stock transfer not found.", 404)
    if transfer.status != "draft":
        return api_error(
            "INVALID_TRANSFER_STATE",
            f"Transfer cannot be dispatched from status '{transfer.status}'.",
            409,
        )

    try:
        ensure_warehouse_authorized(
            ctx, transfer.source_warehouse_id, transfer.source_branch_id, require_branch_auth=True
        )
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    items = db.session.execute(
        select(StockTransferItem)
        .where(
            StockTransferItem.organization_id == ctx.organization_id,
            StockTransferItem.transfer_id == transfer.id,
        )
        .with_for_update()
    ).scalars().all()
    if not items:
        return api_error("EMPTY_TRANSFER", "Transfer has no line items.", 400)

    now = datetime.now(timezone.utc)
    tx = StockTransaction(
        organization_id=ctx.organization_id,
        branch_id=transfer.source_branch_id,
        warehouse_id=transfer.source_warehouse_id,
        transaction_type="transfer_out",
        status="posted",
        reference_number=f"{transfer.transfer_reference}-DISP",
        transaction_date=now,
        source_transfer_id=transfer.id,
        notes=transfer.notes,
        created_by=ctx.user_id,
        posted_by=ctx.user_id,
        posted_at=now,
    )
    db.session.add(tx)
    try:
        db.session.flush()
        for it in items:
            prod = resolve_product(ctx.organization_id, it.product_id, require_active=False)
            bal = lock_or_create_balance(
                ctx.organization_id,
                transfer.source_branch_id,
                transfer.source_warehouse_id,
                prod.id,
            )
            qty_kg = q4(it.requested_kg)
            bag_qty = q4(it.requested_quantity) if it.input_unit == "BAG" else None
            conv = ConversionResult(
                input_unit=it.input_unit,
                input_quantity=q4(it.requested_quantity),
                quantity_kg=qty_kg,
                bag_quantity=bag_qty,
                packaging_id=it.packaging_id,
                packaging_label=it.packaging_label_snapshot,
                kg_per_bag=q4(it.kg_per_bag_snapshot) if it.kg_per_bag_snapshot is not None else None,
            )
            # Transfers ALWAYS require available source stock (never allow negative on transfer dispatch)
            new_avail = apply_stock_movement(
                balance=bal,
                product=prod,
                signed_kg=-qty_kg,
                conv=conv,
                allow_negative=False,
            )
            bal.in_transit_out_kg = q4(Decimal(bal.in_transit_out_kg or ZERO) + qty_kg)

            it.dispatched_kg = qty_kg
            it.dispatched_bags = bag_qty
            it.unit_cost_per_kg = bal.weighted_avg_cost_per_kg

            unit_cost = q4(bal.weighted_avg_cost_per_kg) if bal.weighted_avg_cost_per_kg is not None else None
            total_cost = q4(qty_kg * unit_cost) if unit_cost is not None else None
            db.session.add(
                StockTransactionItem(
                    organization_id=ctx.organization_id,
                    transaction_id=tx.id,
                    branch_id=transfer.source_branch_id,
                    warehouse_id=transfer.source_warehouse_id,
                    product_id=prod.id,
                    input_unit=conv.input_unit,
                    input_quantity=conv.input_quantity,
                    packaging_id=conv.packaging_id,
                    packaging_label_snapshot=conv.packaging_label,
                    kg_per_bag_snapshot=conv.kg_per_bag,
                    bag_quantity=conv.bag_quantity,
                    quantity_kg=qty_kg,
                    signed_quantity_kg=-qty_kg,
                    balance_after_kg=new_avail,
                    unit_cost_per_kg=unit_cost,
                    total_cost=total_cost,
                )
            )

        transfer.status = "in_transit"
        transfer.dispatch_date = now
        transfer.dispatched_by = ctx.user_id
        transfer.dispatch_transaction_id = tx.id

        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=transfer.source_branch_id,
            action="inventory.transfer_dispatched",
            resource_type="stock_transfer",
            resource_id=transfer.id,
            details={"reference": transfer.transfer_reference},
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"transfer": _hydrate_transfers(ctx, [transfer])[0]}), 200


@inventory_transfers_bp.post("/<uuid:transfer_id>/receive")
@require_permission("inventory.transfer", module="admin")
def receive_transfer(transfer_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(ReceiveTransferSchema)
    if err is not None:
        return err

    transfer = db.session.execute(
        select(StockTransfer)
        .where(
            StockTransfer.id == transfer_id,
            StockTransfer.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if transfer is None:
        return api_error("TRANSFER_NOT_FOUND", "Stock transfer not found.", 404)
    if transfer.status not in {"dispatched", "in_transit", "partially_received"}:
        return api_error(
            "INVALID_TRANSFER_STATE",
            f"Transfer in status '{transfer.status}' cannot receive stock.",
            409,
        )

    try:
        ensure_warehouse_authorized(
            ctx,
            transfer.destination_warehouse_id,
            transfer.destination_branch_id,
            require_branch_auth=True,
        )
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    items = db.session.execute(
        select(StockTransferItem)
        .where(
            StockTransferItem.organization_id == ctx.organization_id,
            StockTransferItem.transfer_id == transfer.id,
        )
        .with_for_update()
    ).scalars().all()
    items_by_id = {it.id: it for it in items}

    now = datetime.now(timezone.utc)
    receipt_count = int(
        db.session.execute(
            select(StockTransaction.id).where(
                StockTransaction.organization_id == ctx.organization_id,
                StockTransaction.source_transfer_id == transfer.id,
                StockTransaction.transaction_type == "transfer_in",
            )
        ).scalars().all().__len__()
    )
    receipt_ref = f"{transfer.transfer_reference}-RCV-{receipt_count + 1}"

    tx: StockTransaction | None = None
    any_accounted = False

    try:
        for line in payload.items:
            it = items_by_id.get(line.transfer_item_id)
            if it is None:
                raise InventoryError(
                    "INVALID_TRANSFER_ITEM",
                    f"Transfer item '{line.transfer_item_id}' does not belong to this transfer.",
                    400,
                )

            if it.input_unit == "BAG" and it.kg_per_bag_snapshot is not None:
                good_bags = q4(line.received_quantity)
                good_kg = q4(good_bags * q4(it.kg_per_bag_snapshot))
            else:
                good_bags = None
                good_kg = q4(line.received_quantity)

            dmg_kg = q4(line.damaged_kg)
            short_kg = q4(line.shortage_kg)
            total_now = q4(good_kg + dmg_kg + short_kg)
            if total_now <= ZERO:
                continue

            already_accounted = q4(
                Decimal(it.received_kg) + Decimal(it.damaged_kg) + Decimal(it.shortage_kg)
            )
            remaining = q4(Decimal(it.dispatched_kg) - already_accounted)
            if total_now > remaining:
                raise InventoryError(
                    "EXCEEDS_DISPATCHED_QUANTITY",
                    f"Receipt + damaged + shortage ({total_now} KG) exceeds remaining in-transit quantity ({remaining} KG).",
                    400,
                )

            any_accounted = True
            it.received_kg = q4(Decimal(it.received_kg) + good_kg)
            if good_bags is not None:
                it.received_bags = q4(Decimal(it.received_bags or ZERO) + good_bags)
            it.damaged_kg = q4(Decimal(it.damaged_kg) + dmg_kg)
            it.shortage_kg = q4(Decimal(it.shortage_kg) + short_kg)

            # Clear source warehouse in_transit_out_kg via org-validated SECURITY DEFINER helper
            db.session.execute(
                text("SELECT fn_clear_source_in_transit(:oid, :swh, :pid, :kg)"),
                {
                    "oid": str(ctx.organization_id),
                    "swh": str(transfer.source_warehouse_id),
                    "pid": str(it.product_id),
                    "kg": total_now,
                },
            )

            if good_kg > ZERO:
                if tx is None:
                    tx = StockTransaction(
                        organization_id=ctx.organization_id,
                        branch_id=transfer.destination_branch_id,
                        warehouse_id=transfer.destination_warehouse_id,
                        transaction_type="transfer_in",
                        status="posted",
                        reference_number=receipt_ref,
                        transaction_date=now,
                        source_transfer_id=transfer.id,
                        notes=payload.notes,
                        created_by=ctx.user_id,
                        posted_by=ctx.user_id,
                        posted_at=now,
                    )
                    db.session.add(tx)
                    db.session.flush()

                prod = resolve_product(ctx.organization_id, it.product_id, require_active=False)
                dst_bal = lock_or_create_balance(
                    ctx.organization_id,
                    transfer.destination_branch_id,
                    transfer.destination_warehouse_id,
                    prod.id,
                )
                conv = ConversionResult(
                    input_unit=it.input_unit,
                    input_quantity=good_bags if good_bags is not None else good_kg,
                    quantity_kg=good_kg,
                    bag_quantity=good_bags,
                    packaging_id=it.packaging_id,
                    packaging_label=it.packaging_label_snapshot,
                    kg_per_bag=q4(it.kg_per_bag_snapshot) if it.kg_per_bag_snapshot is not None else None,
                )
                unit_cost = q4(it.unit_cost_per_kg) if it.unit_cost_per_kg is not None else None
                new_avail = apply_stock_movement(
                    balance=dst_bal,
                    product=prod,
                    signed_kg=good_kg,
                    conv=conv,
                    allow_negative=False,
                    unit_cost_per_kg=unit_cost,
                )
                total_cost = q4(good_kg * unit_cost) if unit_cost is not None else None
                db.session.add(
                    StockTransactionItem(
                        organization_id=ctx.organization_id,
                        transaction_id=tx.id,
                        branch_id=transfer.destination_branch_id,
                        warehouse_id=transfer.destination_warehouse_id,
                        product_id=prod.id,
                        input_unit=conv.input_unit,
                        input_quantity=conv.input_quantity,
                        packaging_id=conv.packaging_id,
                        packaging_label_snapshot=conv.packaging_label,
                        kg_per_bag_snapshot=conv.kg_per_bag,
                        bag_quantity=conv.bag_quantity,
                        quantity_kg=good_kg,
                        signed_quantity_kg=good_kg,
                        balance_after_kg=new_avail,
                        unit_cost_per_kg=unit_cost,
                        total_cost=total_cost,
                    )
                )

        if not any_accounted:
            raise InventoryError("ZERO_RECEIPT", "At least one positive received, damaged, or shortage quantity is required.", 400)

        all_complete = all(
            q4(Decimal(i.received_kg) + Decimal(i.damaged_kg) + Decimal(i.shortage_kg)) >= q4(i.dispatched_kg)
            for i in items
        )
        transfer.status = "received" if all_complete else "partially_received"
        transfer.received_date = now
        transfer.received_by = ctx.user_id

        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=transfer.destination_branch_id,
            action=f"inventory.transfer_{transfer.status}",
            resource_type="stock_transfer",
            resource_id=transfer.id,
            details={"reference": transfer.transfer_reference, "receipt_ref": receipt_ref},
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"transfer": _hydrate_transfers(ctx, [transfer])[0]}), 200


@inventory_transfers_bp.post("/<uuid:transfer_id>/cancel")
@require_permission("inventory.transfer", module="admin")
def cancel_transfer(transfer_id: UUID):
    ctx: AuthContext = g.auth
    transfer = db.session.execute(
        select(StockTransfer)
        .where(
            StockTransfer.id == transfer_id,
            StockTransfer.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if transfer is None:
        return api_error("TRANSFER_NOT_FOUND", "Stock transfer not found.", 404)
    if transfer.status in {"received", "partially_received", "cancelled"}:
        return api_error(
            "CANNOT_CANCEL_TRANSFER",
            f"Transfer in status '{transfer.status}' cannot be cancelled.",
            409,
        )

    try:
        ensure_warehouse_authorized(
            ctx, transfer.source_warehouse_id, transfer.source_branch_id, require_branch_auth=True
        )
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    now = datetime.now(timezone.utc)
    if transfer.status in {"dispatched", "in_transit"}:
        # Return all in-transit stock cleanly back to source warehouse via compensating transfer_in
        items = db.session.execute(
            select(StockTransferItem)
            .where(
                StockTransferItem.organization_id == ctx.organization_id,
                StockTransferItem.transfer_id == transfer.id,
            )
            .with_for_update()
        ).scalars().all()
        ret_tx = StockTransaction(
            organization_id=ctx.organization_id,
            branch_id=transfer.source_branch_id,
            warehouse_id=transfer.source_warehouse_id,
            transaction_type="transfer_in",
            status="posted",
            reference_number=f"{transfer.transfer_reference}-CANCEL-RET",
            transaction_date=now,
            source_transfer_id=transfer.id,
            reason="Transfer cancelled before receipt; stock returned to source warehouse.",
            created_by=ctx.user_id,
            posted_by=ctx.user_id,
            posted_at=now,
        )
        db.session.add(ret_tx)
        db.session.flush()
        for it in items:
            qty_kg = q4(it.dispatched_kg)
            if qty_kg <= ZERO:
                continue
            prod = resolve_product(ctx.organization_id, it.product_id, require_active=False)
            src_bal = lock_or_create_balance(
                ctx.organization_id,
                transfer.source_branch_id,
                transfer.source_warehouse_id,
                prod.id,
            )
            conv = ConversionResult(
                input_unit=it.input_unit,
                input_quantity=q4(it.dispatched_bags) if it.dispatched_bags is not None else qty_kg,
                quantity_kg=qty_kg,
                bag_quantity=q4(it.dispatched_bags) if it.dispatched_bags is not None else None,
                packaging_id=it.packaging_id,
                packaging_label=it.packaging_label_snapshot,
                kg_per_bag=q4(it.kg_per_bag_snapshot) if it.kg_per_bag_snapshot is not None else None,
            )
            new_avail = apply_stock_movement(
                balance=src_bal,
                product=prod,
                signed_kg=qty_kg,
                conv=conv,
                allow_negative=False,
            )
            src_bal.in_transit_out_kg = max(
                ZERO, q4(Decimal(src_bal.in_transit_out_kg or ZERO) - qty_kg)
            )
            db.session.add(
                StockTransactionItem(
                    organization_id=ctx.organization_id,
                    transaction_id=ret_tx.id,
                    branch_id=transfer.source_branch_id,
                    warehouse_id=transfer.source_warehouse_id,
                    product_id=prod.id,
                    input_unit=conv.input_unit,
                    input_quantity=conv.input_quantity,
                    packaging_id=conv.packaging_id,
                    packaging_label_snapshot=conv.packaging_label,
                    kg_per_bag_snapshot=conv.kg_per_bag,
                    bag_quantity=conv.bag_quantity,
                    quantity_kg=qty_kg,
                    signed_quantity_kg=qty_kg,
                    balance_after_kg=new_avail,
                )
            )

    transfer.status = "cancelled"
    transfer.cancelled_by = ctx.user_id
    transfer.cancelled_at = now
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=transfer.source_branch_id,
        action="inventory.transfer_cancelled",
        resource_type="stock_transfer",
        resource_id=transfer.id,
        details={"reference": transfer.transfer_reference},
    )
    db.session.commit()
    return jsonify({"transfer": _hydrate_transfers(ctx, [transfer])[0]}), 200
