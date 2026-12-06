from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.security.sanitize import sanitize_code, sanitize_text


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- Categories ---
class CreateCategorySchema(StrictModel):
    name: str = Field(min_length=2, max_length=140)
    code: str = Field(min_length=2, max_length=40)
    product_type: str = Field(pattern="^(raw_material|finished_product)$")
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name", "description", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("code", mode="before")
    @classmethod
    def _clean_code(cls, v: Any) -> str:
        c = sanitize_code(str(v or ""))
        if len(c) < 2:
            raise ValueError("Category code must have at least 2 alphanumeric characters.")
        return c


class UpdateCategorySchema(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    code: str | None = Field(default=None, min_length=2, max_length=40)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None

    @field_validator("name", "description", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("code", mode="before")
    @classmethod
    def _clean_code(cls, v: Any) -> str | None:
        if v is None:
            return None
        c = sanitize_code(str(v))
        if len(c) < 2:
            raise ValueError("Category code must have at least 2 alphanumeric characters.")
        return c


# --- Units ---
class CreateUnitSchema(StrictModel):
    code: str = Field(min_length=1, max_length=24)
    name: str = Field(min_length=2, max_length=80)
    unit_type: str = Field(pattern="^(weight|package)$")
    base_factor_kg: Decimal | None = Field(default=None, gt=0)

    @field_validator("name", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("code", mode="before")
    @classmethod
    def _clean_code(cls, v: Any) -> str:
        return sanitize_code(str(v or ""))[:24]


# --- Packaging ---
class PackagingInputSchema(StrictModel):
    label: str = Field(min_length=2, max_length=80)
    kg_per_bag: Decimal = Field(gt=0, le=Decimal("2000"))
    is_default: bool = False

    @field_validator("label", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v


class UpdatePackagingSchema(StrictModel):
    label: str | None = Field(default=None, min_length=2, max_length=80)
    kg_per_bag: Decimal | None = Field(default=None, gt=0, le=Decimal("2000"))
    is_default: bool | None = None
    is_active: bool | None = None

    @field_validator("label", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v


# --- Products (Raw Materials & Finished Products) ---
class CreateProductSchema(StrictModel):
    category_id: UUID
    product_type: str = Field(pattern="^(raw_material|finished_product)$")
    sku: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=1000)
    feed_type: str | None = Field(default=None, max_length=80)
    default_unit_code: str = Field(default="KG", pattern="^(KG|BAG)$")
    default_bag_weight_kg: Decimal | None = Field(default=None, gt=0, le=Decimal("2000"))
    min_stock_kg: Decimal = Field(default=Decimal("0"), ge=0)
    max_stock_kg: Decimal | None = Field(default=None, ge=0)
    reorder_level_kg: Decimal = Field(default=Decimal("0"), ge=0)
    allow_loose_kg: bool = True
    packagings: list[PackagingInputSchema] = Field(default_factory=list)

    @field_validator("name", "description", "feed_type", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("sku", mode="before")
    @classmethod
    def _clean_sku(cls, v: Any) -> str | None:
        if v is None or str(v).strip() == "":
            return None
        return sanitize_code(str(v))[:64]

    @model_validator(mode="after")
    def _check_bounds(self):
        if self.max_stock_kg is not None and self.max_stock_kg < self.min_stock_kg:
            raise ValueError("max_stock_kg must be greater than or equal to min_stock_kg.")
        if self.default_unit_code == "BAG" and self.default_bag_weight_kg is None and not self.packagings:
            raise ValueError(
                "A bag weight or packaging configuration is required when default_unit_code is BAG."
            )
        return self


class UpdateProductSchema(StrictModel):
    category_id: UUID | None = None
    sku: str | None = Field(default=None, min_length=2, max_length=64)
    name: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=1000)
    feed_type: str | None = Field(default=None, max_length=80)
    default_unit_code: str | None = Field(default=None, pattern="^(KG|BAG)$")
    default_bag_weight_kg: Decimal | None = Field(default=None, gt=0, le=Decimal("2000"))
    min_stock_kg: Decimal | None = Field(default=None, ge=0)
    max_stock_kg: Decimal | None = Field(default=None, ge=0)
    reorder_level_kg: Decimal | None = Field(default=None, ge=0)
    allow_loose_kg: bool | None = None
    is_active: bool | None = None

    @field_validator("name", "description", "feed_type", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("sku", mode="before")
    @classmethod
    def _clean_sku(cls, v: Any) -> str | None:
        if v is None:
            return None
        return sanitize_code(str(v))[:64]


# --- Warehouses ---
class CreateWarehouseSchema(StrictModel):
    branch_id: UUID
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    warehouse_type: str = Field(
        default="raw_material",
        pattern="^(raw_material|finished_feed|packaging|general|quarantine)$",
    )
    capacity_kg: Decimal | None = Field(default=None, gt=0)
    address: str | None = Field(default=None, max_length=500)

    @field_validator("name", "address", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("code", mode="before")
    @classmethod
    def _clean_code(cls, v: Any) -> str:
        c = sanitize_code(str(v or ""))
        if len(c) < 2:
            raise ValueError("Warehouse code must have at least 2 alphanumeric characters.")
        return c


class UpdateWarehouseSchema(StrictModel):
    branch_id: UUID | None = None
    code: str | None = Field(default=None, min_length=2, max_length=40)
    name: str | None = Field(default=None, min_length=2, max_length=160)
    warehouse_type: str | None = Field(
        default=None,
        pattern="^(raw_material|finished_feed|packaging|general|quarantine)$",
    )
    capacity_kg: Decimal | None = Field(default=None, gt=0)
    address: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None

    @field_validator("name", "address", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("code", mode="before")
    @classmethod
    def _clean_code(cls, v: Any) -> str | None:
        if v is None:
            return None
        return sanitize_code(str(v))


# --- Unit Conversion Calculator ---
class ConvertUnitsSchema(StrictModel):
    product_id: UUID | None = None
    packaging_id: UUID | None = None
    kg_per_bag: Decimal | None = Field(default=None, gt=0, le=Decimal("2000"))
    direction: str = Field(pattern="^(bags_to_kg|kg_to_bags)$")
    quantity: Decimal = Field(gt=0)


# --- Opening Stock ---
class CreateOpeningStockSchema(StrictModel):
    branch_id: UUID
    warehouse_id: UUID
    product_id: UUID
    input_unit: str = Field(pattern="^(KG|BAG)$")
    quantity: Decimal = Field(gt=0)
    packaging_id: UUID | None = None
    opening_date: date
    reference_number: str = Field(min_length=2, max_length=80)
    unit_cost_per_kg: Decimal | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("reference_number", "notes", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v


# --- Stock In / Stock Out ---
class StockLineItemSchema(StrictModel):
    product_id: UUID
    input_unit: str = Field(pattern="^(KG|BAG)$")
    quantity: Decimal = Field(gt=0)
    packaging_id: UUID | None = None
    unit_cost_per_kg: Decimal | None = Field(default=None, ge=0)


class CreateStockTransactionSchema(StrictModel):
    branch_id: UUID
    warehouse_id: UUID
    reference_number: str = Field(min_length=2, max_length=80)
    transaction_date: datetime | None = None
    status: str = Field(default="posted", pattern="^(draft|posted)$")
    idempotency_key: str | None = Field(default=None, max_length=120)
    supplier_reference: str | None = Field(default=None, max_length=160)
    reason: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)
    items: list[StockLineItemSchema] = Field(min_length=1, max_length=100)

    @field_validator("reference_number", "supplier_reference", "reason", "notes", "idempotency_key", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v


# --- Stock Adjustments ---
class CreateAdjustmentSchema(StrictModel):
    branch_id: UUID
    warehouse_id: UUID
    product_id: UUID
    reference_number: str = Field(min_length=2, max_length=80)
    adjustment_type: str = Field(pattern="^(increase|decrease)$")
    reason: str = Field(
        pattern="^(physical_correction|damaged_goods|expired_products|wastage|counting_difference|other_authorized)$"
    )
    input_unit: str = Field(pattern="^(KG|BAG)$")
    quantity: Decimal = Field(gt=0)
    packaging_id: UUID | None = None
    require_approval: bool = False
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("reference_number", "notes", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v


class ReverseAdjustmentSchema(StrictModel):
    reason: str = Field(min_length=3, max_length=300)

    @field_validator("reason", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v


# --- Stock Transfers ---
class TransferItemInputSchema(StrictModel):
    product_id: UUID
    input_unit: str = Field(pattern="^(KG|BAG)$")
    quantity: Decimal = Field(gt=0)
    packaging_id: UUID | None = None


class CreateTransferSchema(StrictModel):
    source_branch_id: UUID
    source_warehouse_id: UUID
    destination_branch_id: UUID
    destination_warehouse_id: UUID
    transfer_reference: str = Field(min_length=2, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)
    items: list[TransferItemInputSchema] = Field(min_length=1, max_length=100)

    @field_validator("transfer_reference", "notes", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @model_validator(mode="after")
    def _check_diff(self):
        if self.source_warehouse_id == self.destination_warehouse_id:
            raise ValueError("Source and destination warehouses must be different.")
        return self


class ReceiveTransferItemSchema(StrictModel):
    transfer_item_id: UUID
    received_quantity: Decimal = Field(ge=0)
    damaged_kg: Decimal = Field(default=Decimal("0"), ge=0)
    shortage_kg: Decimal = Field(default=Decimal("0"), ge=0)


class ReceiveTransferSchema(StrictModel):
    items: list[ReceiveTransferItemSchema] = Field(min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v
