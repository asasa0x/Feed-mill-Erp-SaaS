from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import func, select

from app.extensions import db
from app.models.entities import Branch, UserProfile
from app.models.inventory import (
    InventoryBalance,
    InventoryProduct,
    StockTransaction,
    StockTransactionItem,
    Warehouse,
)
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
    ProductionPlanItem,
    ProductionQualityCheck,
    ProductionWastage,
)
from app.security.rbac import AuthContext
from app.services.audit_service import record_audit_event
from app.services.inventory_service import (
    ConversionResult,
    InventoryError,
    ZERO,
    apply_stock_movement,
    convert_quantity,
    ensure_branch_authorized,
    ensure_warehouse_authorized,
    get_organization_allow_negative,
    lock_or_create_balance,
    q4,
    resolve_product,
)

HUNDRED = Decimal("100")
PCT_TOLERANCE = Decimal("0.05")
Q2 = Decimal("0.01")


def q2(val: Decimal | int | str | float) -> Decimal:
    return Decimal(str(val)).quantize(Q2, rounding=ROUND_HALF_UP)


class ProductionError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def log_production_event(
    ctx: AuthContext,
    *,
    entity_type: str,
    entity_id: UUID,
    action: str,
    branch_id: UUID | None = None,
    batch_id: UUID | None = None,
    details: dict | None = None,
) -> None:
    db.session.add(
        ProductionAuditLog(
            organization_id=ctx.organization_id,
            branch_id=branch_id,
            batch_id=batch_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor_user_id=ctx.user_id,
            details_json=details or {},
        )
    )
    record_audit_event(
        action=f"production.{action}",
        resource_type=entity_type,
        resource_id=entity_id,
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        actor_user_id=ctx.user_id,
        details=details or {},
    )


def generate_sequence_number(org_id: UUID, model, col, prefix: str) -> str:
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


# ---------------------------------------------------------------------------
# Formula validation & snapshotting
# ---------------------------------------------------------------------------
def validate_and_normalize_formula_items(
    org_id: UUID,
    finished_product_id: UUID,
    batch_size_kg: Decimal | None,
    raw_items: list,
) -> tuple[InventoryProduct, Decimal, list[dict]]:
    fp = resolve_product(org_id, finished_product_id, require_active=True)
    if fp.product_type != "finished_product":
        raise ProductionError(
            "INVALID_FINISHED_PRODUCT",
            "Selected product must be an active Finished Feed Product.",
            400,
        )

    seen_mats: set[UUID] = set()
    resolved_rows: list[tuple[InventoryProduct, object]] = []
    for item in raw_items:
        if item.raw_material_id in seen_mats:
            raise ProductionError(
                "DUPLICATE_INGREDIENT",
                "Each raw material can appear only once in a formula.",
                400,
            )
        seen_mats.add(item.raw_material_id)
        rm = resolve_product(org_id, item.raw_material_id, require_active=True)
        if rm.product_type != "raw_material":
            raise ProductionError(
                "INVALID_RAW_MATERIAL",
                f"Ingredient '{rm.name}' must be an active Raw Material product.",
                400,
            )
        if item.quantity_kg is None and item.percentage is None:
            raise ProductionError(
                "MISSING_INGREDIENT_AMOUNT",
                f"Provide quantity_kg or percentage for ingredient '{rm.name}'.",
                400,
            )
        resolved_rows.append((rm, item))

    # Determine authoritative batch_size_kg and compute missing quantities / percentages
    has_all_qty = all(it.quantity_kg is not None for _, it in resolved_rows)
    has_all_pct = all(it.percentage is not None for _, it in resolved_rows)

    if has_all_qty:
        sum_qty = q4(sum((q4(it.quantity_kg) for _, it in resolved_rows), ZERO))
        if batch_size_kg is not None and abs(q4(batch_size_kg) - sum_qty) > Decimal("0.01"):
            raise ProductionError(
                "FORMULA_QUANTITY_MISMATCH",
                f"Sum of ingredient quantities ({sum_qty} KG) must match formula batch size ({q4(batch_size_kg)} KG).",
                400,
            )
        final_batch_size = sum_qty
    elif has_all_pct:
        if batch_size_kg is None:
            raise ProductionError(
                "BATCH_SIZE_REQUIRED",
                "batch_size_kg is required when defining ingredients by percentage.",
                400,
            )
        final_batch_size = q4(batch_size_kg)
    else:
        raise ProductionError(
            "INCONSISTENT_FORMULA_INPUT",
            "Specify either quantity_kg for all ingredients or percentage for all ingredients.",
            400,
        )

    normalized: list[dict] = []
    total_pct = ZERO
    total_qty = ZERO
    for idx, (rm, it) in enumerate(resolved_rows):
        if it.quantity_kg is not None:
            qty = q4(it.quantity_kg)
            calc_pct = q4((qty / final_batch_size) * HUNDRED)
            if it.percentage is not None and abs(q4(it.percentage) - calc_pct) > Decimal("0.25"):
                raise ProductionError(
                    "FORMULA_PERCENTAGE_MISMATCH",
                    f"Ingredient '{rm.name}' percentage ({it.percentage}%) does not match quantity ({qty} KG / {final_batch_size} KG = {calc_pct}%).",
                    400,
                )
            pct = calc_pct
        else:
            pct = q4(it.percentage)
            qty = q4((final_batch_size * pct) / HUNDRED)

        total_pct = q4(total_pct + pct)
        total_qty = q4(total_qty + qty)
        normalized.append(
            {
                "raw_material_id": rm.id,
                "raw_material_name": rm.name,
                "raw_material_sku": rm.sku,
                "quantity_kg": qty,
                "percentage": pct,
                "wastage_allowance_pct": q2(it.wastage_allowance_pct),
                "sort_order": it.sort_order if it.sort_order else idx + 1,
                "notes": it.notes,
            }
        )

    if abs(total_pct - HUNDRED) > PCT_TOLERANCE:
        raise ProductionError(
            "FORMULA_PERCENTAGE_INVALID",
            f"Formula ingredient percentages must sum to 100% (got {total_pct}%).",
            400,
        )

    return fp, final_batch_size, normalized


