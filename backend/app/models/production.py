from __future__ import annotations

from decimal import Decimal
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.extensions import db
from app.models.entities import TimestampMixin, utcnow
from app.models.inventory import dec_str


class ProductionFormula(TimestampMixin, db.Model):
    __tablename__ = "production_formulas"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    finished_product_id = Column(UUID(as_uuid=True), nullable=False)
    formula_code = Column(String(60), nullable=False)
    name = Column(String(160), nullable=False)
    version_number = Column(Integer, nullable=False, default=1)
    parent_formula_id = Column(UUID(as_uuid=True), nullable=True)
    batch_size_kg = Column(Numeric(18, 4), nullable=False)
    status = Column(String(24), nullable=False, default="draft")
    wastage_allowance_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    acceptable_variance_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("2.00"))
    requires_qc = Column(Boolean, nullable=False, default=False)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    approved_by = Column(UUID(as_uuid=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(
        self,
        *,
        items: list[dict] | None = None,
        finished_product_name: str | None = None,
        finished_product_sku: str | None = None,
        created_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "finished_product_id": str(self.finished_product_id),
            "formula_code": self.formula_code,
            "name": self.name,
            "version_number": self.version_number,
            "parent_formula_id": str(self.parent_formula_id) if self.parent_formula_id else None,
            "batch_size_kg": dec_str(self.batch_size_kg),
            "status": self.status,
            "wastage_allowance_pct": dec_str(self.wastage_allowance_pct),
            "acceptable_variance_pct": dec_str(self.acceptable_variance_pct),
            "requires_qc": self.requires_qc,
            "notes": self.notes,
            "created_by": str(self.created_by),
            "approved_by": str(self.approved_by) if self.approved_by else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if items is not None:
            data["items"] = items
        if finished_product_name is not None:
            data["finished_product_name"] = finished_product_name
        if finished_product_sku is not None:
            data["finished_product_sku"] = finished_product_sku
        if created_by_name is not None:
            data["created_by_name"] = created_by_name
        return data


class ProductionFormulaItem(TimestampMixin, db.Model):
    __tablename__ = "production_formula_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    formula_id = Column(UUID(as_uuid=True), nullable=False)
    raw_material_id = Column(UUID(as_uuid=True), nullable=False)
    quantity_kg = Column(Numeric(18, 4), nullable=False)
    percentage = Column(Numeric(8, 4), nullable=False)
    wastage_allowance_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    sort_order = Column(Integer, nullable=False, default=0)
    notes = Column(Text, nullable=True)

    def to_dict(
        self,
        *,
        raw_material_name: str | None = None,
        raw_material_sku: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "formula_id": str(self.formula_id),
            "raw_material_id": str(self.raw_material_id),
            "quantity_kg": dec_str(self.quantity_kg),
            "percentage": dec_str(self.percentage),
            "wastage_allowance_pct": dec_str(self.wastage_allowance_pct),
            "sort_order": self.sort_order,
            "notes": self.notes,
        }
        if raw_material_name is not None:
            data["raw_material_name"] = raw_material_name
        if raw_material_sku is not None:
            data["raw_material_sku"] = raw_material_sku
        return data


class ProductionPlan(TimestampMixin, db.Model):
    __tablename__ = "production_plans"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    production_warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    source_warehouse_id = Column(UUID(as_uuid=True), nullable=True)
    finished_product_id = Column(UUID(as_uuid=True), nullable=False)
    formula_id = Column(UUID(as_uuid=True), nullable=False)
    formula_version_snapshot = Column(Integer, nullable=False)
    formula_snapshot_json = Column(JSONB, nullable=False)
    plan_number = Column(String(80), nullable=False)
    planned_quantity_kg = Column(Numeric(18, 4), nullable=False)
    expected_output_kg = Column(Numeric(18, 4), nullable=False)
    wastage_allowance_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    priority = Column(String(16), nullable=False, default="normal")
    scheduled_date = Column(Date, nullable=False)
    status = Column(String(24), nullable=False, default="planned")
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    approved_by = Column(UUID(as_uuid=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_by = Column(UUID(as_uuid=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancel_reason = Column(Text, nullable=True)

    def to_dict(
        self,
        *,
        items: list[dict] | None = None,
        branch_name: str | None = None,
        production_warehouse_name: str | None = None,
        source_warehouse_name: str | None = None,
        finished_product_name: str | None = None,
        finished_product_sku: str | None = None,
        formula_code: str | None = None,
        formula_name: str | None = None,
        created_by_name: str | None = None,
        approved_by_name: str | None = None,
        has_shortage: bool | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "production_warehouse_id": str(self.production_warehouse_id),
            "source_warehouse_id": str(self.source_warehouse_id) if self.source_warehouse_id else None,
            "finished_product_id": str(self.finished_product_id),
            "formula_id": str(self.formula_id),
            "formula_version_snapshot": self.formula_version_snapshot,
            "formula_snapshot": self.formula_snapshot_json,
            "plan_number": self.plan_number,
            "planned_quantity_kg": dec_str(self.planned_quantity_kg),
            "expected_output_kg": dec_str(self.expected_output_kg),
            "wastage_allowance_pct": dec_str(self.wastage_allowance_pct),
            "priority": self.priority,
            "scheduled_date": self.scheduled_date.isoformat() if self.scheduled_date else None,
            "status": self.status,
            "notes": self.notes,
            "created_by": str(self.created_by),
            "approved_by": str(self.approved_by) if self.approved_by else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "cancelled_by": str(self.cancelled_by) if self.cancelled_by else None,
            "cancelled_at": self.cancelled_at.isoformat() if self.cancelled_at else None,
            "cancel_reason": self.cancel_reason,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if items is not None:
            data["items"] = items
        if branch_name is not None:
            data["branch_name"] = branch_name
        if production_warehouse_name is not None:
            data["production_warehouse_name"] = production_warehouse_name
        if source_warehouse_name is not None:
            data["source_warehouse_name"] = source_warehouse_name
        if finished_product_name is not None:
            data["finished_product_name"] = finished_product_name
        if finished_product_sku is not None:
            data["finished_product_sku"] = finished_product_sku
        if formula_code is not None:
            data["formula_code"] = formula_code
        if formula_name is not None:
            data["formula_name"] = formula_name
        if created_by_name is not None:
            data["created_by_name"] = created_by_name
        if approved_by_name is not None:
            data["approved_by_name"] = approved_by_name
        if has_shortage is not None:
            data["has_shortage"] = has_shortage
        return data


class ProductionPlanItem(TimestampMixin, db.Model):
    __tablename__ = "production_plan_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    plan_id = Column(UUID(as_uuid=True), nullable=False)
    raw_material_id = Column(UUID(as_uuid=True), nullable=False)
    source_warehouse_id = Column(UUID(as_uuid=True), nullable=True)
    formula_percentage = Column(Numeric(8, 4), nullable=False)
    required_kg = Column(Numeric(18, 4), nullable=False)
    wastage_allowance_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total_required_kg = Column(Numeric(18, 4), nullable=False)

    def to_dict(
        self,
        *,
        raw_material_name: str | None = None,
        raw_material_sku: str | None = None,
        available_kg: Decimal | None = None,
        shortage_kg: Decimal | None = None,
        source_warehouse_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "plan_id": str(self.plan_id),
            "raw_material_id": str(self.raw_material_id),
            "source_warehouse_id": str(self.source_warehouse_id) if self.source_warehouse_id else None,
            "formula_percentage": dec_str(self.formula_percentage),
            "required_kg": dec_str(self.required_kg),
            "wastage_allowance_kg": dec_str(self.wastage_allowance_kg),
            "total_required_kg": dec_str(self.total_required_kg),
        }
        if raw_material_name is not None:
            data["raw_material_name"] = raw_material_name
        if raw_material_sku is not None:
            data["raw_material_sku"] = raw_material_sku
        if available_kg is not None:
            data["available_kg"] = dec_str(available_kg)
        if shortage_kg is not None:
            data["shortage_kg"] = dec_str(shortage_kg)
            data["is_short"] = shortage_kg > Decimal("0")
        if source_warehouse_name is not None:
            data["source_warehouse_name"] = source_warehouse_name
        return data


class ProductionBatch(TimestampMixin, db.Model):
    __tablename__ = "production_batches"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    production_warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    plan_id = Column(UUID(as_uuid=True), nullable=True)
    finished_product_id = Column(UUID(as_uuid=True), nullable=False)
    formula_id = Column(UUID(as_uuid=True), nullable=False)
    formula_version_snapshot = Column(Integer, nullable=False)
    formula_snapshot_json = Column(JSONB, nullable=False)
    batch_number = Column(String(80), nullable=False)
    planned_quantity_kg = Column(Numeric(18, 4), nullable=False)
    actual_output_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    rejected_output_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total_issued_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total_returned_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total_consumed_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total_wastage_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    acceptable_variance_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("2.00"))
    variance_flagged = Column(Boolean, nullable=False, default=False)
    requires_qc = Column(Boolean, nullable=False, default=False)
    qc_status = Column(String(24), nullable=False, default="not_required")
    status = Column(String(24), nullable=False, default="draft")
    operator_id = Column(UUID(as_uuid=True), nullable=True)
    supervisor_id = Column(UUID(as_uuid=True), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    paused_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancel_reason = Column(Text, nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    approved_by = Column(UUID(as_uuid=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(
        self,
        *,
        branch_name: str | None = None,
        production_warehouse_name: str | None = None,
        finished_product_name: str | None = None,
        finished_product_sku: str | None = None,
        plan_number: str | None = None,
        operator_name: str | None = None,
        supervisor_name: str | None = None,
        created_by_name: str | None = None,
    ) -> dict:
        planned = Decimal(self.planned_quantity_kg or 0)
        actual = Decimal(self.actual_output_kg or 0)
        net_input = Decimal(self.total_consumed_kg or 0)
        if net_input <= 0:
            net_input = max(Decimal("0"), Decimal(self.total_issued_kg or 0) - Decimal(self.total_returned_kg or 0))
        yield_pct = (
            ((actual / net_input) * Decimal("100")).quantize(Decimal("0.01"))
            if net_input > 0 and actual > 0
            else None
        )
        efficiency_pct = (
            ((actual / planned) * Decimal("100")).quantize(Decimal("0.01"))
            if planned > 0 and actual > 0
            else None
        )
        output_variance_kg = (actual - planned).quantize(Decimal("0.0001"))

        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "production_warehouse_id": str(self.production_warehouse_id),
            "plan_id": str(self.plan_id) if self.plan_id else None,
            "finished_product_id": str(self.finished_product_id),
            "formula_id": str(self.formula_id),
            "formula_version_snapshot": self.formula_version_snapshot,
            "formula_snapshot": self.formula_snapshot_json,
            "batch_number": self.batch_number,
            "planned_quantity_kg": dec_str(self.planned_quantity_kg),
            "actual_output_kg": dec_str(self.actual_output_kg),
            "rejected_output_kg": dec_str(self.rejected_output_kg),
            "total_issued_kg": dec_str(self.total_issued_kg),
            "total_returned_kg": dec_str(self.total_returned_kg),
            "total_consumed_kg": dec_str(self.total_consumed_kg),
            "total_wastage_kg": dec_str(self.total_wastage_kg),
            "output_variance_kg": dec_str(output_variance_kg),
            "yield_pct": dec_str(yield_pct),
            "efficiency_pct": dec_str(efficiency_pct),
            "acceptable_variance_pct": dec_str(self.acceptable_variance_pct),
            "variance_flagged": self.variance_flagged,
            "requires_qc": self.requires_qc,
            "qc_status": self.qc_status,
            "status": self.status,
            "operator_id": str(self.operator_id) if self.operator_id else None,
            "supervisor_id": str(self.supervisor_id) if self.supervisor_id else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "paused_at": self.paused_at.isoformat() if self.paused_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "cancelled_at": self.cancelled_at.isoformat() if self.cancelled_at else None,
            "cancel_reason": self.cancel_reason,
            "notes": self.notes,
            "created_by": str(self.created_by),
            "approved_by": str(self.approved_by) if self.approved_by else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if branch_name is not None:
            data["branch_name"] = branch_name
        if production_warehouse_name is not None:
            data["production_warehouse_name"] = production_warehouse_name
        if finished_product_name is not None:
            data["finished_product_name"] = finished_product_name
        if finished_product_sku is not None:
            data["finished_product_sku"] = finished_product_sku
        if plan_number is not None:
            data["plan_number"] = plan_number
        if operator_name is not None:
            data["operator_name"] = operator_name
        if supervisor_name is not None:
            data["supervisor_name"] = supervisor_name
        if created_by_name is not None:
            data["created_by_name"] = created_by_name
        return data


class ProductionMaterialIssue(TimestampMixin, db.Model):
    __tablename__ = "production_material_issues"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    batch_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    movement_type = Column(String(24), nullable=False)
    reference_number = Column(String(80), nullable=False)
    idempotency_key = Column(String(120), nullable=True)
    stock_transaction_id = Column(UUID(as_uuid=True), nullable=False)
    reversed_issue_id = Column(UUID(as_uuid=True), nullable=True)
    is_reversed = Column(Boolean, nullable=False, default=False)
    status = Column(String(24), nullable=False, default="posted")
    reason = Column(String(200), nullable=True)
    notes = Column(Text, nullable=True)
    authorized_by = Column(UUID(as_uuid=True), nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(
        self,
        *,
        items: list[dict] | None = None,
        batch_number: str | None = None,
        warehouse_name: str | None = None,
        created_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "batch_id": str(self.batch_id),
            "warehouse_id": str(self.warehouse_id),
            "movement_type": self.movement_type,
            "reference_number": self.reference_number,
            "stock_transaction_id": str(self.stock_transaction_id),
            "reversed_issue_id": str(self.reversed_issue_id) if self.reversed_issue_id else None,
            "is_reversed": self.is_reversed,
            "status": self.status,
            "reason": self.reason,
            "notes": self.notes,
            "authorized_by": str(self.authorized_by) if self.authorized_by else None,
            "created_by": str(self.created_by),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if items is not None:
            data["items"] = items
        if batch_number is not None:
            data["batch_number"] = batch_number
        if warehouse_name is not None:
            data["warehouse_name"] = warehouse_name
        if created_by_name is not None:
            data["created_by_name"] = created_by_name
        return data


class ProductionMaterialIssueItem(TimestampMixin, db.Model):
    __tablename__ = "production_material_issue_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    issue_id = Column(UUID(as_uuid=True), nullable=False)
    batch_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    raw_material_id = Column(UUID(as_uuid=True), nullable=False)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    quantity_kg = Column(Numeric(18, 4), nullable=False)
    actual_consumed_kg = Column(Numeric(18, 4), nullable=True)
    unit_cost_per_kg_snapshot = Column(Numeric(18, 4), nullable=True)
    total_cost_snapshot = Column(Numeric(18, 4), nullable=True)

    def to_dict(
        self,
        *,
        raw_material_name: str | None = None,
        raw_material_sku: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "issue_id": str(self.issue_id),
            "batch_id": str(self.batch_id),
            "warehouse_id": str(self.warehouse_id),
            "raw_material_id": str(self.raw_material_id),
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "quantity_kg": dec_str(self.quantity_kg),
            "actual_consumed_kg": dec_str(self.actual_consumed_kg),
            "unit_cost_per_kg_snapshot": dec_str(self.unit_cost_per_kg_snapshot),
            "total_cost_snapshot": dec_str(self.total_cost_snapshot),
        }
        if raw_material_name is not None:
            data["raw_material_name"] = raw_material_name
        if raw_material_sku is not None:
            data["raw_material_sku"] = raw_material_sku
        return data


class ProductionOutput(TimestampMixin, db.Model):
    __tablename__ = "production_outputs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    batch_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    finished_product_id = Column(UUID(as_uuid=True), nullable=False)
    reference_number = Column(String(80), nullable=False)
    idempotency_key = Column(String(120), nullable=True)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    good_quantity_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    loose_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    rejected_quantity_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    is_partial = Column(Boolean, nullable=False, default=False)
    stock_transaction_id = Column(UUID(as_uuid=True), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(
        self,
        *,
        batch_number: str | None = None,
        warehouse_name: str | None = None,
        finished_product_name: str | None = None,
        created_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "batch_id": str(self.batch_id),
            "warehouse_id": str(self.warehouse_id),
            "finished_product_id": str(self.finished_product_id),
            "reference_number": self.reference_number,
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "good_quantity_kg": dec_str(self.good_quantity_kg),
            "loose_kg": dec_str(self.loose_kg),
            "rejected_quantity_kg": dec_str(self.rejected_quantity_kg),
            "is_partial": self.is_partial,
            "stock_transaction_id": str(self.stock_transaction_id) if self.stock_transaction_id else None,
            "notes": self.notes,
            "created_by": str(self.created_by),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if batch_number is not None:
            data["batch_number"] = batch_number
        if warehouse_name is not None:
            data["warehouse_name"] = warehouse_name
        if finished_product_name is not None:
            data["finished_product_name"] = finished_product_name
        if created_by_name is not None:
            data["created_by_name"] = created_by_name
        return data


class ProductionWastage(TimestampMixin, db.Model):
    __tablename__ = "production_wastage"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    batch_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    wastage_stage = Column(String(32), nullable=False)
    wastage_kg = Column(Numeric(18, 4), nullable=False)
    reason = Column(String(160), nullable=False)
    notes = Column(Text, nullable=True)
    recorded_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(
        self,
        *,
        batch_number: str | None = None,
        product_name: str | None = None,
        recorded_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "batch_id": str(self.batch_id),
            "product_id": str(self.product_id),
            "wastage_stage": self.wastage_stage,
            "wastage_kg": dec_str(self.wastage_kg),
            "reason": self.reason,
            "notes": self.notes,
            "recorded_by": str(self.recorded_by),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if batch_number is not None:
            data["batch_number"] = batch_number
        if product_name is not None:
            data["product_name"] = product_name
        if recorded_by_name is not None:
            data["recorded_by_name"] = recorded_by_name
        return data


class ProductionQualityParameter(TimestampMixin, db.Model):
    __tablename__ = "production_quality_parameters"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    finished_product_id = Column(UUID(as_uuid=True), nullable=False)
    parameter_code = Column(String(40), nullable=False)
    parameter_name = Column(String(120), nullable=False)
    unit = Column(String(24), nullable=False, default="%")
    min_value = Column(Numeric(12, 4), nullable=True)
    max_value = Column(Numeric(12, 4), nullable=True)
    is_mandatory = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(self, *, finished_product_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "finished_product_id": str(self.finished_product_id),
            "parameter_code": self.parameter_code,
            "parameter_name": self.parameter_name,
            "unit": self.unit,
            "min_value": dec_str(self.min_value),
            "max_value": dec_str(self.max_value),
            "is_mandatory": self.is_mandatory,
            "is_active": self.is_active,
        }
        if finished_product_name is not None:
            data["finished_product_name"] = finished_product_name
        return data


class ProductionQualityCheck(TimestampMixin, db.Model):
    __tablename__ = "production_quality_checks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    batch_id = Column(UUID(as_uuid=True), nullable=False)
    inspection_number = Column(String(80), nullable=False)
    inspection_round = Column(Integer, nullable=False, default=1)
    status = Column(String(24), nullable=False, default="pending")
    moisture_pct = Column(Numeric(6, 2), nullable=True)
    protein_pct = Column(Numeric(6, 2), nullable=True)
    fat_pct = Column(Numeric(6, 2), nullable=True)
    fiber_pct = Column(Numeric(6, 2), nullable=True)
    custom_parameters_json = Column(JSONB, nullable=False, default=dict)
    attachments_json = Column(JSONB, nullable=False, default=list)
    remarks = Column(Text, nullable=True)
    inspector_id = Column(UUID(as_uuid=True), nullable=False)
    inspected_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    approved_by = Column(UUID(as_uuid=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    is_latest = Column(Boolean, nullable=False, default=True)

    def to_dict(
        self,
        *,
        batch_number: str | None = None,
        finished_product_name: str | None = None,
        inspector_name: str | None = None,
        approved_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "batch_id": str(self.batch_id),
            "inspection_number": self.inspection_number,
            "inspection_round": self.inspection_round,
            "status": self.status,
            "moisture_pct": dec_str(self.moisture_pct),
            "protein_pct": dec_str(self.protein_pct),
            "fat_pct": dec_str(self.fat_pct),
            "fiber_pct": dec_str(self.fiber_pct),
            "custom_parameters": self.custom_parameters_json or {},
            "attachments": self.attachments_json or [],
            "remarks": self.remarks,
            "inspector_id": str(self.inspector_id),
            "inspected_at": self.inspected_at.isoformat() if self.inspected_at else None,
            "approved_by": str(self.approved_by) if self.approved_by else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "is_latest": self.is_latest,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if batch_number is not None:
            data["batch_number"] = batch_number
        if finished_product_name is not None:
            data["finished_product_name"] = finished_product_name
        if inspector_name is not None:
            data["inspector_name"] = inspector_name
        if approved_by_name is not None:
            data["approved_by_name"] = approved_by_name
        return data


class ProductionCostRecord(TimestampMixin, db.Model):
    __tablename__ = "production_cost_records"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    batch_id = Column(UUID(as_uuid=True), nullable=False)
    cost_type = Column(String(32), nullable=False)
    description = Column(String(200), nullable=False)
    amount = Column(Numeric(18, 4), nullable=False)
    is_verified_cost = Column(Boolean, nullable=False, default=True)
    is_estimated = Column(Boolean, nullable=False, default=False)
    cost_snapshot_json = Column(JSONB, nullable=False, default=dict)
    recorded_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, recorded_by_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "batch_id": str(self.batch_id),
            "cost_type": self.cost_type,
            "description": self.description,
            "amount": dec_str(self.amount),
            "is_verified_cost": self.is_verified_cost,
            "is_estimated": self.is_estimated,
            "cost_snapshot": self.cost_snapshot_json or {},
            "recorded_by": str(self.recorded_by),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if recorded_by_name is not None:
            data["recorded_by_name"] = recorded_by_name
        return data


class ProductionAuditLog(db.Model):
    __tablename__ = "production_audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=True)
    batch_id = Column(UUID(as_uuid=True), nullable=True)
    entity_type = Column(String(48), nullable=False)
    entity_id = Column(UUID(as_uuid=True), nullable=False)
    action = Column(String(64), nullable=False)
    actor_user_id = Column(UUID(as_uuid=True), nullable=False)
    details_json = Column(JSONB, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    def to_dict(self, *, actor_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id) if self.branch_id else None,
            "batch_id": str(self.batch_id) if self.batch_id else None,
            "entity_type": self.entity_type,
            "entity_id": str(self.entity_id),
            "action": self.action,
            "actor_user_id": str(self.actor_user_id),
            "details": self.details_json or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if actor_name is not None:
            data["actor_name"] = actor_name
        return data
