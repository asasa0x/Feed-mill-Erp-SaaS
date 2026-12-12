from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Branch
from app.models.inventory import (
    InventoryProduct,
    ProductCategory,
    ProductPackaging,
    ProductUnit,
    Warehouse,
    dec_str,
)
from app.schemas.inventory import (
    ConvertUnitsSchema,
    CreateCategorySchema,
    CreateProductSchema,
    CreateUnitSchema,
    CreateWarehouseSchema,
    PackagingInputSchema,
    UpdateCategorySchema,
    UpdatePackagingSchema,
    UpdateProductSchema,
    UpdateWarehouseSchema,
)
from app.security.rbac import AuthContext, require_permission
from app.services.audit_service import record_audit_event
from app.services.inventory_service import (
    InventoryError,
    ensure_branch_authorized,
    q4,
)

inventory_catalog_bp = Blueprint(
    "inventory_catalog", __name__, url_prefix="/api/v1/inventory"
)


def _pg_is_unique_violation(exc: IntegrityError) -> bool:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "pgcode", None) == "23505"


def _next_sku(org_id: UUID, product_type: str) -> str:
    prefix = "RM" if product_type == "raw_material" else "FP"
    count = int(
        db.session.execute(
            select(func.count(InventoryProduct.id)).where(
                InventoryProduct.organization_id == org_id,
                InventoryProduct.product_type == product_type,
            )
        ).scalar_one()
    )
    seq = count + 1
    while True:
        candidate = f"{prefix}-{seq:04d}"
        exists = db.session.execute(
            select(InventoryProduct.id).where(
                InventoryProduct.organization_id == org_id,
                InventoryProduct.sku == candidate,
            )
        ).scalar_one_or_none()
        if exists is None:
            return candidate
        seq += 1


# ============================================================================
# PRODUCT CATEGORIES
# ============================================================================

@inventory_catalog_bp.get("/categories")
@require_permission("inventory.view", module="admin")
def list_categories():
    ctx: AuthContext = g.auth
    product_type = request.args.get("product_type")
    include_inactive = request.args.get("include_inactive", "true").lower() == "true"

    stmt = select(ProductCategory).where(
        ProductCategory.organization_id == ctx.organization_id
    )
    if product_type in {"raw_material", "finished_product"}:
        stmt = stmt.where(ProductCategory.product_type == product_type)
    if not include_inactive:
        stmt = stmt.where(ProductCategory.is_active.is_(True))
    stmt = stmt.order_by(ProductCategory.product_type.asc(), ProductCategory.name.asc())

    cats = db.session.execute(stmt).scalars().all()
    counts = dict(
        db.session.execute(
            select(InventoryProduct.category_id, func.count(InventoryProduct.id))
            .where(InventoryProduct.organization_id == ctx.organization_id)
            .group_by(InventoryProduct.category_id)
        ).all()
    )
    return jsonify(
        {"categories": [c.to_dict(product_count=int(counts.get(c.id, 0))) for c in cats]}
    ), 200


@inventory_catalog_bp.post("/categories")
@require_permission("inventory.manage_products", module="admin")
def create_category():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateCategorySchema)
    if err is not None:
        return err

    cat = ProductCategory(
        organization_id=ctx.organization_id,
        name=payload.name,
        code=payload.code,
        product_type=payload.product_type,
        description=payload.description,
        is_active=True,
    )
    db.session.add(cat)
    try:
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="inventory.category_created",
            resource_type="product_category",
            resource_id=cat.id,
            details={"code": cat.code, "product_type": cat.product_type},
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _pg_is_unique_violation(exc):
            return api_error(
                "CATEGORY_DUPLICATE",
                "A category with this code or name already exists.",
                409,
            )
        raise
    return jsonify({"category": cat.to_dict(product_count=0)}), 201


