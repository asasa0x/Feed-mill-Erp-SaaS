from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.extensions import db
from app.models.entities import TimestampMixin
from app.models.inventory import dec_str


def _u(v) -> str | None:
    return str(v) if v is not None else None


def _dt(v) -> str | None:
    return v.isoformat() if v is not None else None


class SubscriptionPlan(TimestampMixin, db.Model):
    __tablename__ = "subscription_plans"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(40), nullable=False, unique=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    currency = Column(String(10), nullable=False, default="PKR")
    monthly_price = Column(Numeric(18, 4), nullable=False, default=0)
    yearly_price = Column(Numeric(18, 4), nullable=False, default=0)
    trial_days = Column(Integer, nullable=False, default=14)
    grace_period_days = Column(Integer, nullable=False, default=7)
    max_users = Column(Integer, nullable=False, default=10)
    max_branches = Column(Integer, nullable=False, default=3)
    max_districts = Column(Integer, nullable=False, default=3)
    max_storage_mb = Column(Integer, nullable=False, default=2048)
    max_monthly_transactions = Column(Integer, nullable=False, default=5000)
    max_reports = Column(Integer, nullable=False, default=500)
    max_api_requests_per_min = Column(Integer, nullable=False, default=120)
    features = Column(JSONB, nullable=False, default=dict)
    is_active = Column(Boolean, nullable=False, default=True)
    is_public = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "code": self.code,
            "name": self.name,
            "description": self.description,
            "currency": self.currency,
            "monthly_price": dec_str(self.monthly_price),
            "yearly_price": dec_str(self.yearly_price),
            "trial_days": self.trial_days,
            "grace_period_days": self.grace_period_days,
            "max_users": self.max_users,
            "max_branches": self.max_branches,
            "max_districts": self.max_districts,
            "max_storage_mb": self.max_storage_mb,
            "max_monthly_transactions": self.max_monthly_transactions,
            "max_reports": self.max_reports,
            "max_api_requests_per_min": self.max_api_requests_per_min,
            "features": self.features or {},
            "is_active": self.is_active,
            "is_public": self.is_public,
            "sort_order": self.sort_order,
        }


class SubscriptionHistory(TimestampMixin, db.Model):
    __tablename__ = "subscription_history"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    subscription_id = Column(UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="CASCADE"), nullable=False)
    event_type = Column(String(40), nullable=False)
    old_plan_code = Column(String(40), nullable=True)
    new_plan_code = Column(String(40), nullable=True)
    old_status = Column(String(24), nullable=True)
    new_status = Column(String(24), nullable=True)
    billing_cycle = Column(String(16), nullable=True)
    reason = Column(Text, nullable=True)
    actor_user_id = Column(UUID(as_uuid=True), nullable=True)
    metadata_json = Column("metadata", JSONB, nullable=False, default=dict)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "subscription_id": str(self.subscription_id),
            "event_type": self.event_type,
            "old_plan_code": self.old_plan_code,
            "new_plan_code": self.new_plan_code,
            "old_status": self.old_status,
            "new_status": self.new_status,
            "billing_cycle": self.billing_cycle,
            "reason": self.reason,
            "actor_user_id": _u(self.actor_user_id),
            "metadata": self.metadata_json or {},
            "created_at": _dt(self.created_at),
        }


