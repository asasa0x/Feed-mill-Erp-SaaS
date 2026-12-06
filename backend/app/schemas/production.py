from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictBase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Formula / BOM
# ---------------------------------------------------------------------------
class FormulaItemInput(StrictBase):
    raw_material_id: UUID
    quantity_kg: Decimal | None = Field(default=None, gt=0)
    percentage: Decimal | None = Field(default=None, gt=0, le=100)
    wastage_allowance_pct: Decimal = Field(default=Decimal("0"), ge=0, le=50)
    sort_order: int = Field(default=0, ge=0)
    notes: str | None = Field(default=None, max_length=300)


class CreateFormulaSchema(StrictBase):
    finished_product_id: UUID
    formula_code: str | None = Field(default=None, min_length=2, max_length=60)
    name: str = Field(min_length=2, max_length=160)
    batch_size_kg: Decimal | None = Field(default=None, gt=0)
    status: Literal["draft", "active"] = "draft"
    wastage_allowance_pct: Decimal = Field(default=Decimal("0"), ge=0, le=50)
    acceptable_variance_pct: Decimal = Field(default=Decimal("2.00"), ge=0, le=50)
    requires_qc: bool = False
    notes: str | None = Field(default=None, max_length=1000)
    items: list[FormulaItemInput] = Field(min_length=1)


class UpdateFormulaSchema(StrictBase):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    batch_size_kg: Decimal | None = Field(default=None, gt=0)
    wastage_allowance_pct: Decimal | None = Field(default=None, ge=0, le=50)
    acceptable_variance_pct: Decimal | None = Field(default=None, ge=0, le=50)
    requires_qc: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)
    items: list[FormulaItemInput] | None = Field(default=None, min_length=1)


class NewFormulaVersionSchema(StrictBase):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    batch_size_kg: Decimal | None = Field(default=None, gt=0)
    status: Literal["draft", "active"] = "draft"
    wastage_allowance_pct: Decimal | None = Field(default=None, ge=0, le=50)
    acceptable_variance_pct: Decimal | None = Field(default=None, ge=0, le=50)
    requires_qc: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)
    items: list[FormulaItemInput] | None = Field(default=None, min_length=1)


# ---------------------------------------------------------------------------
# Production Planning & Material Requirements
# ---------------------------------------------------------------------------
class MaterialRequirementPreviewSchema(StrictBase):
    branch_id: UUID
    formula_id: UUID
    planned_quantity_kg: Decimal = Field(gt=0)
    source_warehouse_id: UUID | None = None
    wastage_allowance_pct: Decimal | None = Field(default=None, ge=0, le=50)


class CreatePlanSchema(StrictBase):
    branch_id: UUID
    production_warehouse_id: UUID
    source_warehouse_id: UUID | None = None
    finished_product_id: UUID
    formula_id: UUID
    plan_number: str | None = Field(default=None, min_length=2, max_length=80)
    planned_quantity_kg: Decimal = Field(gt=0)
    wastage_allowance_pct: Decimal | None = Field(default=None, ge=0, le=50)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    scheduled_date: date
    notes: str | None = Field(default=None, max_length=1000)


class UpdatePlanSchema(StrictBase):
    production_warehouse_id: UUID | None = None
    source_warehouse_id: UUID | None = None
    planned_quantity_kg: Decimal | None = Field(default=None, gt=0)
    wastage_allowance_pct: Decimal | None = Field(default=None, ge=0, le=50)
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    scheduled_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)


class CancelReasonSchema(StrictBase):
    reason: str = Field(min_length=2, max_length=400)


# ---------------------------------------------------------------------------
# Production Batches
# ---------------------------------------------------------------------------
class CreateBatchSchema(StrictBase):
    plan_id: UUID | None = None
    branch_id: UUID | None = None
    production_warehouse_id: UUID | None = None
    finished_product_id: UUID | None = None
    formula_id: UUID | None = None
    batch_number: str | None = Field(default=None, min_length=2, max_length=80)
    planned_quantity_kg: Decimal | None = Field(default=None, gt=0)
    acceptable_variance_pct: Decimal | None = Field(default=None, ge=0, le=50)
    requires_qc: bool | None = None
    operator_id: UUID | None = None
    supervisor_id: UUID | None = None
    idempotency_key: str | None = Field(default=None, min_length=2, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)


