import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


class Organization(TimestampMixin, db.Model):
    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'suspended', 'inactive')",
            name="ck_organizations_status",
        ),
        UniqueConstraint("slug", name="uq_organizations_slug"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(160), nullable=False)
    slug = Column(String(120), nullable=False)
    legal_name = Column(String(200), nullable=True)
    registration_number = Column(String(100), nullable=True)
    tax_id = Column(String(100), nullable=True)
    contact_email = Column(String(255), nullable=False)
    contact_phone = Column(String(50), nullable=True)
    address = Column(Text, nullable=True)
    country = Column(String(80), nullable=False, default="Pakistan")
    currency = Column(String(10), nullable=False, default="PKR")
    timezone = Column(String(64), nullable=False, default="Asia/Karachi")
    status = Column(String(24), nullable=False, default="active")
    owner_user_id = Column(UUID(as_uuid=True), nullable=True)
    settings = Column(JSONB, nullable=False, default=dict)

    subscription = relationship(
        "Subscription", back_populates="organization", uselist=False, lazy="select"
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "slug": self.slug,
            "legal_name": self.legal_name,
            "registration_number": self.registration_number,
            "tax_id": self.tax_id,
            "contact_email": self.contact_email,
            "contact_phone": self.contact_phone,
            "address": self.address,
            "country": self.country,
            "currency": self.currency,
            "timezone": self.timezone,
            "status": self.status,
            "owner_user_id": str(self.owner_user_id) if self.owner_user_id else None,
            "settings": self.settings or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class District(TimestampMixin, db.Model):
    __tablename__ = "districts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_districts_org_id"),
        UniqueConstraint("organization_id", "code", name="uq_districts_org_code"),
        Index("idx_districts_org_active", "organization_id", "is_active"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name = Column(String(140), nullable=False)
    code = Column(String(40), nullable=False)
    region = Column(String(120), nullable=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)

    branches = relationship("Branch", back_populates="district", lazy="select")

    def to_dict(self, branch_count: int | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "name": self.name,
            "code": self.code,
            "region": self.region,
            "description": self.description,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if branch_count is not None:
            data["branch_count"] = branch_count
        return data


class Branch(TimestampMixin, db.Model):
    __tablename__ = "branches"
    __table_args__ = (
        CheckConstraint(
            "branch_type IN ('mill_branch', 'warehouse', 'distribution_depot', 'head_office')",
            name="ck_branches_type",
        ),
        ForeignKeyConstraint(
            ["organization_id", "district_id"],
            ["districts.organization_id", "districts.id"],
            ondelete="RESTRICT",
            name="fk_branches_org_district",
        ),
        UniqueConstraint("organization_id", "id", name="uq_branches_org_id"),
        UniqueConstraint("organization_id", "code", name="uq_branches_org_code"),
        Index("idx_branches_org_district", "organization_id", "district_id"),
        Index("idx_branches_org_active", "organization_id", "is_active"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    district_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String(160), nullable=False)
    code = Column(String(40), nullable=False)
    address = Column(Text, nullable=True)
    phone = Column(String(50), nullable=True)
    email = Column(String(255), nullable=True)
    branch_type = Column(String(40), nullable=False, default="mill_branch")
    is_active = Column(Boolean, nullable=False, default=True)

    district = relationship(
        "District",
        back_populates="branches",
        primaryjoin="and_(Branch.organization_id==District.organization_id, Branch.district_id==District.id)",
        foreign_keys=[organization_id, district_id],
        overlaps="branches",
    )

    def to_dict(self, district_name: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "district_id": str(self.district_id),
            "name": self.name,
            "code": self.code,
            "address": self.address,
            "phone": self.phone,
            "email": self.email,
            "branch_type": self.branch_type,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if district_name is not None:
            data["district_name"] = district_name
        return data


class Role(TimestampMixin, db.Model):
    __tablename__ = "roles"
    __table_args__ = (
        CheckConstraint("module IN ('admin', 'accountant')", name="ck_roles_module"),
        CheckConstraint(
            "scope_level IN ('organization', 'district', 'branch')",
            name="ck_roles_scope_level",
        ),
        UniqueConstraint("organization_id", "id", name="uq_roles_org_id"),
        UniqueConstraint("organization_id", "code", name="uq_roles_org_code"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    code = Column(String(64), nullable=False)
    name = Column(String(120), nullable=False)
    module = Column(String(24), nullable=False)
    scope_level = Column(String(24), nullable=False)
    description = Column(Text, nullable=True)
    is_system = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(self, permissions: list[str] | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "code": self.code,
            "name": self.name,
            "module": self.module,
            "scope_level": self.scope_level,
            "description": self.description,
            "is_system": self.is_system,
            "is_active": self.is_active,
        }
        if permissions is not None:
            data["permissions"] = sorted(permissions)
        return data


class Permission(TimestampMixin, db.Model):
    __tablename__ = "permissions"
    __table_args__ = (
        CheckConstraint(
            "module IN ('admin', 'accountant')", name="ck_permissions_module"
        ),
        UniqueConstraint("code", name="uq_permissions_code"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(100), nullable=False)
    name = Column(String(160), nullable=False)
    module = Column(String(24), nullable=False)
    category = Column(String(64), nullable=False)
    description = Column(Text, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "code": self.code,
            "name": self.name,
            "module": self.module,
            "category": self.category,
            "description": self.description,
        }


class RolePermission(TimestampMixin, db.Model):
    __tablename__ = "role_permissions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "role_id"],
            ["roles.organization_id", "roles.id"],
            ondelete="CASCADE",
            name="fk_role_permissions_org_role",
        ),
        UniqueConstraint(
            "organization_id", "role_id", "permission_id", name="uq_role_permissions_unique"
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role_id = Column(UUID(as_uuid=True), nullable=False)
    permission_id = Column(
        UUID(as_uuid=True),
        ForeignKey("permissions.id", ondelete="CASCADE"),
        nullable=False,
    )


class UserProfile(TimestampMixin, db.Model):
    __tablename__ = "user_profiles"
    __table_args__ = (
        UniqueConstraint("auth_user_id", name="uq_user_profiles_auth_user_id"),
        UniqueConstraint("organization_id", "id", name="uq_user_profiles_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "role_id"],
            ["roles.organization_id", "roles.id"],
            ondelete="RESTRICT",
            name="fk_user_profiles_org_role",
        ),
        ForeignKeyConstraint(
            ["organization_id", "district_id"],
            ["districts.organization_id", "districts.id"],
            ondelete="RESTRICT",
            name="fk_user_profiles_org_district",
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    auth_user_id = Column(UUID(as_uuid=True), nullable=False)
    role_id = Column(UUID(as_uuid=True), nullable=False)
    district_id = Column(UUID(as_uuid=True), nullable=True)
    email = Column(String(255), nullable=False)
    full_name = Column(String(160), nullable=False)
    phone = Column(String(50), nullable=True)
    job_title = Column(String(120), nullable=True)
    password_hash = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    is_platform_super_admin = Column(Boolean, nullable=False, default=False)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    token_revoked_before = Column(DateTime(timezone=True), nullable=True)

    def to_dict(
        self,
        role: Role | None = None,
        branch_assignments: list[dict] | None = None,
        district_name: str | None = None,
    ) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "auth_user_id": str(self.auth_user_id),
            "role_id": str(self.role_id),
            "district_id": str(self.district_id) if self.district_id else None,
            "email": self.email,
            "full_name": self.full_name,
            "phone": self.phone,
            "job_title": self.job_title,
            "is_active": self.is_active,
            "is_platform_super_admin": bool(self.is_platform_super_admin),
            "last_login_at": self.last_login_at.isoformat() if self.last_login_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if role is not None:
            data["role"] = {
                "id": str(role.id),
                "code": role.code,
                "name": role.name,
                "module": role.module,
                "scope_level": role.scope_level,
            }
        if district_name is not None:
            data["district_name"] = district_name
        if branch_assignments is not None:
            data["branch_assignments"] = branch_assignments
        return data


class UserBranchAssignment(TimestampMixin, db.Model):
    __tablename__ = "user_branch_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["user_profiles.organization_id", "user_profiles.id"],
            ondelete="CASCADE",
            name="fk_uba_org_user",
        ),
        ForeignKeyConstraint(
            ["organization_id", "branch_id"],
            ["branches.organization_id", "branches.id"],
            ondelete="CASCADE",
            name="fk_uba_org_branch",
        ),
        ForeignKeyConstraint(
            ["organization_id", "assigned_by"],
            ["user_profiles.organization_id", "user_profiles.id"],
            ondelete="RESTRICT",
            name="fk_uba_org_assigned_by",
        ),
        UniqueConstraint(
            "organization_id", "user_id", "branch_id", name="uq_uba_org_user_branch"
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id = Column(UUID(as_uuid=True), nullable=False)
    branch_id = Column(UUID(as_uuid=True), nullable=False)
    assigned_by = Column(UUID(as_uuid=True), nullable=True)
    is_primary = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)

    def to_dict(self, branch_name: str | None = None, branch_code: str | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "user_id": str(self.user_id),
            "branch_id": str(self.branch_id),
            "assigned_by": str(self.assigned_by) if self.assigned_by else None,
            "is_primary": self.is_primary,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if branch_name is not None:
            data["branch_name"] = branch_name
        if branch_code is not None:
            data["branch_code"] = branch_code
        return data


class Subscription(TimestampMixin, db.Model):
    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('trial', 'trialing', 'active', 'past_due', 'suspended', 'cancelled', 'canceled', 'expired', 'paused')",
            name="ck_subscriptions_status_v6",
        ),
        UniqueConstraint("organization_id", name="uq_subscriptions_org"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    plan_id = Column(UUID(as_uuid=True), nullable=True)
    plan_code = Column(String(40), nullable=False, default="starter_trial")
    billing_cycle = Column(String(16), nullable=False, default="monthly")
    status = Column(String(24), nullable=False, default="trialing")
    max_branches = Column(Integer, nullable=False, default=10)
    max_users = Column(Integer, nullable=False, default=50)
    max_districts = Column(Integer, nullable=False, default=10)
    max_storage_mb = Column(Integer, nullable=False, default=2048)
    max_monthly_transactions = Column(Integer, nullable=False, default=5000)
    trial_ends_at = Column(DateTime(timezone=True), nullable=True)
    grace_period_ends_at = Column(DateTime(timezone=True), nullable=True)
    current_period_start = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    current_period_end = Column(DateTime(timezone=True), nullable=True)
    next_billing_date = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancel_at_period_end = Column(Boolean, nullable=False, default=False)
    auto_renew = Column(Boolean, nullable=False, default=True)
    billing_email = Column(String(255), nullable=True)
    billing_company_name = Column(String(200), nullable=True)
    billing_tax_id = Column(String(100), nullable=True)
    billing_address = Column(Text, nullable=True)
    metadata_json = Column("metadata", JSONB, nullable=False, default=dict)

    organization = relationship("Organization", back_populates="subscription")

    def to_dict(self, *, plan: dict | None = None) -> dict:
        data = {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "plan_id": str(self.plan_id) if self.plan_id else None,
            "plan_code": self.plan_code,
            "billing_cycle": self.billing_cycle,
            "status": self.status,
            "max_branches": self.max_branches,
            "max_users": self.max_users,
            "max_districts": self.max_districts,
            "max_storage_mb": self.max_storage_mb,
            "max_monthly_transactions": self.max_monthly_transactions,
            "trial_ends_at": self.trial_ends_at.isoformat() if self.trial_ends_at else None,
            "grace_period_ends_at": self.grace_period_ends_at.isoformat() if self.grace_period_ends_at else None,
            "current_period_start": (
                self.current_period_start.isoformat()
                if self.current_period_start
                else None
            ),
            "current_period_end": (
                self.current_period_end.isoformat() if self.current_period_end else None
            ),
            "next_billing_date": self.next_billing_date.isoformat() if self.next_billing_date else None,
            "cancelled_at": self.cancelled_at.isoformat() if self.cancelled_at else None,
            "cancel_at_period_end": bool(self.cancel_at_period_end),
            "auto_renew": bool(self.auto_renew),
            "billing_email": self.billing_email,
            "billing_company_name": self.billing_company_name,
            "billing_tax_id": self.billing_tax_id,
            "billing_address": self.billing_address,
            "metadata": self.metadata_json or {},
        }
        if plan is not None:
            data["plan"] = plan
        return data


class AuditLog(TimestampMixin, db.Model):
    __tablename__ = "audit_logs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["user_profiles.organization_id", "user_profiles.id"],
            ondelete="RESTRICT",
            name="fk_audit_org_actor",
        ),
        ForeignKeyConstraint(
            ["organization_id", "branch_id"],
            ["branches.organization_id", "branches.id"],
            ondelete="RESTRICT",
            name="fk_audit_org_branch",
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_user_id = Column(UUID(as_uuid=True), nullable=True)
    branch_id = Column(UUID(as_uuid=True), nullable=True)
    action = Column(String(120), nullable=False)
    resource_type = Column(String(80), nullable=False)
    resource_id = Column(UUID(as_uuid=True), nullable=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(300), nullable=True)
    details = Column(JSONB, nullable=False, default=dict)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "organization_id": str(self.organization_id),
            "actor_user_id": str(self.actor_user_id) if self.actor_user_id else None,
            "branch_id": str(self.branch_id) if self.branch_id else None,
            "action": self.action,
            "resource_type": self.resource_type,
            "resource_id": str(self.resource_id) if self.resource_id else None,
            "ip_address": self.ip_address,
            "details": self.details or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
