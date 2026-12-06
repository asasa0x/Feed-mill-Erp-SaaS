from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import io
from uuid import UUID

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import select

from app.api.helpers import api_error
from app.extensions import db
from app.models.entities import Branch, UserProfile
from app.models.inventory import InventoryBalance, InventoryProduct, Warehouse
from app.models.production import (
    ProductionAuditLog,
    ProductionBatch,
    ProductionMaterialIssue,
    ProductionMaterialIssueItem,
    ProductionOutput,
    ProductionPlan,
    ProductionPlanItem,
    ProductionQualityCheck,
    ProductionWastage,
)
from app.security.rbac import AuthContext, require_permission
from app.services.inventory_service import ZERO, q4
from app.services.production_service import (
    compute_batch_costs,
    compute_batch_variance,
    q2,
)

production_reports_bp = Blueprint(
    "production_reports", __name__, url_prefix="/api/v1/production"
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


def _safe_csv_cell(val) -> str:
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _csv_response(filename: str, rows: list[dict]) -> Response:
    buf = io.StringIO()
    if rows:
        headers = list(rows[0].keys())
        writer = csv.writer(buf)
        writer.writerow(headers)
        for r in rows:
            writer.writerow([_safe_csv_cell(r.get(h)) for h in headers])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _filter_batches(ctx: AuthContext):
    branch_id = request.args.get("branch_id")
    product_id = request.args.get("product_id")
    batch_id = request.args.get("batch_id")
    status = request.args.get("status")
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")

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
            return None, api_error("INVALID_UUID", "Invalid branch_id.", 400)
    if product_id:
        try:
            stmt = stmt.where(ProductionBatch.finished_product_id == UUID(product_id))
        except ValueError:
            return None, api_error("INVALID_UUID", "Invalid product_id.", 400)
    if batch_id:
        try:
            stmt = stmt.where(ProductionBatch.id == UUID(batch_id))
        except ValueError:
            return None, api_error("INVALID_UUID", "Invalid batch_id.", 400)
    if status:
        stmt = stmt.where(ProductionBatch.status == status)
    if date_from:
        stmt = stmt.where(ProductionBatch.created_at >= f"{date_from}T00:00:00+00:00")
    if date_to:
        stmt = stmt.where(ProductionBatch.created_at <= f"{date_to}T23:59:59+00:00")

    rows = db.session.execute(stmt.order_by(ProductionBatch.created_at.desc())).scalars().all()
    return rows, None


# ============================================================================
# DATABASE-BACKED PRODUCTION DASHBOARD (ZERO FAKE NUMBERS)
# ============================================================================

@production_reports_bp.get("/dashboard")
@require_permission("production.view", module="admin")
def production_dashboard():
    ctx: AuthContext = g.auth
    today = date.today()
    today_start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)

    # Plans
    plan_stmt = select(ProductionPlan).where(
        ProductionPlan.organization_id == ctx.organization_id
    )
    p_clause = _scope_branch_clause(ctx, ProductionPlan.branch_id)
    if p_clause is not None:
        plan_stmt = plan_stmt.where(p_clause)
    plans = db.session.execute(plan_stmt).scalars().all()

    todays_planned_kg = q4(
        sum(
            (
                q4(p.planned_quantity_kg)
                for p in plans
                if p.scheduled_date == today and p.status != "cancelled"
            ),
            ZERO,
        )
    )
    pending_plans_count = sum(1 for p in plans if p.status == "planned")

    # Active plan raw material shortages
    active_plans = [p for p in plans if p.status in ("planned", "approved")]
    shortage_items: list[dict] = []
    if active_plans:
        ap_ids = [p.id for p in active_plans]
        ap_by_id = {p.id: p for p in active_plans}
        plan_items = db.session.execute(
            select(ProductionPlanItem).where(
                ProductionPlanItem.organization_id == ctx.organization_id,
                ProductionPlanItem.plan_id.in_(ap_ids),
            )
        ).scalars().all()
        branch_ids = list({p.branch_id for p in active_plans})
        bals = db.session.execute(
            select(InventoryBalance).where(
                InventoryBalance.organization_id == ctx.organization_id,
                InventoryBalance.branch_id.in_(branch_ids),
            )
        ).scalars().all()
        avail_branch_prod: dict[tuple[UUID, UUID], Decimal] = {}
        for b in bals:
            avail_branch_prod[(b.branch_id, b.product_id)] = q4(
                avail_branch_prod.get((b.branch_id, b.product_id), ZERO) + q4(b.available_kg)
            )
        prods = {
            p.id: (p.name, p.sku)
            for p in db.session.execute(
                select(InventoryProduct).where(
                    InventoryProduct.organization_id == ctx.organization_id
                )
            ).scalars().all()
        }
        req_agg: dict[tuple[UUID, UUID], Decimal] = {}
        for pi in plan_items:
            pl = ap_by_id[pi.plan_id]
            key = (pl.branch_id, pi.raw_material_id)
            req_agg[key] = q4(req_agg.get(key, ZERO) + q4(pi.total_required_kg))
        for (bid, mid), total_req in req_agg.items():
            avail = avail_branch_prod.get((bid, mid), ZERO)
            if total_req > avail:
                rn, rs = prods.get(mid, ("Unknown", ""))
                shortage_items.append(
                    {
                        "branch_id": str(bid),
                        "raw_material_id": str(mid),
                        "raw_material_name": rn,
                        "raw_material_sku": rs,
                        "required_kg": str(total_req),
                        "available_kg": str(avail),
                        "shortage_kg": str(q4(total_req - avail)),
                    }
                )

    # Batches
    batch_stmt = select(ProductionBatch).where(
        ProductionBatch.organization_id == ctx.organization_id
    )
    b_clause = _scope_branch_clause(ctx, ProductionBatch.branch_id)
    if b_clause is not None:
        batch_stmt = batch_stmt.where(b_clause)
    batches = db.session.execute(batch_stmt.order_by(ProductionBatch.created_at.desc())).scalars().all()

    todays_completed_kg = q4(
        sum(
            (
                q4(b.actual_output_kg)
                for b in batches
                if b.status == "completed" and b.completed_at and b.completed_at >= today_start
            ),
            ZERO,
        )
    )
    in_progress_batches = sum(1 for b in batches if b.status in ("in_progress", "paused"))
    pending_qc_batches = sum(
        1 for b in batches if b.qc_status == "pending" and b.status != "cancelled"
    )
    total_wastage_kg = q4(sum((q4(b.total_wastage_kg) for b in batches), ZERO))
    flagged_variance_batches = sum(1 for b in batches if b.variance_flagged)

    # Output by product
    prods = {
        p.id: (p.name, p.sku)
        for p in db.session.execute(
            select(InventoryProduct).where(
                InventoryProduct.organization_id == ctx.organization_id
            )
        ).scalars().all()
    }
    by_prod: dict[UUID, dict] = {}
    for b in batches:
        if q4(b.actual_output_kg) <= ZERO:
            continue
        pn, ps = prods.get(b.finished_product_id, ("Unknown", ""))
        entry = by_prod.setdefault(
            b.finished_product_id,
            {
                "finished_product_id": str(b.finished_product_id),
                "product_name": pn,
                "product_sku": ps,
                "batch_count": 0,
                "total_output_kg": ZERO,
                "total_rejected_kg": ZERO,
            },
        )
        entry["batch_count"] += 1
        entry["total_output_kg"] = q4(entry["total_output_kg"] + q4(b.actual_output_kg))
        entry["total_rejected_kg"] = q4(entry["total_rejected_kg"] + q4(b.rejected_output_kg))

    output_by_product = [
        {
            **v,
            "total_output_kg": str(v["total_output_kg"]),
            "total_rejected_kg": str(v["total_rejected_kg"]),
        }
        for v in sorted(by_prod.values(), key=lambda x: x["total_output_kg"], reverse=True)
    ]

    # Recent production activity
    act_stmt = select(ProductionAuditLog).where(
        ProductionAuditLog.organization_id == ctx.organization_id
    )
    a_clause = _scope_branch_clause(ctx, ProductionAuditLog.branch_id)
    if a_clause is not None:
        act_stmt = act_stmt.where(
            ProductionAuditLog.branch_id.is_(None) | a_clause
        )
    recent_logs = (
        db.session.execute(act_stmt.order_by(ProductionAuditLog.created_at.desc()).limit(15))
        .scalars()
        .all()
    )
    users = {
        u.id: u.full_name
        for u in db.session.execute(
            select(UserProfile).where(UserProfile.organization_id == ctx.organization_id)
        ).scalars().all()
    }

    return jsonify(
        {
            "metrics": {
                "todays_planned_kg": str(todays_planned_kg),
                "todays_completed_kg": str(todays_completed_kg),
                "in_progress_batches": in_progress_batches,
                "pending_plans": pending_plans_count,
                "raw_material_shortage_count": len(shortage_items),
                "pending_qc_inspections": pending_qc_batches,
                "total_wastage_kg": str(total_wastage_kg),
                "flagged_variance_batches": flagged_variance_batches,
                "total_batches": len(batches),
            },
            "raw_material_shortages": shortage_items,
            "output_by_product": output_by_product,
            "recent_activity": [
                a.to_dict(actor_name=users.get(a.actor_user_id)) for a in recent_logs
            ],
        }
    ), 200