class SubscriptionInvoice(TimestampMixin, db.Model):
    __tablename__ = "subscription_invoices"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    subscription_id = Column(UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="RESTRICT"), nullable=False)
    invoice_number = Column(String(80), nullable=False, unique=True)
    invoice_date = Column(Date, nullable=False)
    due_date = Column(Date, nullable=False)
    billing_period_start = Column(Date, nullable=False)
    billing_period_end = Column(Date, nullable=False)
    plan_code = Column(String(40), nullable=False)
    plan_name_snapshot = Column(String(140), nullable=False)
    billing_cycle = Column(String(16), nullable=False)
    currency = Column(String(10), nullable=False, default="PKR")
    subtotal = Column(Numeric(18, 4), nullable=False, default=0)
    discount_amount = Column(Numeric(18, 4), nullable=False, default=0)
    tax_rate_percent = Column(Numeric(8, 4), nullable=False, default=0)
    tax_amount = Column(Numeric(18, 4), nullable=False, default=0)
    total_amount = Column(Numeric(18, 4), nullable=False, default=0)
    paid_amount = Column(Numeric(18, 4), nullable=False, default=0)
    balance_due = Column(Numeric(18, 4), nullable=False, default=0)
    status = Column(String(24), nullable=False, default="unpaid")
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)

    def to_dict(self, *, organization_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "subscription_id": str(self.subscription_id),
            "invoice_number": self.invoice_number,
            "invoice_date": _dt(self.invoice_date),
            "due_date": _dt(self.due_date),
            "billing_period_start": _dt(self.billing_period_start),
            "billing_period_end": _dt(self.billing_period_end),
            "plan_code": self.plan_code,
            "plan_name_snapshot": self.plan_name_snapshot,
            "billing_cycle": self.billing_cycle,
            "currency": self.currency,
            "subtotal": dec_str(self.subtotal),
            "discount_amount": dec_str(self.discount_amount),
            "tax_rate_percent": dec_str(self.tax_rate_percent),
            "tax_amount": dec_str(self.tax_amount),
            "total_amount": dec_str(self.total_amount),
            "paid_amount": dec_str(self.paid_amount),
            "balance_due": dec_str(self.balance_due),
            "status": self.status,
            "journal_entry_id": _u(self.journal_entry_id),
            "notes": self.notes,
            "created_at": _dt(self.created_at),
        }
        if organization_name is not None:
            data["organization_name"] = organization_name
        return data


class PaymentTransaction(TimestampMixin, db.Model):
    __tablename__ = "payment_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    subscription_id = Column(UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="RESTRICT"), nullable=False)
    subscription_invoice_id = Column(UUID(as_uuid=True), ForeignKey("subscription_invoices.id", ondelete="RESTRICT"), nullable=True)
    provider = Column(String(40), nullable=False, default="sandbox")
    provider_mode = Column(String(20), nullable=False, default="sandbox")
    checkout_session_id = Column(String(160), nullable=True, unique=True)
    provider_payment_id = Column(String(160), nullable=True)
    provider_refund_id = Column(String(160), nullable=True)
    amount = Column(Numeric(18, 4), nullable=False)
    refund_amount = Column(Numeric(18, 4), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="PKR")
    status = Column(String(24), nullable=False, default="checkout_created")
    payment_method_summary = Column(String(120), nullable=True)
    receipt_number = Column(String(80), nullable=True)
    failure_reason = Column(Text, nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    refunded_at = Column(DateTime(timezone=True), nullable=True)
    journal_entry_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(String(120), nullable=True)
    metadata_json = Column("metadata", JSONB, nullable=False, default=dict)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "subscription_id": str(self.subscription_id),
            "subscription_invoice_id": _u(self.subscription_invoice_id),
            "provider": self.provider,
            "provider_mode": self.provider_mode,
            "checkout_session_id": self.checkout_session_id,
            "provider_payment_id": self.provider_payment_id,
            "provider_refund_id": self.provider_refund_id,
            "amount": dec_str(self.amount),
            "refund_amount": dec_str(self.refund_amount),
            "currency": self.currency,
            "status": self.status,
            "payment_method_summary": self.payment_method_summary,
            "receipt_number": self.receipt_number,
            "failure_reason": self.failure_reason,
            "verified_at": _dt(self.verified_at),
            "refunded_at": _dt(self.refunded_at),
            "journal_entry_id": _u(self.journal_entry_id),
            "created_at": _dt(self.created_at),
        }