@inventory_catalog_bp.patch("/categories/<uuid:category_id>")
@require_permission("inventory.manage_products", module="admin")
def update_category(category_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateCategorySchema)
    if err is not None:
        return err

    cat = db.session.execute(
        select(ProductCategory).where(
            ProductCategory.id == category_id,
            ProductCategory.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if cat is None:
        return api_error("CATEGORY_NOT_FOUND", "Category not found.", 404)

    for f in ("name", "code", "description", "is_active"):
        val = getattr(payload, f)
        if val is not None:
            setattr(cat, f, val)

    try:
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="inventory.category_updated",
            resource_type="product_category",
            resource_id=cat.id,
            details={"code": cat.code, "is_active": cat.is_active},
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _pg_is_unique_violation(exc):
            return api_error("CATEGORY_DUPLICATE", "Duplicate category name or code.", 409)
        raise
    return jsonify({"category": cat.to_dict()}), 200


@inventory_catalog_bp.post("/categories/<uuid:category_id>/deactivate")
@require_permission("inventory.manage_products", module="admin")
def deactivate_category(category_id: UUID):
    ctx: AuthContext = g.auth
    cat = db.session.execute(
        select(ProductCategory).where(
            ProductCategory.id == category_id,
            ProductCategory.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if cat is None:
        return api_error("CATEGORY_NOT_FOUND", "Category not found.", 404)
    cat.is_active = False
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="inventory.category_deactivated",
        resource_type="product_category",
        resource_id=cat.id,
    )
    db.session.commit()
    return jsonify({"category": cat.to_dict()}), 200


# ============================================================================
# UNITS
# ============================================================================

@inventory_catalog_bp.get("/units")
@require_permission("inventory.view", module="admin")
def list_units():
    ctx: AuthContext = g.auth
    units = db.session.execute(
        select(ProductUnit)
        .where(ProductUnit.organization_id == ctx.organization_id)
        .order_by(ProductUnit.is_system.desc(), ProductUnit.code.asc())
    ).scalars().all()
    return jsonify({"units": [u.to_dict() for u in units]}), 200


@inventory_catalog_bp.post("/units")
@require_permission("inventory.manage_products", module="admin")
def create_unit():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateUnitSchema)
    if err is not None:
        return err

    unit = ProductUnit(
        organization_id=ctx.organization_id,
        code=payload.code,
        name=payload.name,
        unit_type=payload.unit_type,
        base_factor_kg=payload.base_factor_kg,
        is_system=False,
        is_active=True,
    )
    db.session.add(unit)
    try:
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="inventory.unit_created",
            resource_type="product_unit",
            resource_id=unit.id,
            details={"code": unit.code},
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _pg_is_unique_violation(exc):
            return api_error("UNIT_DUPLICATE", "A unit with this code already exists.", 409)
        raise
    return jsonify({"unit": unit.to_dict()}), 201


# ============================================================================
# PRODUCTS (RAW MATERIALS & FINISHED FEED PRODUCTS) + PACKAGING
# ============================================================================

def _hydrate_products(ctx: AuthContext, products: list[InventoryProduct]) -> list[dict]:
    if not products:
        return []
    prod_ids = [p.id for p in products]
    cats = {
        c.id: c.name
        for c in db.session.execute(
            select(ProductCategory).where(
                ProductCategory.organization_id == ctx.organization_id
            )
        ).scalars().all()
    }
    pkgs = db.session.execute(
        select(ProductPackaging)
        .where(
            ProductPackaging.organization_id == ctx.organization_id,
            ProductPackaging.product_id.in_(prod_ids),
        )
        .order_by(ProductPackaging.is_default.desc(), ProductPackaging.kg_per_bag.asc())
    ).scalars().all()
    pkg_map: dict[UUID, list[dict]] = {pid: [] for pid in prod_ids}
    for pk in pkgs:
        pkg_map[pk.product_id].append(pk.to_dict())

    return [
        p.to_dict(category_name=cats.get(p.category_id), packagings=pkg_map.get(p.id, []))
        for p in products
    ]


@inventory_catalog_bp.get("/products")
@require_permission("inventory.view", module="admin")
def list_products():
    ctx: AuthContext = g.auth
    product_type = request.args.get("product_type")
    category_id = request.args.get("category_id")
    search = (request.args.get("search") or "").strip()
    include_inactive = request.args.get("include_inactive", "true").lower() == "true"
    page = max(int(request.args.get("page", "1")), 1)
    per_page = min(max(int(request.args.get("per_page", "50")), 1), 200)

    stmt = select(InventoryProduct).where(
        InventoryProduct.organization_id == ctx.organization_id
    )
    if product_type in {"raw_material", "finished_product"}:
        stmt = stmt.where(InventoryProduct.product_type == product_type)
    if category_id:
        try:
            stmt = stmt.where(InventoryProduct.category_id == UUID(category_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid category_id.", 400)
    if not include_inactive:
        stmt = stmt.where(InventoryProduct.is_active.is_(True))
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(
                InventoryProduct.name.ilike(like),
                InventoryProduct.sku.ilike(like),
                InventoryProduct.feed_type.ilike(like),
            )
        )

    total = int(
        db.session.execute(
            select(func.count()).select_from(stmt.subquery())
        ).scalar_one()
    )
    rows = (
        db.session.execute(
            stmt.order_by(InventoryProduct.name.asc())
            .offset((page - 1) * per_page)
            .limit(per_page)
        )
        .scalars()
        .all()
    )
    return jsonify(
        {
            "products": _hydrate_products(ctx, list(rows)),
            "pagination": {"page": page, "per_page": per_page, "total": total},
        }
    ), 200


@inventory_catalog_bp.post("/products")
@require_permission("inventory.manage_products", module="admin")
def create_product():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateProductSchema)
    if err is not None:
        return err

    cat = db.session.execute(
        select(ProductCategory).where(
            ProductCategory.id == payload.category_id,
            ProductCategory.organization_id == ctx.organization_id,
            ProductCategory.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if cat is None:
        return api_error("INVALID_CATEGORY", "Active category not found in your organization.", 400)
    if cat.product_type != payload.product_type:
        return api_error(
            "CATEGORY_TYPE_MISMATCH",
            f"Category '{cat.name}' is for '{cat.product_type}', not '{payload.product_type}'.",
            400,
        )

    unit = db.session.execute(
        select(ProductUnit).where(
            ProductUnit.organization_id == ctx.organization_id,
            ProductUnit.code == payload.default_unit_code,
        )
    ).scalar_one_or_none()

    sku = payload.sku or _next_sku(ctx.organization_id, payload.product_type)
    product = InventoryProduct(
        organization_id=ctx.organization_id,
        category_id=cat.id,
        default_unit_id=unit.id if unit else None,
        product_type=payload.product_type,
        sku=sku,
        name=payload.name,
        description=payload.description,
        feed_type=payload.feed_type,
        default_unit_code=payload.default_unit_code,
        default_bag_weight_kg=payload.default_bag_weight_kg,
        min_stock_kg=q4(payload.min_stock_kg),
        max_stock_kg=q4(payload.max_stock_kg) if payload.max_stock_kg is not None else None,
        reorder_level_kg=q4(payload.reorder_level_kg),
        allow_loose_kg=payload.allow_loose_kg,
        is_active=True,
    )
    db.session.add(product)
    try:
        db.session.flush()

        # Create packaging configurations if supplied, or auto-create default from default_bag_weight_kg
        seen_weights: set[Decimal] = set()
        if payload.packagings:
            has_default = any(p.is_default for p in payload.packagings)
            for idx, pk in enumerate(payload.packagings):
                w = q4(pk.kg_per_bag)
                if w in seen_weights:
                    db.session.rollback()
                    return api_error(
                        "PACKAGING_DUPLICATE",
                        f"Duplicate packaging weight {w} KG for this product.",
                        409,
                    )
                seen_weights.add(w)
                is_def = pk.is_default if has_default else (idx == 0)
                db.session.add(
                    ProductPackaging(
                        organization_id=ctx.organization_id,
                        product_id=product.id,
                        label=pk.label,
                        kg_per_bag=w,
                        is_default=is_def,
                        is_active=True,
                    )
                )
            if product.default_bag_weight_kg is None:
                default_pk = next((p for p in payload.packagings if p.is_default), payload.packagings[0])
                product.default_bag_weight_kg = q4(default_pk.kg_per_bag)
        elif payload.default_bag_weight_kg is not None:
            w = q4(payload.default_bag_weight_kg)
            db.session.add(
                ProductPackaging(
                    organization_id=ctx.organization_id,
                    product_id=product.id,
                    label=f"{dec_str(w)} KG Bag",
                    kg_per_bag=w,
                    is_default=True,
                    is_active=True,
                )
            )

        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="inventory.product_created",
            resource_type="inventory_product",
            resource_id=product.id,
            details={"sku": product.sku, "product_type": product.product_type},
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _pg_is_unique_violation(exc):
            return api_error(
                "PRODUCT_DUPLICATE",
                "A product with this SKU or name already exists in your organization.",
                409,
            )
        raise

    return jsonify({"product": _hydrate_products(ctx, [product])[0]}), 201


@inventory_catalog_bp.get("/products/<uuid:product_id>")
@require_permission("inventory.view", module="admin")
def get_product(product_id: UUID):
    ctx: AuthContext = g.auth
    product = db.session.execute(
        select(InventoryProduct).where(
            InventoryProduct.id == product_id,
            InventoryProduct.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if product is None:
        return api_error("PRODUCT_NOT_FOUND", "Product not found.", 404)
    return jsonify({"product": _hydrate_products(ctx, [product])[0]}), 200


@inventory_catalog_bp.patch("/products/<uuid:product_id>")
@require_permission("inventory.manage_products", module="admin")
def update_product(product_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateProductSchema)
    if err is not None:
        return err

    product = db.session.execute(
        select(InventoryProduct).where(
            InventoryProduct.id == product_id,
            InventoryProduct.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if product is None:
        return api_error("PRODUCT_NOT_FOUND", "Product not found.", 404)

    if payload.category_id is not None:
        cat = db.session.execute(
            select(ProductCategory).where(
                ProductCategory.id == payload.category_id,
                ProductCategory.organization_id == ctx.organization_id,
            )
        ).scalar_one_or_none()
        if cat is None or cat.product_type != product.product_type:
            return api_error("INVALID_CATEGORY", "Invalid category for this product type.", 400)
        product.category_id = cat.id

    for field in (
        "sku",
        "name",
        "description",
        "feed_type",
        "default_unit_code",
        "default_bag_weight_kg",
        "min_stock_kg",
        "max_stock_kg",
        "reorder_level_kg",
        "allow_loose_kg",
        "is_active",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(product, field, val)

    if product.max_stock_kg is not None and Decimal(product.max_stock_kg) < Decimal(product.min_stock_kg):
        return api_error(
            "INVALID_THRESHOLDS",
            "max_stock_kg must be greater than or equal to min_stock_kg.",
            400,
        )

    try:
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="inventory.product_updated",
            resource_type="inventory_product",
            resource_id=product.id,
            details={"sku": product.sku, "is_active": product.is_active},
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _pg_is_unique_violation(exc):
            return api_error("PRODUCT_DUPLICATE", "Duplicate SKU or product name.", 409)
        raise

    return jsonify({"product": _hydrate_products(ctx, [product])[0]}), 200


@inventory_catalog_bp.post("/products/<uuid:product_id>/deactivate")
@require_permission("inventory.manage_products", module="admin")
def deactivate_product(product_id: UUID):
    ctx: AuthContext = g.auth
    product = db.session.execute(
        select(InventoryProduct).where(
            InventoryProduct.id == product_id,
            InventoryProduct.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if product is None:
        return api_error("PRODUCT_NOT_FOUND", "Product not found.", 404)
    product.is_active = False
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="inventory.product_deactivated",
        resource_type="inventory_product",
        resource_id=product.id,
    )
    db.session.commit()
    return jsonify({"product": _hydrate_products(ctx, [product])[0]}), 200


@inventory_catalog_bp.post("/products/<uuid:product_id>/activate")
@require_permission("inventory.manage_products", module="admin")
def activate_product(product_id: UUID):
    ctx: AuthContext = g.auth
    product = db.session.execute(
        select(InventoryProduct).where(
            InventoryProduct.id == product_id,
            InventoryProduct.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if product is None:
        return api_error("PRODUCT_NOT_FOUND", "Product not found.", 404)
    product.is_active = True
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        action="inventory.product_activated",
        resource_type="inventory_product",
        resource_id=product.id,
    )
    db.session.commit()
    return jsonify({"product": _hydrate_products(ctx, [product])[0]}), 200


@inventory_catalog_bp.post("/products/<uuid:product_id>/packagings")
@require_permission("inventory.manage_products", module="admin")
def add_product_packaging(product_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(PackagingInputSchema)
    if err is not None:
        return err

    product = db.session.execute(
        select(InventoryProduct).where(
            InventoryProduct.id == product_id,
            InventoryProduct.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if product is None:
        return api_error("PRODUCT_NOT_FOUND", "Product not found.", 404)

    if payload.is_default:
        existing_defaults = db.session.execute(
            select(ProductPackaging).where(
                ProductPackaging.organization_id == ctx.organization_id,
                ProductPackaging.product_id == product.id,
                ProductPackaging.is_default.is_(True),
            )
        ).scalars().all()
        for row in existing_defaults:
            row.is_default = False
        product.default_bag_weight_kg = q4(payload.kg_per_bag)

    pkg = ProductPackaging(
        organization_id=ctx.organization_id,
        product_id=product.id,
        label=payload.label,
        kg_per_bag=q4(payload.kg_per_bag),
        is_default=payload.is_default,
        is_active=True,
    )
    db.session.add(pkg)
    try:
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            action="inventory.packaging_created",
            resource_type="product_packaging",
            resource_id=pkg.id,
            details={"product_id": str(product.id), "kg_per_bag": str(pkg.kg_per_bag)},
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _pg_is_unique_violation(exc):
            return api_error(
                "PACKAGING_DUPLICATE",
                "A packaging configuration with this KG weight already exists for this product.",
                409,
            )
        raise

    return jsonify({"packaging": pkg.to_dict()}), 201


@inventory_catalog_bp.patch("/packagings/<uuid:packaging_id>")
@require_permission("inventory.manage_products", module="admin")
def update_packaging(packaging_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdatePackagingSchema)
    if err is not None:
        return err

    pkg = db.session.execute(
        select(ProductPackaging).where(
            ProductPackaging.id == packaging_id,
            ProductPackaging.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if pkg is None:
        return api_error("PACKAGING_NOT_FOUND", "Packaging configuration not found.", 404)

    if payload.label is not None:
        pkg.label = payload.label
    if payload.kg_per_bag is not None:
        pkg.kg_per_bag = q4(payload.kg_per_bag)
    if payload.is_active is not None:
        pkg.is_active = payload.is_active
    if payload.is_default is True:
        others = db.session.execute(
            select(ProductPackaging).where(
                ProductPackaging.organization_id == ctx.organization_id,
                ProductPackaging.product_id == pkg.product_id,
                ProductPackaging.id != pkg.id,
                ProductPackaging.is_default.is_(True),
            )
        ).scalars().all()
        for o in others:
            o.is_default = False
        pkg.is_default = True
    elif payload.is_default is False:
        pkg.is_default = False

    try:
        db.session.flush()
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _pg_is_unique_violation(exc):
            return api_error("PACKAGING_DUPLICATE", "Duplicate packaging weight.", 409)
        raise
    return jsonify({"packaging": pkg.to_dict()}), 200


@inventory_catalog_bp.post("/convert")
@require_permission("inventory.view", module="admin")
def convert_units_calculator():
    """Exact decimal KG <-> Bag conversion helper using configured product packaging."""
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(ConvertUnitsSchema)
    if err is not None:
        return err

    kg_per_bag: Decimal | None = payload.kg_per_bag
    pkg_label: str | None = None

    if payload.packaging_id is not None:
        pkg = db.session.execute(
            select(ProductPackaging).where(
                ProductPackaging.id == payload.packaging_id,
                ProductPackaging.organization_id == ctx.organization_id,
            )
        ).scalar_one_or_none()
        if pkg is None:
            return api_error("PACKAGING_NOT_FOUND", "Packaging configuration not found.", 404)
        kg_per_bag = q4(pkg.kg_per_bag)
        pkg_label = pkg.label
    elif payload.product_id is not None and kg_per_bag is None:
        pkg = db.session.execute(
            select(ProductPackaging)
            .where(
                ProductPackaging.organization_id == ctx.organization_id,
                ProductPackaging.product_id == payload.product_id,
                ProductPackaging.is_active.is_(True),
            )
            .order_by(ProductPackaging.is_default.desc())
            .limit(1)
        ).scalar_one_or_none()
        if pkg is None:
            return api_error("PACKAGING_REQUIRED", "No active packaging configured for this product.", 400)
        kg_per_bag = q4(pkg.kg_per_bag)
        pkg_label = pkg.label

    if kg_per_bag is None or kg_per_bag <= 0:
        return api_error("PACKAGING_REQUIRED", "Provide packaging_id, product_id, or kg_per_bag.", 400)

    qty = q4(payload.quantity)
    if payload.direction == "bags_to_kg":
        total_kg = q4(qty * kg_per_bag)
        return jsonify(
            {
                "direction": "bags_to_kg",
                "packaging_label": pkg_label,
                "kg_per_bag": dec_str(kg_per_bag),
                "bags": dec_str(qty),
                "total_kg": dec_str(total_kg),
            }
        ), 200

    # kg_to_bags: compute exact whole bags + remainder loose KG + exact decimal equivalent
    whole_bags = int(qty // kg_per_bag)
    remainder_kg = q4(qty - (Decimal(whole_bags) * kg_per_bag))
    exact_bags = q4(qty / kg_per_bag)
    return jsonify(
        {
            "direction": "kg_to_bags",
            "packaging_label": pkg_label,
            "kg_per_bag": dec_str(kg_per_bag),
            "total_kg": dec_str(qty),
            "exact_bags": dec_str(exact_bags),
            "whole_bags": whole_bags,
            "remainder_loose_kg": dec_str(remainder_kg),
        }
    ), 200


# ============================================================================
# WAREHOUSES (BRANCH-OWNED)
# ============================================================================

@inventory_catalog_bp.get("/warehouses")
@require_permission("inventory.view", module="admin")
def list_warehouses():
    ctx: AuthContext = g.auth
    branch_filter = request.args.get("branch_id")
    branch_code_filter = (request.args.get("branch_code") or "").strip()
    wh_type = request.args.get("warehouse_type")
    include_inactive = request.args.get("include_inactive", "true").lower() == "true"
    for_transfer = request.args.get("for_transfer", "false").lower() == "true"

    stmt = (
        select(Warehouse, Branch.name, Branch.code)
        .join(
            Branch,
            (Branch.id == Warehouse.branch_id)
            & (Branch.organization_id == Warehouse.organization_id),
        )
        .where(Warehouse.organization_id == ctx.organization_id)
    )

    if not for_transfer:
        if ctx.scope_level == "district" and ctx.district_id:
            stmt = stmt.where(Branch.district_id == ctx.district_id)
        elif ctx.scope_level == "branch":
            if ctx.branch_ids:
                stmt = stmt.where(Warehouse.branch_id.in_(ctx.branch_ids))
            else:
                stmt = stmt.where(Warehouse.id.is_(None))

    if branch_filter:
        try:
            stmt = stmt.where(Warehouse.branch_id == UUID(branch_filter))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
    if branch_code_filter:
        stmt = stmt.where(func.lower(Branch.code) == branch_code_filter.lower())
    if wh_type:
        stmt = stmt.where(Warehouse.warehouse_type == wh_type)
    if not include_inactive:
        stmt = stmt.where(Warehouse.is_active.is_(True))

    rows = db.session.execute(stmt.order_by(Branch.name.asc(), Warehouse.name.asc())).all()
    return jsonify(
        {
            "warehouses": [
                wh.to_dict(branch_name=b_name, branch_code=b_code)
                for wh, b_name, b_code in rows
            ]
        }
    ), 200


@inventory_catalog_bp.post("/warehouses")
@require_permission("inventory.manage_warehouses", module="admin")
def create_warehouse():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateWarehouseSchema)
    if err is not None:
        return err

    try:
        branch = ensure_branch_authorized(ctx, payload.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    if not branch.is_active:
        return api_error("BRANCH_INACTIVE", "Cannot create a warehouse in an inactive branch.", 400)

    wh = Warehouse(
        organization_id=ctx.organization_id,
        branch_id=branch.id,
        code=payload.code,
        name=payload.name,
        warehouse_type=payload.warehouse_type,
        capacity_kg=q4(payload.capacity_kg) if payload.capacity_kg is not None else None,
        address=payload.address,
        is_active=True,
    )
    db.session.add(wh)
    try:
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=branch.id,
            action="inventory.warehouse_created",
            resource_type="warehouse",
            resource_id=wh.id,
            details={"code": wh.code, "type": wh.warehouse_type},
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _pg_is_unique_violation(exc):
            return api_error(
                "WAREHOUSE_DUPLICATE",
                "A warehouse with this code or name already exists.",
                409,
            )
        raise

    return jsonify({"warehouse": wh.to_dict(branch_name=branch.name, branch_code=branch.code)}), 201


@inventory_catalog_bp.patch("/warehouses/<uuid:warehouse_id>")
@require_permission("inventory.manage_warehouses", module="admin")
def update_warehouse(warehouse_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateWarehouseSchema)
    if err is not None:
        return err

    wh = db.session.execute(
        select(Warehouse).where(
            Warehouse.id == warehouse_id,
            Warehouse.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if wh is None:
        return api_error("WAREHOUSE_NOT_FOUND", "Warehouse not found.", 404)

    try:
        ensure_branch_authorized(ctx, wh.branch_id)
        if payload.branch_id is not None and payload.branch_id != wh.branch_id:
            target_branch = ensure_branch_authorized(ctx, payload.branch_id)
            wh.branch_id = target_branch.id
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    for f in ("code", "name", "warehouse_type", "capacity_kg", "address", "is_active"):
        val = getattr(payload, f)
        if val is not None:
            setattr(wh, f, val)

    try:
        db.session.flush()
        record_audit_event(
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user_id,
            branch_id=wh.branch_id,
            action="inventory.warehouse_updated",
            resource_type="warehouse",
            resource_id=wh.id,
            details={"code": wh.code, "is_active": wh.is_active},
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _pg_is_unique_violation(exc):
            return api_error("WAREHOUSE_DUPLICATE", "Duplicate warehouse code or name.", 409)
        raise

    branch = db.session.execute(
        select(Branch).where(Branch.id == wh.branch_id, Branch.organization_id == ctx.organization_id)
    ).scalar_one()
    return jsonify({"warehouse": wh.to_dict(branch_name=branch.name, branch_code=branch.code)}), 200


@inventory_catalog_bp.post("/warehouses/<uuid:warehouse_id>/deactivate")
@require_permission("inventory.manage_warehouses", module="admin")
def deactivate_warehouse(warehouse_id: UUID):
    ctx: AuthContext = g.auth
    wh = db.session.execute(
        select(Warehouse).where(
            Warehouse.id == warehouse_id,
            Warehouse.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if wh is None:
        return api_error("WAREHOUSE_NOT_FOUND", "Warehouse not found.", 404)
    try:
        ensure_branch_authorized(ctx, wh.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    wh.is_active = False
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=wh.branch_id,
        action="inventory.warehouse_deactivated",
        resource_type="warehouse",
        resource_id=wh.id,
    )
    db.session.commit()
    return jsonify({"warehouse": wh.to_dict()}), 200


@inventory_catalog_bp.post("/warehouses/<uuid:warehouse_id>/activate")
@require_permission("inventory.manage_warehouses", module="admin")
def activate_warehouse(warehouse_id: UUID):
    ctx: AuthContext = g.auth
    wh = db.session.execute(
        select(Warehouse).where(
            Warehouse.id == warehouse_id,
            Warehouse.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if wh is None:
        return api_error("WAREHOUSE_NOT_FOUND", "Warehouse not found.", 404)
    try:
        ensure_branch_authorized(ctx, wh.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    wh.is_active = True
    record_audit_event(
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user_id,
        branch_id=wh.branch_id,
        action="inventory.warehouse_activated",
        resource_type="warehouse",
        resource_id=wh.id,
    )
    db.session.commit()
    return jsonify({"warehouse": wh.to_dict()}), 200
