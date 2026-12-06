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
    ProductionAuditLog,
    ProductionBatch,
    ProductionCostRecord,
    ProductionFormula,
    ProductionFormulaItem,
    ProductionMaterialIssue,
    ProductionMaterialIssueItem,
    ProductionOutput,
    ProductionPlan,
    ProductionQualityCheck,
    ProductionQualityParameter,
    ProductionWastage,
)
from app.schemas.production import (
    AddProductionExpenseSchema,
    CancelReasonSchema,
    CreateBatchSchema,
    CreateMaterialIssueSchema,
    CreateMaterialReturnSchema,
    CreateQualityCheckSchema,
    CreateQualityParamSchema,
    QualityDecisionSchema,
    RecordConsumptionSchema,
    RecordOutputSchema,
    RecordWastageSchema,
    ReverseMaterialIssueSchema,
)
from app.security.rbac import AuthContext, require_permission
from app.services.inventory_service import (
    InventoryError,
    ZERO,
    ensure_branch_authorized,
    ensure_warehouse_authorized,
    q4,
    resolve_product,
)
from app.services.production_service import (
    ProductionError,
    build_formula_snapshot,
    compute_batch_costs,
    compute_batch_variance,
    compute_material_requirements,
    generate_sequence_number,
    log_production_event,
    post_material_movement,
    post_production_output,
    q2,
    reverse_material_movement,
)

production_batches_bp = Blueprint(
    "production_batches", __name__, url_prefix="/api/v1/production"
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


def _load_authorized_batch(ctx: AuthContext, batch_id: UUID, *, for_update: bool = False) -> ProductionBatch:
    stmt = select(ProductionBatch).where(
        ProductionBatch.id == batch_id,
        ProductionBatch.organization_id == ctx.organization_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    batch = db.session.execute(stmt).scalar_one_or_none()
    if batch is None:
        raise ProductionError("BATCH_NOT_FOUND", "Production batch not found.", 404)
    ensure_branch_authorized(ctx, batch.branch_id)
    return batch


def _hydrate_batches(ctx: AuthContext, batches: list[ProductionBatch]) -> list[dict]:
    if not batches:
        return []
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
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id
            )
        ).scalars().all()
    }
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    plan_ids = [b.plan_id for b in batches if b.plan_id]
    plans = (
        {
            p.id: p.plan_number
            for p in db.session.execute(
                select(ProductionPlan).where(
                    ProductionPlan.organization_id == ctx.organization_id,
                    ProductionPlan.id.in_(plan_ids),
                )
            ).scalars().all()
        }
        if plan_ids
        else {}
    )
    out = []
    for b in batches:
        fn, fs = prods.get(b.finished_product_id, (None, None))
        out.append(
            b.to_dict(
                branch_name=branches.get(b.branch_id),
                production_warehouse_name=warehouses.get(b.production_warehouse_id),
                finished_product_name=fn,
                finished_product_sku=fs,
                plan_number=plans.get(b.plan_id) if b.plan_id else None,
                operator_name=users.get(b.operator_id) if b.operator_id else None,
                supervisor_name=users.get(b.supervisor_id) if b.supervisor_id else None,
                created_by_name=users.get(b.created_by),
            )
        )
    return out


def _hydrate_issues(ctx: AuthContext, issues: list[ProductionMaterialIssue]) -> list[dict]:
    if not issues:
        return []
    i_ids = [i.id for i in issues]
    items = db.session.execute(
        select(ProductionMaterialIssueItem).where(
            ProductionMaterialIssueItem.organization_id == ctx.organization_id,
            ProductionMaterialIssueItem.issue_id.in_(i_ids),
        )
    ).scalars().all()
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id
            )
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
    batches = {
        b.id: b.batch_number
        for b in db.session.execute(
            select(ProductionBatch).where(
                ProductionBatch.organization_id == ctx.organization_id,
                ProductionBatch.id.in_(list({i.batch_id for i in issues})),
            )
        ).scalars().all()
    }
    by_i: dict[UUID, list[dict]] = {iid: [] for iid in i_ids}
    for it in items:
        rn, rs = prods.get(it.raw_material_id, (None, None))
        by_i[it.issue_id].append(it.to_dict(raw_material_name=rn, raw_material_sku=rs))

    return [
        i.to_dict(
            items=by_i.get(i.id, []),
            batch_number=batches.get(i.batch_id),
            warehouse_name=warehouses.get(i.warehouse_id),
            created_by_name=users.get(i.created_by),
        )
        for i in issues
    ]


# ============================================================================
# PRODUCTION BATCHES — CRUD & LIFECYCLE
# ============================================================================