def build_formula_snapshot(formula: ProductionFormula, items: list[ProductionFormulaItem]) -> dict:
    mat_ids = [it.raw_material_id for it in items]
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == formula.organization_id,
                InventoryProduct.id.in_(mat_ids + [formula.finished_product_id]),
            )
        ).scalars().all()
    }
    fp_name, fp_sku = prods.get(formula.finished_product_id, ("Unknown", ""))
    return {
        "formula_id": str(formula.id),
        "formula_code": formula.formula_code,
        "name": formula.name,
        "version_number": formula.version_number,
        "finished_product_id": str(formula.finished_product_id),
        "finished_product_name": fp_name,
        "finished_product_sku": fp_sku,
        "batch_size_kg": str(q4(formula.batch_size_kg)),
        "wastage_allowance_pct": str(q2(formula.wastage_allowance_pct)),
        "acceptable_variance_pct": str(q2(formula.acceptable_variance_pct)),
        "requires_qc": formula.requires_qc,
        "items": [
            {
                "raw_material_id": str(it.raw_material_id),
                "raw_material_name": prods.get(it.raw_material_id, ("Unknown", ""))[0],
                "raw_material_sku": prods.get(it.raw_material_id, ("Unknown", ""))[1],
                "quantity_kg": str(q4(it.quantity_kg)),
                "percentage": str(q4(it.percentage)),
                "wastage_allowance_pct": str(q2(it.wastage_allowance_pct)),
            }
            for it in sorted(items, key=lambda x: x.sort_order)
        ],
    }


# ---------------------------------------------------------------------------
# Material Requirements & Live Stock Availability (Phase 2 Integration)
# ---------------------------------------------------------------------------
def compute_material_requirements(
    ctx: AuthContext,
    *,
    branch_id: UUID,
    formula: ProductionFormula,
    formula_items: list[ProductionFormulaItem],
    planned_quantity_kg: Decimal,
    source_warehouse_id: UUID | None = None,
    wastage_allowance_pct: Decimal | None = None,
) -> dict:
    ensure_branch_authorized(ctx, branch_id)
    if source_warehouse_id is not None:
        ensure_warehouse_authorized(ctx, source_warehouse_id, expected_branch_id=branch_id)

    plan_qty = q4(planned_quantity_kg)
    base_size = q4(formula.batch_size_kg)
    ratio = plan_qty / base_size
    global_waste_pct = q2(
        wastage_allowance_pct if wastage_allowance_pct is not None else formula.wastage_allowance_pct
    )

    mat_ids = [it.raw_material_id for it in formula_items]
    prods = {
        p.id: p
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id,
                InventoryProduct.id.in_(mat_ids),
            )
        ).scalars().all()
    }

    # Query authoritative Phase 2 inventory_balances (NO duplicated balances!)
    bal_stmt = select(InventoryBalance).where(
        InventoryBalance.organization_id == ctx.organization_id,
        InventoryBalance.branch_id == branch_id,
        InventoryBalance.product_id.in_(mat_ids),
    )
    if source_warehouse_id is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.warehouse_id == source_warehouse_id)

    balances = db.session.execute(bal_stmt).scalars().all()
    avail_by_mat: dict[UUID, Decimal] = {}
    wac_by_mat: dict[UUID, Decimal | None] = {}
    for b in balances:
        avail_by_mat[b.product_id] = q4(avail_by_mat.get(b.product_id, ZERO) + q4(b.available_kg))
        if b.weighted_avg_cost_per_kg is not None and wac_by_mat.get(b.product_id) is None:
            wac_by_mat[b.product_id] = q4(b.weighted_avg_cost_per_kg)

    requirements: list[dict] = []
    any_shortage = False
    est_cost_total = ZERO
    all_costs_verified = True

    for it in sorted(formula_items, key=lambda x: x.sort_order):
        rm = prods.get(it.raw_material_id)
        base_req = q4(q4(it.quantity_kg) * ratio)
        item_waste_pct = q2(it.wastage_allowance_pct) if q2(it.wastage_allowance_pct) > ZERO else global_waste_pct
        waste_kg = q4((base_req * item_waste_pct) / HUNDRED)
        total_req = q4(base_req + waste_kg)
        avail = avail_by_mat.get(it.raw_material_id, ZERO)
        shortage = q4(max(ZERO, total_req - avail))
        if shortage > ZERO:
            any_shortage = True

        wac = wac_by_mat.get(it.raw_material_id)
        est_line_cost = q4(total_req * wac) if wac is not None else None
        if est_line_cost is not None:
            est_cost_total = q4(est_cost_total + est_line_cost)
        else:
            all_costs_verified = False

        requirements.append(
            {
                "raw_material_id": str(it.raw_material_id),
                "raw_material_name": rm.name if rm else "Unknown",
                "raw_material_sku": rm.sku if rm else "",
                "formula_percentage": str(q4(it.percentage)),
                "required_kg": str(base_req),
                "wastage_allowance_pct": str(item_waste_pct),
                "wastage_allowance_kg": str(waste_kg),
                "total_required_kg": str(total_req),
                "available_kg": str(avail),
                "shortage_kg": str(shortage),
                "is_short": shortage > ZERO,
                "verified_unit_cost_per_kg": str(wac) if wac is not None else None,
                "estimated_cost": str(est_line_cost) if est_line_cost is not None else None,
            }
        )

    expected_output_kg = q4(plan_qty)
    return {
        "planned_quantity_kg": str(plan_qty),
        "expected_output_kg": str(expected_output_kg),
        "wastage_allowance_pct": str(global_waste_pct),
        "has_shortage": any_shortage,
        "estimated_material_cost": str(est_cost_total) if all_costs_verified and requirements else None,
        "all_material_costs_verified": all_costs_verified,
        "items": requirements,
    }


