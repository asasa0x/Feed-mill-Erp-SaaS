from __future__ import annotations

from decimal import Decimal
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.extensions import db
from app.models.entities import TimestampMixin, utcnow


def dec_str(val: Decimal | None) -> str | None:
    if val is None:
        return None
    d = Decimal(val).quantize(Decimal("0.0001"))
    # Keep clean human-readable decimal string (e.g. "1000.00" or "25.5")
    normalized = format(d.normalize(), "f")
    if "." not in normalized:
        return normalized
    return normalized.rstrip("0").rstrip(".")


def dec_num(val: Decimal | None) -> float | None:
    if val is None:
        return None
    return float(Decimal(val).quantize(Decimal("0.0001")))


class ProductCategory(TimestampMixin, db.Model):
    __tablename__ = "product_categories"
    __table_args__ = (
        CheckConstraint(
            "product_type IN ('raw_material', 'finished_product')",
            name="ck_product_categories_type",
        ),
        UniqueConstraint("organization_id", "id", name="uq_product_categories_org_id"),
        UniqueConstraint("organization_id", "code", name="uq_product_categories_org_code"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    name = Column(String(140), nullable=False)
    code = Column(String(40), nullable=False)
    product_type = Column(String(24), nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(self, product_count: int | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "name": self.name,
            "code": self.code,
            "product_type": self.product_type,
            "description": self.description,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if product_count is not None:
            data["product_count"] = product_count
        return data


class ProductUnit(TimestampMixin, db.Model):
    __tablename__ = "product_units"
    __table_args__ = (
        CheckConstraint("unit_type IN ('weight', 'package')", name="ck_product_units_type"),
        UniqueConstraint("organization_id", "id", name="uq_product_units_org_id"),
        UniqueConstraint("organization_id", "code", name="uq_product_units_org_code"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    code = Column(String(24), nullable=False)
    name = Column(String(80), nullable=False)
    unit_type = Column(String(24), nullable=False)
    base_factor_kg = Column(Numeric(18, 4), nullable=True)
    is_system = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "code": self.code,
            "name": self.name,
            "unit_type": self.unit_type,
            "base_factor_kg": dec_str(self.base_factor_kg),
            "is_system": self.is_system,
            "is_active": self.is_active,
        }


class InventoryProduct(TimestampMixin, db.Model):
    __tablename__ = "inventory_products"
    __table_args__ = (
        CheckConstraint(
            "product_type IN ('raw_material', 'finished_product')",
            name="ck_inv_products_type",
        ),
        CheckConstraint("default_unit_code IN ('KG', 'BAG')", name="ck_inv_products_unit"),
        ForeignKeyConstraint(
            ["organization_id", "category_id"],
            ["product_categories.organization_id", "product_categories.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "default_unit_id"],
            ["product_units.organization_id", "product_units.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("organization_id", "id", name="uq_inv_products_org_id"),
        UniqueConstraint("organization_id", "sku", name="uq_inv_products_org_sku"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    category_id = Column(UUID(as_uuid=True), nullable=False)
    default_unit_id = Column(UUID(as_uuid=True), nullable=True)
    product_type = Column(String(24), nullable=False)
    sku = Column(String(64), nullable=False)
    name = Column(String(180), nullable=False)
    description = Column(Text, nullable=True)
    feed_type = Column(String(80), nullable=True)
    default_unit_code = Column(String(24), nullable=False, default="KG")
    default_bag_weight_kg = Column(Numeric(12, 4), nullable=True)
    min_stock_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    max_stock_kg = Column(Numeric(18, 4), nullable=True)
    reorder_level_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    allow_loose_kg = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(
        self,
        category_name: str | None = None,
        packagings: list[dict] | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "category_id": str(self.category_id),
            "default_unit_id": str(self.default_unit_id) if self.default_unit_id else None,
            "product_type": self.product_type,
            "sku": self.sku,
            "name": self.name,
            "description": self.description,
            "feed_type": self.feed_type,
            "default_unit_code": self.default_unit_code,
            "default_bag_weight_kg": dec_str(self.default_bag_weight_kg),
            "min_stock_kg": dec_str(self.min_stock_kg),
            "max_stock_kg": dec_str(self.max_stock_kg),
            "reorder_level_kg": dec_str(self.reorder_level_kg),
            "allow_loose_kg": self.allow_loose_kg,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if category_name is not None:
            data["category_name"] = category_name
        if packagings is not None:
            data["packagings"] = packagings
        return data


class ProductPackaging(TimestampMixin, db.Model):
    __tablename__ = "product_packaging"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "product_id"],
            ["inventory_products.organization_id", "inventory_products.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("organization_id", "id", name="uq_product_packaging_org_id"),
        UniqueConstraint(
            "organization_id", "product_id", "kg_per_bag", name="uq_product_packaging_org_prod_weight"
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    product_id = Column(UUID(as_uuid=True), nullable=False)
    label = Column(String(80), nullable=False)
    kg_per_bag = Column(Numeric(12, 4), nullable=False)
    is_default = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "product_id": str(self.product_id),
            "label": self.label,
            "kg_per_bag": dec_str(self.kg_per_bag),
            "is_default": self.is_default,
            "is_active": self.is_active,
        }


class Warehouse(TimestampMixin, db.Model):
    __tablename__ = "warehouses"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "branch_id"],
            ["branches.organization_id", "branches.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("organization_id", "id", name="uq_warehouses_org_id"),
        UniqueConstraint("organization_id", "branch_id", "id", name="uq_warehouses_org_branch_id"),
        UniqueConstraint("organization_id", "code", name="uq_warehouses_org_code"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    code = Column(String(40), nullable=False)
    name = Column(String(160), nullable=False)
    warehouse_type = Column(String(40), nullable=False, default="raw_material")
    capacity_kg = Column(Numeric(18, 4), nullable=True)
    address = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(self, branch_name: str | None = None, branch_code: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "code": self.code,
            "name": self.name,
            "warehouse_type": self.warehouse_type,
            "capacity_kg": dec_str(self.capacity_kg),
            "address": self.address,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if branch_name is not None:
            data["branch_name"] = branch_name
        if branch_code is not None:
            data["branch_code"] = branch_code
        return data


class InventoryBalance(TimestampMixin, db.Model):
    __tablename__ = "inventory_balances"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "branch_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.branch_id", "warehouses.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "product_id"],
            ["inventory_products.organization_id", "inventory_products.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "organization_id", "warehouse_id", "product_id", name="uq_inv_balances_org_wh_product"
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    available_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    loose_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    physical_bag_count = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    packaging_breakdown = Column(JSONB, nullable=False, default=dict)
    in_transit_out_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    weighted_avg_cost_per_kg = Column(Numeric(18, 4), nullable=True)
    last_transaction_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(
        self,
        *,
        product_name: str | None = None,
        product_sku: str | None = None,
        product_type: str | None = None,
        reorder_level_kg: Decimal | None = None,
        branch_name: str | None = None,
        warehouse_name: str | None = None,
        packagings: list[dict] | None = None,
    ) -> dict:
        avail = Decimal(self.available_kg or 0)
        loose = Decimal(self.loose_kg or 0)
        packaged_kg = (avail - loose).quantize(Decimal("0.0001"))
        data: dict = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "warehouse_id": str(self.warehouse_id),
            "product_id": str(self.product_id),
            "available_kg": dec_str(avail),
            "loose_kg": dec_str(loose),
            "packaged_kg": dec_str(packaged_kg),
            "physical_bag_count": dec_str(self.physical_bag_count),
            "packaging_breakdown": self.packaging_breakdown or {},
            "in_transit_out_kg": dec_str(self.in_transit_out_kg),
            "weighted_avg_cost_per_kg": dec_str(self.weighted_avg_cost_per_kg),
            "estimated_value": (
                dec_str((avail * Decimal(self.weighted_avg_cost_per_kg)).quantize(Decimal("0.0001")))
                if self.weighted_avg_cost_per_kg is not None
                else None
            ),
            "last_transaction_at": (
                self.last_transaction_at.isoformat() if self.last_transaction_at else None
            ),
        }
        if product_name is not None:
            data["product_name"] = product_name
        if product_sku is not None:
            data["product_sku"] = product_sku
        if product_type is not None:
            data["product_type"] = product_type
        if reorder_level_kg is not None:
            data["reorder_level_kg"] = dec_str(reorder_level_kg)
            data["is_low_stock"] = avail < Decimal(reorder_level_kg)
        if branch_name is not None:
            data["branch_name"] = branch_name
        if warehouse_name is not None:
            data["warehouse_name"] = warehouse_name
        if packagings is not None:
            equiv = []
            for p in packagings:
                kg_per_bag = Decimal(str(p["kg_per_bag"]))
                if kg_per_bag > 0:
                    equiv.append(
                        {
                            "packaging_id": p["id"],
                            "label": p["label"],
                            "kg_per_bag": p["kg_per_bag"],
                            "equivalent_bags": dec_str((avail / kg_per_bag).quantize(Decimal("0.0001"))),
                        }
                    )
            data["equivalent_bags_by_packaging"] = equiv
        return data


class StockTransaction(TimestampMixin, db.Model):
    __tablename__ = "stock_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    transaction_type = Column(String(32), nullable=False)
    status = Column(String(24), nullable=False, default="posted")
    reference_number = Column(String(80), nullable=False)
    idempotency_key = Column(String(120), nullable=True)
    transaction_date = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    supplier_reference = Column(String(160), nullable=True)
    reason = Column(String(200), nullable=True)
    notes = Column(Text, nullable=True)
    source_transfer_id = Column(UUID(as_uuid=True), nullable=True)
    source_batch_id = Column(UUID(as_uuid=True), nullable=True)
    source_purchase_receipt_id = Column(UUID(as_uuid=True), nullable=True)
    source_sales_dispatch_id = Column(UUID(as_uuid=True), nullable=True)
    reversed_transaction_id = Column(UUID(as_uuid=True), nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    posted_by = Column(UUID(as_uuid=True), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(
        self,
        *,
        items: list[dict] | None = None,
        branch_name: str | None = None,
        warehouse_name: str | None = None,
        created_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "warehouse_id": str(self.warehouse_id),
            "transaction_type": self.transaction_type,
            "status": self.status,
            "reference_number": self.reference_number,
            "idempotency_key": self.idempotency_key,
            "transaction_date": self.transaction_date.isoformat() if self.transaction_date else None,
            "supplier_reference": self.supplier_reference,
            "reason": self.reason,
            "notes": self.notes,
            "source_transfer_id": str(self.source_transfer_id) if self.source_transfer_id else None,
            "source_batch_id": str(self.source_batch_id) if self.source_batch_id else None,
            "source_purchase_receipt_id": str(self.source_purchase_receipt_id) if self.source_purchase_receipt_id else None,
            "source_sales_dispatch_id": str(self.source_sales_dispatch_id) if self.source_sales_dispatch_id else None,
            "reversed_transaction_id": (
                str(self.reversed_transaction_id) if self.reversed_transaction_id else None
            ),
            "created_by": str(self.created_by),
            "posted_by": str(self.posted_by) if self.posted_by else None,
            "posted_at": self.posted_at.isoformat() if self.posted_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if branch_name is not None:
            data["branch_name"] = branch_name
        if warehouse_name is not None:
            data["warehouse_name"] = warehouse_name
        if created_by_name is not None:
            data["created_by_name"] = created_by_name
        if items is not None:
            data["items"] = items
        return data


class StockTransactionItem(TimestampMixin, db.Model):
    __tablename__ = "stock_transaction_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    transaction_id = Column(UUID(as_uuid=True), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    quantity_kg = Column(Numeric(18, 4), nullable=False)
    signed_quantity_kg = Column(Numeric(18, 4), nullable=False)
    balance_after_kg = Column(Numeric(18, 4), nullable=True)
    unit_cost_per_kg = Column(Numeric(18, 4), nullable=True)
    total_cost = Column(Numeric(18, 4), nullable=True)

    def to_dict(self, product_name: str | None = None, product_sku: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "transaction_id": str(self.transaction_id),
            "branch_id": str(self.branch_id),
            "warehouse_id": str(self.warehouse_id),
            "product_id": str(self.product_id),
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "quantity_kg": dec_str(self.quantity_kg),
            "signed_quantity_kg": dec_str(self.signed_quantity_kg),
            "balance_after_kg": dec_str(self.balance_after_kg),
            "unit_cost_per_kg": dec_str(self.unit_cost_per_kg),
            "total_cost": dec_str(self.total_cost),
        }
        if product_name is not None:
            data["product_name"] = product_name
        if product_sku is not None:
            data["product_sku"] = product_sku
        return data


class StockOpeningBalance(TimestampMixin, db.Model):
    __tablename__ = "stock_opening_balances"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    transaction_id = Column(UUID(as_uuid=True), nullable=False)
    opening_date = Column(Date, nullable=False)
    reference_number = Column(String(80), nullable=False)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    opening_kg = Column(Numeric(18, 4), nullable=False)
    unit_cost_per_kg = Column(Numeric(18, 4), nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(
        self,
        *,
        product_name: str | None = None,
        product_sku: str | None = None,
        branch_name: str | None = None,
        warehouse_name: str | None = None,
        created_by_name: str | None = None,
    ) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "branch_name": branch_name,
            "warehouse_id": str(self.warehouse_id),
            "warehouse_name": warehouse_name,
            "product_id": str(self.product_id),
            "product_name": product_name,
            "product_sku": product_sku,
            "transaction_id": str(self.transaction_id),
            "opening_date": self.opening_date.isoformat() if self.opening_date else None,
            "reference_number": self.reference_number,
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "opening_kg": dec_str(self.opening_kg),
            "unit_cost_per_kg": dec_str(self.unit_cost_per_kg),
            "created_by": str(self.created_by),
            "created_by_name": created_by_name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class StockAdjustment(TimestampMixin, db.Model):
    __tablename__ = "stock_adjustments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    transaction_id = Column(UUID(as_uuid=True), nullable=True)
    reversal_transaction_id = Column(UUID(as_uuid=True), nullable=True)
    reference_number = Column(String(80), nullable=False)
    adjustment_type = Column(String(16), nullable=False)
    reason = Column(String(40), nullable=False)
    notes = Column(Text, nullable=True)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    previous_stock_kg = Column(Numeric(18, 4), nullable=False)
    adjustment_kg = Column(Numeric(18, 4), nullable=False)
    new_stock_kg = Column(Numeric(18, 4), nullable=False)
    status = Column(String(24), nullable=False, default="posted")
    created_by = Column(UUID(as_uuid=True), nullable=False)
    approved_by = Column(UUID(as_uuid=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(UUID(as_uuid=True), nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(
        self,
        *,
        product_name: str | None = None,
        product_sku: str | None = None,
        branch_name: str | None = None,
        warehouse_name: str | None = None,
        created_by_name: str | None = None,
    ) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "branch_name": branch_name,
            "warehouse_id": str(self.warehouse_id),
            "warehouse_name": warehouse_name,
            "product_id": str(self.product_id),
            "product_name": product_name,
            "product_sku": product_sku,
            "transaction_id": str(self.transaction_id) if self.transaction_id else None,
            "reversal_transaction_id": (
                str(self.reversal_transaction_id) if self.reversal_transaction_id else None
            ),
            "reference_number": self.reference_number,
            "adjustment_type": self.adjustment_type,
            "reason": self.reason,
            "notes": self.notes,
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "previous_stock_kg": dec_str(self.previous_stock_kg),
            "adjustment_kg": dec_str(self.adjustment_kg),
            "new_stock_kg": dec_str(self.new_stock_kg),
            "status": self.status,
            "created_by": str(self.created_by),
            "created_by_name": created_by_name,
            "approved_by": str(self.approved_by) if self.approved_by else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "reversed_by": str(self.reversed_by) if self.reversed_by else None,
            "reversed_at": self.reversed_at.isoformat() if self.reversed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class StockTransfer(TimestampMixin, db.Model):
    __tablename__ = "stock_transfers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    source_branch_id = Column(UUID(as_uuid=True), nullable=False)
    source_warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    destination_branch_id = Column(UUID(as_uuid=True), nullable=False)
    destination_warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    transfer_reference = Column(String(80), nullable=False)
    status = Column(String(24), nullable=False, default="draft")
    dispatch_date = Column(DateTime(timezone=True), nullable=True)
    received_date = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, nullable=True)
    dispatch_transaction_id = Column(UUID(as_uuid=True), nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    dispatched_by = Column(UUID(as_uuid=True), nullable=True)
    received_by = Column(UUID(as_uuid=True), nullable=True)
    cancelled_by = Column(UUID(as_uuid=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(
        self,
        *,
        items: list[dict] | None = None,
        source_branch_name: str | None = None,
        source_warehouse_name: str | None = None,
        destination_branch_name: str | None = None,
        destination_warehouse_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "source_branch_id": str(self.source_branch_id),
            "source_branch_name": source_branch_name,
            "source_warehouse_id": str(self.source_warehouse_id),
            "source_warehouse_name": source_warehouse_name,
            "destination_branch_id": str(self.destination_branch_id),
            "destination_branch_name": destination_branch_name,
            "destination_warehouse_id": str(self.destination_warehouse_id),
            "destination_warehouse_name": destination_warehouse_name,
            "transfer_reference": self.transfer_reference,
            "status": self.status,
            "dispatch_date": self.dispatch_date.isoformat() if self.dispatch_date else None,
            "received_date": self.received_date.isoformat() if self.received_date else None,
            "notes": self.notes,
            "dispatch_transaction_id": (
                str(self.dispatch_transaction_id) if self.dispatch_transaction_id else None
            ),
            "created_by": str(self.created_by),
            "dispatched_by": str(self.dispatched_by) if self.dispatched_by else None,
            "received_by": str(self.received_by) if self.received_by else None,
            "cancelled_by": str(self.cancelled_by) if self.cancelled_by else None,
            "cancelled_at": self.cancelled_at.isoformat() if self.cancelled_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if items is not None:
            data["items"] = items
        return data


class StockTransferItem(TimestampMixin, db.Model):
    __tablename__ = "stock_transfer_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    transfer_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    input_unit = Column(String(16), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    requested_quantity = Column(Numeric(18, 4), nullable=False)
    requested_kg = Column(Numeric(18, 4), nullable=False)
    dispatched_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    dispatched_bags = Column(Numeric(18, 4), nullable=True)
    received_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    received_bags = Column(Numeric(18, 4), nullable=True)
    damaged_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    shortage_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    unit_cost_per_kg = Column(Numeric(18, 4), nullable=True)

    def to_dict(self, product_name: str | None = None, product_sku: str | None = None) -> dict:
        remaining = max(
            Decimal("0"),
            Decimal(self.dispatched_kg or 0)
            - Decimal(self.received_kg or 0)
            - Decimal(self.damaged_kg or 0)
            - Decimal(self.shortage_kg or 0),
        )
        return {
            "id": str(self.id),
            "transfer_id": str(self.transfer_id),
            "product_id": str(self.product_id),
            "product_name": product_name,
            "product_sku": product_sku,
            "input_unit": self.input_unit,
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "requested_quantity": dec_str(self.requested_quantity),
            "requested_kg": dec_str(self.requested_kg),
            "dispatched_kg": dec_str(self.dispatched_kg),
            "dispatched_bags": dec_str(self.dispatched_bags),
            "received_kg": dec_str(self.received_kg),
            "received_bags": dec_str(self.received_bags),
            "damaged_kg": dec_str(self.damaged_kg),
            "shortage_kg": dec_str(self.shortage_kg),
            "in_transit_remaining_kg": dec_str(remaining),
            "unit_cost_per_kg": dec_str(self.unit_cost_per_kg),
        }


class InventoryAlert(TimestampMixin, db.Model):
    __tablename__ = "inventory_alerts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    alert_type = Column(String(32), nullable=False, default="low_stock")
    status = Column(String(24), nullable=False, default="active")
    current_stock_kg = Column(Numeric(18, 4), nullable=False)
    reorder_level_kg = Column(Numeric(18, 4), nullable=False)
    shortage_kg = Column(Numeric(18, 4), nullable=False)
    acknowledged_by = Column(UUID(as_uuid=True), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(
        self,
        *,
        product_name: str | None = None,
        product_sku: str | None = None,
        branch_name: str | None = None,
        warehouse_name: str | None = None,
    ) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "branch_name": branch_name,
            "warehouse_id": str(self.warehouse_id),
            "warehouse_name": warehouse_name,
            "product_id": str(self.product_id),
            "product_name": product_name,
            "product_sku": product_sku,
            "alert_type": self.alert_type,
            "status": self.status,
            "current_stock_kg": dec_str(self.current_stock_kg),
            "reorder_level_kg": dec_str(self.reorder_level_kg),
            "shortage_kg": dec_str(self.shortage_kg),
            "acknowledged_by": str(self.acknowledged_by) if self.acknowledged_by else None,
            "acknowledged_at": self.acknowledged_at.isoformat() if self.acknowledged_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
