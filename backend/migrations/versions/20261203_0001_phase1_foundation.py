"""Phase 1 foundation schema, RLS policies, and canonical permissions seed.

Revision ID: 20261203_0001
Revises:
Create Date: 2026-12-03
"""

from pathlib import Path
from alembic import op
import sqlalchemy as sa

revision = "20261203_0001"
down_revision = None
branch_labels = None
depends_on = None


def _sql_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "database" / "migrations"


def upgrade() -> None:
    sql_dir = _sql_dir()
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        for filename in (
            "001_phase1_schema.sql",
            "002_phase1_rls.sql",
            "003_seed_permissions.sql",
        ):
            sql = (sql_dir / filename).read_text(encoding="utf-8")
            cur.execute(sql)


def downgrade() -> None:
    tables = [
        "audit_logs",
        "subscriptions",
        "user_branch_assignments",
        "role_permissions",
        "permissions",
        "user_profiles",
        "roles",
        "branches",
        "districts",
        "organizations",
    ]
    for table in tables:
        op.execute(sa.text(f"DROP TABLE IF EXISTS {table} CASCADE;"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS set_updated_at() CASCADE;"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS app_current_org_id() CASCADE;"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS app_current_user_id() CASCADE;"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS app_current_district_id() CASCADE;"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS app_current_scope_level() CASCADE;"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS app_is_system_bootstrap() CASCADE;"))
