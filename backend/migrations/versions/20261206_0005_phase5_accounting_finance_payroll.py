"""Phase 5 accounting, finance & payroll schema, RLS, and permissions.

Revision ID: 20261206_0005
Revises: 20261205_0004
Create Date: 2026-12-06
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "20261206_0005"
down_revision = "20261205_0004"
branch_labels = None
depends_on = None

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "database" / "migrations"


def _run_sql_file(filename: str) -> None:
    sql = (MIGRATIONS_DIR / filename).read_text(encoding="utf-8")
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run_sql_file("013_phase5_accounting_finance_payroll_schema.sql")
    _run_sql_file("014_phase5_accounting_finance_payroll_rls.sql")
    _run_sql_file("015_phase5_seed_accounting_finance_payroll_permissions.sql")


def downgrade() -> None:
    sql = """
    DROP TABLE IF EXISTS payroll_payments CASCADE;
    DROP TABLE IF EXISTS payroll_run_items CASCADE;
    DROP TABLE IF EXISTS payroll_runs CASCADE;
    DROP TABLE IF EXISTS employee_salary_structure_items CASCADE;
    DROP TABLE IF EXISTS employee_salary_structures CASCADE;
    DROP TABLE IF EXISTS salary_components CASCADE;
    DROP TABLE IF EXISTS employees CASCADE;
    DROP TABLE IF EXISTS expenses CASCADE;
    DROP TABLE IF EXISTS expense_categories CASCADE;
    DROP TABLE IF EXISTS customer_payments CASCADE;
    DROP TABLE IF EXISTS customer_credit_notes CASCADE;
    DROP TABLE IF EXISTS customer_invoice_items CASCADE;
    DROP TABLE IF EXISTS customer_invoices CASCADE;
    DROP TABLE IF EXISTS supplier_payments CASCADE;
    DROP TABLE IF EXISTS supplier_credit_notes CASCADE;
    DROP TABLE IF EXISTS supplier_invoice_items CASCADE;
    DROP TABLE IF EXISTS supplier_invoices CASCADE;
    DROP TABLE IF EXISTS cash_bank_transactions CASCADE;
    DROP TABLE IF EXISTS cash_bank_accounts CASCADE;
    DROP TABLE IF EXISTS journal_entry_lines CASCADE;
    DROP TABLE IF EXISTS journal_entries CASCADE;
    DROP TABLE IF EXISTS accounting_mappings CASCADE;
    DROP TABLE IF EXISTS tax_rates CASCADE;
    DROP TABLE IF EXISTS accounting_periods CASCADE;
    DROP TABLE IF EXISTS fiscal_years CASCADE;
    DROP TABLE IF EXISTS chart_of_accounts CASCADE;

    DELETE FROM permissions WHERE category IN ('accounting', 'finance', 'payroll');
    """
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)
