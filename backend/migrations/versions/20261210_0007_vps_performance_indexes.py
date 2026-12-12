"""VPS production multi-tenant FK performance indexes.

Revision ID: 20261210_0007
Revises: 20261206_0006
Create Date: 2026-12-10
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "20261210_0007"
down_revision = "20261206_0006"
branch_labels = None
depends_on = None

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "database" / "migrations"

INDEX_NAMES = [
    "idx_inv_balances_org_branch_wh",
    "idx_stock_tx_org_branch_wh",
    "idx_stock_tx_items_org_branch_wh",
    "idx_stock_transfers_org_src_wh",
    "idx_stock_transfers_org_dst_wh",
    "idx_stock_transfer_items_org_prod",
    "idx_prod_batches_org_branch_plan",
    "idx_prod_batches_org_branch_wh",
    "idx_prod_batches_org_formula",
    "idx_prod_batches_org_finished_prod",
    "idx_prod_mat_issues_org_branch_batch",
    "idx_prod_mat_issues_org_branch_wh",
    "idx_prod_mat_issues_org_stock_tx",
    "idx_prod_outputs_org_branch_batch",
    "idx_prod_outputs_org_branch_wh",
    "idx_prod_outputs_org_stock_tx",
    "idx_po_org_supplier",
    "idx_po_items_org_branch_po",
    "idx_po_items_org_prod",
    "idx_prc_org_supplier",
    "idx_prc_org_branch_po",
    "idx_prc_org_branch_wh",
    "idx_prc_items_org_receipt",
    "idx_prc_items_org_prod",
    "idx_so_org_customer",
    "idx_so_items_org_branch_so",
    "idx_so_items_org_prod",
    "idx_sd_org_customer",
    "idx_sd_org_branch_so",
    "idx_sd_org_branch_wh",
    "idx_sd_items_org_dispatch",
    "idx_sd_items_org_prod",
    "idx_je_org_fy",
    "idx_je_org_period",
    "idx_jel_org_branch",
    "idx_sinv_org_branch",
    "idx_sinv_org_journal",
    "idx_spay_org_supplier",
    "idx_spay_org_inv",
    "idx_spay_org_cba",
    "idx_cinv_org_branch",
    "idx_cinv_org_journal",
    "idx_cpay_org_customer",
    "idx_cpay_org_inv",
    "idx_cpay_org_cba",
    "idx_cbt_org_branch",
    "idx_cbt_org_journal",
    "idx_exp_org_branch",
    "idx_exp_org_cat",
    "idx_exp_org_journal",
    "idx_pri_org_emp",
    "idx_pri_org_branch",
    "idx_ppay_org_emp",
    "idx_ppay_org_run",
    "idx_audit_org_actor",
]


def upgrade() -> None:
    sql = (MIGRATIONS_DIR / "019_phase7_vps_performance_indexes.sql").read_text(
        encoding="utf-8"
    )
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        cur.execute(sql)


def downgrade() -> None:
    raw_conn = op.get_bind().connection.driver_connection
    with raw_conn.cursor() as cur:
        for idx_name in reversed(INDEX_NAMES):
            cur.execute(f"DROP INDEX IF EXISTS public.{idx_name}")