class PaymentWebhookEvent(TimestampMixin, db.Model):
    __tablename__ = "payment_webhook_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider = Column(String(40), nullable=False)
    event_id = Column(String(160), nullable=False)
    event_type = Column(String(80), nullable=False)
    signature_valid = Column(Boolean, nullable=False, default=False)
    payload_hash = Column(String(128), nullable=False)
    processing_status = Column(String(24), nullable=False, default="received")
    organization_id = Column(UUID(as_uuid=True), nullable=True)
    payment_transaction_id = Column(UUID(as_uuid=True), nullable=True)
    error_message = Column(Text, nullable=True)
    processed_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "provider": self.provider,
            "event_id": self.event_id,
            "event_type": self.event_type,
            "signature_valid": self.signature_valid,
            "processing_status": self.processing_status,
            "organization_id": _u(self.organization_id),
            "payment_transaction_id": _u(self.payment_transaction_id),
            "error_message": self.error_message,
            "processed_at": _dt(self.processed_at),
            "created_at": _dt(self.created_at),
        }


class OrganizationUsageSnapshot(TimestampMixin, db.Model):
    __tablename__ = "organization_usage_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    period_month = Column(String(7), nullable=False)
    users_count = Column(Integer, nullable=False, default=0)
    branches_count = Column(Integer, nullable=False, default=0)
    districts_count = Column(Integer, nullable=False, default=0)
    storage_mb = Column(Numeric(14, 2), nullable=False, default=0)
    monthly_transactions_count = Column(Integer, nullable=False, default=0)
    reports_generated_count = Column(Integer, nullable=False, default=0)
    api_requests_count = Column(Integer, nullable=False, default=0)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "period_month": self.period_month,
            "users_count": self.users_count,
            "branches_count": self.branches_count,
            "districts_count": self.districts_count,
            "storage_mb": str(self.storage_mb),
            "monthly_transactions_count": self.monthly_transactions_count,
            "reports_generated_count": self.reports_generated_count,
            "api_requests_count": self.api_requests_count,
        }


class PlatformNotification(TimestampMixin, db.Model):
    __tablename__ = "platform_notifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    event_type = Column(String(48), nullable=False)
    channel = Column(String(16), nullable=False, default="in_app")
    recipient_email = Column(String(255), nullable=True)
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    delivery_status = Column(String(28), nullable=False, default="sent")
    retry_count = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    metadata_json = Column("metadata", JSONB, nullable=False, default=dict)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "event_type": self.event_type,
            "channel": self.channel,
            "recipient_email": self.recipient_email,
            "title": self.title,
            "message": self.message,
            "delivery_status": self.delivery_status,
            "retry_count": self.retry_count,
            "last_error": self.last_error,
            "read_at": _dt(self.read_at),
            "sent_at": _dt(self.sent_at),
            "metadata": self.metadata_json or {},
            "created_at": _dt(self.created_at),
        }


class PlatformAuditLog(TimestampMixin, db.Model):
    __tablename__ = "platform_audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_user_id = Column(UUID(as_uuid=True), nullable=False)
    target_organization_id = Column(UUID(as_uuid=True), nullable=True)
    action = Column(String(120), nullable=False)
    resource_type = Column(String(80), nullable=False)
    resource_id = Column(UUID(as_uuid=True), nullable=True)
    reason = Column(Text, nullable=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(300), nullable=True)
    details = Column(JSONB, nullable=False, default=dict)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "actor_user_id": str(self.actor_user_id),
            "target_organization_id": _u(self.target_organization_id),
            "action": self.action,
            "resource_type": self.resource_type,
            "resource_id": _u(self.resource_id),
            "reason": self.reason,
            "ip_address": self.ip_address,
            "details": self.details or {},
            "created_at": _dt(self.created_at),
        }


class PlatformSetting(TimestampMixin, db.Model):
    __tablename__ = "platform_settings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(80), nullable=False, unique=True)
    value = Column(JSONB, nullable=False, default=dict)
    description = Column(Text, nullable=True)
    updated_by = Column(UUID(as_uuid=True), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "key": self.key,
            "value": self.value or {},
            "description": self.description,
            "updated_at": _dt(self.updated_at),
        }
