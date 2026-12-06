from __future__ import annotations

from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


BillingCycle = Literal["monthly", "yearly"]


class PlanCreateSchema(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    currency: str = Field(default="PKR", max_length=10)
    monthly_price: Decimal = Field(default=Decimal("0"), ge=0)
    yearly_price: Decimal = Field(default=Decimal("0"), ge=0)
    trial_days: int = Field(default=14, ge=0, le=365)
    grace_period_days: int = Field(default=7, ge=0, le=90)
    max_users: int = Field(default=10, gt=0)
    max_branches: int = Field(default=3, gt=0)
    max_districts: int = Field(default=3, gt=0)
    max_storage_mb: int = Field(default=2048, gt=0)
    max_monthly_transactions: int = Field(default=5000, gt=0)
    max_reports: int = Field(default=500, gt=0)
    max_api_requests_per_min: int = Field(default=120, gt=0)
    features: dict[str, bool] = Field(default_factory=dict)
    is_active: bool = True
    is_public: bool = True
    sort_order: int = 0


class PlanUpdateSchema(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    currency: str | None = Field(default=None, max_length=10)
    monthly_price: Decimal | None = Field(default=None, ge=0)
    yearly_price: Decimal | None = Field(default=None, ge=0)
    trial_days: int | None = Field(default=None, ge=0, le=365)
    grace_period_days: int | None = Field(default=None, ge=0, le=90)
    max_users: int | None = Field(default=None, gt=0)
    max_branches: int | None = Field(default=None, gt=0)
    max_districts: int | None = Field(default=None, gt=0)
    max_storage_mb: int | None = Field(default=None, gt=0)
    max_monthly_transactions: int | None = Field(default=None, gt=0)
    max_reports: int | None = Field(default=None, gt=0)
    max_api_requests_per_min: int | None = Field(default=None, gt=0)
    features: dict[str, bool] | None = None
    is_active: bool | None = None
    is_public: bool | None = None
    sort_order: int | None = None


class ChangeSubscriptionPlanSchema(BaseModel):
    plan_code: str = Field(min_length=2, max_length=40)
    billing_cycle: BillingCycle = "monthly"
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    reason: str | None = Field(default=None, max_length=500)
    generate_invoice: bool = True


class CancelSubscriptionSchema(BaseModel):
    immediate: bool = False
    reason: str | None = Field(default=None, max_length=500)


class BillingProfileUpdateSchema(BaseModel):
    billing_email: EmailStr | None = None
    billing_company_name: str | None = Field(default=None, max_length=200)
    billing_tax_id: str | None = Field(default=None, max_length=100)
    billing_address: str | None = Field(default=None, max_length=1000)
    auto_renew: bool | None = None


class CreateCheckoutSchema(BaseModel):
    subscription_invoice_id: UUID
    provider: str | None = Field(default=None, max_length=40)
    idempotency_key: str | None = Field(default=None, max_length=120)


class VerifyPaymentSchema(BaseModel):
    checkout_session_id: str = Field(min_length=4, max_length=160)
    simulate_outcome: Literal["succeeded", "failed"] = "succeeded"
    failure_reason: str | None = Field(default=None, max_length=300)


class RefundPaymentSchema(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0)
    reason: str = Field(min_length=2, max_length=500)


class SuperAdminOrgStatusSchema(BaseModel):
    status: Literal["active", "suspended", "inactive"]
    reason: str = Field(min_length=3, max_length=500)


class SuperAdminAssignPlanSchema(BaseModel):
    plan_code: str = Field(min_length=2, max_length=40)
    billing_cycle: BillingCycle = "monthly"
    status: Literal["trial", "trialing", "active", "past_due", "suspended", "cancelled", "expired"] = "active"
    max_users: int | None = Field(default=None, gt=0)
    max_branches: int | None = Field(default=None, gt=0)
    max_districts: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=3, max_length=500)
