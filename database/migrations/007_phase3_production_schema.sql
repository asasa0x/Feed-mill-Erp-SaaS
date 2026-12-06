-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 3 Production Schema
-- Migration: 007_phase3_production_schema.sql
-- Preserves all Phase 1 (10 tables) and Phase 2 (13 tables).
-- Adds 13 tenant-isolated, branch-scoped manufacturing tables (36 total).
-- All quantities and costs use NUMERIC(18, 4).
-- ============================================================================

-- 1. PRODUCTION FORMULAS / BILL OF MATERIALS (BOM)
CREATE TABLE IF NOT EXISTS production_formulas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    finished_product_id UUID NOT NULL,
    formula_code VARCHAR(60) NOT NULL,
    name VARCHAR(160) NOT NULL,
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number >= 1),
    parent_formula_id UUID,
    batch_size_kg NUMERIC(18, 4) NOT NULL CHECK (batch_size_kg > 0),
    status VARCHAR(24) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'active', 'archived')),
    wastage_allowance_pct NUMERIC(6, 2) NOT NULL DEFAULT 0
        CHECK (wastage_allowance_pct >= 0 AND wastage_allowance_pct <= 50),
    acceptable_variance_pct NUMERIC(6, 2) NOT NULL DEFAULT 2.00
        CHECK (acceptable_variance_pct >= 0 AND acceptable_variance_pct <= 50),
    requires_qc BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT,
    created_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pf_org_finished_prod
        FOREIGN KEY (organization_id, finished_product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pf_org_parent
        FOREIGN KEY (organization_id, parent_formula_id)
        REFERENCES production_formulas(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pf_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pf_org_approved_by
        FOREIGN KEY (organization_id, approved_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_pf_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_pf_org_code_ver UNIQUE (organization_id, formula_code, version_number)
);

CREATE INDEX IF NOT EXISTS idx_pf_org_product_status
    ON production_formulas (organization_id, finished_product_id, status);

-- 2. PRODUCTION FORMULA ITEMS (Raw Material BOM Lines)
CREATE TABLE IF NOT EXISTS production_formula_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    formula_id UUID NOT NULL,
    raw_material_id UUID NOT NULL,
    quantity_kg NUMERIC(18, 4) NOT NULL CHECK (quantity_kg > 0),
    percentage NUMERIC(8, 4) NOT NULL CHECK (percentage > 0 AND percentage <= 100),
    wastage_allowance_pct NUMERIC(6, 2) NOT NULL DEFAULT 0
        CHECK (wastage_allowance_pct >= 0 AND wastage_allowance_pct <= 50),
    sort_order INTEGER NOT NULL DEFAULT 0,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pfi_org_formula
        FOREIGN KEY (organization_id, formula_id)
        REFERENCES production_formulas(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_pfi_org_raw_material
        FOREIGN KEY (organization_id, raw_material_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_pfi_org_formula_mat UNIQUE (organization_id, formula_id, raw_material_id)
);

CREATE INDEX IF NOT EXISTS idx_pfi_org_formula
    ON production_formula_items (organization_id, formula_id);

-- 3. PRODUCTION PLANS (Never deducts or reserves stock on creation)
CREATE TABLE IF NOT EXISTS production_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    production_warehouse_id UUID NOT NULL,
    source_warehouse_id UUID,
    finished_product_id UUID NOT NULL,
    formula_id UUID NOT NULL,
    formula_version_snapshot INTEGER NOT NULL CHECK (formula_version_snapshot >= 1),
    formula_snapshot_json JSONB NOT NULL,
    plan_number VARCHAR(80) NOT NULL,
    planned_quantity_kg NUMERIC(18, 4) NOT NULL CHECK (planned_quantity_kg > 0),
    expected_output_kg NUMERIC(18, 4) NOT NULL CHECK (expected_output_kg > 0),
    wastage_allowance_pct NUMERIC(6, 2) NOT NULL DEFAULT 0
        CHECK (wastage_allowance_pct >= 0 AND wastage_allowance_pct <= 50),
    priority VARCHAR(16) NOT NULL DEFAULT 'normal'
        CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    scheduled_date DATE NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned', 'approved', 'in_progress', 'completed', 'cancelled')),
    notes TEXT,
    created_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    cancelled_by UUID,
    cancelled_at TIMESTAMPTZ,
    cancel_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pp_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, production_warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pp_org_source_wh
        FOREIGN KEY (organization_id, source_warehouse_id)
        REFERENCES warehouses(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pp_org_finished_prod
        FOREIGN KEY (organization_id, finished_product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pp_org_formula
        FOREIGN KEY (organization_id, formula_id)
        REFERENCES production_formulas(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pp_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pp_org_approved_by
        FOREIGN KEY (organization_id, approved_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pp_org_cancelled_by
        FOREIGN KEY (organization_id, cancelled_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_pp_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_pp_org_branch_id UNIQUE (organization_id, branch_id, id),
    CONSTRAINT uq_pp_org_number UNIQUE (organization_id, plan_number)
);

CREATE INDEX IF NOT EXISTS idx_pp_org_branch_status
    ON production_plans (organization_id, branch_id, status, scheduled_date);

-- 4. PRODUCTION PLAN ITEMS (Computed ingredient requirements)
CREATE TABLE IF NOT EXISTS production_plan_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    plan_id UUID NOT NULL,
    raw_material_id UUID NOT NULL,
    source_warehouse_id UUID,
    formula_percentage NUMERIC(8, 4) NOT NULL CHECK (formula_percentage > 0),
    required_kg NUMERIC(18, 4) NOT NULL CHECK (required_kg > 0),
    wastage_allowance_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (wastage_allowance_kg >= 0),
    total_required_kg NUMERIC(18, 4) NOT NULL CHECK (total_required_kg > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_ppi_org_branch_plan
        FOREIGN KEY (organization_id, branch_id, plan_id)
        REFERENCES production_plans(organization_id, branch_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_ppi_org_raw_material
        FOREIGN KEY (organization_id, raw_material_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ppi_org_src_wh
        FOREIGN KEY (organization_id, source_warehouse_id)
        REFERENCES warehouses(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_ppi_org_plan_mat UNIQUE (organization_id, plan_id, raw_material_id)
);

CREATE INDEX IF NOT EXISTS idx_ppi_org_plan
    ON production_plan_items (organization_id, plan_id);

-- 5. PRODUCTION BATCHES (Traceable manufacturing runs with immutable formula snapshot)
CREATE TABLE IF NOT EXISTS production_batches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    production_warehouse_id UUID NOT NULL,
    plan_id UUID,
    finished_product_id UUID NOT NULL,
    formula_id UUID NOT NULL,
    formula_version_snapshot INTEGER NOT NULL CHECK (formula_version_snapshot >= 1),
    formula_snapshot_json JSONB NOT NULL,
    batch_number VARCHAR(80) NOT NULL,
    planned_quantity_kg NUMERIC(18, 4) NOT NULL CHECK (planned_quantity_kg > 0),
    actual_output_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (actual_output_kg >= 0),
    rejected_output_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (rejected_output_kg >= 0),
    total_issued_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (total_issued_kg >= 0),
    total_returned_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (total_returned_kg >= 0),
    total_consumed_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (total_consumed_kg >= 0),
    total_wastage_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (total_wastage_kg >= 0),
    acceptable_variance_pct NUMERIC(6, 2) NOT NULL DEFAULT 2.00
        CHECK (acceptable_variance_pct >= 0 AND acceptable_variance_pct <= 50),
    variance_flagged BOOLEAN NOT NULL DEFAULT FALSE,
    requires_qc BOOLEAN NOT NULL DEFAULT FALSE,
    qc_status VARCHAR(24) NOT NULL DEFAULT 'not_required'
        CHECK (qc_status IN ('not_required', 'pending', 'passed', 'failed')),
    status VARCHAR(24) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'approved', 'in_progress', 'paused', 'completed', 'cancelled')),
    operator_id UUID,
    supervisor_id UUID,
    started_at TIMESTAMPTZ,
    paused_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    cancelled_at TIMESTAMPTZ,
    cancel_reason TEXT,
    idempotency_key VARCHAR(120),
    notes TEXT,
    created_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pb_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, production_warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pb_org_branch_plan
        FOREIGN KEY (organization_id, branch_id, plan_id)
        REFERENCES production_plans(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pb_org_finished_prod
        FOREIGN KEY (organization_id, finished_product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pb_org_formula
        FOREIGN KEY (organization_id, formula_id)
        REFERENCES production_formulas(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pb_org_operator
        FOREIGN KEY (organization_id, operator_id)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pb_org_supervisor
        FOREIGN KEY (organization_id, supervisor_id)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pb_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pb_org_approved_by
        FOREIGN KEY (organization_id, approved_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_pb_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_pb_org_branch_id UNIQUE (organization_id, branch_id, id),
    CONSTRAINT uq_pb_org_batch_number UNIQUE (organization_id, batch_number)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_pb_org_idempotency
    ON production_batches (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_pb_org_branch_status
    ON production_batches (organization_id, branch_id, status, created_at DESC);

-- Extend Phase 2 stock_transactions cleanly for production movements & traceability
ALTER TABLE stock_transactions
    DROP CONSTRAINT IF EXISTS stock_transactions_transaction_type_check;

ALTER TABLE stock_transactions
    ADD CONSTRAINT stock_transactions_transaction_type_check
        CHECK (transaction_type IN (
            'opening_stock',
            'stock_in',
            'stock_out',
            'adjustment_in',
            'adjustment_out',
            'adjustment_reversal',
            'transfer_out',
            'transfer_in',
            'production_issue',
            'production_return',
            'production_output',
            'production_reversal'
        ));

ALTER TABLE stock_transactions
    ADD COLUMN IF NOT EXISTS source_batch_id UUID;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_stock_tx_org_batch'
    ) THEN
        ALTER TABLE stock_transactions
            ADD CONSTRAINT fk_stock_tx_org_batch
            FOREIGN KEY (organization_id, source_batch_id)
            REFERENCES production_batches(organization_id, id) ON DELETE RESTRICT;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_stock_tx_org_batch
    ON stock_transactions (organization_id, source_batch_id)
    WHERE source_batch_id IS NOT NULL;

-- 6. PRODUCTION MATERIAL ISSUES & RETURNS (Linked to Phase 2 stock_transactions)
CREATE TABLE IF NOT EXISTS production_material_issues (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    batch_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    movement_type VARCHAR(24) NOT NULL
        CHECK (movement_type IN ('issue', 'additional_issue', 'return')),
    reference_number VARCHAR(80) NOT NULL,
    idempotency_key VARCHAR(120),
    stock_transaction_id UUID NOT NULL,
    reversed_issue_id UUID,
    is_reversed BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(24) NOT NULL DEFAULT 'posted'
        CHECK (status IN ('posted', 'reversed')),
    reason VARCHAR(200),
    notes TEXT,
    authorized_by UUID,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pmi_org_branch_batch
        FOREIGN KEY (organization_id, branch_id, batch_id)
        REFERENCES production_batches(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pmi_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pmi_org_stock_tx
        FOREIGN KEY (organization_id, stock_transaction_id)
        REFERENCES stock_transactions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pmi_org_reversed
        FOREIGN KEY (organization_id, reversed_issue_id)
        REFERENCES production_material_issues(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pmi_org_auth_by
        FOREIGN KEY (organization_id, authorized_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pmi_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_pmi_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_pmi_org_ref UNIQUE (organization_id, reference_number)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_pmi_org_idempotency
    ON production_material_issues (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_pmi_org_batch
    ON production_material_issues (organization_id, batch_id, movement_type);

-- 7. PRODUCTION MATERIAL ISSUE ITEMS (With verified WAC cost snapshot & consumption tracking)
CREATE TABLE IF NOT EXISTS production_material_issue_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    issue_id UUID NOT NULL,
    batch_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    raw_material_id UUID NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity > 0),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4)
        CHECK (kg_per_bag_snapshot IS NULL OR kg_per_bag_snapshot > 0),
    bag_quantity NUMERIC(18, 4),
    quantity_kg NUMERIC(18, 4) NOT NULL CHECK (quantity_kg > 0),
    actual_consumed_kg NUMERIC(18, 4)
        CHECK (actual_consumed_kg IS NULL OR actual_consumed_kg >= 0),
    unit_cost_per_kg_snapshot NUMERIC(18, 4)
        CHECK (unit_cost_per_kg_snapshot IS NULL OR unit_cost_per_kg_snapshot >= 0),
    total_cost_snapshot NUMERIC(18, 4)
        CHECK (total_cost_snapshot IS NULL OR total_cost_snapshot >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pmii_org_issue
        FOREIGN KEY (organization_id, issue_id)
        REFERENCES production_material_issues(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_pmii_org_branch_batch
        FOREIGN KEY (organization_id, branch_id, batch_id)
        REFERENCES production_batches(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pmii_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pmii_org_raw_material
        FOREIGN KEY (organization_id, raw_material_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pmii_org_pkg
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_pmii_org_batch_mat
    ON production_material_issue_items (organization_id, batch_id, raw_material_id);

-- 8. PRODUCTION OUTPUTS (Finished Feed Receipts into Finished-Goods Warehouse)
CREATE TABLE IF NOT EXISTS production_outputs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    batch_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    finished_product_id UUID NOT NULL,
    reference_number VARCHAR(80) NOT NULL,
    idempotency_key VARCHAR(120),
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity >= 0),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4)
        CHECK (kg_per_bag_snapshot IS NULL OR kg_per_bag_snapshot > 0),
    bag_quantity NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (bag_quantity >= 0),
    good_quantity_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (good_quantity_kg >= 0),
    loose_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (loose_kg >= 0),
    rejected_quantity_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (rejected_quantity_kg >= 0),
    is_partial BOOLEAN NOT NULL DEFAULT FALSE,
    stock_transaction_id UUID,
    notes TEXT,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_po_has_qty CHECK (good_quantity_kg > 0 OR rejected_quantity_kg > 0),
    CONSTRAINT fk_po_org_branch_batch
        FOREIGN KEY (organization_id, branch_id, batch_id)
        REFERENCES production_batches(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_finished_prod
        FOREIGN KEY (organization_id, finished_product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_pkg
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_stock_tx
        FOREIGN KEY (organization_id, stock_transaction_id)
        REFERENCES stock_transactions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_po_org_ref UNIQUE (organization_id, reference_number)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_po_org_idempotency
    ON production_outputs (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_po_org_batch
    ON production_outputs (organization_id, batch_id, created_at DESC);

-- 9. PRODUCTION WASTAGE
CREATE TABLE IF NOT EXISTS production_wastage (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    batch_id UUID NOT NULL,
    product_id UUID NOT NULL,
    wastage_stage VARCHAR(32) NOT NULL
        CHECK (wastage_stage IN ('raw_material', 'processing', 'packaging', 'output_reject')),
    wastage_kg NUMERIC(18, 4) NOT NULL CHECK (wastage_kg > 0),
    reason VARCHAR(160) NOT NULL,
    notes TEXT,
    recorded_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pw_org_branch_batch
        FOREIGN KEY (organization_id, branch_id, batch_id)
        REFERENCES production_batches(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pw_org_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pw_org_recorded_by
        FOREIGN KEY (organization_id, recorded_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_pw_org_batch
    ON production_wastage (organization_id, batch_id);

-- 10. PRODUCTION QUALITY PARAMETERS (Configurable per finished feed product)
CREATE TABLE IF NOT EXISTS production_quality_parameters (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    finished_product_id UUID NOT NULL,
    parameter_code VARCHAR(40) NOT NULL,
    parameter_name VARCHAR(120) NOT NULL,
    unit VARCHAR(24) NOT NULL DEFAULT '%',
    min_value NUMERIC(12, 4),
    max_value NUMERIC(12, 4),
    is_mandatory BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pqp_org_finished_prod
        FOREIGN KEY (organization_id, finished_product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_pqp_org_prod_code UNIQUE (organization_id, finished_product_id, parameter_code)
);

-- 11. PRODUCTION QUALITY CHECKS (Inspections, rejections, and reinspections)
CREATE TABLE IF NOT EXISTS production_quality_checks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    batch_id UUID NOT NULL,
    inspection_number VARCHAR(80) NOT NULL,
    inspection_round INTEGER NOT NULL DEFAULT 1 CHECK (inspection_round >= 1),
    status VARCHAR(24) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'passed', 'failed')),
    moisture_pct NUMERIC(6, 2) CHECK (moisture_pct IS NULL OR (moisture_pct >= 0 AND moisture_pct <= 100)),
    protein_pct NUMERIC(6, 2) CHECK (protein_pct IS NULL OR (protein_pct >= 0 AND protein_pct <= 100)),
    fat_pct NUMERIC(6, 2) CHECK (fat_pct IS NULL OR (fat_pct >= 0 AND fat_pct <= 100)),
    fiber_pct NUMERIC(6, 2) CHECK (fiber_pct IS NULL OR (fiber_pct >= 0 AND fiber_pct <= 100)),
    custom_parameters_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    attachments_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    remarks TEXT,
    inspector_id UUID NOT NULL,
    inspected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    is_latest BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pqc_org_branch_batch
        FOREIGN KEY (organization_id, branch_id, batch_id)
        REFERENCES production_batches(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pqc_org_inspector
        FOREIGN KEY (organization_id, inspector_id)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pqc_org_approved_by
        FOREIGN KEY (organization_id, approved_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_pqc_org_number UNIQUE (organization_id, inspection_number)
);

CREATE INDEX IF NOT EXISTS idx_pqc_org_batch
    ON production_quality_checks (organization_id, batch_id, inspection_round DESC);

-- 12. PRODUCTION COST RECORDS (Estimated vs Actual Verified Cost Snapshots & Expenses)
CREATE TABLE IF NOT EXISTS production_cost_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    batch_id UUID NOT NULL,
    cost_type VARCHAR(32) NOT NULL
        CHECK (cost_type IN (
            'material_estimated',
            'material_actual',
            'labor',
            'electricity',
            'packaging_expense',
            'overhead',
            'other'
        )),
    description VARCHAR(200) NOT NULL,
    amount NUMERIC(18, 4) NOT NULL CHECK (amount >= 0),
    is_verified_cost BOOLEAN NOT NULL DEFAULT TRUE,
    is_estimated BOOLEAN NOT NULL DEFAULT FALSE,
    cost_snapshot_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    recorded_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pcr_org_branch_batch
        FOREIGN KEY (organization_id, branch_id, batch_id)
        REFERENCES production_batches(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pcr_org_recorded_by
        FOREIGN KEY (organization_id, recorded_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_pcr_org_batch
    ON production_cost_records (organization_id, batch_id, cost_type);

-- 13. PRODUCTION AUDIT LOGS (Immutable manufacturing event trail)
CREATE TABLE IF NOT EXISTS production_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID,
    batch_id UUID,
    entity_type VARCHAR(48) NOT NULL,
    entity_id UUID NOT NULL,
    action VARCHAR(64) NOT NULL,
    actor_user_id UUID NOT NULL,
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pal_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pal_org_batch
        FOREIGN KEY (organization_id, batch_id)
        REFERENCES production_batches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pal_org_actor
        FOREIGN KEY (organization_id, actor_user_id)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_pal_org_batch_time
    ON production_audit_logs (organization_id, batch_id, created_at DESC);

-- Attach updated_at triggers to all mutable Phase 3 tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'production_formulas',
        'production_formula_items',
        'production_plans',
        'production_plan_items',
        'production_batches',
        'production_material_issues',
        'production_material_issue_items',
        'production_outputs',
        'production_wastage',
        'production_quality_parameters',
        'production_quality_checks',
        'production_cost_records'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%I_updated_at ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at();',
            tbl, tbl
        );
    END LOOP;
END $$;
