-- ============================================================================
-- Feed Mill ERP SaaS — Step 1: Khata (Party Ledger) Additive Schema & RLS
-- Migration: 020_phase8_khata_party_ledger.sql
--
-- Strictly additive & idempotent:
--   1. Adds opening_balance, opening_balance_type, opening_balance_date, and
--      opening_balance_journal_id to suppliers and customers (for GL-reconciled
--      opening balances with zero drift).
--   2. Adds is_advance and unallocated_amount to supplier_payments and
--      customer_payments (backfilling unlinked completed payments safely).
--   3. Creates party_advance_allocations with composite tenant FKs, strict
--      CHECK constraints, indexes, set_updated_at trigger, and ENABLE + FORCE RLS.
--   4. Adds partial unique deduplication indexes on supplier_invoices
--      (organization_id, purchase_receipt_id) and customer_invoices
--      (organization_id, sales_dispatch_id) for non-cancelled invoices.
-- ============================================================================

-- 1. Party Opening Balance Columns on suppliers & customers
ALTER TABLE suppliers
    ADD COLUMN IF NOT EXISTS opening_balance NUMERIC(18, 4) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS opening_balance_type VARCHAR(16) NOT NULL DEFAULT 'payable',
    ADD COLUMN IF NOT EXISTS opening_balance_date DATE NULL,
    ADD COLUMN IF NOT EXISTS opening_balance_journal_id UUID NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_suppliers_opening_balance_nonneg') THEN
        ALTER TABLE suppliers ADD CONSTRAINT chk_suppliers_opening_balance_nonneg CHECK (opening_balance >= 0);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_suppliers_opening_balance_type') THEN
        ALTER TABLE suppliers ADD CONSTRAINT chk_suppliers_opening_balance_type CHECK (opening_balance_type IN ('payable', 'advance'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_suppliers_org_opening_je') THEN
        ALTER TABLE suppliers
            ADD CONSTRAINT fk_suppliers_org_opening_je
            FOREIGN KEY (organization_id, opening_balance_journal_id)
            REFERENCES journal_entries (organization_id, id)
            ON DELETE RESTRICT;
    END IF;
END $$;

ALTER TABLE customers
    ADD COLUMN IF NOT EXISTS opening_balance NUMERIC(18, 4) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS opening_balance_type VARCHAR(16) NOT NULL DEFAULT 'receivable',
    ADD COLUMN IF NOT EXISTS opening_balance_date DATE NULL,
    ADD COLUMN IF NOT EXISTS opening_balance_journal_id UUID NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_customers_opening_balance_nonneg') THEN
        ALTER TABLE customers ADD CONSTRAINT chk_customers_opening_balance_nonneg CHECK (opening_balance >= 0);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_customers_opening_balance_type') THEN
        ALTER TABLE customers ADD CONSTRAINT chk_customers_opening_balance_type CHECK (opening_balance_type IN ('receivable', 'advance'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_customers_org_opening_je') THEN
        ALTER TABLE customers
            ADD CONSTRAINT fk_customers_org_opening_je
            FOREIGN KEY (organization_id, opening_balance_journal_id)
            REFERENCES journal_entries (organization_id, id)
            ON DELETE RESTRICT;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_suppliers_org_opening_je
    ON suppliers (organization_id, opening_balance_journal_id)
    WHERE opening_balance_journal_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_customers_org_opening_je
    ON customers (organization_id, opening_balance_journal_id)
    WHERE opening_balance_journal_id IS NOT NULL;

-- 2. Explicit Advance Metadata on supplier_payments & customer_payments
ALTER TABLE supplier_payments
    ADD COLUMN IF NOT EXISTS is_advance BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS unallocated_amount NUMERIC(18, 4) NOT NULL DEFAULT 0;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_spay_unallocated_bounds') THEN
        ALTER TABLE supplier_payments
            ADD CONSTRAINT chk_spay_unallocated_bounds
            CHECK (unallocated_amount >= 0 AND unallocated_amount <= amount);
    END IF;
END $$;

UPDATE supplier_payments
   SET is_advance = TRUE,
       unallocated_amount = amount
 WHERE supplier_invoice_id IS NULL
   AND status = 'completed'
   AND is_advance = FALSE
   AND unallocated_amount = 0;

ALTER TABLE customer_payments
    ADD COLUMN IF NOT EXISTS is_advance BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS unallocated_amount NUMERIC(18, 4) NOT NULL DEFAULT 0;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_cpay_unallocated_bounds') THEN
        ALTER TABLE customer_payments
            ADD CONSTRAINT chk_cpay_unallocated_bounds
            CHECK (unallocated_amount >= 0 AND unallocated_amount <= amount);
    END IF;
END $$;

UPDATE customer_payments
   SET is_advance = TRUE,
       unallocated_amount = amount
 WHERE customer_invoice_id IS NULL
   AND status = 'completed'
   AND is_advance = FALSE
   AND unallocated_amount = 0;

-- 3. Party Advance Allocations Table (No Cash/Bank double-counting)
CREATE TABLE IF NOT EXISTS party_advance_allocations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    party_type VARCHAR(16) NOT NULL CHECK (party_type IN ('supplier', 'customer')),
    supplier_id UUID NULL,
    customer_id UUID NULL,
    supplier_payment_id UUID NULL,
    supplier_invoice_id UUID NULL,
    customer_payment_id UUID NULL,
    customer_invoice_id UUID NULL,
    allocated_amount NUMERIC(18, 4) NOT NULL CHECK (allocated_amount > 0),
    allocation_date DATE NOT NULL,
    notes TEXT NULL,
    created_by UUID NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_party_adv_alloc_org_id UNIQUE (organization_id, id),
    CONSTRAINT fk_paa_branch FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches (organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_paa_supplier FOREIGN KEY (organization_id, supplier_id)
        REFERENCES suppliers (organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_paa_customer FOREIGN KEY (organization_id, customer_id)
        REFERENCES customers (organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_paa_spay FOREIGN KEY (organization_id, supplier_payment_id)
        REFERENCES supplier_payments (organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_paa_sinv FOREIGN KEY (organization_id, supplier_invoice_id)
        REFERENCES supplier_invoices (organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_paa_cpay FOREIGN KEY (organization_id, customer_payment_id)
        REFERENCES customer_payments (organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_paa_cinv FOREIGN KEY (organization_id, customer_invoice_id)
        REFERENCES customer_invoices (organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_paa_created_by FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles (organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT chk_paa_party_links CHECK (
        (party_type = 'supplier'
            AND supplier_id IS NOT NULL
            AND supplier_payment_id IS NOT NULL
            AND supplier_invoice_id IS NOT NULL
            AND customer_id IS NULL
            AND customer_payment_id IS NULL
            AND customer_invoice_id IS NULL)
        OR
        (party_type = 'customer'
            AND customer_id IS NOT NULL
            AND customer_payment_id IS NOT NULL
            AND customer_invoice_id IS NOT NULL
            AND supplier_id IS NULL
            AND supplier_payment_id IS NULL
            AND supplier_invoice_id IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_paa_org_branch ON party_advance_allocations (organization_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_paa_org_supplier ON party_advance_allocations (organization_id, supplier_id) WHERE supplier_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_paa_org_customer ON party_advance_allocations (organization_id, customer_id) WHERE customer_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_paa_org_spay ON party_advance_allocations (organization_id, supplier_payment_id) WHERE supplier_payment_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_paa_org_sinv ON party_advance_allocations (organization_id, supplier_invoice_id) WHERE supplier_invoice_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_paa_org_cpay ON party_advance_allocations (organization_id, customer_payment_id) WHERE customer_payment_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_paa_org_cinv ON party_advance_allocations (organization_id, customer_invoice_id) WHERE customer_invoice_id IS NOT NULL;

DROP TRIGGER IF EXISTS trg_party_advance_allocations_updated_at ON party_advance_allocations;
CREATE TRIGGER trg_party_advance_allocations_updated_at
    BEFORE UPDATE ON party_advance_allocations
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

ALTER TABLE party_advance_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE party_advance_allocations FORCE ROW LEVEL SECURITY;

GRANT SELECT, INSERT, UPDATE, DELETE ON party_advance_allocations TO erp_app_user;

DROP POLICY IF EXISTS rls_party_advance_allocations_tenant_branch ON party_advance_allocations;
CREATE POLICY rls_party_advance_allocations_tenant_branch ON party_advance_allocations
    USING (
        app_is_system_bootstrap()
        OR app_is_platform_super_admin()
        OR (
            organization_id = app_current_org_id()
            AND app_branch_authorized(organization_id, branch_id)
        )
    )
    WITH CHECK (
        app_is_system_bootstrap()
        OR app_is_platform_super_admin()
        OR (
            organization_id = app_current_org_id()
            AND app_branch_authorized(organization_id, branch_id)
        )
    );

-- 4. Deduplication Partial Unique Indexes (Idempotent Auto-Invoicing Guard)
CREATE UNIQUE INDEX IF NOT EXISTS uq_sinv_org_receipt
    ON supplier_invoices (organization_id, purchase_receipt_id)
    WHERE purchase_receipt_id IS NOT NULL AND status <> 'cancelled';

CREATE UNIQUE INDEX IF NOT EXISTS uq_cinv_org_dispatch
    ON customer_invoices (organization_id, sales_dispatch_id)
    WHERE sales_dispatch_id IS NOT NULL AND status <> 'cancelled';
