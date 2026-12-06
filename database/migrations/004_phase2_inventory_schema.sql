-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 2 Inventory Schema
-- Migration: 004_phase2_inventory_schema.sql
-- Adds 13 inventory tables with strict UUID PKs, NUMERIC(18,4) quantities,
-- composite same-organization & same-branch FKs, indexes, and triggers.
-- ============================================================================

-- 1. PRODUCT CATEGORIES
CREATE TABLE IF NOT EXISTS product_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    name VARCHAR(140) NOT NULL,
    code VARCHAR(40) NOT NULL,
    product_type VARCHAR(24) NOT NULL
        CHECK (product_type IN ('raw_material', 'finished_product')),
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_product_categories_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_product_categories_org_code UNIQUE (organization_id, code)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_product_categories_org_type_name
    ON product_categories (organization_id, product_type, LOWER(name));
CREATE INDEX IF NOT EXISTS idx_product_categories_org_type
    ON product_categories (organization_id, product_type, is_active);

-- 2. PRODUCT UNITS
CREATE TABLE IF NOT EXISTS product_units (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    code VARCHAR(24) NOT NULL,
    name VARCHAR(80) NOT NULL,
    unit_type VARCHAR(24) NOT NULL
        CHECK (unit_type IN ('weight', 'package')),
    base_factor_kg NUMERIC(18, 4)
        CHECK (base_factor_kg IS NULL OR base_factor_kg > 0),
    is_system BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_product_units_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_product_units_org_code UNIQUE (organization_id, code)
);

