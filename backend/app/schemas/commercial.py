from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class StrictBase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Suppliers
# ---------------------------------------------------------------------------
SupplierCategory = Literal[
    "raw_materials", "packaging", "premix_additives", "logistics", "equipment", "general"
]


class CreateSupplierSchema(StrictBase):
    branch_id: UUID | None = None
    supplier_code: str | None = Field(default=None, min_length=2, max_length=60)
    company_name: str = Field(min_length=2, max_length=180)
    contact_person: str | None = Field(default=None, max_length=140)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    ntn_number: str | None = Field(default=None, max_length=60)
    registration_number: str | None = Field(default=None, max_length=80)
    category: SupplierCategory = "raw_materials"
    payment_terms_days: int = Field(default=0, ge=0, le=365)
    notes: str | None = Field(default=None, max_length=1000)


class UpdateSupplierSchema(StrictBase):
    branch_id: UUID | None = None
    company_name: str | None = Field(default=None, min_length=2, max_length=180)
    contact_person: str | None = Field(default=None, max_length=140)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    ntn_number: str | None = Field(default=None, max_length=60)
    registration_number: str | None = Field(default=None, max_length=80)
    category: SupplierCategory | None = None
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    notes: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


# ---------------------------------------------------------------------------
# Purchase Requisitions & Purchase Orders
# ---------------------------------------------------------------------------
class RequisitionItemInput(StrictBase):
    product_id: UUID
    input_unit: Literal["KG", "BAG"] = "KG"
    quantity: Decimal = Field(gt=0)
    packaging_id: UUID | None = None
    estimated_unit_price_per_kg: Decimal | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=300)


class CreateRequisitionSchema(StrictBase):
    branch_id: UUID
    requisition_number: str | None = Field(default=None, min_length=2, max_length=80)
    required_date: date
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    notes: str | None = Field(default=None, max_length=1000)
    items: list[RequisitionItemInput] = Field(min_length=1)


class OrderLineInput(StrictBase):
    product_id: UUID
    input_unit: Literal["KG", "BAG"] = "KG"
    quantity: Decimal = Field(gt=0)
    packaging_id: UUID | None = None
    unit_price_per_kg: Decimal = Field(ge=0)
    discount_pct: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    tax_pct: Decimal = Field(default=Decimal("0"), ge=0, le=100)


class CreatePurchaseOrderSchema(StrictBase):
    branch_id: UUID
    supplier_id: UUID
    requisition_id: UUID | None = None
    po_number: str | None = Field(default=None, min_length=2, max_length=80)
    idempotency_key: str | None = Field(default=None, min_length=2, max_length=120)
    order_date: date | None = None
    expected_delivery_date: date | None = None
    submit_for_approval: bool = False
    notes: str | None = Field(default=None, max_length=1000)
    items: list[OrderLineInput] = Field(min_length=1)


class ReceiveLineInput(StrictBase):
    purchase_order_item_id: UUID
    input_unit: Literal["KG", "BAG"] = "KG"
    quantity: Decimal = Field(default=Decimal("0"), ge=0)
    packaging_id: UUID | None = None
    rejected_kg: Decimal = Field(default=Decimal("0"), ge=0)
    rejection_reason: str | None = Field(default=None, max_length=200)


class CreatePurchaseReceiptSchema(StrictBase):
    warehouse_id: UUID
    receipt_number: str | None = Field(default=None, min_length=2, max_length=80)
    idempotency_key: str | None = Field(default=None, min_length=2, max_length=120)
    supplier_invoice_ref: str | None = Field(default=None, max_length=120)
    vehicle_number: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=1000)
    items: list[ReceiveLineInput] = Field(min_length=1)


class CancelOrderSchema(StrictBase):
    reason: str = Field(min_length=2, max_length=400)


# ---------------------------------------------------------------------------
# Customers, Sales Quotations, Sales Orders & Dispatches
# ---------------------------------------------------------------------------
CustomerCategory = Literal[
    "poultry_farm", "dairy_farm", "distributor", "dealer", "retailer", "direct_farmer", "other"
]


class CreateCustomerSchema(StrictBase):
    branch_id: UUID | None = None
    customer_code: str | None = Field(default=None, min_length=2, max_length=60)
    business_name: str = Field(min_length=2, max_length=180)
    contact_person: str | None = Field(default=None, max_length=140)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    billing_address: str | None = Field(default=None, max_length=500)
    delivery_address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    ntn_number: str | None = Field(default=None, max_length=60)
    category: CustomerCategory = "poultry_farm"
    notes: str | None = Field(default=None, max_length=1000)


class UpdateCustomerSchema(StrictBase):
    branch_id: UUID | None = None
    business_name: str | None = Field(default=None, min_length=2, max_length=180)
    contact_person: str | None = Field(default=None, max_length=140)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    billing_address: str | None = Field(default=None, max_length=500)
    delivery_address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    ntn_number: str | None = Field(default=None, max_length=60)
    category: CustomerCategory | None = None
    notes: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class CreateQuotationSchema(StrictBase):
    branch_id: UUID
    customer_id: UUID
    quotation_number: str | None = Field(default=None, min_length=2, max_length=80)
    quotation_date: date | None = None
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    items: list[OrderLineInput] = Field(min_length=1)


class CreateSalesOrderSchema(StrictBase):
    branch_id: UUID
    customer_id: UUID
    quotation_id: UUID | None = None
    so_number: str | None = Field(default=None, min_length=2, max_length=80)
    idempotency_key: str | None = Field(default=None, min_length=2, max_length=120)
    order_date: date | None = None
    expected_delivery_date: date | None = None
    delivery_address: str | None = Field(default=None, max_length=500)
    submit_for_approval: bool = False
    notes: str | None = Field(default=None, max_length=1000)
    items: list[OrderLineInput] = Field(min_length=1)


class DispatchLineInput(StrictBase):
    sales_order_item_id: UUID
    input_unit: Literal["KG", "BAG"] = "BAG"
    quantity: Decimal = Field(gt=0)
    packaging_id: UUID | None = None


class CreateSalesDispatchSchema(StrictBase):
    warehouse_id: UUID
    dispatch_number: str | None = Field(default=None, min_length=2, max_length=80)
    idempotency_key: str | None = Field(default=None, min_length=2, max_length=120)
    vehicle_number: str | None = Field(default=None, max_length=60)
    driver_name: str | None = Field(default=None, max_length=120)
    delivery_address: str | None = Field(default=None, max_length=500)
    delivery_status: Literal["dispatched", "in_transit", "delivered"] = "dispatched"
    notes: str | None = Field(default=None, max_length=1000)
    items: list[DispatchLineInput] = Field(min_length=1)


class UpdateDispatchStatusSchema(StrictBase):
    delivery_status: Literal["dispatched", "in_transit", "delivered"]
