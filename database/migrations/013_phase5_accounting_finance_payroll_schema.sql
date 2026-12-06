-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 5 Accounting, Finance & Payroll
-- Migration: 013_phase5_accounting_finance_payroll_schema.sql
-- Adds 26 multi-tenant, branch-aware tables with strict DECIMAL/NUMERIC money
-- precision, double-entry integrity, and composite cross-tenant foreign keys.
-- ============================================================================

-- 1. CHART OF ACCOUNTS (Configurable per organization)
CREATE TABLE IF NOT EXISTS chart_of_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    code VARCHAR(40) NOT NULL,
    name VARCHAR(180) NOT NULL,
    description TEXT,
    category VARCHAR(24) NOT NULL CHECK (category IN ('assets', 'liabilities', 'equity', 'revenue', 'cogs', 'expenses')),
    normal_balance VARCHAR(10) NOT NULL CHECK (normal_balance IN ('debit', 'credit')),
    parent_account_id UUID,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_system BOOLEAN NOT NULL DEFAULT FALSE,
    opening_balance NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (opening_balance >= 0),
    opening_balance_type VARCHAR(10) NOT NULL DEFAULT 'debit' CHECK (opening_balance_type IN ('debit', 'credit')),
    opening_balance_date DATE,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_coa_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_coa_org_code UNIQUE (organization_id, code),
    CONSTRAINT fk_coa_parent
        FOREIGN KEY (organization_id, parent_account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_coa_creator
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT ck_coa_no_self_parent CHECK (parent_account_id IS NULL OR parent_account_id <> id)
);
CREATE INDEX IF NOT EXISTS idx_coa_org_cat ON chart_of_accounts (organization_id, category, is_active);