# ---------------------------------------------------------------------------
# Batch Variance & Yield Engine
# ---------------------------------------------------------------------------
def compute_batch_variance(batch: ProductionBatch) -> dict:
    snap = batch.formula_snapshot_json or {}
    snap_items = snap.get("items") or []
    base_size = Decimal(str(snap.get("batch_size_kg") or batch.planned_quantity_kg))
    planned_qty = q4(batch.planned_quantity_kg)
    ratio = planned_qty / base_size if base_size > ZERO else Decimal("1")

    # Aggregate posted (non-reversed) issues and returns per raw material
    issues = db.session.execute(
        select(ProductionMaterialIssue).where(
            ProductionMaterialIssue.organization_id == batch.organization_id,
            ProductionMaterialIssue.batch_id == batch.id,
            ProductionMaterialIssue.is_reversed.is_(False),
        )
    ).scalars().all()
    issue_type_map = {i.id: i.movement_type for i in issues}

    issue_items = (
        db.session.execute(
            select(ProductionMaterialIssueItem).where(
                ProductionMaterialIssueItem.organization_id == batch.organization_id,
                ProductionMaterialIssueItem.batch_id == batch.id,
                ProductionMaterialIssueItem.issue_id.in_(list(issue_type_map.keys())),
            )
        ).scalars().all()
        if issue_type_map
        else []
    )

    issued_by_mat: dict[str, Decimal] = {}
    returned_by_mat: dict[str, Decimal] = {}
    consumed_override_by_mat: dict[str, Decimal] = {}
    for it in issue_items:
        mid = str(it.raw_material_id)
        mtype = issue_type_map.get(it.issue_id)
        if mtype in ("issue", "additional_issue"):
            issued_by_mat[mid] = q4(issued_by_mat.get(mid, ZERO) + q4(it.quantity_kg))
            if it.actual_consumed_kg is not None:
                consumed_override_by_mat[mid] = q4(
                    consumed_override_by_mat.get(mid, ZERO) + q4(it.actual_consumed_kg)
                )
        elif mtype == "return":
            returned_by_mat[mid] = q4(returned_by_mat.get(mid, ZERO) + q4(it.quantity_kg))

    limit_pct = q2(batch.acceptable_variance_pct)
    ingredient_variances: list[dict] = []
    any_flagged = False
    planned_mat_total = ZERO
    actual_mat_total = ZERO

    for si in snap_items:
        mid = si["raw_material_id"]
        planned_mat_kg = q4(Decimal(str(si["quantity_kg"])) * ratio)
        issued_kg = issued_by_mat.get(mid, ZERO)
        returned_kg = returned_by_mat.get(mid, ZERO)
        net_issued = q4(max(ZERO, issued_kg - returned_kg))
        actual_kg = consumed_override_by_mat.get(mid, net_issued)
        diff_kg = q4(actual_kg - planned_mat_kg)
        diff_pct = (
            q2((diff_kg / planned_mat_kg) * HUNDRED) if planned_mat_kg > ZERO else ZERO
        )
        flagged = actual_kg > ZERO and abs(diff_pct) > limit_pct
        if flagged:
            any_flagged = True
        planned_mat_total = q4(planned_mat_total + planned_mat_kg)
        actual_mat_total = q4(actual_mat_total + actual_kg)

        ingredient_variances.append(
            {
                "raw_material_id": mid,
                "raw_material_name": si.get("raw_material_name", ""),
                "raw_material_sku": si.get("raw_material_sku", ""),
                "planned_kg": str(planned_mat_kg),
                "issued_kg": str(issued_kg),
                "returned_kg": str(returned_kg),
                "actual_consumed_kg": str(actual_kg),
                "variance_kg": str(diff_kg),
                "variance_pct": str(diff_pct),
                "exceeds_limit": flagged,
            }
        )

    actual_out = q4(batch.actual_output_kg)
    output_diff = q4(actual_out - planned_qty)
    output_diff_pct = q2((output_diff / planned_qty) * HUNDRED) if planned_qty > ZERO else ZERO
    output_flagged = actual_out > ZERO and abs(output_diff_pct) > limit_pct
    if output_flagged:
        any_flagged = True

    net_input = actual_mat_total if actual_mat_total > ZERO else q4(
        max(ZERO, q4(batch.total_issued_kg) - q4(batch.total_returned_kg))
    )
    yield_pct = q2((actual_out / net_input) * HUNDRED) if net_input > ZERO and actual_out > ZERO else None
    efficiency_pct = q2((actual_out / planned_qty) * HUNDRED) if planned_qty > ZERO and actual_out > ZERO else None

    return {
        "batch_id": str(batch.id),
        "batch_number": batch.batch_number,
        "acceptable_variance_pct": str(limit_pct),
        "planned_material_total_kg": str(planned_mat_total),
        "actual_material_total_kg": str(actual_mat_total),
        "material_variance_kg": str(q4(actual_mat_total - planned_mat_total)),
        "planned_output_kg": str(planned_qty),
        "actual_output_kg": str(actual_out),
        "rejected_output_kg": str(q4(batch.rejected_output_kg)),
        "total_wastage_kg": str(q4(batch.total_wastage_kg)),
        "output_variance_kg": str(output_diff),
        "output_variance_pct": str(output_diff_pct),
        "output_exceeds_limit": output_flagged,
        "yield_pct": str(yield_pct) if yield_pct is not None else None,
        "efficiency_pct": str(efficiency_pct) if efficiency_pct is not None else None,
        "variance_flagged": any_flagged,
        "ingredients": ingredient_variances,
    }


