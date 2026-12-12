"""Khata party ledger additive schema, advance allocations, RLS & invoice dedup indexes.

Revision ID: 20261212_0008
Revises: 20261210_0007
Create Date: 2026-12-12
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "20261212_0008"
down_revision = "20261210_0007"
branch_labels = None
depends_on = None

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "database" / "migrations"


def upgrade() -> None:
    sql = (MIGRATIONS_DIR / "020_phase8_khata_party_ledger.sql").read_text(
        encoding="utf-8"
    )
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)


def downgrade() -> None:
    sql = """
    DROP INDEX IF EXISTS public.uq_cinv_org_dispatch;
    DROP INDEX IF EXISTS public.uq_sinv_org_receipt;

    DROP TABLE IF EXISTS public.party_advance_allocations CASCADE;

    ALTER TABLE customer_payments DROP CONSTRAINT IF EXISTS chk_cpay_unallocated_bounds;
    ALTER TABLE customer_payments DROP COLUMN IF EXISTS unallocated_amount;
    ALTER TABLE customer_payments DROP COLUMN IF EXISTS is_advance;

    ALTER TABLE supplier_payments DROP CONSTRAINT IF EXISTS chk_spay_unallocated_bounds;
    ALTER TABLE supplier_payments DROP COLUMN IF EXISTS unallocated_amount;
    ALTER TABLE supplier_payments DROP COLUMN IF EXISTS is_advance;

    DROP INDEX IF EXISTS public.idx_customers_org_opening_je;
    ALTER TABLE customers DROP CONSTRAINT IF EXISTS fk_customers_org_opening_je;
    ALTER TABLE customers DROP CONSTRAINT IF EXISTS chk_customers_opening_balance_type;
    ALTER TABLE customers DROP CONSTRAINT IF EXISTS chk_customers_opening_balance_nonneg;
    ALTER TABLE customers DROP COLUMN IF EXISTS opening_balance_journal_id;
    ALTER TABLE customers DROP COLUMN IF EXISTS opening_balance_date;
    ALTER TABLE customers DROP COLUMN IF EXISTS opening_balance_type;
    ALTER TABLE customers DROP COLUMN IF EXISTS opening_balance;

    DROP INDEX IF EXISTS public.idx_suppliers_org_opening_je;
    ALTER TABLE suppliers DROP CONSTRAINT IF EXISTS fk_suppliers_org_opening_je;
    ALTER TABLE suppliers DROP CONSTRAINT IF EXISTS chk_suppliers_opening_balance_type;
    ALTER TABLE suppliers DROP CONSTRAINT IF EXISTS chk_suppliers_opening_balance_nonneg;
    ALTER TABLE suppliers DROP COLUMN IF EXISTS opening_balance_journal_id;
    ALTER TABLE suppliers DROP COLUMN IF EXISTS opening_balance_date;
    ALTER TABLE suppliers DROP COLUMN IF EXISTS opening_balance_type;
    ALTER TABLE suppliers DROP COLUMN IF EXISTS opening_balance;
    """
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)
