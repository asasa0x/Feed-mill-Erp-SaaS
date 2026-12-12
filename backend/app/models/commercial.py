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
from sqlalchemy.dialects.postgresql import UUID

from app.extensions import db
from app.models.entities import TimestampMixin, utcnow
from app.models.inventory import dec_str


class Supplier(TimestampMixin, db.Model):
    __tablename__ = "suppliers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=True)
    supplier_code = Column(String(60), nullable=False)
    company_name = Column(String(180), nullable=False)
    contact_person = Column(String(140), nullable=True)
    phone = Column(String(40), nullable=True)
    email = Column(String(160), nullable=True)
    address = Column(Text, nullable=True)
    city = Column(String(100), nullable=True)
    ntn_number = Column(String(60), nullable=True)
    registration_number = Column(String(80), nullable=True)
    category = Column(String(40), nullable=False, default="raw_materials")
    payment_terms_days = Column(Integer, nullable=False, default=0)
    opening_balance = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    opening_balance_type = Column(String(16), nullable=False, default="payable")
    opening_balance_date = Column(Date, nullable=True)
    opening_balance_journal_id = Column(UUID(as_uuid=True), nullable=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, branch_name: str | None = None, order_count: int | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id) if self.branch_id else None,
            "supplier_code": self.supplier_code,
            "company_name": self.company_name,
            "contact_person": self.contact_person,
            "phone": self.phone,
            "email": self.email,
            "address": self.address,
            "city": self.city,
            "ntn_number": self.ntn_number,
            "registration_number": self.registration_number,
            "category": self.category,
            "payment_terms_days": self.payment_terms_days,
            "opening_balance": dec_str(self.opening_balance),
            "opening_balance_type": self.opening_balance_type,
            "opening_balance_date": self.opening_balance_date.isoformat() if self.opening_balance_date else None,
            "opening_balance_journal_id": str(self.opening_balance_journal_id) if self.opening_balance_journal_id else None,
            "notes": self.notes,
            "is_active": self.is_active,
            "created_by": str(self.created_by),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if branch_name is not None:
            data["branch_name"] = branch_name
        if order_count is not None:
            data["order_count"] = order_count
        return data


