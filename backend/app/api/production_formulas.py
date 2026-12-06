from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.helpers import api_error, parse_json_payload
from app.extensions import db
from app.models.entities import Branch, UserProfile
from app.models.inventory import InventoryProduct, Warehouse
from app.models.production import (
    ProductionFormula,
    ProductionFormulaItem,
    ProductionPlan,
    ProductionPlanItem,
)
from app.schemas.production import (
    CancelReasonSchema,
    CreateFormulaSchema,
    CreatePlanSchema,
    MaterialRequirementPreviewSchema,
    NewFormulaVersionSchema,
    UpdateFormulaSchema,
    UpdatePlanSchema,
)
from app.security.rbac import AuthContext, require_permission
from app.services.inventory_service import (
    InventoryError,
    ZERO,
    ensure_branch_authorized,
    ensure_warehouse_authorized,
    q4,
)
from app.services.production_service import (
    ProductionError,
    build_formula_snapshot,
    compute_material_requirements,
    generate_sequence_number,
    log_production_event,
    q2,
    validate_and_normalize_formula_items,
)

production_formulas_bp = Blueprint(
    "production_formulas", __name__, url_prefix="/api/v1/production"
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


def _hydrate_formulas(ctx: AuthContext, formulas: list[ProductionFormula]) -> list[dict]:
    if not formulas:
        return []
    f_ids = [f.id for f in formulas]
    items = db.session.execute(
        select(ProductionFormulaItem)
        .where(
            ProductionFormulaItem.organization_id == ctx.organization_id,
            ProductionFormulaItem.formula_id.in_(f_ids),
        )
        .order_by(ProductionFormulaItem.sort_order.asc())
    ).scalars().all()
    prod_ids = list(
        {f.finished_product_id for f in formulas} | {it.raw_material_id for it in items}
    )
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id,
                InventoryProduct.id.in_(prod_ids),
            )
        ).scalars().all()
    }
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    by_f: dict[UUID, list[dict]] = {fid: [] for fid in f_ids}
    for it in items:
        rn, rs = prods.get(it.raw_material_id, (None, None))
        by_f[it.formula_id].append(it.to_dict(raw_material_name=rn, raw_material_sku=rs))

    result = []
    for f in formulas:
        fn, fs = prods.get(f.finished_product_id, (None, None))
        result.append(
            f.to_dict(
                items=by_f.get(f.id, []),
                finished_product_name=fn,
                finished_product_sku=fs,
                created_by_name=users.get(f.created_by),
            )
        )
    return result


# ============================================================================
# FEED FORMULAS / BILL OF MATERIALS (BOM)
# ============================================================================

