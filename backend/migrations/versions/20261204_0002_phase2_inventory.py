"""Phase 2 multi-branch inventory management schema, RLS policies, and permissions.

Revision ID: 20261204_0002
Revises: 20261203_0001
Create Date: 2026-12-04
"""

from pathlib import Path
from alembic import op
import sqlalchemy as sa

revision = "20261204_0002"
down_revision = "20261203_0001"
branch_labels = None
depends_on = None


def _sql_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "database" / "migrations"


def upgrade() -> None:
    sql_dir = _sql_dir()
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        for filename in (
            "004_phase2_inventory_schema.sql",
            "005_phase2_inventory_rls.sql",
            "006_phase2_seed_inventory_permissions.sql",
        ):
            sql = (sql_dir / filename).read_text(encoding="utf-8")
            cur.execute(sql)


def downgrade() -> None:
    tables = [
        "inventory_alerts",
        "stock_transfer_items",
        "stock_transfers",
        "stock_adjustments",
        "stock_opening_balances",
        "stock_transaction_items",
        "stock_transactions",
        "inventory_balances",
        "warehouses",
        "product_packaging",
        "inventory_products",
        "product_units",
        "product_categories",
    ]
    for table in tables:
        op.execute(sa.text(f"DROP TABLE IF EXISTS {table} CASCADE;"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS fn_clear_source_in_transit(UUID, UUID, UUID, NUMERIC) CASCADE;"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS app_branch_authorized(UUID, UUID) CASCADE;"))
