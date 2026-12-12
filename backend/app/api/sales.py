from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import UUID

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.commercial import (
    Customer,
    SalesDispatch,
    SalesDispatchItem,
    SalesOrder,
    SalesOrderItem,
    SalesQuotation,
    SalesQuotationItem,
)
from app.models.entities import Branch, Organization, UserProfile
from app.models.inventory import InventoryProduct, Warehouse
from app.schemas.commercial import (
    CancelOrderSchema,
    CreateCustomerSchema,
    CreateQuotationSchema,
    CreateSalesDispatchSchema,
    CreateSalesOrderSchema,
    UpdateCustomerSchema,
    UpdateDispatchStatusSchema,
)
from app.security.rbac import AuthContext, require_permission
from app.services.audit_service import record_audit_event
from app.services.commercial_service import (
    CommercialError,
    compute_line_amounts,
    dispatch_sales_order_goods,
    next_seq,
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

sales_bp = Blueprint("sales", __name__, url_prefix="/api/v1")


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


def _hydrate_sos(ctx: AuthContext, sos: list[SalesOrder]) -> list[dict]:
    if not sos:
        return []
    so_ids = [s.id for s in sos]
    items = db.session.execute(
        select(SalesOrderItem).where(
            SalesOrderItem.organization_id == ctx.organization_id,
            SalesOrderItem.sales_order_id.in_(so_ids),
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
    customers = {
        c.id: c.business_name
        for c in db.session.execute(
            select(Customer).where(Customer.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    by_so: dict[UUID, list[dict]] = {sid: [] for sid in so_ids}
    for it in items:
        pn, ps = prods.get(it.product_id, (None, None))
        by_so[it.sales_order_id].append(it.to_dict(product_name=pn, product_sku=ps))
    return [
        s.to_dict(
            items=by_so.get(s.id, []),
            branch_name=branches.get(s.branch_id),
            customer_name=customers.get(s.customer_id),
            created_by_name=users.get(s.created_by),
            approved_by_name=users.get(s.approved_by) if s.approved_by else None,
        )
        for s in sos
    ]


def _hydrate_dispatches(ctx: AuthContext, dispatches: list[SalesDispatch]) -> list[dict]:
    if not dispatches:
        return []
    d_ids = [d.id for d in dispatches]
    items = db.session.execute(
        select(SalesDispatchItem).where(
            SalesDispatchItem.organization_id == ctx.organization_id,
            SalesDispatchItem.dispatch_id.in_(d_ids),
        )
    ).scalars().all()
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    sos = {
        s.id: s.so_number
        for s in db.session.execute(
            select(SalesOrder).where(SalesOrder.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    customers = {
        c.id: c.business_name
        for c in db.session.execute(
            select(Customer).where(Customer.organization_id == ctx.organization_id)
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
    by_d: dict[UUID, list[dict]] = {did: [] for did in d_ids}
    for it in items:
        pn, ps = prods.get(it.product_id, (None, None))
        by_d[it.dispatch_id].append(it.to_dict(product_name=pn, product_sku=ps))
    return [
        d.to_dict(
            items=by_d.get(d.id, []),
            so_number=sos.get(d.sales_order_id),
            customer_name=customers.get(d.customer_id),
            branch_name=branches.get(d.branch_id),
            warehouse_name=warehouses.get(d.warehouse_id),
            dispatched_by_name=users.get(d.dispatched_by),
        )
        for d in dispatches
    ]


# ============================================================================
# CUSTOMERS
# ============================================================================

@sales_bp.get("/customers")
@require_permission("customers.view", module="admin")
def list_customers():
    ctx: AuthContext = g.auth
    search = (request.args.get("search") or "").strip().lower()
    category = request.args.get("category")
    include_inactive = request.args.get("include_inactive", "true").lower() != "false"

    stmt = select(Customer).where(Customer.organization_id == ctx.organization_id)
    clause = _scope_branch_clause(ctx, Customer.branch_id)
    if clause is not None:
        stmt = stmt.where(Customer.branch_id.is_(None) | clause)
    if category:
        stmt = stmt.where(Customer.category == category)
    if not include_inactive:
        stmt = stmt.where(Customer.is_active.is_(True))
    stmt = stmt.order_by(Customer.business_name.asc())
    rows = db.session.execute(stmt).scalars().all()

    branches = {
        b.id: b.name
        for b in db.session.execute(
            select(Branch).where(Branch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    so_counts = dict(
        db.session.execute(
            select(SalesOrder.customer_id, func.count(SalesOrder.id))
            .where(SalesOrder.organization_id == ctx.organization_id)
            .group_by(SalesOrder.customer_id)
        ).all()
    )

    items = [
        c.to_dict(
            branch_name=branches.get(c.branch_id) if c.branch_id else None,
            order_count=int(so_counts.get(c.id, 0)),
        )
        for c in rows
    ]
    if search:
        items = [
            c
            for c in items
            if search in c["business_name"].lower()
            or search in c["customer_code"].lower()
            or search in (c.get("contact_person") or "").lower()
            or search in (c.get("city") or "").lower()
        ]
    paged, meta = _paginate(items)
    return jsonify({"customers": paged, "pagination": meta}), 200


@sales_bp.post("/customers")
@require_permission("customers.manage", module="admin")
def create_customer():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateCustomerSchema)
    if err:
        return err

    try:
        if payload.branch_id is not None:
            ensure_branch_authorized(ctx, payload.branch_id)
        elif ctx.scope_level == "branch" and ctx.branch_ids:
            payload.branch_id = ctx.branch_ids[0]

        code = (
            payload.customer_code.upper()
            if payload.customer_code
            else next_seq(ctx.organization_id, Customer, Customer.customer_code, "CUS")
        )
        cust = Customer(
            organization_id=ctx.organization_id,
            branch_id=payload.branch_id,
            customer_code=code,
            business_name=payload.business_name,
            contact_person=payload.contact_person,
            phone=payload.phone,
            email=str(payload.email).lower() if payload.email else None,
            billing_address=payload.billing_address,
            delivery_address=payload.delivery_address,
            city=payload.city,
            ntn_number=payload.ntn_number,
            category=payload.category,
            notes=payload.notes,
            created_by=ctx.user_id,
        )
        db.session.add(cust)
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=cust.branch_id,
            action="customer.created",
            resource_type="customer",
            resource_id=cust.id,
            details={"customer_code": cust.customer_code, "business_name": cust.business_name},
        )
        db.session.commit()
    except InventoryError as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("CUSTOMER_CODE_EXISTS", "Customer code already exists.", 409)
    return jsonify({"customer": cust.to_dict()}), 201


@sales_bp.get("/customers/<uuid:customer_id>")
@require_permission("customers.view", module="admin")
def get_customer_detail(customer_id: UUID):
    ctx: AuthContext = g.auth
    cust = db.session.execute(
        select(Customer).where(
            Customer.id == customer_id, Customer.organization_id == ctx.organization_id
        )
    ).scalar_one_or_none()
    if cust is None:
        return api_error("CUSTOMER_NOT_FOUND", "Customer not found.", 404)
    if cust.branch_id is not None:
        try:
            ensure_branch_authorized(ctx, cust.branch_id)
        except InventoryError as exc:
            return api_error(exc.code, exc.message, exc.status_code)

    so_stmt = select(SalesOrder).where(
        SalesOrder.organization_id == ctx.organization_id, SalesOrder.customer_id == cust.id
    )
    clause = _scope_branch_clause(ctx, SalesOrder.branch_id)
    if clause is not None:
        so_stmt = so_stmt.where(clause)
    sos = db.session.execute(so_stmt.order_by(SalesOrder.order_date.desc())).scalars().all()

    dsp_stmt = select(SalesDispatch).where(
        SalesDispatch.organization_id == ctx.organization_id, SalesDispatch.customer_id == cust.id
    )
    d_clause = _scope_branch_clause(ctx, SalesDispatch.branch_id)
    if d_clause is not None:
        dsp_stmt = dsp_stmt.where(d_clause)
    dispatches = db.session.execute(dsp_stmt.order_by(SalesDispatch.dispatch_date.desc())).scalars().all()

    total_sales_amount = q4(sum((q4(s.total_amount) for s in sos if s.status != "cancelled"), ZERO))
    total_dispatched_kg = q4(sum((q4(d.total_dispatched_kg) for d in dispatches), ZERO))

    from app.models.accounting import CustomerInvoice

    ar_stmt = select(CustomerInvoice.balance_due).where(
        CustomerInvoice.organization_id == ctx.organization_id,
        CustomerInvoice.customer_id == cust.id,
        CustomerInvoice.status.in_(("unpaid", "partially_paid", "overdue")),
    )
    ar_clause = _scope_branch_clause(ctx, CustomerInvoice.branch_id)
    if ar_clause is not None:
        ar_stmt = ar_stmt.where(ar_clause)
    outstanding_balance = q4(sum((q4(b) for b in db.session.execute(ar_stmt).scalars().all()), ZERO))

    return jsonify(
        {
            "customer": cust.to_dict(order_count=len(sos)),
            "summary": {
                "order_count": len(sos),
                "dispatch_count": len(dispatches),
                "total_sales_amount": str(total_sales_amount),
                "total_dispatched_kg": str(total_dispatched_kg),
                "outstanding_balance": str(outstanding_balance),
            },
            "sales_orders": _hydrate_sos(ctx, sos),
            "dispatches": _hydrate_dispatches(ctx, dispatches),
        }
    ), 200


@sales_bp.patch("/customers/<uuid:customer_id>")
@require_permission("customers.manage", module="admin")
def update_customer(customer_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateCustomerSchema)
    if err:
        return err
    cust = db.session.execute(
        select(Customer).where(
            Customer.id == customer_id, Customer.organization_id == ctx.organization_id
        )
    ).scalar_one_or_none()
    if cust is None:
        return api_error("CUSTOMER_NOT_FOUND", "Customer not found.", 404)
    if cust.branch_id is not None:
        try:
            ensure_branch_authorized(ctx, cust.branch_id)
        except InventoryError as exc:
            return api_error(exc.code, exc.message, exc.status_code)

    for field, val in payload.model_dump(exclude_unset=True).items():
        if field == "email" and val is not None:
            val = str(val).lower()
        setattr(cust, field, val)
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=cust.branch_id,
        action="customer.updated",
        resource_type="customer",
        resource_id=cust.id,
        details={"business_name": cust.business_name, "is_active": cust.is_active},
    )
    db.session.commit()
    return jsonify({"customer": cust.to_dict()}), 200


# ============================================================================
# SALES QUOTATIONS
# ============================================================================

@sales_bp.get("/sales/quotations")
@require_permission("sales.view", module="admin")
def list_quotations():
    ctx: AuthContext = g.auth
    stmt = select(SalesQuotation).where(SalesQuotation.organization_id == ctx.organization_id)
    clause = _scope_branch_clause(ctx, SalesQuotation.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    quotes = db.session.execute(stmt.order_by(SalesQuotation.quotation_date.desc())).scalars().all()
    if not quotes:
        return jsonify({"quotations": []}), 200

    q_ids = [q.id for q in quotes]
    items = db.session.execute(
        select(SalesQuotationItem).where(
            SalesQuotationItem.organization_id == ctx.organization_id,
            SalesQuotationItem.quotation_id.in_(q_ids),
        )
    ).scalars().all()
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    customers = {
        c.id: c.business_name
        for c in db.session.execute(
            select(Customer).where(Customer.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    branches = {
        b.id: b.name
        for b in db.session.execute(
            select(Branch).where(Branch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    by_q: dict[UUID, list[dict]] = {qid: [] for qid in q_ids}
    for it in items:
        pn, ps = prods.get(it.product_id, (None, None))
        by_q[it.quotation_id].append(it.to_dict(product_name=pn, product_sku=ps))
    return jsonify(
        {
            "quotations": [
                q.to_dict(
                    items=by_q.get(q.id, []),
                    branch_name=branches.get(q.branch_id),
                    customer_name=customers.get(q.customer_id),
                )
                for q in quotes
            ]
        }
    ), 200


@sales_bp.post("/sales/quotations")
@require_permission("sales.create", module="admin")
def create_quotation():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateQuotationSchema)
    if err:
        return err

    try:
        ensure_branch_authorized(ctx, payload.branch_id)
        cust = db.session.execute(
            select(Customer).where(
                Customer.id == payload.customer_id, Customer.organization_id == ctx.organization_id
            )
        ).scalar_one_or_none()
        if cust is None:
            raise CommercialError("CUSTOMER_NOT_FOUND", "Customer not found.", 404)

        num = payload.quotation_number or next_seq(
            ctx.organization_id, SalesQuotation, SalesQuotation.quotation_number, "QTN"
        )
        q_obj = SalesQuotation(
            organization_id=ctx.organization_id,
            branch_id=payload.branch_id,
            customer_id=cust.id,
            quotation_number=num,
            quotation_date=payload.quotation_date or date.today(),
            valid_until=payload.valid_until,
            status="sent",
            notes=payload.notes,
            created_by=ctx.user_id,
        )
        db.session.add(q_obj)
        db.session.flush()

        sub_t, disc_t, tax_t, grand_t = ZERO, ZERO, ZERO, ZERO
        for line in payload.items:
            prod = resolve_product(ctx.organization_id, line.product_id, require_active=True)
            conv = convert_quantity(
                ctx.organization_id, prod, line.input_unit, line.quantity, line.packaging_id
            )
            ls, ld, lt, ltot = compute_line_amounts(
                conv.quantity_kg, line.unit_price_per_kg, line.discount_pct, line.tax_pct
            )
            sub_t, disc_t, tax_t, grand_t = q4(sub_t + ls), q4(disc_t + ld), q4(tax_t + lt), q4(grand_t + ltot)
            db.session.add(
                SalesQuotationItem(
                    organization_id=ctx.organization_id,
                    branch_id=payload.branch_id,
                    quotation_id=q_obj.id,
                    product_id=prod.id,
                    input_unit=conv.input_unit,
                    input_quantity=conv.input_quantity,
                    packaging_id=conv.packaging_id,
                    packaging_label_snapshot=conv.packaging_label,
                    kg_per_bag_snapshot=conv.kg_per_bag,
                    bag_quantity=conv.bag_quantity,
                    quantity_kg=conv.quantity_kg,
                    unit_price_per_kg=q4(line.unit_price_per_kg),
                    discount_pct=line.discount_pct,
                    tax_pct=line.tax_pct,
                    line_total=ltot,
                )
            )
        q_obj.subtotal_amount = sub_t
        q_obj.discount_amount = disc_t
        q_obj.tax_amount = tax_t
        q_obj.total_amount = grand_t
        db.session.commit()
    except (CommercialError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("QUOTATION_EXISTS", "Quotation number already exists.", 409)
    return jsonify({"quotation": q_obj.to_dict()}), 201


# ============================================================================
# SALES ORDERS & DISPATCHES
# ============================================================================

@sales_bp.get("/sales/orders")
@require_permission("sales.view", module="admin")
def list_sales_orders():
    ctx: AuthContext = g.auth
    branch_id = request.args.get("branch_id")
    customer_id = request.args.get("customer_id")
    status = request.args.get("status")
    search = (request.args.get("search") or "").strip().lower()

    stmt = select(SalesOrder).where(SalesOrder.organization_id == ctx.organization_id)
    clause = _scope_branch_clause(ctx, SalesOrder.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if branch_id:
        try:
            stmt = stmt.where(SalesOrder.branch_id == UUID(branch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
    if customer_id:
        try:
            stmt = stmt.where(SalesOrder.customer_id == UUID(customer_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid customer_id.", 400)
    if status:
        stmt = stmt.where(SalesOrder.status == status)

    sos = db.session.execute(stmt.order_by(SalesOrder.order_date.desc(), SalesOrder.created_at.desc())).scalars().all()
    hydrated = _hydrate_sos(ctx, sos)
    if search:
        hydrated = [
            s
            for s in hydrated
            if search in s["so_number"].lower()
            or search in (s.get("customer_name") or "").lower()
        ]
    paged, meta = _paginate(hydrated)
    return jsonify({"sales_orders": paged, "pagination": meta}), 200


@sales_bp.post("/sales/orders")
@require_permission("sales.create", module="admin")
def create_sales_order():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateSalesOrderSchema)
    if err:
        return err

    try:
        ensure_branch_authorized(ctx, payload.branch_id)
        if payload.idempotency_key:
            dup = db.session.execute(
                select(SalesOrder).where(
                    SalesOrder.organization_id == ctx.organization_id,
                    SalesOrder.idempotency_key == payload.idempotency_key,
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise CommercialError("DUPLICATE_IDEMPOTENCY_KEY", "Sales order already created.", 409)

        cust = db.session.execute(
            select(Customer).where(
                Customer.id == payload.customer_id, Customer.organization_id == ctx.organization_id
            )
        ).scalar_one_or_none()
        if cust is None:
            raise CommercialError("CUSTOMER_NOT_FOUND", "Customer not found.", 404)
        if not cust.is_active:
            raise CommercialError("CUSTOMER_INACTIVE", "Cannot create SO for an inactive customer.", 400)

        so_number = payload.so_number or next_seq(
            ctx.organization_id, SalesOrder, SalesOrder.so_number, "SO"
        )
        so = SalesOrder(
            organization_id=ctx.organization_id,
            branch_id=payload.branch_id,
            customer_id=cust.id,
            quotation_id=payload.quotation_id,
            so_number=so_number,
            idempotency_key=payload.idempotency_key,
            order_date=payload.order_date or date.today(),
            expected_delivery_date=payload.expected_delivery_date,
            delivery_address=payload.delivery_address or cust.delivery_address,
            status="pending_approval" if payload.submit_for_approval else "draft",
            notes=payload.notes,
            created_by=ctx.user_id,
        )
        db.session.add(so)
        db.session.flush()

        sub_t, disc_t, tax_t, grand_t = ZERO, ZERO, ZERO, ZERO
        for line in payload.items:
            prod = resolve_product(ctx.organization_id, line.product_id, require_active=True)
            conv = convert_quantity(
                ctx.organization_id, prod, line.input_unit, line.quantity, line.packaging_id
            )
            ls, ld, lt, ltot = compute_line_amounts(
                conv.quantity_kg, line.unit_price_per_kg, line.discount_pct, line.tax_pct
            )
            sub_t, disc_t, tax_t, grand_t = q4(sub_t + ls), q4(disc_t + ld), q4(tax_t + lt), q4(grand_t + ltot)
            db.session.add(
                SalesOrderItem(
                    organization_id=ctx.organization_id,
                    branch_id=payload.branch_id,
                    sales_order_id=so.id,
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
        so.subtotal_amount = sub_t
        so.discount_amount = disc_t
        so.tax_amount = tax_t
        so.total_amount = grand_t

        if payload.quotation_id:
            q_obj = db.session.execute(
                select(SalesQuotation).where(
                    SalesQuotation.id == payload.quotation_id,
                    SalesQuotation.organization_id == ctx.organization_id,
                )
            ).scalar_one_or_none()
            if q_obj:
                q_obj.status = "converted"

        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=so.branch_id,
            action="sales.order_created",
            resource_type="sales_order",
            resource_id=so.id,
            details={"so_number": so.so_number, "total_amount": str(grand_t)},
        )
        db.session.commit()
    except (CommercialError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("SO_NUMBER_EXISTS", "SO number or idempotency key already exists.", 409)

    return jsonify({"sales_order": _hydrate_sos(ctx, [so])[0]}), 201


@sales_bp.get("/sales/orders/<uuid:so_id>")
@require_permission("sales.view", module="admin")
def get_sales_order(so_id: UUID):
    ctx: AuthContext = g.auth
    so = db.session.execute(
        select(SalesOrder).where(SalesOrder.id == so_id, SalesOrder.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if so is None:
        return api_error("SO_NOT_FOUND", "Sales order not found.", 404)
    try:
        ensure_branch_authorized(ctx, so.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    dispatches = db.session.execute(
        select(SalesDispatch)
        .where(
            SalesDispatch.organization_id == ctx.organization_id,
            SalesDispatch.sales_order_id == so.id,
        )
        .order_by(SalesDispatch.dispatch_date.desc())
    ).scalars().all()
    return jsonify(
        {
            "sales_order": _hydrate_sos(ctx, [so])[0],
            "dispatches": _hydrate_dispatches(ctx, dispatches),
        }
    ), 200


@sales_bp.post("/sales/orders/<uuid:so_id>/confirm")
@require_permission("sales.approve", module="admin")
def confirm_sales_order(so_id: UUID):
    ctx: AuthContext = g.auth
    so = db.session.execute(
        select(SalesOrder)
        .where(SalesOrder.id == so_id, SalesOrder.organization_id == ctx.organization_id)
        .with_for_update()
    ).scalar_one_or_none()
    if so is None:
        return api_error("SO_NOT_FOUND", "Sales order not found.", 404)
    try:
        ensure_branch_authorized(ctx, so.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if so.status not in ("draft", "pending_approval"):
        return api_error("INVALID_TRANSITION", f"Cannot confirm SO in '{so.status}' status.", 409)
    so.status = "confirmed"
    so.approved_by = ctx.user_id
    so.approved_at = datetime.now(timezone.utc)
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=so.branch_id,
        action="sales.order_confirmed",
        resource_type="sales_order",
        resource_id=so.id,
        details={"so_number": so.so_number},
    )
    db.session.commit()
    return jsonify({"sales_order": _hydrate_sos(ctx, [so])[0]}), 200


@sales_bp.post("/sales/orders/<uuid:so_id>/cancel")
@require_permission("sales.cancel", module="admin")
def cancel_sales_order(so_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CancelOrderSchema)
    if err:
        return err
    so = db.session.execute(
        select(SalesOrder)
        .where(SalesOrder.id == so_id, SalesOrder.organization_id == ctx.organization_id)
        .with_for_update()
    ).scalar_one_or_none()
    if so is None:
        return api_error("SO_NOT_FOUND", "Sales order not found.", 404)
    try:
        ensure_branch_authorized(ctx, so.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    if so.status in ("partially_fulfilled", "fulfilled", "cancelled"):
        return api_error("CANNOT_CANCEL_FULFILLED_SO", f"Cannot cancel SO in '{so.status}' status.", 409)
    so.status = "cancelled"
    so.cancelled_by = ctx.user_id
    so.cancelled_at = datetime.now(timezone.utc)
    so.cancel_reason = payload.reason
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=so.branch_id,
        action="sales.order_cancelled",
        resource_type="sales_order",
        resource_id=so.id,
        details={"so_number": so.so_number, "reason": payload.reason},
    )
    db.session.commit()
    return jsonify({"sales_order": _hydrate_sos(ctx, [so])[0]}), 200


@sales_bp.get("/sales/orders/<uuid:so_id>/document")
@require_permission("sales.view", module="admin")
def sales_order_pdf(so_id: UUID):
    ctx: AuthContext = g.auth
    so = db.session.execute(
        select(SalesOrder).where(SalesOrder.id == so_id, SalesOrder.organization_id == ctx.organization_id)
    ).scalar_one_or_none()
    if so is None:
        return api_error("SO_NOT_FOUND", "Sales order not found.", 404)
    try:
        ensure_branch_authorized(ctx, so.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    org = db.session.execute(select(Organization).where(Organization.id == ctx.organization_id)).scalar_one()
    hydrated = _hydrate_sos(ctx, [so])[0]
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
        title=f"{org.name} — SALES ORDER {so.so_number}",
        header_lines=[
            f"Customer: {hydrated.get('customer_name', '')} | Branch: {hydrated.get('branch_name', '')}",
            f"Order Date: {hydrated['order_date']} | Expected Delivery: {hydrated['expected_delivery_date'] or 'N/A'}",
            f"Delivery Address: {(hydrated.get('delivery_address') or 'N/A')[:60]}",
            f"Status: {hydrated['status'].upper()} | Currency: {org.currency}",
        ],
        table_headers=["Product", "Ordered KG", "Unit Price", "Disc/Tax", "Line Total"],
        rows=rows,
        footer_lines=[
            f"Subtotal: {hydrated['subtotal_amount']} | Discount: {hydrated['discount_amount']} | Tax: {hydrated['tax_amount']}",
            f"GRAND TOTAL ({org.currency}): {hydrated['total_amount']}",
        ],
    )
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{so.so_number}.pdf"'},
    )


@sales_bp.get("/sales/dispatches")
@require_permission("sales.view", module="admin")
def list_dispatches():
    ctx: AuthContext = g.auth
    so_id = request.args.get("sales_order_id")
    stmt = select(SalesDispatch).where(SalesDispatch.organization_id == ctx.organization_id)
    clause = _scope_branch_clause(ctx, SalesDispatch.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if so_id:
        try:
            stmt = stmt.where(SalesDispatch.sales_order_id == UUID(so_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid sales_order_id.", 400)
    rows = db.session.execute(stmt.order_by(SalesDispatch.dispatch_date.desc())).scalars().all()
    paged, meta = _paginate(_hydrate_dispatches(ctx, rows))
    return jsonify({"dispatches": paged, "pagination": meta}), 200


@sales_bp.post("/sales/orders/<uuid:so_id>/dispatch")
@require_permission("sales.dispatch", module="admin")
def dispatch_goods(so_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateSalesDispatchSchema)
    if err:
        return err

    try:
        so = db.session.execute(
            select(SalesOrder)
            .where(SalesOrder.id == so_id, SalesOrder.organization_id == ctx.organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if so is None:
            raise CommercialError("SO_NOT_FOUND", "Sales order not found.", 404)
        ensure_branch_authorized(ctx, so.branch_id)
        dispatch = dispatch_sales_order_goods(ctx, so=so, payload=payload)
        db.session.commit()
    except (CommercialError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("DUPLICATE_DISPATCH", "Dispatch number or idempotency key already exists.", 409)

    return jsonify(
        {
            "dispatch": _hydrate_dispatches(ctx, [dispatch])[0],
            "sales_order": _hydrate_sos(ctx, [so])[0],
        }
    ), 201


@sales_bp.patch("/sales/dispatches/<uuid:dispatch_id>/status")
@require_permission("sales.dispatch", module="admin")
def update_dispatch_status(dispatch_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateDispatchStatusSchema)
    if err:
        return err
    dsp = db.session.execute(
        select(SalesDispatch).where(
            SalesDispatch.id == dispatch_id,
            SalesDispatch.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if dsp is None:
        return api_error("DISPATCH_NOT_FOUND", "Dispatch record not found.", 404)
    try:
        ensure_branch_authorized(ctx, dsp.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    dsp.delivery_status = payload.delivery_status
    db.session.commit()
    return jsonify({"dispatch": _hydrate_dispatches(ctx, [dsp])[0]}), 200