class PurchaseRequisition(TimestampMixin, db.Model):
    __tablename__ = "purchase_requisitions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    requisition_number = Column(String(80), nullable=False)
    required_date = Column(Date, nullable=False)
    priority = Column(String(16), nullable=False, default="normal")
    status = Column(String(24), nullable=False, default="draft")
    notes = Column(Text, nullable=True)
    requested_by = Column(UUID(as_uuid=True), nullable=False)
    approved_by = Column(UUID(as_uuid=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(
        self,
        *,
        items: list[dict] | None = None,
        branch_name: str | None = None,
        requested_by_name: str | None = None,
        approved_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "requisition_number": self.requisition_number,
            "required_date": self.required_date.isoformat() if self.required_date else None,
            "priority": self.priority,
            "status": self.status,
            "notes": self.notes,
            "requested_by": str(self.requested_by),
            "approved_by": str(self.approved_by) if self.approved_by else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if items is not None:
            data["items"] = items
        if branch_name is not None:
            data["branch_name"] = branch_name
        if requested_by_name is not None:
            data["requested_by_name"] = requested_by_name
        if approved_by_name is not None:
            data["approved_by_name"] = approved_by_name
        return data


class PurchaseRequisitionItem(TimestampMixin, db.Model):
    __tablename__ = "purchase_requisition_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    requisition_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    quantity_kg = Column(Numeric(18, 4), nullable=False)
    estimated_unit_price_per_kg = Column(Numeric(18, 4), nullable=True)
    notes = Column(Text, nullable=True)

    def to_dict(self, *, product_name: str | None = None, product_sku: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "requisition_id": str(self.requisition_id),
            "product_id": str(self.product_id),
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "quantity_kg": dec_str(self.quantity_kg),
            "estimated_unit_price_per_kg": dec_str(self.estimated_unit_price_per_kg),
            "notes": self.notes,
        }
        if product_name is not None:
            data["product_name"] = product_name
        if product_sku is not None:
            data["product_sku"] = product_sku
        return data


class PurchaseOrder(TimestampMixin, db.Model):
    __tablename__ = "purchase_orders"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    supplier_id = Column(UUID(as_uuid=True), nullable=False)
    requisition_id = Column(UUID(as_uuid=True), nullable=True)
    po_number = Column(String(80), nullable=False)
    idempotency_key = Column(String(120), nullable=True)
    order_date = Column(Date, nullable=False)
    expected_delivery_date = Column(Date, nullable=True)
    status = Column(String(24), nullable=False, default="draft")
    subtotal_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    discount_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    tax_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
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
        supplier_name: str | None = None,
        created_by_name: str | None = None,
        approved_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "supplier_id": str(self.supplier_id),
            "requisition_id": str(self.requisition_id) if self.requisition_id else None,
            "po_number": self.po_number,
            "order_date": self.order_date.isoformat() if self.order_date else None,
            "expected_delivery_date": self.expected_delivery_date.isoformat() if self.expected_delivery_date else None,
            "status": self.status,
            "subtotal_amount": dec_str(self.subtotal_amount),
            "discount_amount": dec_str(self.discount_amount),
            "tax_amount": dec_str(self.tax_amount),
            "total_amount": dec_str(self.total_amount),
            "notes": self.notes,
            "created_by": str(self.created_by),
            "approved_by": str(self.approved_by) if self.approved_by else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "cancel_reason": self.cancel_reason,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if items is not None:
            data["items"] = items
        if branch_name is not None:
            data["branch_name"] = branch_name
        if supplier_name is not None:
            data["supplier_name"] = supplier_name
        if created_by_name is not None:
            data["created_by_name"] = created_by_name
        if approved_by_name is not None:
            data["approved_by_name"] = approved_by_name
        return data


class PurchaseOrderItem(TimestampMixin, db.Model):
    __tablename__ = "purchase_order_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    purchase_order_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    ordered_kg = Column(Numeric(18, 4), nullable=False)
    received_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    rejected_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    unit_price_per_kg = Column(Numeric(18, 4), nullable=False)
    discount_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    tax_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    line_subtotal = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    line_discount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    line_tax = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    line_total = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))

    def to_dict(self, *, product_name: str | None = None, product_sku: str | None = None) -> dict:
        remaining = max(Decimal("0"), Decimal(self.ordered_kg) - Decimal(self.received_kg))
        data = {
            "id": str(self.id),
            "purchase_order_id": str(self.purchase_order_id),
            "product_id": str(self.product_id),
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "ordered_kg": dec_str(self.ordered_kg),
            "received_kg": dec_str(self.received_kg),
            "rejected_kg": dec_str(self.rejected_kg),
            "remaining_kg": dec_str(remaining),
            "unit_price_per_kg": dec_str(self.unit_price_per_kg),
            "discount_pct": dec_str(self.discount_pct),
            "tax_pct": dec_str(self.tax_pct),
            "line_subtotal": dec_str(self.line_subtotal),
            "line_discount": dec_str(self.line_discount),
            "line_tax": dec_str(self.line_tax),
            "line_total": dec_str(self.line_total),
        }
        if product_name is not None:
            data["product_name"] = product_name
        if product_sku is not None:
            data["product_sku"] = product_sku
        return data


class PurchaseReceipt(TimestampMixin, db.Model):
    __tablename__ = "purchase_receipts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    purchase_order_id = Column(UUID(as_uuid=True), nullable=False)
    supplier_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    receipt_number = Column(String(80), nullable=False)
    idempotency_key = Column(String(120), nullable=True)
    receipt_date = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    supplier_invoice_ref = Column(String(120), nullable=True)
    vehicle_number = Column(String(60), nullable=True)
    stock_transaction_id = Column(UUID(as_uuid=True), nullable=True)
    total_received_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total_rejected_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    notes = Column(Text, nullable=True)
    received_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(
        self,
        *,
        items: list[dict] | None = None,
        po_number: str | None = None,
        supplier_name: str | None = None,
        branch_name: str | None = None,
        warehouse_name: str | None = None,
        received_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "purchase_order_id": str(self.purchase_order_id),
            "supplier_id": str(self.supplier_id),
            "warehouse_id": str(self.warehouse_id),
            "receipt_number": self.receipt_number,
            "receipt_date": self.receipt_date.isoformat() if self.receipt_date else None,
            "supplier_invoice_ref": self.supplier_invoice_ref,
            "vehicle_number": self.vehicle_number,
            "stock_transaction_id": str(self.stock_transaction_id) if self.stock_transaction_id else None,
            "total_received_kg": dec_str(self.total_received_kg),
            "total_rejected_kg": dec_str(self.total_rejected_kg),
            "notes": self.notes,
            "received_by": str(self.received_by),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if items is not None:
            data["items"] = items
        if po_number is not None:
            data["po_number"] = po_number
        if supplier_name is not None:
            data["supplier_name"] = supplier_name
        if branch_name is not None:
            data["branch_name"] = branch_name
        if warehouse_name is not None:
            data["warehouse_name"] = warehouse_name
        if received_by_name is not None:
            data["received_by_name"] = received_by_name
        return data


class PurchaseReceiptItem(TimestampMixin, db.Model):
    __tablename__ = "purchase_receipt_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    receipt_id = Column(UUID(as_uuid=True), nullable=False)
    purchase_order_item_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    received_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    rejected_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    rejection_reason = Column(String(200), nullable=True)
    unit_cost_per_kg = Column(Numeric(18, 4), nullable=False)

    def to_dict(self, *, product_name: str | None = None, product_sku: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "receipt_id": str(self.receipt_id),
            "purchase_order_item_id": str(self.purchase_order_item_id),
            "product_id": str(self.product_id),
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "received_kg": dec_str(self.received_kg),
            "rejected_kg": dec_str(self.rejected_kg),
            "rejection_reason": self.rejection_reason,
            "unit_cost_per_kg": dec_str(self.unit_cost_per_kg),
        }
        if product_name is not None:
            data["product_name"] = product_name
        if product_sku is not None:
            data["product_sku"] = product_sku
        return data


class Customer(TimestampMixin, db.Model):
    __tablename__ = "customers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=True)
    customer_code = Column(String(60), nullable=False)
    business_name = Column(String(180), nullable=False)
    contact_person = Column(String(140), nullable=True)
    phone = Column(String(40), nullable=True)
    email = Column(String(160), nullable=True)
    billing_address = Column(Text, nullable=True)
    delivery_address = Column(Text, nullable=True)
    city = Column(String(100), nullable=True)
    ntn_number = Column(String(60), nullable=True)
    category = Column(String(40), nullable=False, default="poultry_farm")
    opening_balance = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    opening_balance_type = Column(String(16), nullable=False, default="receivable")
    opening_balance_date = Column(Date, nullable=True)
    opening_balance_journal_id = Column(UUID(as_uuid=True), nullable=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(self, *, branch_name: str | None = None, order_count: int | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id) if self.branch_id else None,
            "customer_code": self.customer_code,
            "business_name": self.business_name,
            "contact_person": self.contact_person,
            "phone": self.phone,
            "email": self.email,
            "billing_address": self.billing_address,
            "delivery_address": self.delivery_address,
            "city": self.city,
            "ntn_number": self.ntn_number,
            "category": self.category,
            "opening_balance": dec_str(self.opening_balance),
            "opening_balance_type": self.opening_balance_type,
            "opening_balance_date": self.opening_balance_date.isoformat() if self.opening_balance_date else None,
            "opening_balance_journal_id": str(self.opening_balance_journal_id) if self.opening_balance_journal_id else None,
            "notes": self.notes,
            "is_active": self.is_active,
            "created_by": str(self.created_by),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if branch_name is not None:
            data["branch_name"] = branch_name
        if order_count is not None:
            data["order_count"] = order_count
        return data


class SalesQuotation(TimestampMixin, db.Model):
    __tablename__ = "sales_quotations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    customer_id = Column(UUID(as_uuid=True), nullable=False)
    quotation_number = Column(String(80), nullable=False)
    quotation_date = Column(Date, nullable=False)
    valid_until = Column(Date, nullable=True)
    status = Column(String(24), nullable=False, default="draft")
    subtotal_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    discount_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    tax_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    notes = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(
        self,
        *,
        items: list[dict] | None = None,
        branch_name: str | None = None,
        customer_name: str | None = None,
        created_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "customer_id": str(self.customer_id),
            "quotation_number": self.quotation_number,
            "quotation_date": self.quotation_date.isoformat() if self.quotation_date else None,
            "valid_until": self.valid_until.isoformat() if self.valid_until else None,
            "status": self.status,
            "subtotal_amount": dec_str(self.subtotal_amount),
            "discount_amount": dec_str(self.discount_amount),
            "tax_amount": dec_str(self.tax_amount),
            "total_amount": dec_str(self.total_amount),
            "notes": self.notes,
            "created_by": str(self.created_by),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if items is not None:
            data["items"] = items
        if branch_name is not None:
            data["branch_name"] = branch_name
        if customer_name is not None:
            data["customer_name"] = customer_name
        if created_by_name is not None:
            data["created_by_name"] = created_by_name
        return data


class SalesQuotationItem(TimestampMixin, db.Model):
    __tablename__ = "sales_quotation_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    quotation_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    quantity_kg = Column(Numeric(18, 4), nullable=False)
    unit_price_per_kg = Column(Numeric(18, 4), nullable=False)
    discount_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    tax_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    line_total = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))

    def to_dict(self, *, product_name: str | None = None, product_sku: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "quotation_id": str(self.quotation_id),
            "product_id": str(self.product_id),
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "quantity_kg": dec_str(self.quantity_kg),
            "unit_price_per_kg": dec_str(self.unit_price_per_kg),
            "discount_pct": dec_str(self.discount_pct),
            "tax_pct": dec_str(self.tax_pct),
            "line_total": dec_str(self.line_total),
        }
        if product_name is not None:
            data["product_name"] = product_name
        if product_sku is not None:
            data["product_sku"] = product_sku
        return data


class SalesOrder(TimestampMixin, db.Model):
    __tablename__ = "sales_orders"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    customer_id = Column(UUID(as_uuid=True), nullable=False)
    quotation_id = Column(UUID(as_uuid=True), nullable=True)
    so_number = Column(String(80), nullable=False)
    idempotency_key = Column(String(120), nullable=True)
    order_date = Column(Date, nullable=False)
    expected_delivery_date = Column(Date, nullable=True)
    delivery_address = Column(Text, nullable=True)
    status = Column(String(24), nullable=False, default="draft")
    subtotal_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    discount_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    tax_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total_amount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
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
        customer_name: str | None = None,
        created_by_name: str | None = None,
        approved_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "customer_id": str(self.customer_id),
            "quotation_id": str(self.quotation_id) if self.quotation_id else None,
            "so_number": self.so_number,
            "order_date": self.order_date.isoformat() if self.order_date else None,
            "expected_delivery_date": self.expected_delivery_date.isoformat() if self.expected_delivery_date else None,
            "delivery_address": self.delivery_address,
            "status": self.status,
            "subtotal_amount": dec_str(self.subtotal_amount),
            "discount_amount": dec_str(self.discount_amount),
            "tax_amount": dec_str(self.tax_amount),
            "total_amount": dec_str(self.total_amount),
            "notes": self.notes,
            "created_by": str(self.created_by),
            "approved_by": str(self.approved_by) if self.approved_by else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "cancel_reason": self.cancel_reason,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if items is not None:
            data["items"] = items
        if branch_name is not None:
            data["branch_name"] = branch_name
        if customer_name is not None:
            data["customer_name"] = customer_name
        if created_by_name is not None:
            data["created_by_name"] = created_by_name
        if approved_by_name is not None:
            data["approved_by_name"] = approved_by_name
        return data


class SalesOrderItem(TimestampMixin, db.Model):
    __tablename__ = "sales_order_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    sales_order_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    ordered_kg = Column(Numeric(18, 4), nullable=False)
    dispatched_kg = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    unit_price_per_kg = Column(Numeric(18, 4), nullable=False)
    discount_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    tax_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    line_subtotal = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    line_discount = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    line_tax = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    line_total = Column(Numeric(18, 4), nullable=False, default=Decimal("0"))

    def to_dict(self, *, product_name: str | None = None, product_sku: str | None = None) -> dict:
        remaining = max(Decimal("0"), Decimal(self.ordered_kg) - Decimal(self.dispatched_kg))
        data = {
            "id": str(self.id),
            "sales_order_id": str(self.sales_order_id),
            "product_id": str(self.product_id),
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_id": str(self.packaging_id) if self.packaging_id else None,
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "ordered_kg": dec_str(self.ordered_kg),
            "dispatched_kg": dec_str(self.dispatched_kg),
            "remaining_kg": dec_str(remaining),
            "unit_price_per_kg": dec_str(self.unit_price_per_kg),
            "discount_pct": dec_str(self.discount_pct),
            "tax_pct": dec_str(self.tax_pct),
            "line_subtotal": dec_str(self.line_subtotal),
            "line_discount": dec_str(self.line_discount),
            "line_tax": dec_str(self.line_tax),
            "line_total": dec_str(self.line_total),
        }
        if product_name is not None:
            data["product_name"] = product_name
        if product_sku is not None:
            data["product_sku"] = product_sku
        return data


class SalesDispatch(TimestampMixin, db.Model):
    __tablename__ = "sales_dispatches"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    sales_order_id = Column(UUID(as_uuid=True), nullable=False)
    customer_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    dispatch_number = Column(String(80), nullable=False)
    idempotency_key = Column(String(120), nullable=True)
    dispatch_date = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    delivery_status = Column(String(24), nullable=False, default="dispatched")
    vehicle_number = Column(String(60), nullable=True)
    driver_name = Column(String(120), nullable=True)
    delivery_address = Column(Text, nullable=True)
    stock_transaction_id = Column(UUID(as_uuid=True), nullable=False)
    total_dispatched_kg = Column(Numeric(18, 4), nullable=False)
    notes = Column(Text, nullable=True)
    dispatched_by = Column(UUID(as_uuid=True), nullable=False)

    def to_dict(
        self,
        *,
        items: list[dict] | None = None,
        so_number: str | None = None,
        customer_name: str | None = None,
        branch_name: str | None = None,
        warehouse_name: str | None = None,
        dispatched_by_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "branch_id": str(self.branch_id),
            "sales_order_id": str(self.sales_order_id),
            "customer_id": str(self.customer_id),
            "warehouse_id": str(self.warehouse_id),
            "dispatch_number": self.dispatch_number,
            "dispatch_date": self.dispatch_date.isoformat() if self.dispatch_date else None,
            "delivery_status": self.delivery_status,
            "vehicle_number": self.vehicle_number,
            "driver_name": self.driver_name,
            "delivery_address": self.delivery_address,
            "stock_transaction_id": str(self.stock_transaction_id),
            "total_dispatched_kg": dec_str(self.total_dispatched_kg),
            "notes": self.notes,
            "dispatched_by": str(self.dispatched_by),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if items is not None:
            data["items"] = items
        if so_number is not None:
            data["so_number"] = so_number
        if customer_name is not None:
            data["customer_name"] = customer_name
        if branch_name is not None:
            data["branch_name"] = branch_name
        if warehouse_name is not None:
            data["warehouse_name"] = warehouse_name
        if dispatched_by_name is not None:
            data["dispatched_by_name"] = dispatched_by_name
        return data


class SalesDispatchItem(TimestampMixin, db.Model):
    __tablename__ = "sales_dispatch_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    dispatch_id = Column(UUID(as_uuid=True), nullable=False)
    sales_order_item_id = Column(UUID(as_uuid=True), nullable=False)
    product_id = Column(UUID(as_uuid=True), nullable=False)
    warehouse_id = Column(UUID(as_uuid=True), nullable=False)
    input_unit = Column(String(16), nullable=False)
    input_quantity = Column(Numeric(18, 4), nullable=False)
    packaging_id = Column(UUID(as_uuid=True), nullable=True)
    packaging_label_snapshot = Column(String(80), nullable=True)
    kg_per_bag_snapshot = Column(Numeric(12, 4), nullable=True)
    bag_quantity = Column(Numeric(18, 4), nullable=True)
    dispatched_kg = Column(Numeric(18, 4), nullable=False)

    def to_dict(self, *, product_name: str | None = None, product_sku: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "dispatch_id": str(self.dispatch_id),
            "sales_order_item_id": str(self.sales_order_item_id),
            "product_id": str(self.product_id),
            "input_unit": self.input_unit,
            "input_quantity": dec_str(self.input_quantity),
            "packaging_label_snapshot": self.packaging_label_snapshot,
            "kg_per_bag_snapshot": dec_str(self.kg_per_bag_snapshot),
            "bag_quantity": dec_str(self.bag_quantity),
            "dispatched_kg": dec_str(self.dispatched_kg),
        }
        if product_name is not None:
            data["product_name"] = product_name
        if product_sku is not None:
            data["product_sku"] = product_sku
        return data