@production_batches_bp.get("/batches")
@require_permission("production.view", module="admin")
def list_batches():
    ctx: AuthContext = g.auth
    branch_id = request.args.get("branch_id")
    status = request.args.get("status")
    qc_status = request.args.get("qc_status")
    search = (request.args.get("search") or "").strip().lower()

    stmt = select(ProductionBatch).where(
        ProductionBatch.organization_id == ctx.organization_id
    )
    clause = _scope_branch_clause(ctx, ProductionBatch.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if branch_id:
        try:
            stmt = stmt.where(ProductionBatch.branch_id == UUID(branch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid branch_id.", 400)
    if status:
        stmt = stmt.where(ProductionBatch.status == status)
    if qc_status:
        stmt = stmt.where(ProductionBatch.qc_status == qc_status)

    stmt = stmt.order_by(ProductionBatch.created_at.desc())
    batches = db.session.execute(stmt).scalars().all()
    hydrated = _hydrate_batches(ctx, batches)
    if search:
        hydrated = [
            b
            for b in hydrated
            if search in b["batch_number"].lower()
            or search in (b.get("finished_product_name") or "").lower()
        ]
    return jsonify({"batches": hydrated}), 200


@production_batches_bp.post("/batches")
@require_permission("production.create_batch", module="admin")
def create_batch():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateBatchSchema)
    if err:
        return err

    try:
        if payload.idempotency_key:
            dup = db.session.execute(
                select(ProductionBatch).where(
                    ProductionBatch.organization_id == ctx.organization_id,
                    ProductionBatch.idempotency_key == payload.idempotency_key,
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise ProductionError(
                    "DUPLICATE_IDEMPOTENCY_KEY",
                    "A batch with this idempotency key already exists.",
                    409,
                )

        plan: ProductionPlan | None = None
        if payload.plan_id is not None:
            plan = db.session.execute(
                select(ProductionPlan)
                .where(
                    ProductionPlan.id == payload.plan_id,
                    ProductionPlan.organization_id == ctx.organization_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if plan is None:
                raise ProductionError("PLAN_NOT_FOUND", "Production plan not found.", 404)
            if plan.status != "approved":
                raise ProductionError(
                    "PLAN_NOT_APPROVED",
                    f"Batches can only be created from approved production plans (current status: '{plan.status}').",
                    409,
                )
            branch_id = plan.branch_id
            wh_id = payload.production_warehouse_id or plan.production_warehouse_id
            fp_id = plan.finished_product_id
            formula_id = plan.formula_id
            planned_qty = q4(payload.planned_quantity_kg or plan.planned_quantity_kg)
            snap = plan.formula_snapshot_json
            ver_snap = plan.formula_version_snapshot
            formula = db.session.execute(
                select(ProductionFormula).where(
                    ProductionFormula.id == formula_id,
                    ProductionFormula.organization_id == ctx.organization_id,
                )
            ).scalar_one()
        else:
            if not (
                payload.branch_id
                and payload.production_warehouse_id
                and payload.finished_product_id
                and payload.formula_id
                and payload.planned_quantity_kg
            ):
                raise ProductionError(
                    "MISSING_BATCH_FIELDS",
                    "Provide either plan_id OR (branch_id, production_warehouse_id, finished_product_id, formula_id, planned_quantity_kg).",
                    400,
                )
            branch_id = payload.branch_id
            wh_id = payload.production_warehouse_id
            fp_id = payload.finished_product_id
            formula_id = payload.formula_id
            planned_qty = q4(payload.planned_quantity_kg)
            formula = db.session.execute(
                select(ProductionFormula).where(
                    ProductionFormula.id == formula_id,
                    ProductionFormula.organization_id == ctx.organization_id,
                )
            ).scalar_one_or_none()
            if formula is None:
                raise ProductionError("FORMULA_NOT_FOUND", "Formula not found.", 404)
            if formula.status != "active":
                raise ProductionError("FORMULA_NOT_ACTIVE", "Formula must be active.", 400)
            if formula.finished_product_id != fp_id:
                raise ProductionError(
                    "FORMULA_PRODUCT_MISMATCH",
                    "Formula does not belong to the chosen finished feed product.",
                    400,
                )
            f_items = db.session.execute(
                select(ProductionFormulaItem).where(
                    ProductionFormulaItem.organization_id == ctx.organization_id,
                    ProductionFormulaItem.formula_id == formula.id,
                )
            ).scalars().all()
            snap = build_formula_snapshot(formula, f_items)
            ver_snap = formula.version_number

        ensure_branch_authorized(ctx, branch_id)
        ensure_warehouse_authorized(ctx, wh_id, expected_branch_id=branch_id)

        requires_qc = payload.requires_qc if payload.requires_qc is not None else formula.requires_qc
        batch_number = payload.batch_number or generate_sequence_number(
            ctx.organization_id, ProductionBatch, ProductionBatch.batch_number, "BTH"
        )
        now = datetime.now(timezone.utc)
        initial_status = "approved" if plan is not None else "draft"

        batch = ProductionBatch(
            organization_id=ctx.organization_id,
            branch_id=branch_id,
            production_warehouse_id=wh_id,
            plan_id=plan.id if plan else None,
            finished_product_id=fp_id,
            formula_id=formula.id,
            formula_version_snapshot=ver_snap,
            formula_snapshot_json=snap,
            batch_number=batch_number,
            planned_quantity_kg=planned_qty,
            acceptable_variance_pct=q2(
                payload.acceptable_variance_pct
                if payload.acceptable_variance_pct is not None
                else formula.acceptable_variance_pct
            ),
            requires_qc=requires_qc,
            qc_status="pending" if requires_qc else "not_required",
            status=initial_status,
            operator_id=payload.operator_id or ctx.user_id,
            supervisor_id=payload.supervisor_id,
            idempotency_key=payload.idempotency_key,
            notes=payload.notes,
            created_by=ctx.user_id,
            approved_by=ctx.user_id if initial_status == "approved" else None,
            approved_at=now if initial_status == "approved" else None,
        )
        db.session.add(batch)
        db.session.flush()

        # Snapshot estimated material cost ONLY if all raw materials have verified WAC
        f_items = db.session.execute(
            select(ProductionFormulaItem).where(
                ProductionFormulaItem.organization_id == ctx.organization_id,
                ProductionFormulaItem.formula_id == formula.id,
            )
        ).scalars().all()
        req = compute_material_requirements(
            ctx,
            branch_id=branch_id,
            formula=formula,
            formula_items=f_items,
            planned_quantity_kg=planned_qty,
            source_warehouse_id=plan.source_warehouse_id if plan else None,
        )
        if req["estimated_material_cost"] is not None:
            db.session.add(
                ProductionCostRecord(
                    organization_id=ctx.organization_id,
                    branch_id=branch_id,
                    batch_id=batch.id,
                    cost_type="material_estimated",
                    description="Estimated raw material cost from verified WAC at batch creation",
                    amount=Decimal(req["estimated_material_cost"]),
                    is_verified_cost=True,
                    is_estimated=True,
                    cost_snapshot_json={"items": req["items"]},
                    recorded_by=ctx.user_id,
                )
            )

        if plan is not None:
            plan.status = "in_progress"

        log_production_event(
            ctx,
            entity_type="production_batch",
            entity_id=batch.id,
            action="batch_created",
            branch_id=batch.branch_id,
            batch_id=batch.id,
            details={
                "batch_number": batch.batch_number,
                "plan_id": str(plan.id) if plan else None,
                "planned_quantity_kg": str(planned_qty),
                "requires_qc": requires_qc,
            },
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("BATCH_NUMBER_EXISTS", "Batch number already exists in your organization.", 409)

    return jsonify({"batch": _hydrate_batches(ctx, [batch])[0]}), 201


@production_batches_bp.get("/batches/<uuid:batch_id>")
@require_permission("production.view", module="admin")
def get_batch_detail(batch_id: UUID):
    ctx: AuthContext = g.auth
    try:
        batch = _load_authorized_batch(ctx, batch_id)
    except (ProductionError, InventoryError) as exc:
        return api_error(exc.code, exc.message, exc.status_code)

    issues = db.session.execute(
        select(ProductionMaterialIssue)
        .where(
            ProductionMaterialIssue.organization_id == ctx.organization_id,
            ProductionMaterialIssue.batch_id == batch.id,
        )
        .order_by(ProductionMaterialIssue.created_at.desc())
    ).scalars().all()
    outputs = db.session.execute(
        select(ProductionOutput)
        .where(
            ProductionOutput.organization_id == ctx.organization_id,
            ProductionOutput.batch_id == batch.id,
        )
        .order_by(ProductionOutput.created_at.desc())
    ).scalars().all()
    wastage = db.session.execute(
        select(ProductionWastage)
        .where(
            ProductionWastage.organization_id == ctx.organization_id,
            ProductionWastage.batch_id == batch.id,
        )
        .order_by(ProductionWastage.created_at.desc())
    ).scalars().all()
    qc_checks = db.session.execute(
        select(ProductionQualityCheck)
        .where(
            ProductionQualityCheck.organization_id == ctx.organization_id,
            ProductionQualityCheck.batch_id == batch.id,
        )
        .order_by(ProductionQualityCheck.inspection_round.desc())
    ).scalars().all()
    audit_logs = db.session.execute(
        select(ProductionAuditLog)
        .where(
            ProductionAuditLog.organization_id == ctx.organization_id,
            ProductionAuditLog.batch_id == batch.id,
        )
        .order_by(ProductionAuditLog.created_at.desc())
        .limit(50)
    ).scalars().all()

    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    prods = {
        p.id: p.name
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id
            )
        ).scalars().all()
    }
    warehouses = {
        w.id: w.name
        for w in db.session.execute(
            select(Warehouse).where(Warehouse.organization_id == ctx.organization_id)
        ).scalars().all()
    }

    variance = compute_batch_variance(batch)
    costs = compute_batch_costs(batch) if "production.view_costs" in ctx.permissions else None

    return jsonify(
        {
            "batch": _hydrate_batches(ctx, [batch])[0],
            "material_issues": _hydrate_issues(ctx, issues),
            "outputs": [
                o.to_dict(
                    batch_number=batch.batch_number,
                    warehouse_name=warehouses.get(o.warehouse_id),
                    finished_product_name=prods.get(o.finished_product_id),
                    created_by_name=users.get(o.created_by),
                )
                for o in outputs
            ],
            "wastage": [
                w.to_dict(
                    batch_number=batch.batch_number,
                    product_name=prods.get(w.product_id),
                    recorded_by_name=users.get(w.recorded_by),
                )
                for w in wastage
            ],
            "quality_checks": [
                q.to_dict(
                    batch_number=batch.batch_number,
                    finished_product_name=prods.get(batch.finished_product_id),
                    inspector_name=users.get(q.inspector_id),
                    approved_by_name=users.get(q.approved_by) if q.approved_by else None,
                )
                for q in qc_checks
            ],
            "variance": variance,
            "costs": costs,
            "audit_trail": [a.to_dict(actor_name=users.get(a.actor_user_id)) for a in audit_logs],
        }
    ), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/approve")
@require_permission("production.create_batch", module="admin")
def approve_batch(batch_id: UUID):
    ctx: AuthContext = g.auth
    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        if batch.status != "draft":
            raise ProductionError(
                "INVALID_BATCH_TRANSITION",
                f"Only draft batches can be approved (current: '{batch.status}').",
                409,
            )
        batch.status = "approved"
        batch.approved_by = ctx.user_id
        batch.approved_at = datetime.now(timezone.utc)
        log_production_event(
            ctx,
            entity_type="production_batch",
            entity_id=batch.id,
            action="batch_approved",
            branch_id=batch.branch_id,
            batch_id=batch.id,
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"batch": _hydrate_batches(ctx, [batch])[0]}), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/start")
@require_permission("production.start_batch", module="admin")
def start_batch(batch_id: UUID):
    ctx: AuthContext = g.auth
    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        if batch.status not in ("approved", "paused"):
            raise ProductionError(
                "INVALID_BATCH_TRANSITION",
                f"Batch must be 'approved' or 'paused' to start (current: '{batch.status}').",
                409,
            )
        now = datetime.now(timezone.utc)
        batch.status = "in_progress"
        if batch.started_at is None:
            batch.started_at = now
        batch.paused_at = None
        log_production_event(
            ctx,
            entity_type="production_batch",
            entity_id=batch.id,
            action="batch_started",
            branch_id=batch.branch_id,
            batch_id=batch.id,
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"batch": _hydrate_batches(ctx, [batch])[0]}), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/pause")
@require_permission("production.start_batch", module="admin")
def pause_batch(batch_id: UUID):
    ctx: AuthContext = g.auth
    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        if batch.status != "in_progress":
            raise ProductionError(
                "INVALID_BATCH_TRANSITION",
                f"Only in-progress batches can be paused (current: '{batch.status}').",
                409,
            )
        batch.status = "paused"
        batch.paused_at = datetime.now(timezone.utc)
        log_production_event(
            ctx,
            entity_type="production_batch",
            entity_id=batch.id,
            action="batch_paused",
            branch_id=batch.branch_id,
            batch_id=batch.id,
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"batch": _hydrate_batches(ctx, [batch])[0]}), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/complete")
@require_permission("production.complete_batch", module="admin")
def complete_batch(batch_id: UUID):
    ctx: AuthContext = g.auth
    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        if batch.status == "completed":
            raise ProductionError("ALREADY_COMPLETED", "Batch is already completed.", 409)
        if batch.status not in ("in_progress", "paused"):
            raise ProductionError(
                "INVALID_BATCH_TRANSITION",
                f"Batch must be in progress or paused to complete (current: '{batch.status}').",
                409,
            )
        if batch.requires_qc and batch.qc_status != "passed":
            raise ProductionError(
                "QC_APPROVAL_REQUIRED",
                f"Batch requires approved Quality Control inspection before release/completion (current QC status: '{batch.qc_status}').",
                400,
            )
        if q4(batch.actual_output_kg) <= ZERO:
            raise ProductionError(
                "NO_OUTPUT_RECORDED",
                "Record at least one finished product output before completing the batch.",
                400,
            )

        now = datetime.now(timezone.utc)
        var = compute_batch_variance(batch)
        batch.variance_flagged = bool(var["variance_flagged"])
        batch.status = "completed"
        batch.completed_at = now

        # Persist verified actual material cost snapshot if verified
        costs = compute_batch_costs(batch)
        if costs["actual_material_cost"] is not None:
            db.session.add(
                ProductionCostRecord(
                    organization_id=ctx.organization_id,
                    branch_id=batch.branch_id,
                    batch_id=batch.id,
                    cost_type="material_actual",
                    description="Finalized verified actual raw material cost at batch completion",
                    amount=Decimal(costs["actual_material_cost"]),
                    is_verified_cost=True,
                    is_estimated=False,
                    cost_snapshot_json={
                        "actual_cost_per_kg": costs["actual_cost_per_kg"],
                        "total_actual_cost": costs["total_actual_cost"],
                    },
                    recorded_by=ctx.user_id,
                )
            )

        if batch.plan_id:
            plan = db.session.execute(
                select(ProductionPlan).where(
                    ProductionPlan.id == batch.plan_id,
                    ProductionPlan.organization_id == ctx.organization_id,
                )
            ).scalar_one_or_none()
            if plan is not None and plan.status == "in_progress":
                plan.status = "completed"

        log_production_event(
            ctx,
            entity_type="production_batch",
            entity_id=batch.id,
            action="batch_completed",
            branch_id=batch.branch_id,
            batch_id=batch.id,
            details={
                "actual_output_kg": str(batch.actual_output_kg),
                "variance_flagged": batch.variance_flagged,
                "yield_pct": var["yield_pct"],
            },
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"batch": _hydrate_batches(ctx, [batch])[0], "variance": var}), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/cancel")
@require_permission("production.start_batch", module="admin")
def cancel_batch(batch_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CancelReasonSchema)
    if err:
        return err

    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        if batch.status in ("completed", "cancelled"):
            raise ProductionError(
                "INVALID_BATCH_TRANSITION",
                f"Cannot cancel batch in '{batch.status}' status.",
                409,
            )
        net_issued = q4(q4(batch.total_issued_kg) - q4(batch.total_returned_kg))
        if net_issued > ZERO or q4(batch.actual_output_kg) > ZERO:
            raise ProductionError(
                "BATCH_HAS_STOCK_MOVEMENTS",
                "Return or reverse all issued materials before cancelling a batch with stock movements.",
                409,
            )
        batch.status = "cancelled"
        batch.cancelled_at = datetime.now(timezone.utc)
        batch.cancel_reason = payload.reason
        log_production_event(
            ctx,
            entity_type="production_batch",
            entity_id=batch.id,
            action="batch_cancelled",
            branch_id=batch.branch_id,
            batch_id=batch.id,
            details={"reason": payload.reason},
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"batch": _hydrate_batches(ctx, [batch])[0]}), 200