# ---------------------------------------------------------------------------
# Material Issues, Consumption, Returns & Reversals
# ---------------------------------------------------------------------------
class MaterialLineInput(StrictBase):
    raw_material_id: UUID
    input_unit: Literal["KG", "BAG"] = "KG"
    quantity: Decimal = Field(gt=0)
    packaging_id: UUID | None = None


class CreateMaterialIssueSchema(StrictBase):
    warehouse_id: UUID
    movement_type: Literal["issue", "additional_issue"] = "issue"
    reference_number: str | None = Field(default=None, min_length=2, max_length=80)
    idempotency_key: str | None = Field(default=None, min_length=2, max_length=120)
    reason: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)
    items: list[MaterialLineInput] = Field(min_length=1)


class CreateMaterialReturnSchema(StrictBase):
    warehouse_id: UUID
    reference_number: str | None = Field(default=None, min_length=2, max_length=80)
    idempotency_key: str | None = Field(default=None, min_length=2, max_length=120)
    reason: str = Field(default="Unused material returned from production", min_length=2, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)
    items: list[MaterialLineInput] = Field(min_length=1)


class RecordConsumptionItem(StrictBase):
    raw_material_id: UUID
    actual_consumed_kg: Decimal = Field(ge=0)


class RecordConsumptionSchema(StrictBase):
    items: list[RecordConsumptionItem] = Field(min_length=1)
    notes: str | None = Field(default=None, max_length=500)


class ReverseMaterialIssueSchema(StrictBase):
    reason: str = Field(min_length=3, max_length=300)


# ---------------------------------------------------------------------------
# Production Output & Wastage
# ---------------------------------------------------------------------------
class RecordOutputSchema(StrictBase):
    warehouse_id: UUID | None = None
    reference_number: str | None = Field(default=None, min_length=2, max_length=80)
    idempotency_key: str | None = Field(default=None, min_length=2, max_length=120)
    input_unit: Literal["KG", "BAG"] = "BAG"
    quantity: Decimal = Field(default=Decimal("0"), ge=0)
    packaging_id: UUID | None = None
    loose_kg: Decimal = Field(default=Decimal("0"), ge=0)
    rejected_quantity_kg: Decimal = Field(default=Decimal("0"), ge=0)
    is_partial: bool = False
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("quantity", "loose_kg", "rejected_quantity_kg")
    @classmethod
    def check_non_negative(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("Quantity cannot be negative.")
        return v


class RecordWastageSchema(StrictBase):
    product_id: UUID
    wastage_stage: Literal["raw_material", "processing", "packaging", "output_reject"]
    wastage_kg: Decimal = Field(gt=0)
    reason: str = Field(min_length=2, max_length=160)
    notes: str | None = Field(default=None, max_length=500)


# ---------------------------------------------------------------------------
# Quality Control (QC)
# ---------------------------------------------------------------------------
class CreateQualityParamSchema(StrictBase):
    finished_product_id: UUID
    parameter_code: str = Field(min_length=2, max_length=40)
    parameter_name: str = Field(min_length=2, max_length=120)
    unit: str = Field(default="%", min_length=1, max_length=24)
    min_value: Decimal | None = None
    max_value: Decimal | None = None
    is_mandatory: bool = True


class CreateQualityCheckSchema(StrictBase):
    inspection_number: str | None = Field(default=None, min_length=2, max_length=80)
    moisture_pct: Decimal | None = Field(default=None, ge=0, le=100)
    protein_pct: Decimal | None = Field(default=None, ge=0, le=100)
    fat_pct: Decimal | None = Field(default=None, ge=0, le=100)
    fiber_pct: Decimal | None = Field(default=None, ge=0, le=100)
    custom_parameters: dict[str, Decimal | str] = Field(default_factory=dict)
    attachments: list[dict[str, str]] = Field(default_factory=list)
    remarks: str | None = Field(default=None, max_length=1000)


class QualityDecisionSchema(StrictBase):
    decision: Literal["passed", "failed"]
    remarks: str | None = Field(default=None, max_length=1000)


# ---------------------------------------------------------------------------
# Production Costs
# ---------------------------------------------------------------------------
class AddProductionExpenseSchema(StrictBase):
    cost_type: Literal["labor", "electricity", "packaging_expense", "overhead", "other"]
    description: str = Field(min_length=2, max_length=200)
    amount: Decimal = Field(gt=0)
    is_estimated: bool = False