-- 2. FISCAL YEARS
CREATE TABLE IF NOT EXISTS fiscal_years (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    name VARCHAR(120) NOT NULL,
    code VARCHAR(40) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed', 'locked')),
    closing_journal_id UUID,
    closed_by UUID,
    closed_at TIMESTAMPTZ,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_fy_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_fy_org_code UNIQUE (organization_id, code),
    CONSTRAINT ck_fy_dates CHECK (end_date >= start_date),
    CONSTRAINT fk_fy_creator
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_fy_org_dates ON fiscal_years (organization_id, start_date, end_date);

-- 3. ACCOUNTING PERIODS
CREATE TABLE IF NOT EXISTS accounting_periods (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    fiscal_year_id UUID NOT NULL,
    period_number INTEGER NOT NULL CHECK (period_number >= 1 AND period_number <= 13),
    name VARCHAR(120) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed', 'locked')),
    locked_by UUID,
    locked_at TIMESTAMPTZ,
    reopened_by UUID,
    reopened_at TIMESTAMPTZ,
    reopen_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ap_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_ap_org_fy_num UNIQUE (organization_id, fiscal_year_id, period_number),
    CONSTRAINT ck_ap_dates CHECK (end_date >= start_date),
    CONSTRAINT fk_ap_fy
        FOREIGN KEY (organization_id, fiscal_year_id)
        REFERENCES fiscal_years(organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_ap_org_dates ON accounting_periods (organization_id, start_date, end_date);

-- 4. TAX RATES (Configurable per organization)
CREATE TABLE IF NOT EXISTS tax_rates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    code VARCHAR(40) NOT NULL,
    name VARCHAR(140) NOT NULL,
    tax_type VARCHAR(24) NOT NULL CHECK (tax_type IN ('sales_tax', 'purchase_tax', 'withholding', 'vat', 'gst', 'other')),
    rate_percent NUMERIC(8, 4) NOT NULL CHECK (rate_percent >= 0 AND rate_percent <= 100),
    output_account_id UUID,
    input_account_id UUID,
    effective_from DATE NOT NULL DEFAULT CURRENT_DATE,
    effective_to DATE,
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_tax_rates_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_tax_rates_org_code UNIQUE (organization_id, code),
    CONSTRAINT ck_tax_effective_dates CHECK (effective_to IS NULL OR effective_to >= effective_from),
    CONSTRAINT fk_tax_output_acc
        FOREIGN KEY (organization_id, output_account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_tax_input_acc
        FOREIGN KEY (organization_id, input_account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT
);

-- 5. ACCOUNTING MAPPINGS (Configurable GL mappings for Inventory, Production, Commercial, Payroll)
CREATE TABLE IF NOT EXISTS accounting_mappings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    mapping_key VARCHAR(64) NOT NULL CHECK (mapping_key IN (
        'raw_material_inventory', 'finished_goods_inventory', 'grni_accrual',
        'production_wip', 'production_consumption', 'finished_goods_production',
        'cost_of_goods_sold', 'inventory_adjustment', 'inventory_wastage',
        'purchase_returns', 'sales_returns',
        'accounts_payable', 'accounts_receivable', 'sales_revenue',
        'purchase_discount', 'sales_discount',
        'salary_expense', 'salary_payable', 'allowance_expense', 'payroll_deduction_payable',
        'default_cash', 'default_bank', 'retained_earnings'
    )),
    account_id UUID NOT NULL,
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_acc_map_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_acc_map_org_key UNIQUE (organization_id, mapping_key),
    CONSTRAINT fk_acc_map_account
        FOREIGN KEY (organization_id, account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT
);

-- 6. JOURNAL ENTRIES (Double-entry GL headers)
CREATE TABLE IF NOT EXISTS journal_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID,
    fiscal_year_id UUID,
    accounting_period_id UUID,
    journal_number VARCHAR(80) NOT NULL,
    entry_date DATE NOT NULL,
    description TEXT NOT NULL,
    reference_number VARCHAR(120),
    source_type VARCHAR(36) NOT NULL DEFAULT 'manual' CHECK (source_type IN (
        'manual', 'supplier_invoice', 'supplier_credit_note', 'supplier_payment',
        'customer_invoice', 'customer_credit_note', 'customer_payment',
        'cash_bank_transaction', 'expense', 'inventory_transaction',
        'production_batch', 'sales_dispatch', 'payroll_run', 'payroll_payment',
        'period_closing', 'reversal'
    )),
    source_id UUID,
    idempotency_key VARCHAR(120),
    status VARCHAR(24) NOT NULL DEFAULT 'draft' CHECK (status IN (
        'draft', 'pending_approval', 'approved', 'posted', 'rejected', 'reversed'
    )),
    total_debit NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (total_debit >= 0),
    total_credit NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (total_credit >= 0),
    reversal_of_journal_id UUID,
    reversed_by_journal_id UUID,
    rejected_reason TEXT,
    created_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    posted_by UUID,
    posted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_je_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_je_org_num UNIQUE (organization_id, journal_number),
    CONSTRAINT ck_je_posted_balanced CHECK (status <> 'posted' OR (total_debit = total_credit AND total_debit > 0)),
    CONSTRAINT fk_je_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_je_fy
        FOREIGN KEY (organization_id, fiscal_year_id)
        REFERENCES fiscal_years(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_je_period
        FOREIGN KEY (organization_id, accounting_period_id)
        REFERENCES accounting_periods(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_je_reversal_of
        FOREIGN KEY (organization_id, reversal_of_journal_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_je_org_date_status ON journal_entries (organization_id, entry_date DESC, status);
CREATE INDEX IF NOT EXISTS idx_je_org_branch ON journal_entries (organization_id, branch_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_je_org_source_once
    ON journal_entries (organization_id, source_type, source_id)
    WHERE source_type <> 'manual' AND source_id IS NOT NULL AND status NOT IN ('rejected');
CREATE UNIQUE INDEX IF NOT EXISTS uq_je_org_idemp
    ON journal_entries (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

-- 7. JOURNAL ENTRY LINES (Double-entry GL lines)
CREATE TABLE IF NOT EXISTS journal_entry_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID,
    journal_entry_id UUID NOT NULL,
    line_number INTEGER NOT NULL CHECK (line_number >= 1),
    account_id UUID NOT NULL,
    description TEXT,
    debit_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (debit_amount >= 0),
    credit_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (credit_amount >= 0),
    party_type VARCHAR(20) CHECK (party_type IS NULL OR party_type IN ('supplier', 'customer', 'employee')),
    party_id UUID,
    tax_rate_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_jel_org_id UNIQUE (organization_id, id),
    CONSTRAINT ck_jel_one_side CHECK (
        (debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)
    ),
    CONSTRAINT fk_jel_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_jel_account
        FOREIGN KEY (organization_id, account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_jel_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_jel_tax
        FOREIGN KEY (organization_id, tax_rate_id)
        REFERENCES tax_rates(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_jel_org_account ON journal_entry_lines (organization_id, account_id);
CREATE INDEX IF NOT EXISTS idx_jel_org_journal ON journal_entry_lines (organization_id, journal_entry_id);

-- 8. CASH & BANK ACCOUNTS
CREATE TABLE IF NOT EXISTS cash_bank_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID,
    gl_account_id UUID NOT NULL,
    account_type VARCHAR(16) NOT NULL CHECK (account_type IN ('cash', 'bank')),
    code VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    bank_name VARCHAR(140),
    account_number VARCHAR(80),
    iban_or_routing VARCHAR(80),
    currency VARCHAR(10) NOT NULL DEFAULT 'PKR',
    opening_balance NUMERIC(18, 4) NOT NULL DEFAULT 0.0000,
    current_balance NUMERIC(18, 4) NOT NULL DEFAULT 0.0000,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_cba_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_cba_org_code UNIQUE (organization_id, code),
    CONSTRAINT fk_cba_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cba_gl_account
        FOREIGN KEY (organization_id, gl_account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_cba_org_type ON cash_bank_accounts (organization_id, account_type, is_active);

-- 9. CASH & BANK TRANSACTIONS (Receipts, Payments, Internal Transfers, Reconciliation)
CREATE TABLE IF NOT EXISTS cash_bank_transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    cash_bank_account_id UUID NOT NULL,
    counter_cash_bank_account_id UUID,
    counter_gl_account_id UUID,
    transaction_number VARCHAR(80) NOT NULL,
    transaction_type VARCHAR(28) NOT NULL CHECK (transaction_type IN (
        'cash_receipt', 'cash_payment', 'bank_receipt', 'bank_payment', 'internal_transfer'
    )),
    transaction_date DATE NOT NULL,
    amount NUMERIC(18, 4) NOT NULL CHECK (amount > 0),
    payment_method VARCHAR(24) NOT NULL DEFAULT 'cash' CHECK (payment_method IN ('cash', 'bank_transfer', 'cheque', 'other')),
    reference_number VARCHAR(120),
    cheque_number VARCHAR(80),
    cheque_date DATE,
    description TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'completed' CHECK (status IN ('draft', 'completed', 'cancelled')),
    is_reconciled BOOLEAN NOT NULL DEFAULT FALSE,
    reconciled_at TIMESTAMPTZ,
    reconciled_by UUID,
    statement_reference VARCHAR(120),
    journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_cbt_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_cbt_org_num UNIQUE (organization_id, transaction_number),
    CONSTRAINT fk_cbt_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cbt_account
        FOREIGN KEY (organization_id, cash_bank_account_id)
        REFERENCES cash_bank_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cbt_counter_account
        FOREIGN KEY (organization_id, counter_cash_bank_account_id)
        REFERENCES cash_bank_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cbt_counter_gl
        FOREIGN KEY (organization_id, counter_gl_account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cbt_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_cbt_org_idemp
    ON cash_bank_transactions (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_cbt_org_acc_date ON cash_bank_transactions (organization_id, cash_bank_account_id, transaction_date DESC);

-- 10. SUPPLIER INVOICES (Accounts Payable — integrates with Phase 4 Suppliers, POs & Receipts)
CREATE TABLE IF NOT EXISTS supplier_invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    supplier_id UUID NOT NULL,
    purchase_order_id UUID,
    purchase_receipt_id UUID,
    invoice_number VARCHAR(80) NOT NULL,
    supplier_bill_number VARCHAR(100),
    invoice_date DATE NOT NULL,
    due_date DATE NOT NULL,
    subtotal NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (subtotal >= 0),
    discount_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (discount_amount >= 0),
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (total_amount >= 0),
    paid_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (paid_amount >= 0),
    credit_note_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (credit_note_amount >= 0),
    balance_due NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (balance_due >= 0),
    status VARCHAR(24) NOT NULL DEFAULT 'draft' CHECK (status IN (
        'draft', 'unpaid', 'partially_paid', 'paid', 'overdue', 'cancelled'
    )),
    journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    notes TEXT,
    created_by UUID NOT NULL,
    posted_by UUID,
    posted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_sinv_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_sinv_org_num UNIQUE (organization_id, invoice_number),
    CONSTRAINT ck_sinv_dates CHECK (due_date >= invoice_date),
    CONSTRAINT fk_sinv_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sinv_supplier
        FOREIGN KEY (organization_id, supplier_id)
        REFERENCES suppliers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sinv_po
        FOREIGN KEY (organization_id, purchase_order_id)
        REFERENCES purchase_orders(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sinv_receipt
        FOREIGN KEY (organization_id, purchase_receipt_id)
        REFERENCES purchase_receipts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sinv_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_sinv_org_idemp
    ON supplier_invoices (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_sinv_org_sup_status ON supplier_invoices (organization_id, supplier_id, status);

-- 11. SUPPLIER INVOICE ITEMS
CREATE TABLE IF NOT EXISTS supplier_invoice_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    supplier_invoice_id UUID NOT NULL,
    product_id UUID,
    account_id UUID,
    description VARCHAR(240) NOT NULL,
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
    unit VARCHAR(24) NOT NULL DEFAULT 'KG',
    unit_price NUMERIC(18, 4) NOT NULL CHECK (unit_price >= 0),
    discount_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (discount_amount >= 0),
    tax_rate_id UUID,
    tax_rate_snapshot NUMERIC(8, 4) NOT NULL DEFAULT 0.0000,
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    line_total NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (line_total >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_sinvi_inv
        FOREIGN KEY (organization_id, supplier_invoice_id)
        REFERENCES supplier_invoices(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_sinvi_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sinvi_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sinvi_account
        FOREIGN KEY (organization_id, account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sinvi_tax
        FOREIGN KEY (organization_id, tax_rate_id)
        REFERENCES tax_rates(organization_id, id) ON DELETE RESTRICT
);

-- 12. SUPPLIER CREDIT NOTES
CREATE TABLE IF NOT EXISTS supplier_credit_notes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    supplier_id UUID NOT NULL,
    supplier_invoice_id UUID,
    credit_note_number VARCHAR(80) NOT NULL,
    credit_date DATE NOT NULL,
    reason TEXT NOT NULL,
    subtotal NUMERIC(18, 4) NOT NULL CHECK (subtotal > 0),
    tax_rate_id UUID,
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL CHECK (total_amount > 0),
    status VARCHAR(20) NOT NULL DEFAULT 'posted' CHECK (status IN ('draft', 'posted', 'cancelled')),
    journal_entry_id UUID,
    created_by UUID NOT NULL,
    posted_by UUID,
    posted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_scn_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_scn_org_num UNIQUE (organization_id, credit_note_number),
    CONSTRAINT fk_scn_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_scn_supplier
        FOREIGN KEY (organization_id, supplier_id)
        REFERENCES suppliers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_scn_inv
        FOREIGN KEY (organization_id, supplier_invoice_id)
        REFERENCES supplier_invoices(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_scn_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);

-- 13. SUPPLIER PAYMENTS
CREATE TABLE IF NOT EXISTS supplier_payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    supplier_id UUID NOT NULL,
    supplier_invoice_id UUID,
    cash_bank_account_id UUID NOT NULL,
    payment_number VARCHAR(80) NOT NULL,
    payment_date DATE NOT NULL,
    amount NUMERIC(18, 4) NOT NULL CHECK (amount > 0),
    payment_method VARCHAR(24) NOT NULL DEFAULT 'bank_transfer' CHECK (payment_method IN ('cash', 'bank_transfer', 'cheque', 'other')),
    reference_number VARCHAR(120),
    cheque_number VARCHAR(80),
    cheque_date DATE,
    status VARCHAR(20) NOT NULL DEFAULT 'completed' CHECK (status IN ('draft', 'completed', 'cancelled')),
    journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    notes TEXT,
    created_by UUID NOT NULL,
    completed_by UUID,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_spay_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_spay_org_num UNIQUE (organization_id, payment_number),
    CONSTRAINT fk_spay_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_spay_supplier
        FOREIGN KEY (organization_id, supplier_id)
        REFERENCES suppliers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_spay_inv
        FOREIGN KEY (organization_id, supplier_invoice_id)
        REFERENCES supplier_invoices(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_spay_cba
        FOREIGN KEY (organization_id, cash_bank_account_id)
        REFERENCES cash_bank_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_spay_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_spay_org_idemp
    ON supplier_payments (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

-- 14. CUSTOMER INVOICES (Accounts Receivable — integrates with Phase 4 Customers, SOs & Dispatches)
CREATE TABLE IF NOT EXISTS customer_invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    customer_id UUID NOT NULL,
    sales_order_id UUID,
    sales_dispatch_id UUID,
    invoice_number VARCHAR(80) NOT NULL,
    invoice_date DATE NOT NULL,
    due_date DATE NOT NULL,
    subtotal NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (subtotal >= 0),
    discount_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (discount_amount >= 0),
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (total_amount >= 0),
    paid_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (paid_amount >= 0),
    credit_note_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (credit_note_amount >= 0),
    balance_due NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (balance_due >= 0),
    status VARCHAR(24) NOT NULL DEFAULT 'draft' CHECK (status IN (
        'draft', 'unpaid', 'partially_paid', 'paid', 'overdue', 'cancelled'
    )),
    journal_entry_id UUID,
    cogs_journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    notes TEXT,
    created_by UUID NOT NULL,
    posted_by UUID,
    posted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_cinv_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_cinv_org_num UNIQUE (organization_id, invoice_number),
    CONSTRAINT ck_cinv_dates CHECK (due_date >= invoice_date),
    CONSTRAINT fk_cinv_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cinv_customer
        FOREIGN KEY (organization_id, customer_id)
        REFERENCES customers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cinv_so
        FOREIGN KEY (organization_id, sales_order_id)
        REFERENCES sales_orders(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cinv_dispatch
        FOREIGN KEY (organization_id, sales_dispatch_id)
        REFERENCES sales_dispatches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cinv_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_cinv_org_idemp
    ON customer_invoices (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_cinv_org_cust_status ON customer_invoices (organization_id, customer_id, status);

-- 15. CUSTOMER INVOICE ITEMS
CREATE TABLE IF NOT EXISTS customer_invoice_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    customer_invoice_id UUID NOT NULL,
    product_id UUID,
    account_id UUID,
    description VARCHAR(240) NOT NULL,
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
    unit VARCHAR(24) NOT NULL DEFAULT 'KG',
    unit_price NUMERIC(18, 4) NOT NULL CHECK (unit_price >= 0),
    discount_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (discount_amount >= 0),
    tax_rate_id UUID,
    tax_rate_snapshot NUMERIC(8, 4) NOT NULL DEFAULT 0.0000,
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    line_total NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (line_total >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_cinvi_inv
        FOREIGN KEY (organization_id, customer_invoice_id)
        REFERENCES customer_invoices(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_cinvi_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cinvi_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cinvi_account
        FOREIGN KEY (organization_id, account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cinvi_tax
        FOREIGN KEY (organization_id, tax_rate_id)
        REFERENCES tax_rates(organization_id, id) ON DELETE RESTRICT
);

-- 16. CUSTOMER CREDIT NOTES
CREATE TABLE IF NOT EXISTS customer_credit_notes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    customer_id UUID NOT NULL,
    customer_invoice_id UUID,
    credit_note_number VARCHAR(80) NOT NULL,
    credit_date DATE NOT NULL,
    reason TEXT NOT NULL,
    subtotal NUMERIC(18, 4) NOT NULL CHECK (subtotal > 0),
    tax_rate_id UUID,
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL CHECK (total_amount > 0),
    status VARCHAR(20) NOT NULL DEFAULT 'posted' CHECK (status IN ('draft', 'posted', 'cancelled')),
    journal_entry_id UUID,
    created_by UUID NOT NULL,
    posted_by UUID,
    posted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ccn_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_ccn_org_num UNIQUE (organization_id, credit_note_number),
    CONSTRAINT fk_ccn_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ccn_customer
        FOREIGN KEY (organization_id, customer_id)
        REFERENCES customers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ccn_inv
        FOREIGN KEY (organization_id, customer_invoice_id)
        REFERENCES customer_invoices(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ccn_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);

-- 17. CUSTOMER PAYMENTS
CREATE TABLE IF NOT EXISTS customer_payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    customer_id UUID NOT NULL,
    customer_invoice_id UUID,
    cash_bank_account_id UUID NOT NULL,
    receipt_number VARCHAR(80) NOT NULL,
    payment_date DATE NOT NULL,
    amount NUMERIC(18, 4) NOT NULL CHECK (amount > 0),
    payment_method VARCHAR(24) NOT NULL DEFAULT 'bank_transfer' CHECK (payment_method IN ('cash', 'bank_transfer', 'cheque', 'other')),
    reference_number VARCHAR(120),
    cheque_number VARCHAR(80),
    cheque_date DATE,
    status VARCHAR(20) NOT NULL DEFAULT 'completed' CHECK (status IN ('draft', 'completed', 'cancelled')),
    journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    notes TEXT,
    created_by UUID NOT NULL,
    completed_by UUID,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_cpay_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_cpay_org_num UNIQUE (organization_id, receipt_number),
    CONSTRAINT fk_cpay_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cpay_customer
        FOREIGN KEY (organization_id, customer_id)
        REFERENCES customers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cpay_inv
        FOREIGN KEY (organization_id, customer_invoice_id)
        REFERENCES customer_invoices(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cpay_cba
        FOREIGN KEY (organization_id, cash_bank_account_id)
        REFERENCES cash_bank_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cpay_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_cpay_org_idemp
    ON customer_payments (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

-- 18. EXPENSE CATEGORIES
CREATE TABLE IF NOT EXISTS expense_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    code VARCHAR(40) NOT NULL,
    name VARCHAR(140) NOT NULL,
    default_gl_account_id UUID,
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_exp_cat_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_exp_cat_org_code UNIQUE (organization_id, code),
    CONSTRAINT fk_exp_cat_gl
        FOREIGN KEY (organization_id, default_gl_account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT
);

-- 19. EXPENSES
CREATE TABLE IF NOT EXISTS expenses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    expense_category_id UUID NOT NULL,
    gl_account_id UUID NOT NULL,
    cash_bank_account_id UUID,
    expense_number VARCHAR(80) NOT NULL,
    expense_date DATE NOT NULL,
    amount NUMERIC(18, 4) NOT NULL CHECK (amount > 0),
    tax_rate_id UUID,
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL CHECK (total_amount > 0),
    payment_method VARCHAR(24) NOT NULL DEFAULT 'cash' CHECK (payment_method IN ('cash', 'bank_transfer', 'cheque', 'other')),
    description TEXT NOT NULL,
    supporting_document_ref VARCHAR(160),
    status VARCHAR(24) NOT NULL DEFAULT 'draft' CHECK (status IN (
        'draft', 'pending_approval', 'approved', 'posted', 'rejected', 'cancelled'
    )),
    journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    created_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    posted_by UUID,
    posted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_exp_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_exp_org_num UNIQUE (organization_id, expense_number),
    CONSTRAINT fk_exp_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_exp_cat
        FOREIGN KEY (organization_id, expense_category_id)
        REFERENCES expense_categories(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_exp_gl
        FOREIGN KEY (organization_id, gl_account_id)
        REFERENCES chart_of_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_exp_cba
        FOREIGN KEY (organization_id, cash_bank_account_id)
        REFERENCES cash_bank_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_exp_tax
        FOREIGN KEY (organization_id, tax_rate_id)
        REFERENCES tax_rates(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_exp_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_exp_org_idemp
    ON expenses (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_exp_org_date ON expenses (organization_id, expense_date DESC, status);

-- 20. EMPLOYEES (Payroll HR Foundation)
CREATE TABLE IF NOT EXISTS employees (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    employee_code VARCHAR(60) NOT NULL,
    full_name VARCHAR(160) NOT NULL,
    email VARCHAR(160),
    phone VARCHAR(40),
    national_id VARCHAR(60),
    address TEXT,
    department VARCHAR(100) NOT NULL DEFAULT 'Operations',
    designation VARCHAR(120) NOT NULL DEFAULT 'Staff',
    joining_date DATE NOT NULL,
    employment_status VARCHAR(24) NOT NULL DEFAULT 'active' CHECK (employment_status IN (
        'active', 'on_leave', 'suspended', 'terminated'
    )),
    bank_name VARCHAR(120),
    bank_account_number VARCHAR(80),
    notes TEXT,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_emp_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_emp_org_code UNIQUE (organization_id, employee_code),
    CONSTRAINT fk_emp_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_emp_org_branch ON employees (organization_id, branch_id, employment_status);

-- 21. SALARY COMPONENTS (Configurable Earning & Deduction Components)
CREATE TABLE IF NOT EXISTS salary_components (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    code VARCHAR(40) NOT NULL,
    name VARCHAR(140) NOT NULL,
    component_type VARCHAR(16) NOT NULL CHECK (component_type IN ('earning', 'deduction')),
    calculation_type VARCHAR(24) NOT NULL DEFAULT 'fixed' CHECK (calculation_type IN ('fixed', 'percentage_of_basic')),
    default_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (default_amount >= 0),
    is_taxable BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_sal_comp_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_sal_comp_org_code UNIQUE (organization_id, code)
);

-- 22. EMPLOYEE SALARY STRUCTURES
CREATE TABLE IF NOT EXISTS employee_salary_structures (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    employee_id UUID NOT NULL,
    effective_from DATE NOT NULL,
    effective_to DATE,
    basic_salary NUMERIC(18, 4) NOT NULL CHECK (basic_salary >= 0),
    overtime_hourly_rate NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (overtime_hourly_rate >= 0),
    currency VARCHAR(10) NOT NULL DEFAULT 'PKR',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    notes TEXT,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ess_org_id UNIQUE (organization_id, id),
    CONSTRAINT fk_ess_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ess_employee
        FOREIGN KEY (organization_id, employee_id)
        REFERENCES employees(organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_ess_org_emp ON employee_salary_structures (organization_id, employee_id, is_active);

-- 23. EMPLOYEE SALARY STRUCTURE ITEMS
CREATE TABLE IF NOT EXISTS employee_salary_structure_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    salary_structure_id UUID NOT NULL,
    salary_component_id UUID NOT NULL,
    amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (amount >= 0),
    percentage NUMERIC(8, 4) NOT NULL DEFAULT 0.0000 CHECK (percentage >= 0 AND percentage <= 100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_essi_struct
        FOREIGN KEY (organization_id, salary_structure_id)
        REFERENCES employee_salary_structures(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_essi_comp
        FOREIGN KEY (organization_id, salary_component_id)
        REFERENCES salary_components(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_essi_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT
);

-- 24. PAYROLL RUNS (Monthly Payroll Processing)
CREATE TABLE IF NOT EXISTS payroll_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    payroll_number VARCHAR(80) NOT NULL,
    period_year INTEGER NOT NULL CHECK (period_year >= 2000 AND period_year <= 2100),
    period_month INTEGER NOT NULL CHECK (period_month >= 1 AND period_month <= 12),
    period_start_date DATE NOT NULL,
    period_end_date DATE NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'draft' CHECK (status IN (
        'draft', 'calculated', 'pending_approval', 'approved', 'posted', 'paid', 'cancelled'
    )),
    total_gross NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (total_gross >= 0),
    total_deductions NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (total_deductions >= 0),
    total_net NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (total_net >= 0),
    paid_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (paid_amount >= 0),
    journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    notes TEXT,
    created_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    posted_by UUID,
    posted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_prun_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_prun_org_num UNIQUE (organization_id, payroll_number),
    CONSTRAINT fk_prun_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_prun_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_prun_org_branch_period_active
    ON payroll_runs (organization_id, branch_id, period_year, period_month)
    WHERE status <> 'cancelled';

-- 25. PAYROLL RUN ITEMS (Per-Employee Calculation & Payslip Snapshot)
CREATE TABLE IF NOT EXISTS payroll_run_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    payroll_run_id UUID NOT NULL,
    employee_id UUID NOT NULL,
    salary_structure_id UUID,
    working_days INTEGER NOT NULL DEFAULT 30 CHECK (working_days > 0),
    present_days NUMERIC(8, 2) NOT NULL DEFAULT 30 CHECK (present_days >= 0),
    absent_days NUMERIC(8, 2) NOT NULL DEFAULT 0 CHECK (absent_days >= 0),
    overtime_hours NUMERIC(10, 2) NOT NULL DEFAULT 0 CHECK (overtime_hours >= 0),
    basic_salary NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (basic_salary >= 0),
    allowances_total NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (allowances_total >= 0),
    overtime_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (overtime_amount >= 0),
    bonus_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (bonus_amount >= 0),
    gross_salary NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (gross_salary >= 0),
    deductions_total NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (deductions_total >= 0),
    net_salary NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (net_salary >= 0),
    paid_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (paid_amount >= 0),
    payment_status VARCHAR(20) NOT NULL DEFAULT 'unpaid' CHECK (payment_status IN ('unpaid', 'partially_paid', 'paid')),
    breakdown JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_pri_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_pri_run_emp UNIQUE (organization_id, payroll_run_id, employee_id),
    CONSTRAINT fk_pri_run
        FOREIGN KEY (organization_id, payroll_run_id)
        REFERENCES payroll_runs(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_pri_emp
        FOREIGN KEY (organization_id, employee_id)
        REFERENCES employees(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pri_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT
);

-- 26. PAYROLL PAYMENTS (Individual & Bulk Salary Disbursements)
CREATE TABLE IF NOT EXISTS payroll_payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    payroll_run_id UUID NOT NULL,
    payroll_run_item_id UUID,
    employee_id UUID,
    cash_bank_account_id UUID NOT NULL,
    payment_number VARCHAR(80) NOT NULL,
    payment_date DATE NOT NULL,
    amount NUMERIC(18, 4) NOT NULL CHECK (amount > 0),
    payment_method VARCHAR(24) NOT NULL DEFAULT 'bank_transfer' CHECK (payment_method IN ('cash', 'bank_transfer', 'cheque', 'other')),
    reference_number VARCHAR(120),
    status VARCHAR(20) NOT NULL DEFAULT 'completed' CHECK (status IN ('completed', 'cancelled')),
    journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    notes TEXT,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ppay_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_ppay_org_num UNIQUE (organization_id, payment_number),
    CONSTRAINT fk_ppay_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ppay_run
        FOREIGN KEY (organization_id, payroll_run_id)
        REFERENCES payroll_runs(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ppay_item
        FOREIGN KEY (organization_id, payroll_run_item_id)
        REFERENCES payroll_run_items(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ppay_emp
        FOREIGN KEY (organization_id, employee_id)
        REFERENCES employees(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ppay_cba
        FOREIGN KEY (organization_id, cash_bank_account_id)
        REFERENCES cash_bank_accounts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ppay_journal
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ppay_org_idemp
    ON payroll_payments (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

-- Attach updated_at triggers to all 26 Phase 5 tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'chart_of_accounts',
        'fiscal_years',
        'accounting_periods',
        'tax_rates',
        'accounting_mappings',
        'journal_entries',
        'journal_entry_lines',
        'cash_bank_accounts',
        'cash_bank_transactions',
        'supplier_invoices',
        'supplier_invoice_items',
        'supplier_credit_notes',
        'supplier_payments',
        'customer_invoices',
        'customer_invoice_items',
        'customer_credit_notes',
        'customer_payments',
        'expense_categories',
        'expenses',
        'employees',
        'salary_components',
        'employee_salary_structures',
        'employee_salary_structure_items',
        'payroll_runs',
        'payroll_run_items',
        'payroll_payments'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%I_updated_at ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at();',
            tbl, tbl
        );
    END LOOP;
END $$;
