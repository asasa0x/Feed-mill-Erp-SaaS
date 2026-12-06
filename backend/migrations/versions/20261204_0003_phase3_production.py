"""Phase 3 production & manufacturing management schema, RLS policies, and permissions.

Revision ID: 20261204_0003
Revises: 20261204_0002
Create Date: 2026-12-04
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "20261204_0003"
down_revision = "20261204_0002"
branch_labels = None
depends_on = None

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "database" / "migrations"


def _run_sql_file(filename: str) -> None:
    sql = (MIGRATIONS_DIR / filename).read_text(encoding="utf-8")
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run_sql_file("007_phase3_production_schema.sql")
    _run_sql_file("008_phase3_production_rls.sql")
    _run_sql_file("009_phase3_seed_production_permissions.sql")


def downgrade() -> None:
    sql = """
    ALTER TABLE stock_transactions DROP CONSTRAINT IF EXISTS fk_stock_tx_org_batch;
    ALTER TABLE stock_transactions DROP COLUMN IF EXISTS source_batch_id;
    ALTER TABLE stock_transactions DROP CONSTRAINT IF EXISTS stock_transactions_transaction_type_check;
    ALTER TABLE stock_transactions
        ADD CONSTRAINT stock_transactions_transaction_type_check
        CHECK (transaction_type IN (
            'opening_stock', 'stock_in', 'stock_out',
            'adjustment_in', 'adjustment_out', 'adjustment_reversal',
            'transfer_out', 'transfer_in'
        ));

    DROP TABLE IF EXISTS production_audit_logs CASCADE;
    DROP TABLE IF EXISTS production_cost_records CASCADE;
    DROP TABLE IF EXISTS production_quality_checks CASCADE;
    DROP TABLE IF EXISTS production_quality_parameters CASCADE;
    DROP TABLE IF EXISTS production_wastage CASCADE;
    DROP TABLE IF EXISTS production_outputs CASCADE;
    DROP TABLE IF EXISTS production_material_issue_items CASCADE;
    DROP TABLE IF EXISTS production_material_issues CASCADE;
    DROP TABLE IF EXISTS production_batches CASCADE;
    DROP TABLE IF EXISTS production_plan_items CASCADE;
    DROP TABLE IF EXISTS production_plans CASCADE;
    DROP TABLE IF EXISTS production_formula_items CASCADE;
    DROP TABLE IF EXISTS production_formulas CASCADE;

    DELETE FROM permissions WHERE category = 'production';
    """
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)