# ============================================================================
# MATERIAL ISSUES, RETURNS, REVERSALS & CONSUMPTION
# ============================================================================

@production_batches_bp.get("/material-issues")
@require_permission("production.view", module="admin")
def list_all_material_issues():
    ctx: AuthContext = g.auth
    batch_id = request.args.get("batch_id")
    movement_type = request.args.get("movement_type")

    stmt = select(ProductionMaterialIssue).where(
        ProductionMaterialIssue.organization_id == ctx.organization_id
    )
    clause = _scope_branch_clause(ctx, ProductionMaterialIssue.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if batch_id:
        try:
            stmt = stmt.where(ProductionMaterialIssue.batch_id == UUID(batch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid batch_id.", 400)
    if movement_type:
        stmt = stmt.where(ProductionMaterialIssue.movement_type == movement_type)

    stmt = stmt.order_by(ProductionMaterialIssue.created_at.desc()).limit(200)
    issues = db.session.execute(stmt).scalars().all()
    return jsonify({"material_issues": _hydrate_issues(ctx, issues)}), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/material-issues")
@require_permission("production.issue_materials", module="admin")
def create_material_issue(batch_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateMaterialIssueSchema)
    if err:
        return err

    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        issue = post_material_movement(
            ctx,
            batch=batch,
            warehouse_id=payload.warehouse_id,
            movement_type=payload.movement_type,
            reference_number=payload.reference_number,
            idempotency_key=payload.idempotency_key,
            reason=payload.reason,
            notes=payload.notes,
            raw_items=payload.items,
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("DUPLICATE_REFERENCE", "Material issue reference or idempotency key already exists.", 409)

    return jsonify({"material_issue": _hydrate_issues(ctx, [issue])[0]}), 201


@production_batches_bp.post("/batches/<uuid:batch_id>/material-returns")
@require_permission("production.issue_materials", module="admin")
def create_material_return(batch_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateMaterialReturnSchema)
    if err:
        return err

    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        issue = post_material_movement(
            ctx,
            batch=batch,
            warehouse_id=payload.warehouse_id,
            movement_type="return",
            reference_number=payload.reference_number,
            idempotency_key=payload.idempotency_key,
            reason=payload.reason,
            notes=payload.notes,
            raw_items=payload.items,
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("DUPLICATE_REFERENCE", "Material return reference or idempotency key already exists.", 409)

    return jsonify({"material_return": _hydrate_issues(ctx, [issue])[0]}), 201


@production_batches_bp.post("/batches/<uuid:batch_id>/material-issues/<uuid:issue_id>/reverse")
@require_permission("production.issue_materials", module="admin")
def reverse_issue(batch_id: UUID, issue_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(ReverseMaterialIssueSchema)
    if err:
        return err

    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        issue = db.session.execute(
            select(ProductionMaterialIssue)
            .where(
                ProductionMaterialIssue.id == issue_id,
                ProductionMaterialIssue.batch_id == batch.id,
                ProductionMaterialIssue.organization_id == ctx.organization_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if issue is None:
            raise ProductionError("ISSUE_NOT_FOUND", "Material movement not found.", 404)
        rev_tx = reverse_material_movement(ctx, batch=batch, issue=issue, reason=payload.reason)
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify(
        {
            "material_issue": _hydrate_issues(ctx, [issue])[0],
            "reversal_transaction_id": str(rev_tx.id),
        }
    ), 200


@production_batches_bp.delete("/batches/<uuid:batch_id>/material-issues/<uuid:issue_id>")
@require_permission("production.issue_materials", module="admin")
def delete_issue_forbidden(batch_id: UUID, issue_id: UUID):
    return api_error(
        "MOVEMENT_IMMUTABLE",
        "Posted production material movements cannot be deleted. Use the reversal endpoint instead.",
        405,
    )


@production_batches_bp.post("/batches/<uuid:batch_id>/consumption")
@require_permission("production.record_consumption", module="admin")
def record_consumption(batch_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(RecordConsumptionSchema)
    if err:
        return err

    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        if batch.status not in ("approved", "in_progress", "paused"):
            raise ProductionError(
                "BATCH_NOT_EXECUTABLE",
                f"Cannot record consumption when batch is '{batch.status}'.",
                409,
            )
        issues = db.session.execute(
            select(ProductionMaterialIssue).where(
                ProductionMaterialIssue.organization_id == ctx.organization_id,
                ProductionMaterialIssue.batch_id == batch.id,
                ProductionMaterialIssue.is_reversed.is_(False),
                ProductionMaterialIssue.movement_type.in_(("issue", "additional_issue")),
            )
        ).scalars().all()
        if not issues:
            raise ProductionError(
                "NO_MATERIALS_ISSUED",
                "Issue raw materials to this batch before recording consumption.",
                400,
            )
        issue_ids = [i.id for i in issues]
        items = db.session.execute(
            select(ProductionMaterialIssueItem).where(
                ProductionMaterialIssueItem.organization_id == ctx.organization_id,
                ProductionMaterialIssueItem.issue_id.in_(issue_ids),
            )
        ).scalars().all()

        by_mat: dict[UUID, list[ProductionMaterialIssueItem]] = {}
        for it in items:
            by_mat.setdefault(it.raw_material_id, []).append(it)

        for entry in payload.items:
            mat_lines = by_mat.get(entry.raw_material_id)
            if not mat_lines:
                raise ProductionError(
                    "MATERIAL_NOT_ISSUED",
                    "Cannot record consumption for a raw material that has not been issued to this batch.",
                    400,
                )
            # Store total actual consumption cleanly on the first line (resetting others to 0 so sums stay exact)
            mat_lines[0].actual_consumed_kg = q4(entry.actual_consumed_kg)
            for extra in mat_lines[1:]:
                extra.actual_consumed_kg = ZERO

        db.session.flush()
        var = compute_batch_variance(batch)
        batch.total_consumed_kg = Decimal(var["actual_material_total_kg"])
        batch.variance_flagged = bool(var["variance_flagged"])
        log_production_event(
            ctx,
            entity_type="production_batch",
            entity_id=batch.id,
            action="consumption_recorded",
            branch_id=batch.branch_id,
            batch_id=batch.id,
            details={
                "actual_material_total_kg": var["actual_material_total_kg"],
                "variance_flagged": var["variance_flagged"],
                "notes": payload.notes,
            },
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"batch": _hydrate_batches(ctx, [batch])[0], "variance": var}), 200


# ============================================================================
# PRODUCTION OUTPUTS & WASTAGE
# ============================================================================

@production_batches_bp.get("/outputs")
@require_permission("production.view", module="admin")
def list_all_outputs():
    ctx: AuthContext = g.auth
    batch_id = request.args.get("batch_id")
    stmt = select(ProductionOutput).where(
        ProductionOutput.organization_id == ctx.organization_id
    )
    clause = _scope_branch_clause(ctx, ProductionOutput.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if batch_id:
        try:
            stmt = stmt.where(ProductionOutput.batch_id == UUID(batch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid batch_id.", 400)
    rows = db.session.execute(stmt.order_by(ProductionOutput.created_at.desc()).limit(200)).scalars().all()
    prods = {
        p.id: p.name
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
    batches = {
        b.id: b.batch_number
        for b in db.session.execute(
            select(ProductionBatch).where(ProductionBatch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    return jsonify(
        {
            "outputs": [
                o.to_dict(
                    batch_number=batches.get(o.batch_id),
                    warehouse_name=warehouses.get(o.warehouse_id),
                    finished_product_name=prods.get(o.finished_product_id),
                    created_by_name=users.get(o.created_by),
                )
                for o in rows
            ]
        }
    ), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/outputs")
@require_permission("production.record_output", module="admin")
def record_output(batch_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(RecordOutputSchema)
    if err:
        return err

    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        out = post_production_output(ctx, batch=batch, payload=payload)
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("DUPLICATE_OUTPUT_REF", "Output reference number or idempotency key already exists.", 409)

    return jsonify(
        {
            "output": out.to_dict(batch_number=batch.batch_number),
            "batch": _hydrate_batches(ctx, [batch])[0],
        }
    ), 201


@production_batches_bp.get("/wastage")
@require_permission("production.view", module="admin")
def list_all_wastage():
    ctx: AuthContext = g.auth
    batch_id = request.args.get("batch_id")
    stmt = select(ProductionWastage).where(
        ProductionWastage.organization_id == ctx.organization_id
    )
    clause = _scope_branch_clause(ctx, ProductionWastage.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if batch_id:
        try:
            stmt = stmt.where(ProductionWastage.batch_id == UUID(batch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid batch_id.", 400)
    rows = db.session.execute(stmt.order_by(ProductionWastage.created_at.desc()).limit(200)).scalars().all()
    prods = {
        p.id: p.name
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    batches = {
        b.id: b.batch_number
        for b in db.session.execute(
            select(ProductionBatch).where(ProductionBatch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    return jsonify(
        {
            "wastage": [
                w.to_dict(
                    batch_number=batches.get(w.batch_id),
                    product_name=prods.get(w.product_id),
                    recorded_by_name=users.get(w.recorded_by),
                )
                for w in rows
            ]
        }
    ), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/wastage")
@require_permission("production.record_wastage", module="admin")
def record_wastage(batch_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(RecordWastageSchema)
    if err:
        return err

    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        if batch.status in ("completed", "cancelled"):
            raise ProductionError("BATCH_LOCKED", "Cannot log wastage on completed or cancelled batch.", 409)
        prod = resolve_product(ctx.organization_id, payload.product_id, require_active=False)
        w = ProductionWastage(
            organization_id=ctx.organization_id,
            branch_id=batch.branch_id,
            batch_id=batch.id,
            product_id=prod.id,
            wastage_stage=payload.wastage_stage,
            wastage_kg=q4(payload.wastage_kg),
            reason=payload.reason,
            notes=payload.notes,
            recorded_by=ctx.user_id,
        )
        db.session.add(w)
        batch.total_wastage_kg = q4(q4(batch.total_wastage_kg) + q4(payload.wastage_kg))
        log_production_event(
            ctx,
            entity_type="production_wastage",
            entity_id=batch.id,
            action="wastage_recorded",
            branch_id=batch.branch_id,
            batch_id=batch.id,
            details={
                "product_id": str(prod.id),
                "stage": payload.wastage_stage,
                "wastage_kg": str(q4(payload.wastage_kg)),
                "reason": payload.reason,
            },
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify(
        {"wastage": w.to_dict(batch_number=batch.batch_number, product_name=prod.name)}
    ), 201


@production_batches_bp.get("/batches/<uuid:batch_id>/variance")
@require_permission("production.view", module="admin")
def get_batch_variance(batch_id: UUID):
    ctx: AuthContext = g.auth
    try:
        batch = _load_authorized_batch(ctx, batch_id)
    except (ProductionError, InventoryError) as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"variance": compute_batch_variance(batch)}), 200


# ============================================================================
# QUALITY CONTROL (PARAMETERS, INSPECTIONS & APPROVALS)
# ============================================================================

@production_batches_bp.get("/quality-parameters")
@require_permission("production.view", module="admin")
def list_quality_parameters():
    ctx: AuthContext = g.auth
    fp_id = request.args.get("finished_product_id")
    stmt = select(ProductionQualityParameter).where(
        ProductionQualityParameter.organization_id == ctx.organization_id
    )
    if fp_id:
        try:
            stmt = stmt.where(ProductionQualityParameter.finished_product_id == UUID(fp_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid finished_product_id.", 400)
    rows = db.session.execute(stmt.order_by(ProductionQualityParameter.parameter_code.asc())).scalars().all()
    prods = {
        p.id: p.name
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    return jsonify(
        {
            "parameters": [
                r.to_dict(finished_product_name=prods.get(r.finished_product_id)) for r in rows
            ]
        }
    ), 200


@production_batches_bp.post("/quality-parameters")
@require_permission("production.manage_quality", module="admin")
def create_quality_parameter():
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateQualityParamSchema)
    if err:
        return err

    try:
        fp = resolve_product(ctx.organization_id, payload.finished_product_id, require_active=True)
        if fp.product_type != "finished_product":
            raise ProductionError(
                "INVALID_FINISHED_PRODUCT",
                "QC parameters can only be configured for Finished Feed Products.",
                400,
            )
        if (
            payload.min_value is not None
            and payload.max_value is not None
            and payload.min_value > payload.max_value
        ):
            raise ProductionError("INVALID_RANGE", "min_value cannot exceed max_value.", 400)

        param = ProductionQualityParameter(
            organization_id=ctx.organization_id,
            finished_product_id=fp.id,
            parameter_code=payload.parameter_code.upper(),
            parameter_name=payload.parameter_name,
            unit=payload.unit,
            min_value=q4(payload.min_value) if payload.min_value is not None else None,
            max_value=q4(payload.max_value) if payload.max_value is not None else None,
            is_mandatory=payload.is_mandatory,
        )
        db.session.add(param)
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("DUPLICATE_QC_PARAM", "Parameter code already exists for this product.", 409)

    return jsonify({"parameter": param.to_dict(finished_product_name=fp.name)}), 201


@production_batches_bp.get("/quality-checks")
@require_permission("production.view", module="admin")
def list_quality_checks():
    ctx: AuthContext = g.auth
    status = request.args.get("status")
    batch_id = request.args.get("batch_id")

    stmt = select(ProductionQualityCheck).where(
        ProductionQualityCheck.organization_id == ctx.organization_id
    )
    clause = _scope_branch_clause(ctx, ProductionQualityCheck.branch_id)
    if clause is not None:
        stmt = stmt.where(clause)
    if status:
        stmt = stmt.where(ProductionQualityCheck.status == status)
    if batch_id:
        try:
            stmt = stmt.where(ProductionQualityCheck.batch_id == UUID(batch_id))
        except ValueError:
            return api_error("INVALID_UUID", "Invalid batch_id.", 400)

    checks = db.session.execute(
        stmt.order_by(ProductionQualityCheck.inspected_at.desc()).limit(200)
    ).scalars().all()
    batches = {
        b.id: (b.batch_number, b.finished_product_id)
        for b in db.session.execute(
            select(ProductionBatch).where(ProductionBatch.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    prods = {
        p.id: p.name
        for p in db.session.execute(
            select(InventoryProduct).where(InventoryProduct.organization_id == ctx.organization_id)
        ).scalars().all()
    }
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }

    return jsonify(
        {
            "quality_checks": [
                q.to_dict(
                    batch_number=batches.get(q.batch_id, (None, None))[0],
                    finished_product_name=prods.get(batches.get(q.batch_id, (None, None))[1]),
                    inspector_name=users.get(q.inspector_id),
                    approved_by_name=users.get(q.approved_by) if q.approved_by else None,
                )
                for q in checks
            ]
        }
    ), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/quality-checks")
@require_permission("production.manage_quality", module="admin")
def create_quality_check(batch_id: UUID):
    """Logs a QC inspection round (always starts in 'pending' status until approved)."""
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(CreateQualityCheckSchema)
    if err:
        return err

    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        if batch.status == "cancelled":
            raise ProductionError("BATCH_CANCELLED", "Cannot inspect a cancelled batch.", 409)

        prev_checks = db.session.execute(
            select(ProductionQualityCheck).where(
                ProductionQualityCheck.organization_id == ctx.organization_id,
                ProductionQualityCheck.batch_id == batch.id,
            )
        ).scalars().all()
        next_round = max((c.inspection_round for c in prev_checks), default=0) + 1
        for prev in prev_checks:
            prev.is_latest = False

        insp_num = payload.inspection_number or generate_sequence_number(
            ctx.organization_id,
            ProductionQualityCheck,
            ProductionQualityCheck.inspection_number,
            "QC",
        )
        custom_serialized = {k: str(v) for k, v in payload.custom_parameters.items()}
        check = ProductionQualityCheck(
            organization_id=ctx.organization_id,
            branch_id=batch.branch_id,
            batch_id=batch.id,
            inspection_number=insp_num,
            inspection_round=next_round,
            status="pending",
            moisture_pct=q2(payload.moisture_pct) if payload.moisture_pct is not None else None,
            protein_pct=q2(payload.protein_pct) if payload.protein_pct is not None else None,
            fat_pct=q2(payload.fat_pct) if payload.fat_pct is not None else None,
            fiber_pct=q2(payload.fiber_pct) if payload.fiber_pct is not None else None,
            custom_parameters_json=custom_serialized,
            attachments_json=payload.attachments,
            remarks=payload.remarks,
            inspector_id=ctx.user_id,
            inspected_at=datetime.now(timezone.utc),
            is_latest=True,
        )
        db.session.add(check)
        batch.qc_status = "pending"
        log_production_event(
            ctx,
            entity_type="production_quality_check",
            entity_id=batch.id,
            action="qc_inspection_logged",
            branch_id=batch.branch_id,
            batch_id=batch.id,
            details={"inspection_number": insp_num, "round": next_round},
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)
    except IntegrityError:
        db.session.rollback()
        return api_error("DUPLICATE_INSPECTION_NUMBER", "Inspection number already exists.", 409)

    return jsonify({"quality_check": check.to_dict(batch_number=batch.batch_number)}), 201


@production_batches_bp.post("/quality-checks/<uuid:check_id>/decision")
@require_permission("production.approve_quality", module="admin")
def decide_quality_check(check_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(QualityDecisionSchema)
    if err:
        return err

    try:
        check = db.session.execute(
            select(ProductionQualityCheck)
            .where(
                ProductionQualityCheck.id == check_id,
                ProductionQualityCheck.organization_id == ctx.organization_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if check is None:
            raise ProductionError("QC_NOT_FOUND", "Quality check record not found.", 404)
        batch = _load_authorized_batch(ctx, check.batch_id, for_update=True)
        if check.status != "pending":
            raise ProductionError(
                "QC_ALREADY_DECIDED",
                f"Quality check is already '{check.status}'. Log a new reinspection round if needed.",
                409,
            )

        now = datetime.now(timezone.utc)
        check.status = payload.decision
        check.approved_by = ctx.user_id
        check.approved_at = now
        if payload.remarks:
            check.remarks = (
                f"{check.remarks}\n[Decision] {payload.remarks}"
                if check.remarks
                else payload.remarks
            )
        if check.is_latest:
            batch.qc_status = payload.decision

        log_production_event(
            ctx,
            entity_type="production_quality_check",
            entity_id=check.id,
            action=f"qc_{payload.decision}",
            branch_id=batch.branch_id,
            batch_id=batch.id,
            details={
                "inspection_number": check.inspection_number,
                "round": check.inspection_round,
                "decision": payload.decision,
            },
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify(
        {
            "quality_check": check.to_dict(batch_number=batch.batch_number),
            "batch_qc_status": batch.qc_status,
        }
    ), 200


# ============================================================================
# PRODUCTION COSTS (VERIFIED SNAPSHOTS + ADDITIONAL EXPENSES)
# ============================================================================

@production_batches_bp.get("/batches/<uuid:batch_id>/costs")
@require_permission("production.view_costs", module="admin")
def get_batch_costs(batch_id: UUID):
    ctx: AuthContext = g.auth
    try:
        batch = _load_authorized_batch(ctx, batch_id)
    except (ProductionError, InventoryError) as exc:
        return api_error(exc.code, exc.message, exc.status_code)
    return jsonify({"costs": compute_batch_costs(batch)}), 200


@production_batches_bp.post("/batches/<uuid:batch_id>/costs")
@require_permission("production.view_costs", module="admin")
def add_batch_expense(batch_id: UUID):
    ctx: AuthContext = g.auth
    payload, err = parse_json_payload(AddProductionExpenseSchema)
    if err:
        return err

    try:
        batch = _load_authorized_batch(ctx, batch_id, for_update=True)
        if batch.status == "cancelled":
            raise ProductionError("BATCH_CANCELLED", "Cannot add cost expenses to a cancelled batch.", 409)
        rec = ProductionCostRecord(
            organization_id=ctx.organization_id,
            branch_id=batch.branch_id,
            batch_id=batch.id,
            cost_type=payload.cost_type,
            description=payload.description,
            amount=q4(payload.amount),
            is_verified_cost=not payload.is_estimated,
            is_estimated=payload.is_estimated,
            recorded_by=ctx.user_id,
        )
        db.session.add(rec)
        log_production_event(
            ctx,
            entity_type="production_cost_record",
            entity_id=batch.id,
            action="cost_expense_added",
            branch_id=batch.branch_id,
            batch_id=batch.id,
            details={
                "cost_type": payload.cost_type,
                "amount": str(q4(payload.amount)),
                "is_estimated": payload.is_estimated,
            },
        )
        db.session.commit()
    except (ProductionError, InventoryError) as exc:
        db.session.rollback()
        return api_error(exc.code, exc.message, exc.status_code)

    return jsonify({"cost_record": rec.to_dict(), "costs": compute_batch_costs(batch)}), 201
