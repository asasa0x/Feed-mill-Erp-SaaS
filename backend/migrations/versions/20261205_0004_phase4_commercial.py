"""Phase 4 sales, purchases, suppliers, customers & order management schema, RLS, and permissions.

Revision ID: 20261205_0004
Revises: 20261204_0003
Create Date: 2026-12-05
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "20261205_0004"
down_revision = "20261204_0003"
branch_labels = None
depends_on = None

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "database" / "migrations"


def _run_sql_file(filename: str) -> None:
    sql = (MIGRATIONS_DIR / filename).read_text(encoding="utf-8")
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run_sql_file("010_phase4_commercial_schema.sql")
    _run_sql_file("011_phase4_commercial_rls.sql")
    _run_sql_file("012_phase4_seed_commercial_permissions.sql")


def downgrade() -> None:
    sql = """
    ALTER TABLE stock_transactions DROP COLUMN IF EXISTS source_purchase_receipt_id;
    ALTER TABLE stock_transactions DROP COLUMN IF EXISTS source_sales_dispatch_id;
    ALTER TABLE stock_transactions DROP CONSTRAINT IF EXISTS stock_transactions_transaction_type_check;
    ALTER TABLE stock_transactions
        ADD CONSTRAINT stock_transactions_transaction_type_check
        CHECK (transaction_type IN (
            'opening_stock', 'stock_in', 'stock_out',
            'adjustment_in', 'adjustment_out', 'adjustment_reversal',
            'transfer_out', 'transfer_in',
            'production_issue', 'production_return', 'production_output', 'production_reversal'
        ));

    DROP TABLE IF EXISTS sales_dispatch_items CASCADE;
    DROP TABLE IF EXISTS sales_dispatches CASCADE;
    DROP TABLE IF EXISTS sales_order_items CASCADE;
    DROP TABLE IF EXISTS sales_orders CASCADE;
    DROP TABLE IF EXISTS sales_quotation_items CASCADE;
    DROP TABLE IF EXISTS sales_quotations CASCADE;
    DROP TABLE IF EXISTS customers CASCADE;
    DROP TABLE IF EXISTS purchase_receipt_items CASCADE;
    DROP TABLE IF EXISTS purchase_receipts CASCADE;
    DROP TABLE IF EXISTS purchase_order_items CASCADE;
    DROP TABLE IF EXISTS purchase_orders CASCADE;
    DROP TABLE IF EXISTS purchase_requisition_items CASCADE;
    DROP TABLE IF EXISTS purchase_requisitions CASCADE;
    DROP TABLE IF EXISTS suppliers CASCADE;

    DELETE FROM permissions WHERE category IN ('purchases', 'sales', 'commercial');
    """
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)