def compute_batch_costs(batch: ProductionBatch) -> dict:
    """Computes strictly verified actual material costs vs estimated costs + additional expenses.

    NEVER invents missing raw material costs.
    """
    issues = db.session.execute(
        select(ProductionMaterialIssue).where(
            ProductionMaterialIssue.organization_id == batch.organization_id,
            ProductionMaterialIssue.batch_id == batch.id,
            ProductionMaterialIssue.is_reversed.is_(False),
        )
    ).scalars().all()
    issue_type_map = {i.id: i.movement_type for i in issues}
    issue_items = (
        db.session.execute(
            select(ProductionMaterialIssueItem).where(
                ProductionMaterialIssueItem.organization_id == batch.organization_id,
                ProductionMaterialIssueItem.batch_id == batch.id,
                ProductionMaterialIssueItem.issue_id.in_(list(issue_type_map.keys())),
            )
        ).scalars().all()
        if issue_type_map
        else []
    )

    actual_mat_cost = ZERO
    any_issue_item = False
    all_issue_costs_verified = True
    for it in issue_items:
        mtype = issue_type_map.get(it.issue_id)
        if mtype in ("issue", "additional_issue"):
            any_issue_item = True
            if it.total_cost_snapshot is None:
                all_issue_costs_verified = False
            else:
                actual_mat_cost = q4(actual_mat_cost + q4(it.total_cost_snapshot))
        elif mtype == "return":
            if it.total_cost_snapshot is not None:
                actual_mat_cost = q4(max(ZERO, actual_mat_cost - q4(it.total_cost_snapshot)))

    records = db.session.execute(
        select(ProductionCostRecord)
        .where(
            ProductionCostRecord.organization_id == batch.organization_id,
            ProductionCostRecord.batch_id == batch.id,
        )
        .order_by(ProductionCostRecord.created_at.asc())
    ).scalars().all()

    estimated_material_cost = None
    additional_actual_expenses = ZERO
    additional_estimated_expenses = ZERO
    for r in records:
        if r.cost_type == "material_estimated":
            estimated_material_cost = q4(r.amount)
        elif r.cost_type not in ("material_estimated", "material_actual"):
            if r.is_estimated:
                additional_estimated_expenses = q4(additional_estimated_expenses + q4(r.amount))
            else:
                additional_actual_expenses = q4(additional_actual_expenses + q4(r.amount))

    verified_actual_material_cost = (
        actual_mat_cost if (any_issue_item and all_issue_costs_verified) else None
    )
    total_actual_cost = (
        q4(verified_actual_material_cost + additional_actual_expenses)
        if verified_actual_material_cost is not None
        else None
    )
    total_estimated_cost = (
        q4(estimated_material_cost + additional_estimated_expenses + additional_actual_expenses)
        if estimated_material_cost is not None
        else None
    )

    actual_out = q4(batch.actual_output_kg)
    cost_per_kg_actual = (
        q4(total_actual_cost / actual_out)
        if (total_actual_cost is not None and actual_out > ZERO)
        else None
    )
    planned_qty = q4(batch.planned_quantity_kg)
    cost_per_kg_estimated = (
        q4(total_estimated_cost / planned_qty)
        if (total_estimated_cost is not None and planned_qty > ZERO)
        else None
    )

    return {
        "batch_id": str(batch.id),
        "batch_number": batch.batch_number,
        "actual_material_cost_verified": any_issue_item and all_issue_costs_verified,
        "estimated_material_cost": str(estimated_material_cost) if estimated_material_cost is not None else None,
        "actual_material_cost": str(verified_actual_material_cost) if verified_actual_material_cost is not None else None,
        "additional_actual_expenses": str(additional_actual_expenses),
        "additional_estimated_expenses": str(additional_estimated_expenses),
        "total_estimated_cost": str(total_estimated_cost) if total_estimated_cost is not None else None,
        "total_actual_cost": str(total_actual_cost) if total_actual_cost is not None else None,
        "estimated_cost_per_kg": str(cost_per_kg_estimated) if cost_per_kg_estimated is not None else None,
        "actual_cost_per_kg": str(cost_per_kg_actual) if cost_per_kg_actual is not None else None,
        "records": [r.to_dict() for r in records],
    }


