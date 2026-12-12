-- Phase 7: VPS Production Multi-Tenant Performance Indexes
-- Adds composite (organization_id, ...) B-tree indexes on high-traffic transactional
-- foreign keys identified in COMPLETE_DATABASE_INFRASTRUCTURE_AUDIT.md.
-- 100% additive and idempotent (zero data or schema behavior change).

-- Inventory & Stock Movements
CREATE INDEX IF NOT EXISTS idx_inv_balances_org_branch_wh ON inventory_balances (organization_id, branch_id, warehouse_id);
CREATE INDEX IF NOT EXISTS idx_stock_tx_org_branch_wh ON stock_transactions (organization_id, branch_id, warehouse_id);
CREATE INDEX IF NOT EXISTS idx_stock_tx_items_org_branch_wh ON stock_transaction_items (organization_id, branch_id, warehouse_id);
CREATE INDEX IF NOT EXISTS idx_stock_transfers_org_src_wh ON stock_transfers (organization_id, source_branch_id, source_warehouse_id);
CREATE INDEX IF NOT EXISTS idx_stock_transfers_org_dst_wh ON stock_transfers (organization_id, destination_branch_id, destination_warehouse_id);
CREATE INDEX IF NOT EXISTS idx_stock_transfer_items_org_prod ON stock_transfer_items (organization_id, product_id);

-- Production & Manufacturing
CREATE INDEX IF NOT EXISTS idx_prod_batches_org_branch_plan ON production_batches (organization_id, branch_id, plan_id);
CREATE INDEX IF NOT EXISTS idx_prod_batches_org_branch_wh ON production_batches (organization_id, branch_id, production_warehouse_id);
CREATE INDEX IF NOT EXISTS idx_prod_batches_org_formula ON production_batches (organization_id, formula_id);
CREATE INDEX IF NOT EXISTS idx_prod_batches_org_finished_prod ON production_batches (organization_id, finished_product_id);
CREATE INDEX IF NOT EXISTS idx_prod_mat_issues_org_branch_batch ON production_material_issues (organization_id, branch_id, batch_id);
CREATE INDEX IF NOT EXISTS idx_prod_mat_issues_org_branch_wh ON production_material_issues (organization_id, branch_id, warehouse_id);
CREATE INDEX IF NOT EXISTS idx_prod_mat_issues_org_stock_tx ON production_material_issues (organization_id, stock_transaction_id);
CREATE INDEX IF NOT EXISTS idx_prod_outputs_org_branch_batch ON production_outputs (organization_id, branch_id, batch_id);
CREATE INDEX IF NOT EXISTS idx_prod_outputs_org_branch_wh ON production_outputs (organization_id, branch_id, warehouse_id);
CREATE INDEX IF NOT EXISTS idx_prod_outputs_org_stock_tx ON production_outputs (organization_id, stock_transaction_id);

-- Purchasing & Receiving
CREATE INDEX IF NOT EXISTS idx_po_org_supplier ON purchase_orders (organization_id, supplier_id);
CREATE INDEX IF NOT EXISTS idx_po_items_org_branch_po ON purchase_order_items (organization_id, branch_id, purchase_order_id);
CREATE INDEX IF NOT EXISTS idx_po_items_org_prod ON purchase_order_items (organization_id, product_id);
CREATE INDEX IF NOT EXISTS idx_prc_org_supplier ON purchase_receipts (organization_id, supplier_id);
CREATE INDEX IF NOT EXISTS idx_prc_org_branch_po ON purchase_receipts (organization_id, branch_id, purchase_order_id);
CREATE INDEX IF NOT EXISTS idx_prc_org_branch_wh ON purchase_receipts (organization_id, branch_id, warehouse_id);
CREATE INDEX IF NOT EXISTS idx_prc_items_org_receipt ON purchase_receipt_items (organization_id, receipt_id);
CREATE INDEX IF NOT EXISTS idx_prc_items_org_prod ON purchase_receipt_items (organization_id, product_id);

-- Sales & Dispatches
CREATE INDEX IF NOT EXISTS idx_so_org_customer ON sales_orders (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_so_items_org_branch_so ON sales_order_items (organization_id, branch_id, sales_order_id);
CREATE INDEX IF NOT EXISTS idx_so_items_org_prod ON sales_order_items (organization_id, product_id);
CREATE INDEX IF NOT EXISTS idx_sd_org_customer ON sales_dispatches (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_sd_org_branch_so ON sales_dispatches (organization_id, branch_id, sales_order_id);
CREATE INDEX IF NOT EXISTS idx_sd_org_branch_wh ON sales_dispatches (organization_id, branch_id, warehouse_id);
CREATE INDEX IF NOT EXISTS idx_sd_items_org_dispatch ON sales_dispatch_items (organization_id, dispatch_id);
CREATE INDEX IF NOT EXISTS idx_sd_items_org_prod ON sales_dispatch_items (organization_id, product_id);

-- Accounting, AP/AR, Cash/Bank, Expenses & Payroll
CREATE INDEX IF NOT EXISTS idx_je_org_fy ON journal_entries (organization_id, fiscal_year_id);
CREATE INDEX IF NOT EXISTS idx_je_org_period ON journal_entries (organization_id, accounting_period_id);
CREATE INDEX IF NOT EXISTS idx_jel_org_branch ON journal_entry_lines (organization_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_sinv_org_branch ON supplier_invoices (organization_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_sinv_org_journal ON supplier_invoices (organization_id, journal_entry_id);
CREATE INDEX IF NOT EXISTS idx_spay_org_supplier ON supplier_payments (organization_id, supplier_id);
CREATE INDEX IF NOT EXISTS idx_spay_org_inv ON supplier_payments (organization_id, supplier_invoice_id);
CREATE INDEX IF NOT EXISTS idx_spay_org_cba ON supplier_payments (organization_id, cash_bank_account_id);
CREATE INDEX IF NOT EXISTS idx_cinv_org_branch ON customer_invoices (organization_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_cinv_org_journal ON customer_invoices (organization_id, journal_entry_id);
CREATE INDEX IF NOT EXISTS idx_cpay_org_customer ON customer_payments (organization_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_cpay_org_inv ON customer_payments (organization_id, customer_invoice_id);
CREATE INDEX IF NOT EXISTS idx_cpay_org_cba ON customer_payments (organization_id, cash_bank_account_id);
CREATE INDEX IF NOT EXISTS idx_cbt_org_branch ON cash_bank_transactions (organization_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_cbt_org_journal ON cash_bank_transactions (organization_id, journal_entry_id);
CREATE INDEX IF NOT EXISTS idx_exp_org_branch ON expenses (organization_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_exp_org_cat ON expenses (organization_id, expense_category_id);
CREATE INDEX IF NOT EXISTS idx_exp_org_journal ON expenses (organization_id, journal_entry_id);
CREATE INDEX IF NOT EXISTS idx_pri_org_emp ON payroll_run_items (organization_id, employee_id);
CREATE INDEX IF NOT EXISTS idx_pri_org_branch ON payroll_run_items (organization_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_ppay_org_emp ON payroll_payments (organization_id, employee_id);
CREATE INDEX IF NOT EXISTS idx_ppay_org_run ON payroll_payments (organization_id, payroll_run_id);
CREATE INDEX IF NOT EXISTS idx_audit_org_actor ON audit_logs (organization_id, actor_user_id);
