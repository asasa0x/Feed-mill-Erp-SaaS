from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import func, select

from app.extensions import db
from app.models.entities import (
    Organization,
    Permission,
    Role,
    RolePermission,
    Subscription,
    UserProfile,
)
from app.models.inventory import ProductUnit
from app.models.saas import PlatformNotification, SubscriptionHistory, SubscriptionPlan
from app.security.auth_provider import AuthProviderError, auth_provider
from app.security.rbac import DEFAULT_ORG_ROLES
from app.security.rls import activate_system_bootstrap
from app.security.sanitize import slugify
from app.services.audit_service import record_audit_event


class ProvisioningError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _generate_unique_slug(org_name: str) -> str:
    base = slugify(org_name)
    candidate = base
    suffix = 1
    while (
        db.session.execute(
            select(Organization.id).where(Organization.slug == candidate)
        ).scalar_one_or_none()
        is not None
    ):
        suffix += 1
        candidate = f"{base}-{suffix}"
    return candidate


def register_organization_and_owner(payload) -> tuple[Organization, UserProfile, Role]:
    """Transactionally provisions an organization, default RBAC roles, permissions, subscription, and owner."""
    activate_system_bootstrap(db.session)

    normalized_email = str(payload.owner_email).strip().lower()

    existing_user = db.session.execute(
        select(UserProfile.id).where(func.lower(UserProfile.email) == normalized_email)
    ).scalar_one_or_none()
    if existing_user is not None:
        raise ProvisioningError(
            "EMAIL_ALREADY_REGISTERED",
            "An account with this email address already exists.",
            409,
        )

    # Create identity in auth provider first (rolled back if DB transaction fails)
    try:
        auth_user_id, password_hash = auth_provider.create_auth_user(
            email=normalized_email,
            password=payload.password,
            full_name=payload.owner_full_name,
        )
    except AuthProviderError as exc:
        raise ProvisioningError(exc.code, exc.message, exc.status_code) from exc

    try:
        slug = _generate_unique_slug(payload.organization_name)
        org = Organization(
            name=payload.organization_name,
            slug=slug,
            legal_name=payload.legal_name or payload.organization_name,
            registration_number=payload.registration_number,
            tax_id=payload.tax_id,
            contact_email=normalized_email,
            contact_phone=payload.contact_phone or payload.owner_phone,
            address=payload.address,
            country=payload.country,
            currency=payload.currency,
            timezone=payload.timezone,
            status="active",
            settings={
                "fiscal_year_start_month": 7,
                "default_weight_unit": "kg",
                "bag_standard_weight_kg": 50,
            },
        )
        db.session.add(org)
        db.session.flush()

        # Load canonical permissions catalog
        all_perms = db.session.execute(select(Permission)).scalars().all()
        perm_by_code = {p.code: p for p in all_perms}
        if not perm_by_code:
            raise ProvisioningError(
                "PERMISSIONS_NOT_SEEDED",
                "Database permissions catalog is empty. Run migrations first.",
                500,
            )

        owner_role: Role | None = None
        for role_def in DEFAULT_ORG_ROLES:
            role = Role(
                organization_id=org.id,
                code=role_def["code"],
                name=role_def["name"],
                module=role_def["module"],
                scope_level=role_def["scope_level"],
                description=role_def["description"],
                is_system=True,
                is_active=True,
            )
            db.session.add(role)
            db.session.flush()

            for perm_code in role_def["permissions"]:
                perm = perm_by_code.get(perm_code)
                if perm is not None:
                    db.session.add(
                        RolePermission(
                            organization_id=org.id,
                            role_id=role.id,
                            permission_id=perm.id,
                        )
                    )
            if role.code == "company_owner":
                owner_role = role

        assert owner_role is not None

        owner_profile = UserProfile(
            organization_id=org.id,
            auth_user_id=auth_user_id,
            role_id=owner_role.id,
            email=normalized_email,
            full_name=payload.owner_full_name,
            phone=payload.owner_phone,
            job_title="Company Owner",
            password_hash=password_hash,
            is_active=True,
        )
        db.session.add(owner_profile)
        db.session.flush()

        org.owner_user_id = owner_profile.id

        now = datetime.now(timezone.utc)
        trial_plan = db.session.execute(
            select(SubscriptionPlan).where(SubscriptionPlan.code == "starter_trial")
        ).scalar_one_or_none()
        trial_days = trial_plan.trial_days if trial_plan else 30
        grace_days = trial_plan.grace_period_days if trial_plan else 7
        trial_end = now + timedelta(days=trial_days)

        subscription = Subscription(
            organization_id=org.id,
            plan_id=trial_plan.id if trial_plan else None,
            plan_code="starter_trial",
            billing_cycle="monthly",
            status="trialing",
            max_branches=trial_plan.max_branches if trial_plan else 10,
            max_users=trial_plan.max_users if trial_plan else 50,
            max_districts=trial_plan.max_districts if trial_plan else 10,
            max_storage_mb=trial_plan.max_storage_mb if trial_plan else 2048,
            max_monthly_transactions=trial_plan.max_monthly_transactions if trial_plan else 5000,
            trial_ends_at=trial_end,
            grace_period_ends_at=trial_end + timedelta(days=grace_days),
            current_period_start=now,
            current_period_end=trial_end,
            next_billing_date=trial_end,
            billing_email=normalized_email,
            billing_company_name=org.legal_name or org.name,
            billing_tax_id=org.tax_id,
            billing_address=org.address,
            metadata_json={"phase": "phase_6_saas"},
        )
        db.session.add(subscription)
        db.session.flush()

        db.session.add(
            SubscriptionHistory(
                organization_id=org.id,
                subscription_id=subscription.id,
                event_type="trial_started",
                new_plan_code="starter_trial",
                new_status="trialing",
                billing_cycle="monthly",
                actor_user_id=owner_profile.id,
                reason="Initial organization trial provisioned upon registration.",
            )
        )
        db.session.add(
            PlatformNotification(
                organization_id=org.id,
                event_type="trial_starting",
                channel="in_app",
                recipient_email=normalized_email,
                title=f"Welcome to FeedMill ERP — {trial_days}-Day Trial Active",
                message=f"Your Free/Trial subscription is active until {trial_end.date().isoformat()}.",
                delivery_status="sent",
                sent_at=now,
            )
        )

        # Provision standard KG and BAG units for the organization
        db.session.add_all(
            [
                ProductUnit(
                    organization_id=org.id,
                    code="KG",
                    name="Kilogram",
                    unit_type="weight",
                    base_factor_kg=1,
                    is_system=True,
                    is_active=True,
                ),
                ProductUnit(
                    organization_id=org.id,
                    code="BAG",
                    name="Bag (Configured Packaging)",
                    unit_type="package",
                    base_factor_kg=None,
                    is_system=True,
                    is_active=True,
                ),
            ]
        )

        record_audit_event(
            organization_id=org.id,
            actor_user_id=owner_profile.id,
            action="organization.registered",
            resource_type="organization",
            resource_id=org.id,
            details={"slug": org.slug, "owner_email": normalized_email},
        )

        db.session.commit()
        return org, owner_profile, owner_role
    except Exception:
        db.session.rollback()
        auth_provider.delete_auth_user_best_effort(auth_user_id)
        raise