# ============================================================================
# 11 PRODUCTION REPORTS + SECURE CSV EXPORT
# ============================================================================

@production_reports_bp.get("/reports/<string:report_type>")
@require_permission("production.view_reports", module="admin")
def production_report(report_type: str):
    ctx: AuthContext = g.auth
    fmt = (request.args.get("format") or "json").lower()
    if fmt == "csv" and "production.export_reports" not in ctx.permissions:
        return api_error(
            "PERMISSION_DENIED",
            "You do not have permission to export production reports.",
            403,
        )

    batches, err = _filter_batches(ctx)
    if err:
        return err

    branches = {
        b.id: b.name
        for b in db.session.execute(
            select(Branch).where(Branch.organization_id == ctx.organization_id)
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

    rows: list[dict] = []

    if report_type in ("daily", "monthly"):
        buckets: dict[str, dict] = {}
        for b in batches:
            dt = b.completed_at or b.started_at or b.created_at
            key = dt.strftime("%Y-%m-%d") if report_type == "daily" else dt.strftime("%Y-%m")
            entry = buckets.setdefault(
                key,
                {
                    "period": key,
                    "batch_count": 0,
                    "completed_batches": 0,
                    "planned_kg": ZERO,
                    "actual_output_kg": ZERO,
                    "rejected_output_kg": ZERO,
                    "wastage_kg": ZERO,
                },
            )
            entry["batch_count"] += 1
            if b.status == "completed":
                entry["completed_batches"] += 1
            entry["planned_kg"] = q4(entry["planned_kg"] + q4(b.planned_quantity_kg))
            entry["actual_output_kg"] = q4(entry["actual_output_kg"] + q4(b.actual_output_kg))
            entry["rejected_output_kg"] = q4(entry["rejected_output_kg"] + q4(b.rejected_output_kg))
            entry["wastage_kg"] = q4(entry["wastage_kg"] + q4(b.total_wastage_kg))
        rows = [
            {
                **v,
                "planned_kg": str(v["planned_kg"]),
                "actual_output_kg": str(v["actual_output_kg"]),
                "rejected_output_kg": str(v["rejected_output_kg"]),
                "wastage_kg": str(v["wastage_kg"]),
            }
            for k, v in sorted(buckets.items(), reverse=True)
        ]

    elif report_type == "by-product":
        buckets: dict[UUID, dict] = {}
        for b in batches:
            pn, ps = prods.get(b.finished_product_id, ("Unknown", ""))
            e = buckets.setdefault(
                b.finished_product_id,
                {
                    "finished_product_id": str(b.finished_product_id),
                    "product_name": pn,
                    "product_sku": ps,
                    "batch_count": 0,
                    "planned_kg": ZERO,
                    "actual_output_kg": ZERO,
                    "rejected_output_kg": ZERO,
                    "wastage_kg": ZERO,
                },
            )
            e["batch_count"] += 1
            e["planned_kg"] = q4(e["planned_kg"] + q4(b.planned_quantity_kg))
            e["actual_output_kg"] = q4(e["actual_output_kg"] + q4(b.actual_output_kg))
            e["rejected_output_kg"] = q4(e["rejected_output_kg"] + q4(b.rejected_output_kg))
            e["wastage_kg"] = q4(e["wastage_kg"] + q4(b.total_wastage_kg))
        rows = [
            {
                **v,
                "planned_kg": str(v["planned_kg"]),
                "actual_output_kg": str(v["actual_output_kg"]),
                "rejected_output_kg": str(v["rejected_output_kg"]),
                "wastage_kg": str(v["wastage_kg"]),
            }
            for v in buckets.values()
        ]

    elif report_type == "by-branch":
        buckets: dict[UUID, dict] = {}
        for b in batches:
            e = buckets.setdefault(
                b.branch_id,
                {
                    "branch_id": str(b.branch_id),
                    "branch_name": branches.get(b.branch_id, "Unknown"),
                    "batch_count": 0,
                    "completed_batches": 0,
                    "planned_kg": ZERO,
                    "actual_output_kg": ZERO,
                    "wastage_kg": ZERO,
                },
            )
            e["batch_count"] += 1
            if b.status == "completed":
                e["completed_batches"] += 1
            e["planned_kg"] = q4(e["planned_kg"] + q4(b.planned_quantity_kg))
            e["actual_output_kg"] = q4(e["actual_output_kg"] + q4(b.actual_output_kg))
            e["wastage_kg"] = q4(e["wastage_kg"] + q4(b.total_wastage_kg))
        rows = [
            {
                **v,
                "planned_kg": str(v["planned_kg"]),
                "actual_output_kg": str(v["actual_output_kg"]),
                "wastage_kg": str(v["wastage_kg"]),
            }
            for v in buckets.values()
        ]

    elif report_type == "batch-history":
        for b in batches:
            pn, ps = prods.get(b.finished_product_id, ("Unknown", ""))
            d = b.to_dict(
                branch_name=branches.get(b.branch_id),
                finished_product_name=pn,
                finished_product_sku=ps,
                operator_name=users.get(b.operator_id) if b.operator_id else None,
            )
            rows.append(
                {
                    "batch_id": d["id"],
                    "batch_number": d["batch_number"],
                    "branch_name": d.get("branch_name"),
                    "product_name": pn,
                    "formula_version": d["formula_version_snapshot"],
                    "status": d["status"],
                    "qc_status": d["qc_status"],
                    "planned_quantity_kg": d["planned_quantity_kg"],
                    "actual_output_kg": d["actual_output_kg"],
                    "total_wastage_kg": d["total_wastage_kg"],
                    "yield_pct": d["yield_pct"],
                    "started_at": d["started_at"],
                    "completed_at": d["completed_at"],
                }
            )

    elif report_type == "raw-material-consumption":
        b_ids = [b.id for b in batches]
        if b_ids:
            issues = db.session.execute(
                select(ProductionMaterialIssue).where(
                    ProductionMaterialIssue.organization_id == ctx.organization_id,
                    ProductionMaterialIssue.batch_id.in_(b_ids),
                    ProductionMaterialIssue.is_reversed.is_(False),
                )
            ).scalars().all()
            itype = {i.id: i.movement_type for i in issues}
            if itype:
                items = db.session.execute(
                    select(ProductionMaterialIssueItem).where(
                        ProductionMaterialIssueItem.organization_id == ctx.organization_id,
                        ProductionMaterialIssueItem.issue_id.in_(list(itype.keys())),
                    )
                ).scalars().all()
                agg: dict[UUID, dict] = {}
                for it in items:
                    rn, rs = prods.get(it.raw_material_id, ("Unknown", ""))
                    e = agg.setdefault(
                        it.raw_material_id,
                        {
                            "raw_material_id": str(it.raw_material_id),
                            "raw_material_name": rn,
                            "raw_material_sku": rs,
                            "issued_kg": ZERO,
                            "returned_kg": ZERO,
                            "net_consumed_kg": ZERO,
                        },
                    )
                    if itype[it.issue_id] in ("issue", "additional_issue"):
                        e["issued_kg"] = q4(e["issued_kg"] + q4(it.quantity_kg))
                    else:
                        e["returned_kg"] = q4(e["returned_kg"] + q4(it.quantity_kg))
                for e in agg.values():
                    e["net_consumed_kg"] = q4(max(ZERO, e["issued_kg"] - e["returned_kg"]))
                    rows.append(
                        {
                            **e,
                            "issued_kg": str(e["issued_kg"]),
                            "returned_kg": str(e["returned_kg"]),
                            "net_consumed_kg": str(e["net_consumed_kg"]),
                        }
                    )

    elif report_type in ("variance", "yield-efficiency"):
        for b in batches:
            v = compute_batch_variance(b)
            pn, _ = prods.get(b.finished_product_id, ("Unknown", ""))
            rows.append(
                {
                    "batch_id": v["batch_id"],
                    "batch_number": v["batch_number"],
                    "branch_name": branches.get(b.branch_id),
                    "product_name": pn,
                    "status": b.status,
                    "planned_material_total_kg": v["planned_material_total_kg"],
                    "actual_material_total_kg": v["actual_material_total_kg"],
                    "material_variance_kg": v["material_variance_kg"],
                    "planned_output_kg": v["planned_output_kg"],
                    "actual_output_kg": v["actual_output_kg"],
                    "output_variance_kg": v["output_variance_kg"],
                    "output_variance_pct": v["output_variance_pct"],
                    "yield_pct": v["yield_pct"],
                    "efficiency_pct": v["efficiency_pct"],
                    "acceptable_variance_pct": v["acceptable_variance_pct"],
                    "variance_flagged": v["variance_flagged"],
                }
            )

    elif report_type == "wastage":
        b_ids = [b.id for b in batches]
        b_map = {b.id: b for b in batches}
        if b_ids:
            w_rows = db.session.execute(
                select(ProductionWastage)
                .where(
                    ProductionWastage.organization_id == ctx.organization_id,
                    ProductionWastage.batch_id.in_(b_ids),
                )
                .order_by(ProductionWastage.created_at.desc())
            ).scalars().all()
            for w in w_rows:
                b = b_map[w.batch_id]
                pn, _ = prods.get(w.product_id, ("Unknown", ""))
                rows.append(
                    {
                        "id": str(w.id),
                        "batch_number": b.batch_number,
                        "branch_name": branches.get(w.branch_id),
                        "product_name": pn,
                        "wastage_stage": w.wastage_stage,
                        "wastage_kg": str(q4(w.wastage_kg)),
                        "reason": w.reason,
                        "recorded_by": users.get(w.recorded_by),
                        "created_at": w.created_at.isoformat() if w.created_at else None,
                    }
                )

    elif report_type == "quality-control":
        b_ids = [b.id for b in batches]
        b_map = {b.id: b for b in batches}
        if b_ids:
            q_rows = db.session.execute(
                select(ProductionQualityCheck)
                .where(
                    ProductionQualityCheck.organization_id == ctx.organization_id,
                    ProductionQualityCheck.batch_id.in_(b_ids),
                )
                .order_by(ProductionQualityCheck.inspected_at.desc())
            ).scalars().all()
            for q in q_rows:
                b = b_map[q.batch_id]
                pn, _ = prods.get(b.finished_product_id, ("Unknown", ""))
                rows.append(
                    {
                        "inspection_number": q.inspection_number,
                        "batch_number": b.batch_number,
                        "branch_name": branches.get(q.branch_id),
                        "product_name": pn,
                        "round": q.inspection_round,
                        "status": q.status,
                        "moisture_pct": str(q.moisture_pct) if q.moisture_pct is not None else None,
                        "protein_pct": str(q.protein_pct) if q.protein_pct is not None else None,
                        "fat_pct": str(q.fat_pct) if q.fat_pct is not None else None,
                        "fiber_pct": str(q.fiber_pct) if q.fiber_pct is not None else None,
                        "inspector": users.get(q.inspector_id),
                        "approved_by": users.get(q.approved_by) if q.approved_by else None,
                        "inspected_at": q.inspected_at.isoformat() if q.inspected_at else None,
                    }
                )

    elif report_type == "costs":
        if "production.view_costs" not in ctx.permissions:
            return api_error(
                "PERMISSION_DENIED",
                "You do not have permission to view production cost reports.",
                403,
            )
        for b in batches:
            c = compute_batch_costs(b)
            pn, _ = prods.get(b.finished_product_id, ("Unknown", ""))
            rows.append(
                {
                    "batch_id": c["batch_id"],
                    "batch_number": c["batch_number"],
                    "branch_name": branches.get(b.branch_id),
                    "product_name": pn,
                    "status": b.status,
                    "actual_output_kg": str(q4(b.actual_output_kg)),
                    "cost_verified": c["actual_material_cost_verified"],
                    "estimated_material_cost": c["estimated_material_cost"],
                    "actual_material_cost": c["actual_material_cost"],
                    "additional_actual_expenses": c["additional_actual_expenses"],
                    "total_actual_cost": c["total_actual_cost"],
                    "actual_cost_per_kg": c["actual_cost_per_kg"],
                }
            )
    else:
        return api_error("UNKNOWN_REPORT", f"Unknown production report type '{report_type}'.", 404)

    if fmt == "csv":
        return _csv_response(f"production-{report_type}.csv", rows)

    return jsonify({"report_type": report_type, "count": len(rows), "rows": rows}), 200
