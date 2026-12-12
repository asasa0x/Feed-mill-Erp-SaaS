from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.commercial import (
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    PurchaseRequisition,
    PurchaseRequisitionItem,
    Supplier,
)
from app.models.entities import Branch, Organization, UserProfile
from app.models.inventory import InventoryProduct, Warehouse
from app.schemas.commercial import (
    CancelOrderSchema,
    CreatePurchaseOrderSchema,
    CreatePurchaseReceiptSchema,
    CreateRequisitionSchema,
    CreateSupplierSchema,
    UpdateSupplierSchema,
)
from app.security.rbac import AuthContext, require_permission
from app.services.audit_service import record_audit_event
from app.services.commercial_service import (
    CommercialError,
    compute_line_amounts,
    next_seq,
    receive_purchase_order_goods,
)
from app.services.inventory_service import (
    InventoryError,
    ZERO,
    convert_quantity,
    ensure_branch_authorized,
    q4,
    resolve_product,
)
from app.services.pdf_service import generate_order_pdf

purchases_bp = Blueprint("purchases", __name__, url_prefix="/api/v1")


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


def _paginate(items: list, default_limit: int = 50):
    try:
        page = max(1, int(request.args.get("page", "1")))
        page_size = min(200, max(1, int(request.args.get("page_size", str(default_limit)))))
    except ValueError:
        page, page_size = 1, default_limit
    total = len(items)
    start = (page - 1) * page_size
    return items[start : start + page_size], {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


def _hydrate_pos(ctx: AuthContext, pos: list[PurchaseOrder]) -> list[dict]:
    if not pos:
        return []
    po_ids = [p.id for p in pos]
    items = db.session.execute(
        select(PurchaseOrderItem).where(
            PurchaseOrderItem.organization_id == ctx.organization_id,
            PurchaseOrderItem.purchase_order_id.in_(po_ids),
        )
    ).scalars().all()
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }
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
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    by_po: dict[UUID, list[dict]] = {pid: [] for pid in po_ids}
    for it in items:
        pn, ps = prods.get(it.product_id, (None, None))
        by_po[it.purchase_order_id].append(it.to_dict(product_name=pn, product_sku=ps))

    return [
        p.to_dict(
            items=by_po.get(p.id, []),
            branch_name=branches.get(p.branch_id),
            supplier_name=suppliers.get(p.supplier_id),
            created_by_name=users.get(p.created_by),
            approved_by_name=users.get(p.approved_by) if p.approved_by else None,
        )
        for p in pos
    ]