-- 3. INVENTORY PRODUCTS (Raw Materials & Finished Feed Products)
CREATE TABLE IF NOT EXISTS inventory_products (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    category_id UUID NOT NULL,
    default_unit_id UUID,
    product_type VARCHAR(24) NOT NULL
        CHECK (product_type IN ('raw_material', 'finished_product')),
    sku VARCHAR(64) NOT NULL,
    name VARCHAR(180) NOT NULL,
    description TEXT,
    feed_type VARCHAR(80),
    default_unit_code VARCHAR(24) NOT NULL DEFAULT 'KG'
        CHECK (default_unit_code IN ('KG', 'BAG')),
    default_bag_weight_kg NUMERIC(12, 4)
        CHECK (default_bag_weight_kg IS NULL OR default_bag_weight_kg > 0),
    min_stock_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (min_stock_kg >= 0),
    max_stock_kg NUMERIC(18, 4)
        CHECK (max_stock_kg IS NULL OR max_stock_kg >= min_stock_kg),
    reorder_level_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (reorder_level_kg >= 0),
    allow_loose_kg BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_inv_products_org_category
        FOREIGN KEY (organization_id, category_id)
        REFERENCES product_categories(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_inv_products_org_unit
        FOREIGN KEY (organization_id, default_unit_id)
        REFERENCES product_units(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_inv_products_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_inv_products_org_sku UNIQUE (organization_id, sku)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_inv_products_org_name_lower
    ON inventory_products (organization_id, LOWER(name));
CREATE INDEX IF NOT EXISTS idx_inv_products_org_type_active
    ON inventory_products (organization_id, product_type, is_active);
CREATE INDEX IF NOT EXISTS idx_inv_products_org_category
    ON inventory_products (organization_id, category_id);

-- 4. PRODUCT PACKAGING (Configurable KG per Bag per Product)
CREATE TABLE IF NOT EXISTS product_packaging (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    product_id UUID NOT NULL,
    label VARCHAR(80) NOT NULL,
    kg_per_bag NUMERIC(12, 4) NOT NULL CHECK (kg_per_bag > 0),
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_product_packaging_org_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT uq_product_packaging_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_product_packaging_org_prod_weight UNIQUE (organization_id, product_id, kg_per_bag)
);

CREATE INDEX IF NOT EXISTS idx_product_packaging_org_product
    ON product_packaging (organization_id, product_id, is_active);

-- 5. WAREHOUSES (Branch-owned)
CREATE TABLE IF NOT EXISTS warehouses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    code VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    warehouse_type VARCHAR(40) NOT NULL DEFAULT 'raw_material'
        CHECK (warehouse_type IN ('raw_material', 'finished_feed', 'packaging', 'general', 'quarantine')),
    capacity_kg NUMERIC(18, 4) CHECK (capacity_kg IS NULL OR capacity_kg > 0),
    address TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_warehouses_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_warehouses_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_warehouses_org_branch_id UNIQUE (organization_id, branch_id, id),
    CONSTRAINT uq_warehouses_org_code UNIQUE (organization_id, code)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_warehouses_org_branch_name_lower
    ON warehouses (organization_id, branch_id, LOWER(name));
CREATE INDEX IF NOT EXISTS idx_warehouses_org_branch_active
    ON warehouses (organization_id, branch_id, is_active);

-- 6. INVENTORY BALANCES (Single authoritative stock row per warehouse + product)
CREATE TABLE IF NOT EXISTS inventory_balances (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    product_id UUID NOT NULL,
    available_kg NUMERIC(18, 4) NOT NULL DEFAULT 0,
    loose_kg NUMERIC(18, 4) NOT NULL DEFAULT 0,
    physical_bag_count NUMERIC(18, 4) NOT NULL DEFAULT 0,
    packaging_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb,
    in_transit_out_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (in_transit_out_kg >= 0),
    weighted_avg_cost_per_kg NUMERIC(18, 4)
        CHECK (weighted_avg_cost_per_kg IS NULL OR weighted_avg_cost_per_kg >= 0),
    last_transaction_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_inv_balances_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_inv_balances_org_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_inv_balances_org_wh_product UNIQUE (organization_id, warehouse_id, product_id)
);

CREATE INDEX IF NOT EXISTS idx_inv_balances_org_branch
    ON inventory_balances (organization_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_inv_balances_org_product
    ON inventory_balances (organization_id, product_id);

-- 7. STOCK TRANSACTIONS (Immutable once posted)
CREATE TABLE IF NOT EXISTS stock_transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    transaction_type VARCHAR(32) NOT NULL
        CHECK (transaction_type IN (
            'opening_stock',
            'stock_in',
            'stock_out',
            'adjustment_in',
            'adjustment_out',
            'adjustment_reversal',
            'transfer_out',
            'transfer_in'
        )),
    status VARCHAR(24) NOT NULL DEFAULT 'posted'
        CHECK (status IN ('draft', 'posted', 'reversed', 'cancelled')),
    reference_number VARCHAR(80) NOT NULL,
    idempotency_key VARCHAR(120),
    transaction_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    supplier_reference VARCHAR(160),
    reason VARCHAR(200),
    notes TEXT,
    source_transfer_id UUID,
    reversed_transaction_id UUID,
    created_by UUID NOT NULL,
    posted_by UUID,
    posted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_stock_tx_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_stock_tx_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_stock_tx_org_posted_by
        FOREIGN KEY (organization_id, posted_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_stock_tx_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_stock_tx_org_ref UNIQUE (organization_id, reference_number)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_tx_org_idempotency
    ON stock_transactions (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_stock_tx_org_date
    ON stock_transactions (organization_id, transaction_date DESC);
CREATE INDEX IF NOT EXISTS idx_stock_tx_org_wh_type
    ON stock_transactions (organization_id, warehouse_id, transaction_type, status);

-- 8. STOCK TRANSACTION ITEMS (Ledger lines with historical packaging & cost snapshots)
CREATE TABLE IF NOT EXISTS stock_transaction_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    transaction_id UUID NOT NULL,
    branch_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    product_id UUID NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity > 0),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4)
        CHECK (kg_per_bag_snapshot IS NULL OR kg_per_bag_snapshot > 0),
    bag_quantity NUMERIC(18, 4),
    quantity_kg NUMERIC(18, 4) NOT NULL CHECK (quantity_kg > 0),
    signed_quantity_kg NUMERIC(18, 4) NOT NULL,
    balance_after_kg NUMERIC(18, 4),
    unit_cost_per_kg NUMERIC(18, 4)
        CHECK (unit_cost_per_kg IS NULL OR unit_cost_per_kg >= 0),
    total_cost NUMERIC(18, 4)
        CHECK (total_cost IS NULL OR total_cost >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_sti_org_tx
        FOREIGN KEY (organization_id, transaction_id)
        REFERENCES stock_transactions(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_sti_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sti_org_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sti_org_packaging
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_sti_org_tx ON stock_transaction_items (organization_id, transaction_id);
CREATE INDEX IF NOT EXISTS idx_sti_org_product_created
    ON stock_transaction_items (organization_id, product_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_sti_org_wh_product
    ON stock_transaction_items (organization_id, warehouse_id, product_id, created_at DESC);

-- 9. STOCK OPENING BALANCES (Enforces unique initial opening stock per warehouse + product)
CREATE TABLE IF NOT EXISTS stock_opening_balances (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    product_id UUID NOT NULL,
    transaction_id UUID NOT NULL,
    opening_date DATE NOT NULL,
    reference_number VARCHAR(80) NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity > 0),
    packaging_id UUID,
    kg_per_bag_snapshot NUMERIC(12, 4),
    bag_quantity NUMERIC(18, 4),
    opening_kg NUMERIC(18, 4) NOT NULL CHECK (opening_kg > 0),
    unit_cost_per_kg NUMERIC(18, 4)
        CHECK (unit_cost_per_kg IS NULL OR unit_cost_per_kg >= 0),
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_sob_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sob_org_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sob_org_tx
        FOREIGN KEY (organization_id, transaction_id)
        REFERENCES stock_transactions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sob_org_packaging
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sob_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_sob_org_wh_product UNIQUE (organization_id, warehouse_id, product_id)
);

-- 10. STOCK ADJUSTMENTS (Controlled, auditable, reversible — never deleted)
CREATE TABLE IF NOT EXISTS stock_adjustments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    product_id UUID NOT NULL,
    transaction_id UUID,
    reversal_transaction_id UUID,
    reference_number VARCHAR(80) NOT NULL,
    adjustment_type VARCHAR(16) NOT NULL CHECK (adjustment_type IN ('increase', 'decrease')),
    reason VARCHAR(40) NOT NULL
        CHECK (reason IN (
            'physical_correction',
            'damaged_goods',
            'expired_products',
            'wastage',
            'counting_difference',
            'other_authorized'
        )),
    notes TEXT,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity > 0),
    packaging_id UUID,
    kg_per_bag_snapshot NUMERIC(12, 4),
    bag_quantity NUMERIC(18, 4),
    previous_stock_kg NUMERIC(18, 4) NOT NULL,
    adjustment_kg NUMERIC(18, 4) NOT NULL,
    new_stock_kg NUMERIC(18, 4) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'posted'
        CHECK (status IN ('pending_approval', 'posted', 'reversed', 'rejected')),
    created_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    reversed_by UUID,
    reversed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_sadj_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sadj_org_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sadj_org_tx
        FOREIGN KEY (organization_id, transaction_id)
        REFERENCES stock_transactions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sadj_org_rev_tx
        FOREIGN KEY (organization_id, reversal_transaction_id)
        REFERENCES stock_transactions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sadj_org_packaging
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sadj_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sadj_org_approved_by
        FOREIGN KEY (organization_id, approved_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sadj_org_reversed_by
        FOREIGN KEY (organization_id, reversed_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_sadj_org_ref UNIQUE (organization_id, reference_number)
);

CREATE INDEX IF NOT EXISTS idx_sadj_org_status_created
    ON stock_adjustments (organization_id, status, created_at DESC);

-- 11. STOCK TRANSFERS (Branch-to-branch & warehouse-to-warehouse)
CREATE TABLE IF NOT EXISTS stock_transfers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    source_branch_id UUID NOT NULL,
    source_warehouse_id UUID NOT NULL,
    destination_branch_id UUID NOT NULL,
    destination_warehouse_id UUID NOT NULL,
    transfer_reference VARCHAR(80) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'draft'
        CHECK (status IN (
            'draft',
            'dispatched',
            'in_transit',
            'partially_received',
            'received',
            'cancelled'
        )),
    dispatch_date TIMESTAMPTZ,
    received_date TIMESTAMPTZ,
    notes TEXT,
    dispatch_transaction_id UUID,
    created_by UUID NOT NULL,
    dispatched_by UUID,
    received_by UUID,
    cancelled_by UUID,
    cancelled_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_stock_transfers_diff_wh CHECK (source_warehouse_id <> destination_warehouse_id),
    CONSTRAINT fk_st_org_src_wh
        FOREIGN KEY (organization_id, source_branch_id, source_warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_st_org_dst_wh
        FOREIGN KEY (organization_id, destination_branch_id, destination_warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_st_org_dispatch_tx
        FOREIGN KEY (organization_id, dispatch_transaction_id)
        REFERENCES stock_transactions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_st_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_st_org_dispatched_by
        FOREIGN KEY (organization_id, dispatched_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_st_org_received_by
        FOREIGN KEY (organization_id, received_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_st_org_cancelled_by
        FOREIGN KEY (organization_id, cancelled_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_stock_transfers_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_stock_transfers_org_ref UNIQUE (organization_id, transfer_reference)
);

CREATE INDEX IF NOT EXISTS idx_stock_transfers_org_status
    ON stock_transfers (organization_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_stock_transfers_org_branches
    ON stock_transfers (organization_id, source_branch_id, destination_branch_id);

-- 12. STOCK TRANSFER ITEMS
CREATE TABLE IF NOT EXISTS stock_transfer_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    transfer_id UUID NOT NULL,
    product_id UUID NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4),
    requested_quantity NUMERIC(18, 4) NOT NULL CHECK (requested_quantity > 0),
    requested_kg NUMERIC(18, 4) NOT NULL CHECK (requested_kg > 0),
    dispatched_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (dispatched_kg >= 0),
    dispatched_bags NUMERIC(18, 4),
    received_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (received_kg >= 0),
    received_bags NUMERIC(18, 4),
    damaged_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (damaged_kg >= 0),
    shortage_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (shortage_kg >= 0),
    unit_cost_per_kg NUMERIC(18, 4)
        CHECK (unit_cost_per_kg IS NULL OR unit_cost_per_kg >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_sti_received_le_dispatched
        CHECK (dispatched_kg = 0 OR (received_kg + damaged_kg + shortage_kg <= dispatched_kg)),
    CONSTRAINT fk_st_items_org_transfer
        FOREIGN KEY (organization_id, transfer_id)
        REFERENCES stock_transfers(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_st_items_org_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_st_items_org_packaging
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_st_items_org_transfer
    ON stock_transfer_items (organization_id, transfer_id);

-- 13. INVENTORY ALERTS (Low stock / out of stock — unique active alert per warehouse+product)
CREATE TABLE IF NOT EXISTS inventory_alerts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    product_id UUID NOT NULL,
    alert_type VARCHAR(32) NOT NULL DEFAULT 'low_stock'
        CHECK (alert_type IN ('low_stock', 'out_of_stock')),
    status VARCHAR(24) NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'acknowledged', 'resolved')),
    current_stock_kg NUMERIC(18, 4) NOT NULL,
    reorder_level_kg NUMERIC(18, 4) NOT NULL,
    shortage_kg NUMERIC(18, 4) NOT NULL,
    acknowledged_by UUID,
    acknowledged_at TIMESTAMPTZ,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_inv_alerts_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_inv_alerts_org_product
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_inv_alerts_org_ack_by
        FOREIGN KEY (organization_id, acknowledged_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_inv_alerts_active_condition
    ON inventory_alerts (organization_id, warehouse_id, product_id)
    WHERE status IN ('active', 'acknowledged');
CREATE INDEX IF NOT EXISTS idx_inv_alerts_org_status
    ON inventory_alerts (organization_id, status, created_at DESC);

-- Attach updated_at triggers to all 13 Phase 2 tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'product_categories',
        'product_units',
        'inventory_products',
        'product_packaging',
        'warehouses',
        'inventory_balances',
        'stock_transactions',
        'stock_transaction_items',
        'stock_opening_balances',
        'stock_adjustments',
        'stock_transfers',
        'stock_transfer_items',
        'inventory_alerts'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%I_updated_at ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at();',
            tbl, tbl
        );
    END LOOP;
END $$;