@production_formulas_bp.get("/formulas")
@require_permission("production.view", module="admin")
def list_formulas():
    ctx: AuthContext = g.auth
    finished_product_id = request.args.get("finished_product_id")
    status = request.args.get("status")
    search = (request.args.get("search") or "").strip().lower()

    stmt = select(ProductionFormula).where(
        ProductionFormula.organization_id == ctx.organization_id
    )
    if finished_product_id:
        try:
            stmt = stmt.where(ProductionFormula.finished_product_id == UUID(finished_product_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid finished_product_id.", 400)
    if status:
        stmt = stmt.where(ProductionFormula.status == status)
    stmt = stmt.order_by(
        ProductionFormula.formula_code.asc(), ProductionFormula.version_number.desc()
    )
    rows = db.session.execute(stmt).scalars().all()
    hydrated = _hydrate_formulas(ctx, rows)
    if search:
        hydrated = [
            f
            for f in hydrated
            if search in f["name"].lower()
            or search in f["formula_code"].lower()
            or search in (f.get("finished_product_name") or "").lower()
        ]
    return jsonify({"formulas": hydrated}), 200


@production_formulas_bp.post("/formulas")
@require_permission("production.manage_formulas", module="admin")
def create_formula():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateFormulaSchema)
    if err:
        return err

    try:
        fp, batch_size, normalized = validate_and_normalize_formula_items(
            ctx.organization_id,
            payload.finished_product_id,
            payload.batch_size_kg,
            payload.items,
        )
        code = (
            payload.formula_code.upper()
            if payload.formula_code
            else generate_sequence_number(
                ctx.organization_id, ProductionFormula, ProductionFormula.formula_code, "FRM"
            )
        )
        existing_code = db.session.execute(
            select(ProductionFormula.id).where(
                ProductionFormula.organization_id == ctx.organization_id,
                ProductionFormula.formula_code == code,
            )
        ).scalar_one_or_none()
        if existing_code is not None:
            return api_error(
                "DUPLICATE_FORMULA_CODE",
                f"Formula code '{code}' already exists. Create a new version instead.",
                409,
            )

        now = datetime.now(timezone.utc)
        formula = ProductionFormula(
            organization_id=ctx.organization_id,
            finished_product_id=fp.id,
            formula_code=code,
            name=payload.name,
            version_number=1,
            batch_size_kg=batch_size,
            status=payload.status,
            wastage_allowance_pct=q2(payload.wastage_allowance_pct),
            acceptable_variance_pct=q2(payload.acceptable_variance_pct),
            requires_qc=payload.requires_qc,
            notes=payload.notes,
            created_by=ctx.user_id,
            approved_by=ctx.user_id if payload.status == "active" else None,
            approved_at=now if payload.status == "active" else None,
        )
        db.session.add(formula)
        db.session.flush()

        for row in normalized:
            db.session.add(
                ProductionFormulaItem(
                    organization_id=ctx.organization_id,
                    formula_id=formula.id,
                    raw_material_id=row["raw_material_id"],
                    quantity_kg=row["quantity_kg"],
                    percentage=row["percentage"],
                    wastage_allowance_pct=row["wastage_allowance_pct"],
                    sort_order=row["sort_order"],
                    notes=row["notes"],
                )
            )
        db.session.flush()
        log_production_event(
            ctx,
            entity_type="production_formula",
            entity_id=formula.id,
            action="formula_created",
            details={
                "formula_code": formula.formula_code,
                "version_number": formula.version_number,
                "batch_size_kg": str(batch_size),
                "status": formula.status,
            },
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("FORMULA_CONFLICT", "Duplicate formula code or ingredient.", 409)

    return jsonify({"formula": _hydrate_formulas(ctx, [formula])[0]}), 201


@production_formulas_bp.get("/formulas/<uuid:formula_id>")
@require_permission("production.view", module="admin")
def get_formula(formula_id: UUID):
    ctx: AuthContext = g.auth
    formula = db.session.execute(
        select(ProductionFormula).where(
            ProductionFormula.id == formula_id,
            ProductionFormula.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if formula is None:
        return api_error("FORMULA_NOT_FOUND", "Formula not found.", 404)

    versions = db.session.execute(
        select(ProductionFormula)
        .where(
            ProductionFormula.organization_id == ctx.organization_id,
            ProductionFormula.formula_code == formula.formula_code,
        )
        .order_by(ProductionFormula.version_number.desc())
    ).scalars().all()

    return jsonify(
        {
            "formula": _hydrate_formulas(ctx, [formula])[0],
            "versions": _hydrate_formulas(ctx, versions),
        }
    ), 200


@production_formulas_bp.patch("/formulas/<uuid:formula_id>")
@require_permission("production.manage_formulas", module="admin")
def update_formula(formula_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(UpdateFormulaSchema)
    if err:
        return err

    formula = db.session.execute(
        select(ProductionFormula).where(
            ProductionFormula.id == formula_id,
            ProductionFormula.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if formula is None:
        return api_error("FORMULA_NOT_FOUND", "Formula not found.", 404)
    if formula.status != "draft":
        return api_error(
            "FORMULA_IMMUTABLE",
            "Only draft formulas can be edited directly. Create a new formula version to preserve historical BOMs.",
            409,
        )

    try:
        if payload.name is not None:
            formula.name = payload.name
        if payload.wastage_allowance_pct is not None:
            formula.wastage_allowance_pct = q2(payload.wastage_allowance_pct)
        if payload.acceptable_variance_pct is not None:
            formula.acceptable_variance_pct = q2(payload.acceptable_variance_pct)
        if payload.requires_qc is not None:
            formula.requires_qc = payload.requires_qc
        if payload.notes is not None:
            formula.notes = payload.notes

        if payload.items is not None:
            _, batch_size, normalized = validate_and_normalize_formula_items(
                ctx.organization_id,
                formula.finished_product_id,
                payload.batch_size_kg,
                payload.items,
            )
            formula.batch_size_kg = batch_size
            existing_items = db.session.execute(
                select(ProductionFormulaItem).where(
                    ProductionFormulaItem.organization_id == ctx.organization_id,
                    ProductionFormulaItem.formula_id == formula.id,
                )
            ).scalars().all()
            for old in existing_items:
                db.session.delete(old)
            db.session.flush()
            for row in normalized:
                db.session.add(
                    ProductionFormulaItem(
                        organization_id=ctx.organization_id,
                        formula_id=formula.id,
                        raw_material_id=row["raw_material_id"],
                        quantity_kg=row["quantity_kg"],
                        percentage=row["percentage"],
                        wastage_allowance_pct=row["wastage_allowance_pct"],
                        sort_order=row["sort_order"],
                        notes=row["notes"],
                    )
                )

        log_production_event(
            ctx,
            entity_type="production_formula",
            entity_id=formula.id,
            action="formula_updated",
            details={"formula_code": formula.formula_code, "version": formula.version_number},
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"formula": _hydrate_formulas(ctx, [formula])[0]}), 200


@production_formulas_bp.post("/formulas/<uuid:formula_id>/versions")
@require_permission("production.manage_formulas", module="admin")
def create_formula_version(formula_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(NewFormulaVersionSchema)
    if err:
        return err

    base = db.session.execute(
        select(ProductionFormula).where(
            ProductionFormula.id == formula_id,
            ProductionFormula.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if base is None:
        return api_error("FORMULA_NOT_FOUND", "Base formula not found.", 404)

    max_ver = (
        db.session.execute(
            select(func.max(ProductionFormula.version_number)).where(
                ProductionFormula.organization_id == ctx.organization_id,
                ProductionFormula.formula_code == base.formula_code,
            )
        ).scalar_one()
        or base.version_number
    )
    next_ver = int(max_ver) + 1

    try:
        if payload.items is not None:
            _, batch_size, normalized = validate_and_normalize_formula_items(
                ctx.organization_id,
                base.finished_product_id,
                payload.batch_size_kg,
                payload.items,
            )
        else:
            base_items = db.session.execute(
                select(ProductionFormulaItem)
                .where(
                    ProductionFormulaItem.organization_id == ctx.organization_id,
                    ProductionFormulaItem.formula_id == base.id,
                )
                .order_by(ProductionFormulaItem.sort_order.asc())
            ).scalars().all()
            batch_size = q4(payload.batch_size_kg or base.batch_size_kg)
            ratio = batch_size / q4(base.batch_size_kg)
            normalized = [
                {
                    "raw_material_id": it.raw_material_id,
                    "quantity_kg": q4(q4(it.quantity_kg) * ratio),
                    "percentage": q4(it.percentage),
                    "wastage_allowance_pct": q2(it.wastage_allowance_pct),
                    "sort_order": it.sort_order,
                    "notes": it.notes,
                }
                for it in base_items
            ]

        now = datetime.now(timezone.utc)
        new_formula = ProductionFormula(
            organization_id=ctx.organization_id,
            finished_product_id=base.finished_product_id,
            formula_code=base.formula_code,
            name=payload.name or base.name,
            version_number=next_ver,
            parent_formula_id=base.id,
            batch_size_kg=batch_size,
            status=payload.status,
            wastage_allowance_pct=q2(
                payload.wastage_allowance_pct
                if payload.wastage_allowance_pct is not None
                else base.wastage_allowance_pct
            ),
            acceptable_variance_pct=q2(
                payload.acceptable_variance_pct
                if payload.acceptable_variance_pct is not None
                else base.acceptable_variance_pct
            ),
            requires_qc=payload.requires_qc if payload.requires_qc is not None else base.requires_qc,
            notes=payload.notes if payload.notes is not None else base.notes,
            created_by=ctx.user_id,
            approved_by=ctx.user_id if payload.status == "active" else None,
            approved_at=now if payload.status == "active" else None,
        )
        db.session.add(new_formula)
        db.session.flush()
        for row in normalized:
            db.session.add(
                ProductionFormulaItem(
                    organization_id=ctx.organization_id,
                    formula_id=new_formula.id,
                    raw_material_id=row["raw_material_id"],
                    quantity_kg=row["quantity_kg"],
                    percentage=row["percentage"],
                    wastage_allowance_pct=row["wastage_allowance_pct"],
                    sort_order=row["sort_order"],
                    notes=row["notes"],
                )
            )
        log_production_event(
            ctx,
            entity_type="production_formula",
            entity_id=new_formula.id,
            action="formula_version_created",
            details={
                "formula_code": new_formula.formula_code,
                "parent_version": base.version_number,
                "new_version": next_ver,
            },
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"formula": _hydrate_formulas(ctx, [new_formula])[0]}), 201


@production_formulas_bp.post("/formulas/<uuid:formula_id>/activate")
@require_permission("production.manage_formulas", module="admin")
def activate_formula(formula_id: UUID):
    ctx: AuthContext = g.auth
    formula = db.session.execute(
        select(ProductionFormula).where(
            ProductionFormula.id == formula_id,
            ProductionFormula.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if formula is None:
        return api_error("FORMULA_NOT_FOUND", "Formula not found.", 404)
    if formula.status == "archived":
        return api_error("FORMULA_ARCHIVED", "Archived formulas cannot be reactivated; create a new version.", 409)

    formula.status = "active"
    formula.approved_by = ctx.user_id
    formula.approved_at = datetime.now(timezone.utc)
    log_production_event(
        ctx,
        entity_type="production_formula",
        entity_id=formula.id,
        action="formula_activated",
        details={"formula_code": formula.formula_code, "version": formula.version_number},
    )
    db.session.commit()
    return jsonify({"formula": _hydrate_formulas(ctx, [formula])[0]}), 200


@production_formulas_bp.post("/formulas/<uuid:formula_id>/archive")
@require_permission("production.manage_formulas", module="admin")
def archive_formula(formula_id: UUID):
    ctx: AuthContext = g.auth
    formula = db.session.execute(
        select(ProductionFormula).where(
            ProductionFormula.id == formula_id,
            ProductionFormula.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if formula is None:
        return api_error("FORMULA_NOT_FOUND", "Formula not found.", 404)

    formula.status = "archived"
    log_production_event(
        ctx,
        entity_type="production_formula",
        entity_id=formula.id,
        action="formula_archived",
        details={"formula_code": formula.formula_code, "version": formula.version_number},
    )
    db.session.commit()
    return jsonify({"formula": _hydrate_formulas(ctx, [formula])[0]}), 200


# ============================================================================
# MATERIAL REQUIREMENT PREVIEW & PRODUCTION PLANNING
# ============================================================================

@production_formulas_bp.post("/requirements/preview")
@require_permission("production.view", module="admin")
def preview_material_requirements():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(MaterialRequirementPreviewSchema)
    if err:
        return err

    formula = db.session.execute(
        select(ProductionFormula).where(
            ProductionFormula.id == payload.formula_id,
            ProductionFormula.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if formula is None:
        return api_error("FORMULA_NOT_FOUND", "Formula not found.", 404)
    items = db.session.execute(
        select(ProductionFormulaItem).where(
            ProductionFormulaItem.organization_id == ctx.organization_id,
            ProductionFormulaItem.formula_id == formula.id,
        )
    ).scalars().all()

    try:
        result = compute_material_requirements(
            ctx,
            branch_id=payload.branch_id,
            formula=formula,
            formula_items=items,
            planned_quantity_kg=payload.planned_quantity_kg,
            source_warehouse_id=payload.source_warehouse_id,
            wastage_allowance_pct=payload.wastage_allowance_pct,
        )
    except (ProductionError, InventoryError) as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"requirements": result}), 200


def _hydrate_plans(ctx: AuthContext, plans: list[ProductionPlan]) -> list[dict]:
    if not plans:
        return []
    p_ids = [p.id for p in plans]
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
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id
            )
        ).scalars().all()
    }
    plan_items = db.session.execute(
        select(ProductionPlanItem).where(
            ProductionPlanItem.organization_id == ctx.organization_id,
            ProductionPlanItem.plan_id.in_(p_ids),
        )
    ).scalars().all()

    # Fetch live available stock across authorized branch warehouses for shortage indicators
    from app.models.inventory import InventoryBalance

    branch_ids = list({p.branch_id for p in plans})
    balances = db.session.execute(
        select(InventoryBalance).where(
            InventoryBalance.organization_id == ctx.organization_id,
            InventoryBalance.branch_id.in_(branch_ids),
        )
    ).scalars().all()
    avail_branch_prod: dict[tuple[UUID, UUID], Decimal] = {}
    avail_wh_prod: dict[tuple[UUID, UUID], Decimal] = {}
    for b in balances:
        avail_branch_prod[(b.branch_id, b.product_id)] = q4(
            avail_branch_prod.get((b.branch_id, b.product_id), ZERO) + q4(b.available_kg)
        )
        avail_wh_prod[(b.warehouse_id, b.product_id)] = q4(b.available_kg)

    by_plan: dict[UUID, list[dict]] = {pid: [] for pid in p_ids}
    shortage_by_plan: dict[UUID, bool] = {pid: False for pid in p_ids}
    plan_by_id = {p.id: p for p in plans}
    for it in plan_items:
        pl = plan_by_id[it.plan_id]
        wh_id = it.source_warehouse_id or pl.source_warehouse_id
        avail = (
            avail_wh_prod.get((wh_id, it.raw_material_id), ZERO)
            if wh_id
            else avail_branch_prod.get((pl.branch_id, it.raw_material_id), ZERO)
        )
        shortage = q4(max(ZERO, q4(it.total_required_kg) - avail))
        if shortage > ZERO:
            shortage_by_plan[it.plan_id] = True
        rn, rs = prods.get(it.raw_material_id, (None, None))
        by_plan[it.plan_id].append(
            it.to_dict(
                raw_material_name=rn,
                raw_material_sku=rs,
                available_kg=avail,
                shortage_kg=shortage,
                source_warehouse_name=warehouses.get(wh_id) if wh_id else None,
            )
        )

    out = []
    for p in plans:
        fn, fs = prods.get(p.finished_product_id, (None, None))
        snap = p.formula_snapshot_json or {}
        out.append(
            p.to_dict(
                items=by_plan.get(p.id, []),
                branch_name=branches.get(p.branch_id),
                production_warehouse_name=warehouses.get(p.production_warehouse_id),
                source_warehouse_name=warehouses.get(p.source_warehouse_id)
                if p.source_warehouse_id
                else None,
                finished_product_name=fn,
                finished_product_sku=fs,
                formula_code=snap.get("formula_code"),
                formula_name=snap.get("name"),
                created_by_name=users.get(p.created_by),
                approved_by_name=users.get(p.approved_by) if p.approved_by else None,
                has_shortage=shortage_by_plan.get(p.id, False),
            )
        )
    return out


@production_formulas_bp.get("/plans")
@require_permission("production.view", module="admin")
def list_plans():
    ctx: AuthContext = g.auth
    branch_id = request.args.get("branch_id")
    status = request.args.get("status")
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")

    stmt = select(ProductionPlan).where(ProductionPlan.organization_id == ctx.organization_id)
    clause = _scope_branch_clause(ctx, ProductionPlan.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if branch_id:
        try:
            stmt = stmt.where(ProductionPlan.branch_id == UUID(branch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
    if status:
        stmt = stmt.where(ProductionPlan.status == status)
    if date_from:
        stmt = stmt.where(ProductionPlan.scheduled_date >= date_from)
    if date_to:
        stmt = stmt.where(ProductionPlan.scheduled_date <= date_to)

    stmt = stmt.order_by(ProductionPlan.scheduled_date.asc(), ProductionPlan.created_at.desc())
    plans = db.session.execute(stmt).scalars().all()
    return jsonify({"plans": _hydrate_plans(ctx, plans)}), 200


@production_formulas_bp.post("/plans")
@require_permission("production.create_plan", module="admin")
def create_plan():
    """Creates a production plan. NEVER reserves or deducts inventory!"""
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreatePlanSchema)
    if err:
        return err

    try:
        ensure_branch_authorized(ctx, payload.branch_id)
        ensure_warehouse_authorized(
            ctx, payload.production_warehouse_id, expected_branch_id=payload.branch_id
        )
        if payload.source_warehouse_id is not None:
            ensure_warehouse_authorized(
                ctx, payload.source_warehouse_id, expected_branch_id=payload.branch_id
            )

        formula = db.session.execute(
            select(ProductionFormula).where(
                ProductionFormula.id == payload.formula_id,
                ProductionFormula.organization_id == ctx.organization_id,
            )
        ).scalar_one_or_none()
        if formula is None:
            raise ProductionError("FORMULA_NOT_FOUND", "Formula not found.", 404)
        if formula.status != "active":
            raise ProductionError(
                "FORMULA_NOT_ACTIVE",
                "Only an active formula can be selected for production planning.",
                400,
            )
        if formula.finished_product_id != payload.finished_product_id:
            raise ProductionError(
                "FORMULA_PRODUCT_MISMATCH",
                "Selected formula does not belong to the chosen finished feed product.",
                400,
            )

        f_items = db.session.execute(
            select(ProductionFormulaItem).where(
                ProductionFormulaItem.organization_id == ctx.organization_id,
                ProductionFormulaItem.formula_id == formula.id,
            )
        ).scalars().all()
        if not f_items:
            raise ProductionError("EMPTY_FORMULA", "Formula has no ingredients.", 400)

        req = compute_material_requirements(
            ctx,
            branch_id=payload.branch_id,
            formula=formula,
            formula_items=f_items,
            planned_quantity_kg=payload.planned_quantity_kg,
            source_warehouse_id=payload.source_warehouse_id,
            wastage_allowance_pct=payload.wastage_allowance_pct,
        )
        plan_number = payload.plan_number or generate_sequence_number(
            ctx.organization_id, ProductionPlan, ProductionPlan.plan_number, "PLN"
        )
        snap = build_formula_snapshot(formula, f_items)

        plan = ProductionPlan(
            organization_id=ctx.organization_id,
            branch_id=payload.branch_id,
            production_warehouse_id=payload.production_warehouse_id,
            source_warehouse_id=payload.source_warehouse_id,
            finished_product_id=payload.finished_product_id,
            formula_id=formula.id,
            formula_version_snapshot=formula.version_number,
            formula_snapshot_json=snap,
            plan_number=plan_number,
            planned_quantity_kg=q4(payload.planned_quantity_kg),
            expected_output_kg=Decimal(req["expected_output_kg"]),
            wastage_allowance_pct=Decimal(req["wastage_allowance_pct"]),
            priority=payload.priority,
            scheduled_date=payload.scheduled_date,
            status="planned",
            notes=payload.notes,
            created_by=ctx.user_id,
        )
        db.session.add(plan)
        db.session.flush()

        for item in req["items"]:
            db.session.add(
                ProductionPlanItem(
                    organization_id=ctx.organization_id,
                    branch_id=payload.branch_id,
                    plan_id=plan.id,
                    raw_material_id=UUID(item["raw_material_id"]),
                    source_warehouse_id=payload.source_warehouse_id,
                    formula_percentage=Decimal(item["formula_percentage"]),
                    required_kg=Decimal(item["required_kg"]),
                    wastage_allowance_kg=Decimal(item["wastage_allowance_kg"]),
                    total_required_kg=Decimal(item["total_required_kg"]),
                )
            )

        log_production_event(
            ctx,
            entity_type="production_plan",
            entity_id=plan.id,
            action="plan_created",
            branch_id=plan.branch_id,
            details={
                "plan_number": plan.plan_number,
                "planned_quantity_kg": str(plan.planned_quantity_kg),
                "has_shortage": req["has_shortage"],
            },
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("PLAN_NUMBER_EXISTS", "Production plan number already exists.", 409)

    return jsonify({"plan": _hydrate_plans(ctx, [plan])[0]}), 201


@production_formulas_bp.get("/plans/<uuid:plan_id>")
@require_permission("production.view", module="admin")
def get_plan(plan_id: UUID):
    ctx: AuthContext = g.auth
    plan = db.session.execute(
        select(ProductionPlan).where(
            ProductionPlan.id == plan_id,
            ProductionPlan.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if plan is None:
        return api_error("PLAN_NOT_FOUND", "Production plan not found.", 404)
    try:
        ensure_branch_authorized(ctx, plan.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"plan": _hydrate_plans(ctx, [plan])[0]}), 200


@production_formulas_bp.post("/plans/<uuid:plan_id>/approve")
@require_permission("production.approve_plan", module="admin")
def approve_plan(plan_id: UUID):
    ctx: AuthContext = g.auth
    plan = db.session.execute(
        select(ProductionPlan)
        .where(
            ProductionPlan.id == plan_id,
            ProductionPlan.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if plan is None:
        return api_error("PLAN_NOT_FOUND", "Production plan not found.", 404)
    try:
        ensure_branch_authorized(ctx, plan.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    if plan.status != "planned":
        return api_error(
            "INVALID_PLAN_TRANSITION",
            f"Only plans in 'planned' status can be approved (current: '{plan.status}').",
            409,
        )

    plan.status = "approved"
    plan.approved_by = ctx.user_id
    plan.approved_at = datetime.now(timezone.utc)
    log_production_event(
        ctx,
        entity_type="production_plan",
        entity_id=plan.id,
        action="plan_approved",
        branch_id=plan.branch_id,
        details={"plan_number": plan.plan_number},
    )
    db.session.commit()
    return jsonify({"plan": _hydrate_plans(ctx, [plan])[0]}), 200


@production_formulas_bp.post("/plans/<uuid:plan_id>/cancel")
@require_permission("production.create_plan", module="admin")
def cancel_plan(plan_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CancelReasonSchema)
    if err:
        return err

    plan = db.session.execute(
        select(ProductionPlan)
        .where(
            ProductionPlan.id == plan_id,
            ProductionPlan.organization_id == ctx.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if plan is None:
        return api_error("PLAN_NOT_FOUND", "Production plan not found.", 404)
    try:
        ensure_branch_authorized(ctx, plan.branch_id)
    except InventoryError as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    if plan.status in ("completed", "cancelled", "in_progress"):
        return api_error(
            "INVALID_PLAN_TRANSITION",
            f"Cannot cancel a plan in '{plan.status}' status.",
            409,
        )

    plan.status = "cancelled"
    plan.cancelled_by = ctx.user_id
    plan.cancelled_at = datetime.now(timezone.utc)
    plan.cancel_reason = payload.reason
    log_production_event(
        ctx,
        entity_type="production_plan",
        entity_id=plan.id,
        action="plan_cancelled",
        branch_id=plan.branch_id,
        details={"plan_number": plan.plan_number, "reason": payload.reason},
    )
    db.session.commit()
    return jsonify({"plan": _hydrate_plans(ctx, [plan])[0]}), 200