def _hydrate_receipts(ctx: AuthContext, receipts: list[PurchaseReceipt]) -> list[dict]:
    if not receipts:
        return []
    r_ids = [r.id for r in receipts]
    items = db.session.execute(
        select(PurchaseReceiptItem).where(
            PurchaseReceiptItem.organization_id == ctx.organization_id,
            PurchaseReceiptItem.receipt_id.in_(r_ids),
        )
    ).scalars().all()
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    pos = {
        p.id: p.po_number
        for p in db.session.execute(
            select(PurchaseOrder).where(PurchaseOrder.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    suppliers = {
        s.id: s.company_name
        for s in db.session.execute(
            select(Supplier).where(Supplier.organization_id == ctx.organization_id)
        ).scalars().all()
    }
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
    by_r: dict[UUID, list[dict]] = {rid: [] for rid in r_ids}
    for it in items:
        pn, ps = prods.get(it.product_id, (None, None))
        by_r[it.receipt_id].append(it.to_dict(product_name=pn, product_sku=ps))
    return [
        r.to_dict(
            items=by_r.get(r.id, []),
            po_number=pos.get(r.purchase_order_id),
            supplier_name=suppliers.get(r.supplier_id),
            branch_name=branches.get(r.branch_id),
            warehouse_name=warehouses.get(r.warehouse_id),
            received_by_name=users.get(r.received_by),
        )
        for r in receipts
    ]


# ============================================================================
# SUPPLIERS
# ============================================================================

@purchases_bp.get("/suppliers")
@require_permission("suppliers.view", module="admin")
def list_suppliers():
    ctx: AuthContext = g.auth
    search = (request.args.get("search") or "").strip().lower()
    category = request.args.get("category")
    include_inactive = request.args.get("include_inactive", "true").lower() != "false"

    stmt = select(Supplier).where(Supplier.organization_id == ctx.organization_id)
    clause = _scope_branch_clause(ctx, Supplier.branch_id)
    if clause is not None:
        stmt = stmt.where(Supplier.branch_id.is_(None) | clause)
    if category:
        stmt = stmt.where(Supplier.category == category)
    if not include_inactive:
        stmt = stmt.where(Supplier.is_active.is_(True))
    stmt = stmt.order_by(Supplier.company_name.asc())
    rows = db.session.execute(stmt).scalars().all()

    branches = {
        b.id: b.name
        for b in db.session.execute(
            select(Branch).where(Branch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    po_counts = dict(
        db.session.execute(
            select(PurchaseOrder.supplier_id, func.count(PurchaseOrder.id))
            .where(PurchaseOrder.organization_id == ctx.organization_id)
            .group_by(PurchaseOrder.supplier_id)
        ).all()
    )

    items = [
        s.to_dict(
            branch_name=branches.get(s.branch_id) if s.branch_id else None,
            order_count=int(po_counts.get(s.id, 0)),
        )
        for s in rows
    ]
    if search:
        items = [
            s
            for s in items
            if search in s["company_name"].lower()
            or search in s["supplier_code"].lower()
            or search in (s.get("contact_person") or "").lower()
            or search in (s.get("ntn_number") or "").lower()
        ]
    paged, meta = _paginate(items)
    return jsonify({"suppliers": paged, "pagination": meta}), 200


@purchases_bp.post("/suppliers")
@require_permission("suppliers.manage", module="admin")
def create_supplier():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateSupplierSchema)
    if err:
        return err
    try:
        if payload.branch_id is not None:
            ensure_branch_authorized(ctx, payload.branch_id)
        elif ctx.scope_level == "branch" and ctx.branch_ids:
            payload.branch_id = ctx.branch_ids[0]

        code = (
            payload.supplier_code.upper()
            if payload.supplier_code
            else next_seq(ctx.organization_id, Supplier, Supplier.supplier_code, "SUP")
        )
        sup = Supplier(
            organization_id=ctx.organization_id,
            branch_id=payload.branch_id,
            supplier_code=code,
            company_name=payload.company_name,
            contact_person=payload.contact_person,
            phone=payload.phone,
            email=str(payload.email).lower() if payload.email else None,
            address=payload.address,
            city=payload.city,
            ntn_number=payload.ntn_number,
            registration_number=payload.registration_number,
            category=payload.category,
            payment_terms_days=payload.payment_terms_days,
            notes=payload.notes,
            created_by=ctx.user_id,
        )
        db.session.add(sup)
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=sup.branch_id,
            action="supplier.created",
            resource_type="supplier",
            resource_id=sup.id,
            details={"supplier_code": sup.supplier_code, "company_name": sup.company_name},
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("SUPPLIER_CODE_EXISTS", "Supplier code already exists.", 409)
    return jsonify({"supplier": sup.to_dict()}), 201


@purchases_bp.get("/suppliers/<uuid:supplier_id>")
@require_permission("suppliers.view", module="admin")
def get_supplier_detail(supplier_id: UUID):
    ctx: AuthContext = g.auth
    sup = db.session.execute(
        select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if sup is None:
        return api_error("SUPPLIER_NOT_FOUND", "Supplier not found.", 404)
    if sup.branch_id is not None:
        try:
            ensure_branch_authorized(ctx, sup.branch_id)
        except InventoryError as exc:
            return api_error(exc.code, exc.message, exc.status_code)

    po_stmt = select(PurchaseOrder).where(
        PurchaseOrder.organization_id == ctx.organization_id,
        PurchaseOrder.supplier_id == sup.id,
    )
    clause = _scope_branch_clause(ctx, PurchaseOrder.branch_id)
    if clause is not None:
        po_stmt = po_stmt.where(clause)
    pos = db.session.execute(po_stmt.order_by(PurchaseOrder.order_date.desc())).scalars().all()

    rc_stmt = select(PurchaseReceipt).where(
        PurchaseReceipt.organization_id == ctx.organization_id,
        PurchaseReceipt.supplier_id == sup.id,
    )
    rc_clause = _scope_branch_clause(ctx, PurchaseReceipt.branch_id)
    if rc_clause is not None:
        rc_stmt = rc_stmt.where(rc_clause)
    receipts = db.session.execute(rc_stmt.order_by(PurchaseReceipt.receipt_date.desc())).scalars().all()

    total_ordered_amount = q4(sum((q4(p.total_amount) for p in pos if p.status != "cancelled"), ZERO))
    total_received_kg = q4(sum((q4(r.total_received_kg) for r in receipts), ZERO))

    from app.models.accounting import SupplierInvoice

    ap_stmt = select(SupplierInvoice.balance_due).where(
        SupplierInvoice.organization_id == ctx.organization_id,
        SupplierInvoice.supplier_id == sup.id,
        SupplierInvoice.status.in_(("unpaid", "partially_paid", "overdue")),
    )
    ap_clause = _scope_branch_clause(ctx, SupplierInvoice.branch_id)
    if ap_clause is not None:
        ap_stmt = ap_stmt.where(ap_clause)
    outstanding_balance = q4(sum((q4(b) for b in db.session.execute(ap_stmt).scalars().all()), ZERO))

    return jsonify(
        {
            "supplier": sup.to_dict(order_count=len(pos)),
            "summary": {
                "order_count": len(pos),
                "receipt_count": len(receipts),
                "total_purchase_amount": str(total_ordered_amount),
                "total_received_kg": str(total_received_kg),
                "outstanding_balance": str(outstanding_balance),
            },
            "purchase_orders": _hydrate_pos(ctx, pos),
            "receipts": _hydrate_receipts(ctx, receipts),
        }
    ), 200


@purchases_bp.patch("/suppliers/<uuid:supplier_id>")
@require_permission("suppliers.manage", module="admin")
def update_supplier(supplier_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateSupplierSchema)
    if err:
        return err

    sup = db.session.execute(
        select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if sup is None:
        return api_error("SUPPLIER_NOT_FOUND", "Supplier not found.", 404)
    if sup.branch_id is not None:
        try:
            ensure_branch_authorized(ctx, sup.branch_id)
        except InventoryError as exc:
            return api_error(exc.code, exc.message, exc.status_code)

    for field, val in payload.model_dump(exclude_unset=True).items():
        if field == "email" and val is not None:
            val = str(val).lower()
        setattr(sup, field, val)
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=sup.branch_id,
        action="supplier.updated",
        resource_type="supplier",
        resource_id=sup.id,
        details={"company_name": sup.company_name, "is_active": sup.is_active},
    )
    db.session.commit()
    return jsonify({"supplier": sup.to_dict()}), 200


# ============================================================================
# PURCHASE REQUISITIONS
# ============================================================================

@purchases_bp.get("/purchases/requisitions")
@require_permission("purchases.view", module="admin")
def list_requisitions():
    ctx: AuthContext = g.auth
    status = request.args.get("status")
    stmt = select(PurchaseRequisition).where(
        PurchaseRequisition.organization_id == ctx.organization_id
    )
    clause = _scope_branch_clause(ctx, PurchaseRequisition.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if status:
        stmt = stmt.where(PurchaseRequisition.status == status)
    reqs = db.session.execute(stmt.order_by(PurchaseRequisition.created_at.desc())).scalars().all()
    if not reqs:
        return jsonify({"requisitions": []}), 200

    req_ids = [r.id for r in reqs]
    items = db.session.execute(
        select(PurchaseRequisitionItem).where(
            PurchaseRequisitionItem.organization_id == ctx.organization_id,
            PurchaseRequisitionItem.requisition_id.in_(req_ids),
        )
    ).scalars().all()
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    branches = {
        b.id: b.name
        for b in db.session.execute(
            select(Branch).where(Branch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    by_r: dict[UUID, list[dict]] = {rid: [] for rid in req_ids}
    for it in items:
        pn, ps = prods.get(it.product_id, (None, None))
        by_r[it.requisition_id].append(it.to_dict(product_name=pn, product_sku=ps))
    return jsonify(
        {
            "requisitions": [
                r.to_dict(
                    items=by_r.get(r.id, []),
                    branch_name=branches.get(r.branch_id),
                    requested_by_name=users.get(r.requested_by),
                    approved_by_name=users.get(r.approved_by) if r.approved_by else None,
                )
                for r in reqs
            ]
        }
    ), 200


@purchases_bp.post("/purchases/requisitions")
@require_permission("purchases.create", module="admin")
def create_requisition():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateRequisitionSchema)
    if err:
        return err

    try:
        ensure_branch_authorized(ctx, payload.branch_id)
        num = payload.requisition_number or next_seq(
            ctx.organization_id, PurchaseRequisition, PurchaseRequisition.requisition_number, "PRQ"
        )
        req_obj = PurchaseRequisition(
            organization_id=ctx.organization_id,
            branch_id=payload.branch_id,
            requisition_number=num,
            required_date=payload.required_date,
            priority=payload.priority,
            status="submitted",
            notes=payload.notes,
            requested_by=ctx.user_id,
        )
        db.session.add(req_obj)
        db.session.flush()
        for it in payload.items:
            prod = resolve_product(ctx.organization_id, it.product_id, require_active=True)
            conv = convert_quantity(
                ctx.organization_id, prod, it.input_unit, it.quantity, it.packaging_id
            )
            db.session.add(
                PurchaseRequisitionItem(
                    organization_id=ctx.organization_id,
                    branch_id=payload.branch_id,
                    requisition_id=req_obj.id,
                    product_id=prod.id,
                    input_unit=conv.input_unit,
                    input_quantity=conv.input_quantity,
                    packaging_id=conv.packaging_id,
                    packaging_label_snapshot=conv.packaging_label,
                    kg_per_bag_snapshot=conv.kg_per_bag,
                    bag_quantity=conv.bag_quantity,
                    quantity_kg=conv.quantity_kg,
                    estimated_unit_price_per_kg=q4(it.estimated_unit_price_per_kg)
                    if it.estimated_unit_price_per_kg is not None
                    else None,
                    notes=it.notes,
                )
            )
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=payload.branch_id,
            action="purchase.requisition_created",
            resource_type="purchase_requisition",
            resource_id=req_obj.id,
            details={"requisition_number": num},
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("REQUISITION_EXISTS", "Requisition number already exists.", 409)
    return jsonify({"requisition": req_obj.to_dict()}), 201


@purchases_bp.post("/purchases/requisitions/<uuid:req_id>/approve")
@require_permission("purchases.approve", module="admin")
def approve_requisition(req_id: UUID):
    ctx: AuthContext = g.auth
    req_obj = db.session.execute(
        select(PurchaseRequisition)
        .where(
            PurchaseRequisition.id == req_id,
            PurchaseRequisition.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if req_obj is None:
        return api_error("REQUISITION_NOT_FOUND", "Purchase requisition not found.", 404)
    try:
        ensure_branch_authorized(ctx, req_obj.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if req_obj.status not in ("draft", "submitted"):
        return api_error("INVALID_TRANSITION", f"Cannot approve requisition in '{req_obj.status}' status.", 409)
    req_obj.status = "approved"
    req_obj.approved_by = ctx.user_id
    req_obj.approved_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"requisition": req_obj.to_dict()}), 200


# ============================================================================
# PURCHASE ORDERS & GOODS RECEIVING
# ============================================================================

@purchases_bp.get("/purchases/orders")
@require_permission("purchases.view", module="admin")
def list_purchase_orders():
    ctx: AuthContext = g.auth
    branch_id = request.args.get("branch_id")
    supplier_id = request.args.get("supplier_id")
    status = request.args.get("status")
    search = (request.args.get("search") or "").strip().lower()

    stmt = select(PurchaseOrder).where(PurchaseOrder.organization_id == ctx.organization_id)
    clause = _scope_branch_clause(ctx, PurchaseOrder.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if branch_id:
        try:
            stmt = stmt.where(PurchaseOrder.branch_id == UUID(branch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
    if supplier_id:
        try:
            stmt = stmt.where(PurchaseOrder.supplier_id == UUID(supplier_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid supplier_id.", 400)
    if status:
        stmt = stmt.where(PurchaseOrder.status == status)

    pos = db.session.execute(stmt.order_by(PurchaseOrder.order_date.desc(), PurchaseOrder.created_at.desc())).scalars().all()
    hydrated = _hydrate_pos(ctx, pos)
    if search:
        hydrated = [
            p
            for p in hydrated
            if search in p["po_number"].lower()
            or search in (p.get("supplier_name") or "").lower()
        ]
    paged, meta = _paginate(hydrated)
    return jsonify({"purchase_orders": paged, "pagination": meta}), 200


@purchases_bp.post("/purchases/orders")
@require_permission("purchases.create", module="admin")
def create_purchase_order():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreatePurchaseOrderSchema)
    if err:
        return err

    try:
        ensure_branch_authorized(ctx, payload.branch_id)
        if payload.idempotency_key:
            dup = db.session.execute(
                select(PurchaseOrder).where(
                    PurchaseOrder.organization_id == ctx.organization_id,
                    PurchaseOrder.idempotency_key == payload.idempotency_key,
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise CommercialError("DUPLICATE_IDEMPOTENCY_KEY", "Purchase order already created.", 409)

        sup = db.session.execute(
            select(Supplier).where(
                Supplier.id == payload.supplier_id,
                Supplier.organization_id == ctx.organization_id,
            )
        ).scalar_one_or_none()
        if sup is None:
            raise CommercialError("SUPPLIER_NOT_FOUND", "Supplier not found.", 404)
        if not sup.is_active:
            raise CommercialError("SUPPLIER_INACTIVE", "Cannot create PO for an inactive supplier.", 400)

        po_number = payload.po_number or next_seq(
            ctx.organization_id, PurchaseOrder, PurchaseOrder.po_number, "PO"
        )
        po = PurchaseOrder(
            organization_id=ctx.organization_id,
            branch_id=payload.branch_id,
            supplier_id=sup.id,
            requisition_id=payload.requisition_id,
            po_number=po_number,
            idempotency_key=payload.idempotency_key,
            order_date=payload.order_date or date.today(),
            expected_delivery_date=payload.expected_delivery_date,
            status="pending_approval" if payload.submit_for_approval else "draft",
            notes=payload.notes,
            created_by=ctx.user_id,
        )
        db.session.add(po)
        db.session.flush()

        sub_tot = ZERO
        disc_tot = ZERO
        tax_tot = ZERO
        grand_tot = ZERO

        for line in payload.items:
            prod = resolve_product(ctx.organization_id, line.product_id, require_active=True)
            conv = convert_quantity(
                ctx.organization_id, prod, line.input_unit, line.quantity, line.packaging_id
            )
            ls, ld, lt, ltot = compute_line_amounts(
                conv.quantity_kg, line.unit_price_per_kg, line.discount_pct, line.tax_pct
            )
            sub_tot = q4(sub_tot + ls)
            disc_tot = q4(disc_tot + ld)
            tax_tot = q4(tax_tot + lt)
            grand_tot = q4(grand_tot + ltot)
            db.session.add(
                PurchaseOrderItem(
                    organization_id=ctx.organization_id,
                    branch_id=payload.branch_id,
                    purchase_order_id=po.id,
                    product_id=prod.id,
                    input_unit=conv.input_unit,
                    input_quantity=conv.input_quantity,
                    packaging_id=conv.packaging_id,
                    packaging_label_snapshot=conv.packaging_label,
                    kg_per_bag_snapshot=conv.kg_per_bag,
                    bag_quantity=conv.bag_quantity,
                    ordered_kg=conv.quantity_kg,
                    unit_price_per_kg=q4(line.unit_price_per_kg),
                    discount_pct=line.discount_pct,
                    tax_pct=line.tax_pct,
                    line_subtotal=ls,
                    line_discount=ld,
                    line_tax=lt,
                    line_total=ltot,
                )
            )

        po.subtotal_amount = sub_tot
        po.discount_amount = disc_tot
        po.tax_amount = tax_tot
        po.total_amount = grand_tot

        if payload.requisition_id:
            req_obj = db.session.execute(
                select(PurchaseRequisition).where(
                    PurchaseRequisition.id == payload.requisition_id,
                    PurchaseRequisition.organization_id == ctx.organization_id,
                )
            ).scalar_one_or_none()
            if req_obj:
                req_obj.status = "converted"

        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=po.branch_id,
            action="purchase.order_created",
            resource_type="purchase_order",
            resource_id=po.id,
            details={"po_number": po.po_number, "total_amount": str(grand_tot)},
        )
        db.session.commit()
    except (CommercialError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("PO_NUMBER_EXISTS", "PO number or idempotency key already exists.", 409)

    return jsonify({"purchase_order": _hydrate_pos(ctx, [po])[0]}), 201


@purchases_bp.get("/purchases/orders/<uuid:po_id>")
@require_permission("purchases.view", module="admin")
def get_purchase_order(po_id: UUID):
    ctx: AuthContext = g.auth
    po = db.session.execute(
        select(PurchaseOrder).where(
            PurchaseOrder.id == po_id,
            PurchaseOrder.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if po is None:
        return api_error("PO_NOT_FOUND", "Purchase order not found.", 404)
    try:
        ensure_branch_authorized(ctx, po.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    receipts = db.session.execute(
        select(PurchaseReceipt)
        .where(
            PurchaseReceipt.organization_id == ctx.organization_id,
            PurchaseReceipt.purchase_order_id == po.id,
        )
        .order_by(PurchaseReceipt.receipt_date.desc())
    ).scalars().all()
    return jsonify(
        {
            "purchase_order": _hydrate_pos(ctx, [po])[0],
            "receipts": _hydrate_receipts(ctx, receipts),
        }
    ), 200


@purchases_bp.post("/purchases/orders/<uuid:po_id>/submit")
@require_permission("purchases.create", module="admin")
def submit_purchase_order(po_id: UUID):
    ctx: AuthContext = g.auth
    po = db.session.execute(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id, PurchaseOrder.organization_id == ctx.organization_id)
        .with_for_update()
    ).scalar_one_or_none()
    if po is None:
        return api_error("PO_NOT_FOUND", "Purchase order not found.", 404)
    try:
        ensure_branch_authorized(ctx, po.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if po.status != "draft":
        return api_error("INVALID_TRANSITION", "Only draft POs can be submitted for approval.", 409)
    po.status = "pending_approval"
    db.session.commit()
    return jsonify({"purchase_order": _hydrate_pos(ctx, [po])[0]}), 200


@purchases_bp.post("/purchases/orders/<uuid:po_id>/approve")
@require_permission("purchases.approve", module="admin")
def approve_purchase_order(po_id: UUID):
    ctx: AuthContext = g.auth
    po = db.session.execute(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id, PurchaseOrder.organization_id == ctx.organization_id)
        .with_for_update()
    ).scalar_one_or_none()
    if po is None:
        return api_error("PO_NOT_FOUND", "Purchase order not found.", 404)
    try:
        ensure_branch_authorized(ctx, po.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if po.status not in ("draft", "pending_approval"):
        return api_error("INVALID_TRANSITION", f"Cannot approve PO in '{po.status}' status.", 409)
    po.status = "approved"
    po.approved_by = ctx.user_id
    po.approved_at = datetime.now(timezone.utc)
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=po.branch_id,
        action="purchase.order_approved",
        resource_type="purchase_order",
        resource_id=po.id,
        details={"po_number": po.po_number},
    )
    db.session.commit()
    return jsonify({"purchase_order": _hydrate_pos(ctx, [po])[0]}), 200


@purchases_bp.post("/purchases/orders/<uuid:po_id>/cancel")
@require_permission("purchases.cancel", module="admin")
def cancel_purchase_order(po_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CancelOrderSchema)
    if err:
        return err
    po = db.session.execute(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id, PurchaseOrder.organization_id == ctx.organization_id)
        .with_for_update()
    ).scalar_one_or_none()
    if po is None:
        return api_error("PO_NOT_FOUND", "Purchase order not found.", 404)
    try:
        ensure_branch_authorized(ctx, po.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if po.status in ("partially_received", "received", "cancelled"):
        return api_error(
            "CANNOT_CANCEL_RECEIVED_PO",
            f"Cannot cancel purchase order in '{po.status}' status.",
            409,
        )
    po.status = "cancelled"
    po.cancelled_by = ctx.user_id
    po.cancelled_at = datetime.now(timezone.utc)
    po.cancel_reason = payload.reason
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=po.branch_id,
        action="purchase.order_cancelled",
        resource_type="purchase_order",
        resource_id=po.id,
        details={"po_number": po.po_number, "reason": payload.reason},
    )
    db.session.commit()
    return jsonify({"purchase_order": _hydrate_pos(ctx, [po])[0]}), 200


@purchases_bp.get("/purchases/orders/<uuid:po_id>/document")
@require_permission("purchases.view", module="admin")
def purchase_order_pdf(po_id: UUID):
    ctx: AuthContext = g.auth
    po = db.session.execute(
        select(PurchaseOrder).where(
            PurchaseOrder.id == po_id, PurchaseOrder.organization_id == ctx.organization_id
        )
    ).scalar_one_or_none()
    if po is None:
        return api_error("PO_NOT_FOUND", "Purchase order not found.", 404)
    try:
        ensure_branch_authorized(ctx, po.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    hydrated = _hydrate_pos(ctx, [po])[0]
    rows = [
        [
            (it.get("product_name") or "")[:24],
            f"{it['ordered_kg']} KG",
            f"{it['unit_price_per_kg']}/KG",
            f"{it['discount_pct']}%/{it['tax_pct']}%",
            f"{it['line_total']}",
        ]
        for it in hydrated.get("items", [])
    ]
    pdf_bytes = generate_order_pdf(
        title=f"{org.name} — PURCHASE ORDER {po.po_number}",
        header_lines=[
            f"Supplier: {hydrated.get('supplier_name', '')} | Branch: {hydrated.get('branch_name', '')}",
            f"Order Date: {hydrated['order_date']} | Expected Delivery: {hydrated['expected_delivery_date'] or 'N/A'}",
            f"Status: {hydrated['status'].upper()} | Currency: {org.currency}",
        ],
        table_headers=["Material", "Ordered KG", "Unit Price", "Disc/Tax", "Line Total"],
        rows=rows,
        footer_lines=[
            f"Subtotal: {hydrated['subtotal_amount']} | Discount: {hydrated['discount_amount']} | Tax: {hydrated['tax_amount']}",
            f"GRAND TOTAL ({org.currency}): {hydrated['total_amount']}",
        ],
    )
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{po.po_number}.pdf"'},
    )


@purchases_bp.get("/purchases/receipts")
@require_permission("purchases.view", module="admin")
def list_purchase_receipts():
    ctx: AuthContext = g.auth
    po_id = request.args.get("purchase_order_id")
    stmt = select(PurchaseReceipt).where(PurchaseReceipt.organization_id == ctx.organization_id)
    clause = _scope_branch_clause(ctx, PurchaseReceipt.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if po_id:
        try:
            stmt = stmt.where(PurchaseReceipt.purchase_order_id == UUID(po_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid purchase_order_id.", 400)
    rows = db.session.execute(stmt.order_by(PurchaseReceipt.receipt_date.desc())).scalars().all()
    paged, meta = _paginate(_hydrate_receipts(ctx, rows))
    return jsonify({"receipts": paged, "pagination": meta}), 200


@purchases_bp.post("/purchases/orders/<uuid:po_id>/receive")
@require_permission("purchases.receive", module="admin")
def receive_goods(po_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreatePurchaseReceiptSchema)
    if err:
        return err

    try:
        po = db.session.execute(
            select(PurchaseOrder)
            .where(PurchaseOrder.id == po_id, PurchaseOrder.organization_id == ctx.organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if po is None:
            raise CommercialError("PO_NOT_FOUND", "Purchase order not found.", 404)
        ensure_branch_authorized(ctx, po.branch_id)
        receipt = receive_purchase_order_goods(ctx, po=po, payload=payload)
        db.session.commit()
    except (CommercialError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("DUPLICATE_RECEIPT", "Receipt number or idempotency key already exists.", 409)

    return jsonify(
        {
            "receipt": _hydrate_receipts(ctx, [receipt])[0],
            "purchase_order": _hydrate_pos(ctx, [po])[0],
        }
    ), 201
