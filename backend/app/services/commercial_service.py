from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select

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
from app.models.inventory import StockTransaction, StockTransactionItem
from app.security.rbac import AuthContext
from app.services.audit_service import record_audit_event
from app.services.inventory_service import (
    ZERO,
    apply_stock_movement,
    convert_quantity,
    ensure_warehouse_authorized,
    lock_or_create_balance,
    q4,
    resolve_product,
)

HUNDRED = Decimal("100")


class CommercialError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def next_seq(org_id: UUID, model, col, prefix: str) -> str:
    cnt = (
        db.session.execute(
            select(func.count(model.id)).where(model.organization_id == org_id)
        ).scalar_one()
        or 0
    )
    seq = cnt + 1
    while True:
        candidate = f"{prefix}-{seq:05d}"
        exists = db.session.execute(
            select(model.id).where(model.organization_id == org_id, col == candidate)
        ).scalar_one_or_none()
        if exists is None:
            return candidate
        seq += 1


def compute_line_amounts(
    quantity_kg: Decimal,
    unit_price_per_kg: Decimal,
    discount_pct: Decimal,
    tax_pct: Decimal,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    subtotal = q4(q4(quantity_kg) * q4(unit_price_per_kg))
    discount = q4((subtotal * q4(discount_pct)) / HUNDRED)
    taxable = q4(subtotal - discount)
    tax = q4((taxable * q4(tax_pct)) / HUNDRED)
    total = q4(taxable + tax)
    return subtotal, discount, tax, total


def receive_purchase_order_goods(
    ctx: AuthContext,
    *,
    po: PurchaseOrder,
    payload,
) -> PurchaseReceipt:
    """Receives goods against an approved/partially_received PO via Phase 2 inventory services."""
    if po.status not in ("approved", "partially_received"):
        raise CommercialError(
            "PO_NOT_RECEIVABLE",
            f"Purchase order '{po.po_number}' in '{po.status}' status cannot receive goods.",
            409,
        )

    if payload.idempotency_key:
        dup = db.session.execute(
            select(PurchaseReceipt).where(
                PurchaseReceipt.organization_id == ctx.organization_id,
                PurchaseReceipt.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise CommercialError(
                "DUPLICATE_IDEMPOTENCY_KEY",
                "A purchase receipt with this idempotency key has already been processed.",
                409,
            )

    wh = ensure_warehouse_authorized(ctx, payload.warehouse_id, expected_branch_id=po.branch_id)
    po_items = {
        it.id: it
        for it in db.session.execute(
            select(PurchaseOrderItem)
            .where(
                PurchaseOrderItem.organization_id == ctx.organization_id,
                PurchaseOrderItem.purchase_order_id == po.id,
            )
            .with_for_update()
        ).scalars().all()
    }

    receipt_number = payload.receipt_number or next_seq(
        ctx.organization_id, PurchaseReceipt, PurchaseReceipt.receipt_number, "GRN"
    )
    now = datetime.now(timezone.utc)

    # Pre-validate lines and compute total received/rejected
    prepared = []
    total_rec_kg = ZERO
    total_rej_kg = ZERO
    for line in payload.items:
        poi = po_items.get(line.purchase_order_item_id)
        if poi is None:
            raise CommercialError(
                "PO_ITEM_NOT_FOUND",
                "Specified item does not belong to this purchase order.",
                404,
            )
        prod = resolve_product(ctx.organization_id, poi.product_id, require_active=False)
        conv = None
        rec_kg = ZERO
        if line.quantity > ZERO:
            conv = convert_quantity(
                ctx.organization_id,
                prod,
                line.input_unit,
                line.quantity,
                line.packaging_id or (poi.packaging_id if line.input_unit == "BAG" else None),
            )
            rec_kg = conv.quantity_kg
        rej_kg = q4(line.rejected_kg)
        if rec_kg <= ZERO and rej_kg <= ZERO:
            raise CommercialError(
                "EMPTY_RECEIPT_LINE",
                "Each receiving line must specify positive received quantity or rejected KG.",
                400,
            )
        remaining = q4(q4(poi.ordered_kg) - q4(poi.received_kg))
        if rec_kg > remaining:
            raise CommercialError(
                "RECEIPT_EXCEEDS_ORDERED",
                f"Cannot receive {rec_kg} KG of '{prod.name}'; only {remaining} KG remaining on PO {po.po_number}.",
                400,
            )
        prepared.append((poi, prod, conv, rec_kg, rej_kg, line))
        total_rec_kg = q4(total_rec_kg + rec_kg)
        total_rej_kg = q4(total_rej_kg + rej_kg)

    tx = None
    if total_rec_kg > ZERO:
        tx = StockTransaction(
            organization_id=ctx.organization_id,
            branch_id=po.branch_id,
            warehouse_id=wh.id,
            transaction_type="purchase_receipt",
            status="posted",
            reference_number=f"TX-{receipt_number}",
            idempotency_key=f"grn-{payload.idempotency_key}" if payload.idempotency_key else None,
            transaction_date=now,
            supplier_reference=payload.supplier_invoice_ref,
            reason=f"Purchase receipt {receipt_number} for PO {po.po_number}",
            notes=payload.notes,
            created_by=ctx.user_id,
            posted_by=ctx.user_id,
            posted_at=now,
        )
        db.session.add(tx)
        db.session.flush()

    receipt = PurchaseReceipt(
        organization_id=ctx.organization_id,
        branch_id=po.branch_id,
        purchase_order_id=po.id,
        supplier_id=po.supplier_id,
        warehouse_id=wh.id,
        receipt_number=receipt_number,
        idempotency_key=payload.idempotency_key,
        receipt_date=now,
        supplier_invoice_ref=payload.supplier_invoice_ref,
        vehicle_number=payload.vehicle_number,
        stock_transaction_id=tx.id if tx else None,
        total_received_kg=total_rec_kg,
        total_rejected_kg=total_rej_kg,
        notes=payload.notes,
        received_by=ctx.user_id,
    )
    db.session.add(receipt)
    db.session.flush()

    if tx is not None:
        tx.source_purchase_receipt_id = receipt.id

    for poi, prod, conv, rec_kg, rej_kg, line in prepared:
        unit_cost = q4(poi.unit_price_per_kg)
        if conv is not None and rec_kg > ZERO and tx is not None:
            bal = lock_or_create_balance(ctx.organization_id, po.branch_id, wh.id, prod.id)
            new_bal = apply_stock_movement(
                balance=bal,
                product=prod,
                signed_kg=rec_kg,
                conv=conv,
                allow_negative=False,
                unit_cost_per_kg=unit_cost,
            )
            db.session.add(
                StockTransactionItem(
                    organization_id=ctx.organization_id,
                    transaction_id=tx.id,
                    branch_id=po.branch_id,
                    warehouse_id=wh.id,
                    product_id=prod.id,
                    input_unit=conv.input_unit,
                    input_quantity=conv.input_quantity,
                    packaging_id=conv.packaging_id,
                    packaging_label_snapshot=conv.packaging_label,
                    kg_per_bag_snapshot=conv.kg_per_bag,
                    bag_quantity=conv.bag_quantity,
                    quantity_kg=rec_kg,
                    signed_quantity_kg=rec_kg,
                    balance_after_kg=new_bal,
                    unit_cost_per_kg=unit_cost,
                    total_cost=q4(rec_kg * unit_cost),
                )
            )

        db.session.add(
            PurchaseReceiptItem(
                organization_id=ctx.organization_id,
                branch_id=po.branch_id,
                receipt_id=receipt.id,
                purchase_order_item_id=poi.id,
                product_id=prod.id,
                warehouse_id=wh.id,
                input_unit=conv.input_unit if conv else line.input_unit,
                input_quantity=conv.input_quantity if conv else ZERO,
                packaging_id=conv.packaging_id if conv else None,
                packaging_label_snapshot=conv.packaging_label if conv else None,
                kg_per_bag_snapshot=conv.kg_per_bag if conv else None,
                bag_quantity=conv.bag_quantity if conv else None,
                received_kg=rec_kg,
                rejected_kg=rej_kg,
                rejection_reason=line.rejection_reason,
                unit_cost_per_kg=unit_cost,
            )
        )
        poi.received_kg = q4(q4(poi.received_kg) + rec_kg)
        poi.rejected_kg = q4(q4(poi.rejected_kg) + rej_kg)

    # Update PO status accurately based on remaining ordered_kg
    all_received = all(q4(it.received_kg) >= q4(it.ordered_kg) for it in po_items.values())
    any_received = any(q4(it.received_kg) > ZERO for it in po_items.values())
    if all_received:
        po.status = "received"
    elif any_received:
        po.status = "partially_received"

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=po.branch_id,
        action="purchase.goods_received",
        resource_type="purchase_receipt",
        resource_id=receipt.id,
        details={
            "po_number": po.po_number,
            "receipt_number": receipt_number,
            "warehouse_id": str(wh.id),
            "total_received_kg": str(total_rec_kg),
            "total_rejected_kg": str(total_rej_kg),
            "po_status": po.status,
        },
    )
    # Safe, idempotent Khata / AP invoice auto-generation (never blocks stock receiving)
    if total_rec_kg > ZERO:
        db.session.flush()
        nested_inv = db.session.begin_nested()
        try:
            from app.services.khata_service import auto_generate_supplier_invoice_for_receipt

            auto_generate_supplier_invoice_for_receipt(ctx, receipt.id)
            nested_inv.commit()
        except Exception:
            nested_inv.rollback()
    return receipt


def dispatch_sales_order_goods(
    ctx: AuthContext,
    *,
    so: SalesOrder,
    payload,
) -> SalesDispatch:
    """Fulfills/dispatches goods against a confirmed/partially_fulfilled SO via Phase 2 inventory.

    STRICTLY prohibits negative stock (allow_negative=False always).
    """
    if so.status not in ("confirmed", "partially_fulfilled"):
        raise CommercialError(
            "SO_NOT_DISPATCHABLE",
            f"Sales order '{so.so_number}' in '{so.status}' status cannot be dispatched.",
            409,
        )

    if payload.idempotency_key:
        dup = db.session.execute(
            select(SalesDispatch).where(
                SalesDispatch.organization_id == ctx.organization_id,
                SalesDispatch.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise CommercialError(
                "DUPLICATE_IDEMPOTENCY_KEY",
                "A sales dispatch with this idempotency key has already been processed.",
                409,
            )

    wh = ensure_warehouse_authorized(ctx, payload.warehouse_id, expected_branch_id=so.branch_id)
    so_items = {
        it.id: it
        for it in db.session.execute(
            select(SalesOrderItem)
            .where(
                SalesOrderItem.organization_id == ctx.organization_id,
                SalesOrderItem.sales_order_id == so.id,
            )
            .with_for_update()
        ).scalars().all()
    }

    dispatch_number = payload.dispatch_number or next_seq(
        ctx.organization_id, SalesDispatch, SalesDispatch.dispatch_number, "DSP"
    )
    now = datetime.now(timezone.utc)

    prepared = []
    total_disp_kg = ZERO
    for line in payload.items:
        soi = so_items.get(line.sales_order_item_id)
        if soi is None:
            raise CommercialError(
                "SO_ITEM_NOT_FOUND",
                "Specified item does not belong to this sales order.",
                404,
            )
        prod = resolve_product(ctx.organization_id, soi.product_id, require_active=False)
        conv = convert_quantity(
            ctx.organization_id,
            prod,
            line.input_unit,
            line.quantity,
            line.packaging_id or (soi.packaging_id if line.input_unit == "BAG" else None),
        )
        remaining = q4(q4(soi.ordered_kg) - q4(soi.dispatched_kg))
        if conv.quantity_kg > remaining:
            raise CommercialError(
                "DISPATCH_EXCEEDS_ORDERED",
                f"Cannot dispatch {conv.quantity_kg} KG of '{prod.name}'; only {remaining} KG remaining on SO {so.so_number}.",
                400,
            )
        prepared.append((soi, prod, conv))
        total_disp_kg = q4(total_disp_kg + conv.quantity_kg)

    tx = StockTransaction(
        organization_id=ctx.organization_id,
        branch_id=so.branch_id,
        warehouse_id=wh.id,
        transaction_type="sales_dispatch",
        status="posted",
        reference_number=f"TX-{dispatch_number}",
        idempotency_key=f"dsp-{payload.idempotency_key}" if payload.idempotency_key else None,
        transaction_date=now,
        reason=f"Sales dispatch {dispatch_number} for SO {so.so_number}",
        notes=payload.notes,
        created_by=ctx.user_id,
        posted_by=ctx.user_id,
        posted_at=now,
    )
    db.session.add(tx)
    db.session.flush()

    dispatch = SalesDispatch(
        organization_id=ctx.organization_id,
        branch_id=so.branch_id,
        sales_order_id=so.id,
        customer_id=so.customer_id,
        warehouse_id=wh.id,
        dispatch_number=dispatch_number,
        idempotency_key=payload.idempotency_key,
        dispatch_date=now,
        delivery_status=payload.delivery_status,
        vehicle_number=payload.vehicle_number,
        driver_name=payload.driver_name,
        delivery_address=payload.delivery_address or so.delivery_address,
        stock_transaction_id=tx.id,
        total_dispatched_kg=total_disp_kg,
        notes=payload.notes,
        dispatched_by=ctx.user_id,
    )
    db.session.add(dispatch)
    db.session.flush()
    tx.source_sales_dispatch_id = dispatch.id

    for soi, prod, conv in prepared:
        bal = lock_or_create_balance(ctx.organization_id, so.branch_id, wh.id, prod.id)
        # NEVER allow negative stock on sales dispatch!
        new_bal = apply_stock_movement(
            balance=bal,
            product=prod,
            signed_kg=-conv.quantity_kg,
            conv=conv,
            allow_negative=False,
        )
        db.session.add(
            StockTransactionItem(
                organization_id=ctx.organization_id,
                transaction_id=tx.id,
                branch_id=so.branch_id,
                warehouse_id=wh.id,
                product_id=prod.id,
                input_unit=conv.input_unit,
                input_quantity=conv.input_quantity,
                packaging_id=conv.packaging_id,
                packaging_label_snapshot=conv.packaging_label,
                kg_per_bag_snapshot=conv.kg_per_bag,
                bag_quantity=conv.bag_quantity,
                quantity_kg=conv.quantity_kg,
                signed_quantity_kg=-conv.quantity_kg,
                balance_after_kg=new_bal,
            )
        )
        db.session.add(
            SalesDispatchItem(
                organization_id=ctx.organization_id,
                branch_id=so.branch_id,
                dispatch_id=dispatch.id,
                sales_order_item_id=soi.id,
                product_id=prod.id,
                warehouse_id=wh.id,
                input_unit=conv.input_unit,
                input_quantity=conv.input_quantity,
                packaging_id=conv.packaging_id,
                packaging_label_snapshot=conv.packaging_label,
                kg_per_bag_snapshot=conv.kg_per_bag,
                bag_quantity=conv.bag_quantity,
                dispatched_kg=conv.quantity_kg,
            )
        )
        soi.dispatched_kg = q4(q4(soi.dispatched_kg) + conv.quantity_kg)

    all_fulfilled = all(q4(it.dispatched_kg) >= q4(it.ordered_kg) for it in so_items.values())
    so.status = "fulfilled" if all_fulfilled else "partially_fulfilled"

    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=so.branch_id,
        action="sales.goods_dispatched",
        resource_type="sales_dispatch",
        resource_id=dispatch.id,
        details={
            "so_number": so.so_number,
            "dispatch_number": dispatch_number,
            "warehouse_id": str(wh.id),
            "total_dispatched_kg": str(total_disp_kg),
            "so_status": so.status,
        },
    )
    # Safe, idempotent Khata / AR invoice auto-generation (never blocks stock dispatch)
    if total_disp_kg > ZERO:
        db.session.flush()
        nested_inv = db.session.begin_nested()
        try:
            from app.services.khata_service import auto_generate_customer_invoice_for_dispatch

            auto_generate_customer_invoice_for_dispatch(ctx, dispatch.id)
            nested_inv.commit()
        except Exception:
            nested_inv.rollback()
    return dispatch
