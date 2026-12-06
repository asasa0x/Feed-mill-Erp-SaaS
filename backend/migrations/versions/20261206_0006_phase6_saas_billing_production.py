"""Phase 6 SaaS subscriptions, billing, payment gateway, notifications & super admin.

Revision ID: 20261206_0006
Revises: 20261206_0005
Create Date: 2026-12-06
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "20261206_0006"
down_revision = "20261206_0005"
branch_labels = None
depends_on = None

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "database" / "migrations"


def _run_sql_file(filename: str) -> None:
    sql = (MIGRATIONS_DIR / filename).read_text(encoding="utf-8")
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run_sql_file("016_phase6_saas_subscriptions_billing_schema.sql")
    _run_sql_file("017_phase6_saas_rls.sql")
    _run_sql_file("018_phase6_seed_saas_permissions.sql")


def downgrade() -> None:
    sql = """
    DROP TABLE IF EXISTS platform_settings CASCADE;
    DROP TABLE IF EXISTS platform_audit_logs CASCADE;
    DROP TABLE IF EXISTS platform_notifications CASCADE;
    DROP TABLE IF EXISTS organization_usage_snapshots CASCADE;
    DROP TABLE IF EXISTS payment_webhook_events CASCADE;
    DROP TABLE IF EXISTS payment_transactions CASCADE;
    DROP TABLE IF EXISTS subscription_invoices CASCADE;
    DROP TABLE IF EXISTS subscription_history CASCADE;

    ALTER TABLE subscriptions DROP COLUMN IF EXISTS plan_id;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS billing_cycle;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS max_districts;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS max_storage_mb;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS max_monthly_transactions;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS grace_period_ends_at;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS next_billing_date;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS cancelled_at;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS cancel_at_period_end;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS auto_renew;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS billing_email;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS billing_company_name;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS billing_tax_id;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS billing_address;
    ALTER TABLE user_profiles DROP COLUMN IF EXISTS is_platform_super_admin;

    DROP TABLE IF EXISTS subscription_plans CASCADE;
    DROP FUNCTION IF EXISTS app_is_platform_super_admin() CASCADE;
    DELETE FROM permissions WHERE category = 'saas_billing';
    """
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)