def _ensure_batch_mutable_for_execution(batch: ProductionBatch) -> None:
    if batch.status not in ("approved", "in_progress", "paused"):
        raise ProductionError(
            "BATCH_NOT_EXECUTABLE",
            f"Batch '{batch.batch_number}' is in '{batch.status}' status and cannot accept stock operations.",
            409,
        )


def post_material_movement(
    ctx: AuthContext,
    *,
    batch: ProductionBatch,
    warehouse_id: UUID,
    movement_type: str,  # 'issue', 'additional_issue', 'return'
    reference_number: str | None,
    idempotency_key: str | None,
    reason: str | None,
    notes: str | None,
    raw_items: list,
) -> ProductionMaterialIssue:
    _ensure_batch_mutable_for_execution(batch)
    wh = ensure_warehouse_authorized(ctx, warehouse_id, expected_branch_id=batch.branch_id)

    if idempotency_key:
        dup = db.session.execute(
            select(ProductionMaterialIssue).where(
                ProductionMaterialIssue.organization_id == ctx.organization_id,
                ProductionMaterialIssue.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise ProductionError(
                "DUPLICATE_IDEMPOTENCY_KEY",
                "A material movement with this idempotency key has already been processed.",
                409,
            )

    prefix = "MRET" if movement_type == "return" else "MISS"
    ref = reference_number or generate_sequence_number(
        ctx.organization_id, ProductionMaterialIssue, ProductionMaterialIssue.reference_number, prefix
    )
    tx_type = "production_return" if movement_type == "return" else "production_issue"
    is_return = movement_type == "return"

    allow_negative = get_organization_allow_negative(ctx.organization_id)
    now = datetime.now(timezone.utc)

    # For returns, ensure we never return more than net issued for a raw material on this batch
    net_issued_by_mat: dict[UUID, Decimal] = {}
    if is_return:
        prev_issues = db.session.execute(
            select(ProductionMaterialIssue).where(
                ProductionMaterialIssue.organization_id == ctx.organization_id,
                ProductionMaterialIssue.batch_id == batch.id,
                ProductionMaterialIssue.is_reversed.is_(False),
            )
        ).scalars().all()
        p_types = {p.id: p.movement_type for p in prev_issues}
        if p_types:
            p_items = db.session.execute(
                select(ProductionMaterialIssueItem).where(
                    ProductionMaterialIssueItem.organization_id == ctx.organization_id,
                    ProductionMaterialIssueItem.batch_id == batch.id,
                    ProductionMaterialIssueItem.issue_id.in_(list(p_types.keys())),
                )
            ).scalars().all()
            for pi in p_items:
                if p_types[pi.issue_id] in ("issue", "additional_issue"):
                    net_issued_by_mat[pi.raw_material_id] = q4(
                        net_issued_by_mat.get(pi.raw_material_id, ZERO) + q4(pi.quantity_kg)
                    )
                elif p_types[pi.issue_id] == "return":
                    net_issued_by_mat[pi.raw_material_id] = q4(
                        net_issued_by_mat.get(pi.raw_material_id, ZERO) - q4(pi.quantity_kg)
                    )

    tx = StockTransaction(
        organization_id=ctx.organization_id,
        branch_id=batch.branch_id,
        warehouse_id=wh.id,
        transaction_type=tx_type,
        status="posted",
        reference_number=f"TX-{ref}",
        idempotency_key=f"prod-{idempotency_key}" if idempotency_key else None,
        transaction_date=now,
        reason=reason or f"Production batch {batch.batch_number} ({movement_type})",
        notes=notes,
        source_batch_id=batch.id,
        created_by=ctx.user_id,
        posted_by=ctx.user_id,
        posted_at=now,
    )
    db.session.add(tx)
    db.session.flush()

    issue = ProductionMaterialIssue(
        organization_id=ctx.organization_id,
        branch_id=batch.branch_id,
        batch_id=batch.id,
        warehouse_id=wh.id,
        movement_type=movement_type,
        reference_number=ref,
        idempotency_key=idempotency_key,
        stock_transaction_id=tx.id,
        status="posted",
        reason=reason,
        notes=notes,
        authorized_by=ctx.user_id if movement_type == "additional_issue" else None,
        created_by=ctx.user_id,
    )
    db.session.add(issue)
    db.session.flush()

    total_kg_moved = ZERO
    for line in raw_items:
        rm = resolve_product(ctx.organization_id, line.raw_material_id, require_active=True)
        if rm.product_type != "raw_material":
            raise ProductionError(
                "INVALID_RAW_MATERIAL",
                f"Product '{rm.name}' is not a Raw Material.",
                400,
            )
        conv = convert_quantity(
            ctx.organization_id, rm, line.input_unit, line.quantity, line.packaging_id
        )
        if is_return:
            max_ret = net_issued_by_mat.get(rm.id, ZERO)
            if conv.quantity_kg > max_ret:
                raise ProductionError(
                    "RETURN_EXCEEDS_ISSUED",
                    f"Cannot return {conv.quantity_kg} KG of '{rm.name}'; only {max_ret} KG net issued to batch.",
                    400,
                )
            net_issued_by_mat[rm.id] = q4(max_ret - conv.quantity_kg)

        bal = lock_or_create_balance(ctx.organization_id, batch.branch_id, wh.id, rm.id)
        # Capture verified WAC snapshot BEFORE mutating balance (never invent!)
        wac_snapshot = q4(bal.weighted_avg_cost_per_kg) if bal.weighted_avg_cost_per_kg is not None else None
        signed_kg = conv.quantity_kg if is_return else -conv.quantity_kg
        new_bal_kg = apply_stock_movement(
            balance=bal,
            product=rm,
            signed_kg=signed_kg,
            conv=conv,
            allow_negative=allow_negative,
            unit_cost_per_kg=wac_snapshot if is_return else None,
        )
        line_cost = q4(conv.quantity_kg * wac_snapshot) if wac_snapshot is not None else None

        db.session.add(
            StockTransactionItem(
                organization_id=ctx.organization_id,
                transaction_id=tx.id,
                branch_id=batch.branch_id,
                warehouse_id=wh.id,
                product_id=rm.id,
                input_unit=conv.input_unit,
                input_quantity=conv.input_quantity,
                packaging_id=conv.packaging_id,
                packaging_label_snapshot=conv.packaging_label,
                kg_per_bag_snapshot=conv.kg_per_bag,
                bag_quantity=conv.bag_quantity,
                quantity_kg=conv.quantity_kg,
                signed_quantity_kg=signed_kg,
                balance_after_kg=new_bal_kg,
                unit_cost_per_kg=wac_snapshot,
                total_cost=line_cost,
            )
        )
        db.session.add(
            ProductionMaterialIssueItem(
                organization_id=ctx.organization_id,
                branch_id=batch.branch_id,
                issue_id=issue.id,
                batch_id=batch.id,
                warehouse_id=wh.id,
                raw_material_id=rm.id,
                input_unit=conv.input_unit,
                input_quantity=conv.input_quantity,
                packaging_id=conv.packaging_id,
                packaging_label_snapshot=conv.packaging_label,
                kg_per_bag_snapshot=conv.kg_per_bag,
                bag_quantity=conv.bag_quantity,
                quantity_kg=conv.quantity_kg,
                unit_cost_per_kg_snapshot=wac_snapshot,
                total_cost_snapshot=line_cost,
            )
        )
        total_kg_moved = q4(total_kg_moved + conv.quantity_kg)

    if is_return:
        batch.total_returned_kg = q4(q4(batch.total_returned_kg) + total_kg_moved)
    else:
        batch.total_issued_kg = q4(q4(batch.total_issued_kg) + total_kg_moved)
        if batch.status == "approved":
            batch.status = "in_progress"
            if batch.started_at is None:
                batch.started_at = now

    batch.total_consumed_kg = q4(
        max(ZERO, q4(batch.total_issued_kg) - q4(batch.total_returned_kg))
    )
    var = compute_batch_variance(batch)
    batch.variance_flagged = bool(var["variance_flagged"])

    log_production_event(
        ctx,
        entity_type="production_material_issue",
        entity_id=issue.id,
        action=f"material_{movement_type}",
        branch_id=batch.branch_id,
        batch_id=batch.id,
        details={
            "reference_number": ref,
            "warehouse_id": str(wh.id),
            "total_kg": str(total_kg_moved),
            "stock_transaction_id": str(tx.id),
        },
    )
    return issue


def reverse_material_movement(
    ctx: AuthContext,
    *,
    batch: ProductionBatch,
    issue: ProductionMaterialIssue,
    reason: str,
) -> StockTransaction:
    if issue.is_reversed or issue.status == "reversed":
        raise ProductionError("ALREADY_REVERSED", "Material movement has already been reversed.", 409)
    if batch.status in ("completed", "cancelled"):
        raise ProductionError(
            "BATCH_LOCKED",
            "Cannot reverse material movements on a completed or cancelled batch.",
            409,
        )

    orig_items = db.session.execute(
        select(ProductionMaterialIssueItem).where(
            ProductionMaterialIssueItem.organization_id == ctx.organization_id,
            ProductionMaterialIssueItem.issue_id == issue.id,
        )
    ).scalars().all()
    if not orig_items:
        raise ProductionError("EMPTY_ISSUE", "No items found on material movement.", 400)

    now = datetime.now(timezone.utc)
    allow_negative = get_organization_allow_negative(ctx.organization_id)
    was_return = issue.movement_type == "return"
    rev_tx = StockTransaction(
        organization_id=ctx.organization_id,
        branch_id=issue.branch_id,
        warehouse_id=issue.warehouse_id,
        transaction_type="production_reversal",
        status="posted",
        reference_number=f"REV-{issue.reference_number}",
        transaction_date=now,
        reason=f"Reversal of {issue.reference_number}: {reason}",
        source_batch_id=batch.id,
        reversed_transaction_id=issue.stock_transaction_id,
        created_by=ctx.user_id,
        posted_by=ctx.user_id,
        posted_at=now,
    )
    db.session.add(rev_tx)
    db.session.flush()

    rev_total = ZERO
    for oi in orig_items:
        rm = resolve_product(ctx.organization_id, oi.raw_material_id, require_active=False)
        conv = ConversionResult(
            input_unit=oi.input_unit,
            input_quantity=q4(oi.input_quantity),
            quantity_kg=q4(oi.quantity_kg),
            bag_quantity=q4(oi.bag_quantity) if oi.bag_quantity is not None else None,
            packaging_id=oi.packaging_id,
            packaging_label=oi.packaging_label_snapshot,
            kg_per_bag=q4(oi.kg_per_bag_snapshot) if oi.kg_per_bag_snapshot is not None else None,
        )
        # Reversing an issue restores stock (+); reversing a return deducts stock (-)
        signed_kg = -conv.quantity_kg if was_return else conv.quantity_kg
        bal = lock_or_create_balance(ctx.organization_id, issue.branch_id, issue.warehouse_id, rm.id)
        new_bal_kg = apply_stock_movement(
            balance=bal,
            product=rm,
            signed_kg=signed_kg,
            conv=conv,
            allow_negative=allow_negative,
            unit_cost_per_kg=q4(oi.unit_cost_per_kg_snapshot)
            if (not was_return and oi.unit_cost_per_kg_snapshot is not None)
            else None,
        )
        db.session.add(
            StockTransactionItem(
                organization_id=ctx.organization_id,
                transaction_id=rev_tx.id,
                branch_id=issue.branch_id,
                warehouse_id=issue.warehouse_id,
                product_id=rm.id,
                input_unit=conv.input_unit,
                input_quantity=conv.input_quantity,
                packaging_id=conv.packaging_id,
                packaging_label_snapshot=conv.packaging_label,
                kg_per_bag_snapshot=conv.kg_per_bag,
                bag_quantity=conv.bag_quantity,
                quantity_kg=conv.quantity_kg,
                signed_quantity_kg=signed_kg,
                balance_after_kg=new_bal_kg,
                unit_cost_per_kg=oi.unit_cost_per_kg_snapshot,
                total_cost=oi.total_cost_snapshot,
            )
        )
        rev_total = q4(rev_total + conv.quantity_kg)

    issue.is_reversed = True
    issue.status = "reversed"
    if was_return:
        batch.total_returned_kg = q4(max(ZERO, q4(batch.total_returned_kg) - rev_total))
    else:
        batch.total_issued_kg = q4(max(ZERO, q4(batch.total_issued_kg) - rev_total))
    batch.total_consumed_kg = q4(
        max(ZERO, q4(batch.total_issued_kg) - q4(batch.total_returned_kg))
    )
    var = compute_batch_variance(batch)
    batch.variance_flagged = bool(var["variance_flagged"])

    log_production_event(
        ctx,
        entity_type="production_material_issue",
        entity_id=issue.id,
        action="material_issue_reversed",
        branch_id=batch.branch_id,
        batch_id=batch.id,
        details={
            "reversed_reference": issue.reference_number,
            "reversal_tx_id": str(rev_tx.id),
            "reason": reason,
        },
    )
    return rev_tx


def post_production_output(
    ctx: AuthContext,
    *,
    batch: ProductionBatch,
    payload,
) -> ProductionOutput:
    _ensure_batch_mutable_for_execution(batch)
    wh_id = payload.warehouse_id or batch.production_warehouse_id
    wh = ensure_warehouse_authorized(ctx, wh_id, expected_branch_id=batch.branch_id)
    fp = resolve_product(ctx.organization_id, batch.finished_product_id, require_active=True)

    if payload.idempotency_key:
        dup = db.session.execute(
            select(ProductionOutput).where(
                ProductionOutput.organization_id == ctx.organization_id,
                ProductionOutput.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise ProductionError(
                "DUPLICATE_IDEMPOTENCY_KEY",
                "Production output with this idempotency key has already been recorded.",
                409,
            )

    bag_qty = ZERO
    packaged_kg = ZERO
    loose_kg = q4(payload.loose_kg)
    rejected_kg = q4(payload.rejected_quantity_kg)
    pkg_id = None
    pkg_label = None
    kg_per_bag = None

    # Support bagged + loose simultaneously, or pure KG, or pure rejected output
    conv_bag: ConversionResult | None = None
    if payload.quantity > ZERO:
        if payload.input_unit == "BAG":
            conv_bag = convert_quantity(
                ctx.organization_id, fp, "BAG", payload.quantity, payload.packaging_id
            )
            bag_qty = conv_bag.bag_quantity or ZERO
            packaged_kg = conv_bag.quantity_kg
            pkg_id = conv_bag.packaging_id
            pkg_label = conv_bag.packaging_label
            kg_per_bag = conv_bag.kg_per_bag
        else:
            # Loose KG input
            conv_loose_check = convert_quantity(ctx.organization_id, fp, "KG", payload.quantity, None)
            loose_kg = q4(loose_kg + conv_loose_check.quantity_kg)

    good_kg = q4(packaged_kg + loose_kg)
    if good_kg <= ZERO and rejected_kg <= ZERO:
        raise ProductionError(
            "EMPTY_OUTPUT",
            "Specify positive good output quantity (bags or loose KG) or rejected output quantity.",
            400,
        )

    ref = payload.reference_number or generate_sequence_number(
        ctx.organization_id, ProductionOutput, ProductionOutput.reference_number, "POUT"
    )
    now = datetime.now(timezone.utc)
    tx_id = None

    if good_kg > ZERO:
        tx = StockTransaction(
            organization_id=ctx.organization_id,
            branch_id=batch.branch_id,
            warehouse_id=wh.id,
            transaction_type="production_output",
            status="posted",
            reference_number=f"TX-{ref}",
            idempotency_key=f"pout-{payload.idempotency_key}" if payload.idempotency_key else None,
            transaction_date=now,
            reason=f"Finished goods output from batch {batch.batch_number}",
            notes=payload.notes,
            source_batch_id=batch.id,
            created_by=ctx.user_id,
            posted_by=ctx.user_id,
            posted_at=now,
        )
        db.session.add(tx)
        db.session.flush()
        tx_id = tx.id

        bal = lock_or_create_balance(ctx.organization_id, batch.branch_id, wh.id, fp.id)
        allow_negative = get_organization_allow_negative(ctx.organization_id)

        # Post bagged portion cleanly if present
        if conv_bag is not None and packaged_kg > ZERO:
            new_bal = apply_stock_movement(
                balance=bal,
                product=fp,
                signed_kg=packaged_kg,
                conv=conv_bag,
                allow_negative=allow_negative,
            )
            db.session.add(
                StockTransactionItem(
                    organization_id=ctx.organization_id,
                    transaction_id=tx.id,
                    branch_id=batch.branch_id,
                    warehouse_id=wh.id,
                    product_id=fp.id,
                    input_unit="BAG",
                    input_quantity=conv_bag.input_quantity,
                    packaging_id=conv_bag.packaging_id,
                    packaging_label_snapshot=conv_bag.packaging_label,
                    kg_per_bag_snapshot=conv_bag.kg_per_bag,
                    bag_quantity=conv_bag.bag_quantity,
                    quantity_kg=packaged_kg,
                    signed_quantity_kg=packaged_kg,
                    balance_after_kg=new_bal,
                )
            )

        # Post loose KG portion separately so physical bags and loose KG remain 100% distinct!
        if loose_kg > ZERO:
            conv_loose = convert_quantity(ctx.organization_id, fp, "KG", loose_kg, None)
            new_bal = apply_stock_movement(
                balance=bal,
                product=fp,
                signed_kg=loose_kg,
                conv=conv_loose,
                allow_negative=allow_negative,
            )
            db.session.add(
                StockTransactionItem(
                    organization_id=ctx.organization_id,
                    transaction_id=tx.id,
                    branch_id=batch.branch_id,
                    warehouse_id=wh.id,
                    product_id=fp.id,
                    input_unit="KG",
                    input_quantity=loose_kg,
                    quantity_kg=loose_kg,
                    signed_quantity_kg=loose_kg,
                    balance_after_kg=new_bal,
                )
            )

    out = ProductionOutput(
        organization_id=ctx.organization_id,
        branch_id=batch.branch_id,
        batch_id=batch.id,
        warehouse_id=wh.id,
        finished_product_id=fp.id,
        reference_number=ref,
        idempotency_key=payload.idempotency_key,
        input_unit=payload.input_unit,
        input_quantity=q4(payload.quantity),
        packaging_id=pkg_id,
        packaging_label_snapshot=pkg_label,
        kg_per_bag_snapshot=kg_per_bag,
        bag_quantity=bag_qty,
        good_quantity_kg=good_kg,
        loose_kg=loose_kg,
        rejected_quantity_kg=rejected_kg,
        is_partial=payload.is_partial,
        stock_transaction_id=tx_id,
        notes=payload.notes,
        created_by=ctx.user_id,
    )
    db.session.add(out)
    db.session.flush()

    batch.actual_output_kg = q4(q4(batch.actual_output_kg) + good_kg)
    batch.rejected_output_kg = q4(q4(batch.rejected_output_kg) + rejected_kg)
    if rejected_kg > ZERO:
        db.session.add(
            ProductionWastage(
                organization_id=ctx.organization_id,
                branch_id=batch.branch_id,
                batch_id=batch.id,
                product_id=fp.id,
                wastage_stage="output_reject",
                wastage_kg=rejected_kg,
                reason=f"Rejected output on receipt {ref}",
                notes=payload.notes,
                recorded_by=ctx.user_id,
            )
        )
        batch.total_wastage_kg = q4(q4(batch.total_wastage_kg) + rejected_kg)

    if batch.status == "approved":
        batch.status = "in_progress"
        if batch.started_at is None:
            batch.started_at = now

    var = compute_batch_variance(batch)
    batch.variance_flagged = bool(var["variance_flagged"])

    log_production_event(
        ctx,
        entity_type="production_output",
        entity_id=out.id,
        action="output_recorded",
        branch_id=batch.branch_id,
        batch_id=batch.id,
        details={
            "reference_number": ref,
            "good_quantity_kg": str(good_kg),
            "bag_quantity": str(bag_qty),
            "loose_kg": str(loose_kg),
            "rejected_quantity_kg": str(rejected_kg),
            "stock_transaction_id": str(tx_id) if tx_id else None,
        },
    )
    return out
