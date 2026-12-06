-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 4 Commercial Schema
-- Migration: 010_phase4_commercial_schema.sql
-- Preserves all Phase 1 (10), Phase 2 (13), and Phase 3 (13) tables.
-- Adds 14 Sales, Purchases & Order Management tables (50 total).
-- All quantities, prices, taxes, discounts, and totals use NUMERIC(18, 4).
-- ============================================================================

-- 1. SUPPLIERS
CREATE TABLE IF NOT EXISTS suppliers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID,
    supplier_code VARCHAR(60) NOT NULL,
    company_name VARCHAR(180) NOT NULL,
    contact_person VARCHAR(140),
    phone VARCHAR(40),
    email VARCHAR(160),
    address TEXT,
    city VARCHAR(100),
    ntn_number VARCHAR(60),
    registration_number VARCHAR(80),
    category VARCHAR(40) NOT NULL DEFAULT 'raw_materials'
        CHECK (category IN ('raw_materials', 'packaging', 'premix_additives', 'logistics', 'equipment', 'general')),
    payment_terms_days INTEGER NOT NULL DEFAULT 0 CHECK (payment_terms_days >= 0 AND payment_terms_days <= 365),
    notes TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_sup_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sup_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_sup_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_sup_org_code UNIQUE (organization_id, supplier_code)
);

CREATE INDEX IF NOT EXISTS idx_sup_org_active ON suppliers (organization_id, is_active, company_name);

-- 2. PURCHASE REQUISITIONS
CREATE TABLE IF NOT EXISTS purchase_requisitions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    requisition_number VARCHAR(80) NOT NULL,
    required_date DATE NOT NULL,
    priority VARCHAR(16) NOT NULL DEFAULT 'normal'
        CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    status VARCHAR(24) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'submitted', 'approved', 'converted', 'rejected', 'cancelled')),
    notes TEXT,
    requested_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pr_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pr_org_requested_by
        FOREIGN KEY (organization_id, requested_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pr_org_approved_by
        FOREIGN KEY (organization_id, approved_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_pr_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_pr_org_branch_id UNIQUE (organization_id, branch_id, id),
    CONSTRAINT uq_pr_org_number UNIQUE (organization_id, requisition_number)
);

CREATE INDEX IF NOT EXISTS idx_pr_org_branch_status ON purchase_requisitions (organization_id, branch_id, status);

-- 3. PURCHASE REQUISITION ITEMS
CREATE TABLE IF NOT EXISTS purchase_requisition_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    requisition_id UUID NOT NULL,
    product_id UUID NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity > 0),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4) CHECK (kg_per_bag_snapshot IS NULL OR kg_per_bag_snapshot > 0),
    bag_quantity NUMERIC(18, 4),
    quantity_kg NUMERIC(18, 4) NOT NULL CHECK (quantity_kg > 0),
    estimated_unit_price_per_kg NUMERIC(18, 4) CHECK (estimated_unit_price_per_kg IS NULL OR estimated_unit_price_per_kg >= 0),
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_pri_org_branch_req
        FOREIGN KEY (organization_id, branch_id, requisition_id)
        REFERENCES purchase_requisitions(organization_id, branch_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_pri_org_prod
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_pri_org_pkg
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT
);

-- 4. PURCHASE ORDERS
CREATE TABLE IF NOT EXISTS purchase_orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    supplier_id UUID NOT NULL,
    requisition_id UUID,
    po_number VARCHAR(80) NOT NULL,
    idempotency_key VARCHAR(120),
    order_date DATE NOT NULL DEFAULT CURRENT_DATE,
    expected_delivery_date DATE,
    status VARCHAR(24) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'pending_approval', 'approved', 'partially_received', 'received', 'cancelled')),
    subtotal_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (subtotal_amount >= 0),
    discount_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (discount_amount >= 0),
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    notes TEXT,
    created_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    cancelled_by UUID,
    cancelled_at TIMESTAMPTZ,
    cancel_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_po_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_supplier
        FOREIGN KEY (organization_id, supplier_id)
        REFERENCES suppliers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_branch_req
        FOREIGN KEY (organization_id, branch_id, requisition_id)
        REFERENCES purchase_requisitions(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_approved_by
        FOREIGN KEY (organization_id, approved_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_po_org_cancelled_by
        FOREIGN KEY (organization_id, cancelled_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_po_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_po_org_branch_id UNIQUE (organization_id, branch_id, id),
    CONSTRAINT uq_po_org_number UNIQUE (organization_id, po_number)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_po_org_idempotency
    ON purchase_orders (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_po_org_branch_status
    ON purchase_orders (organization_id, branch_id, status, order_date DESC);

-- 5. PURCHASE ORDER ITEMS
CREATE TABLE IF NOT EXISTS purchase_order_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    purchase_order_id UUID NOT NULL,
    product_id UUID NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity > 0),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4) CHECK (kg_per_bag_snapshot IS NULL OR kg_per_bag_snapshot > 0),
    bag_quantity NUMERIC(18, 4),
    ordered_kg NUMERIC(18, 4) NOT NULL CHECK (ordered_kg > 0),
    received_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (received_kg >= 0),
    rejected_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (rejected_kg >= 0),
    unit_price_per_kg NUMERIC(18, 4) NOT NULL CHECK (unit_price_per_kg >= 0),
    discount_pct NUMERIC(6, 2) NOT NULL DEFAULT 0 CHECK (discount_pct >= 0 AND discount_pct <= 100),
    tax_pct NUMERIC(6, 2) NOT NULL DEFAULT 0 CHECK (tax_pct >= 0 AND tax_pct <= 100),
    line_subtotal NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (line_subtotal >= 0),
    line_discount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (line_discount >= 0),
    line_tax NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (line_tax >= 0),
    line_total NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (line_total >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_poi_org_branch_po
        FOREIGN KEY (organization_id, branch_id, purchase_order_id)
        REFERENCES purchase_orders(organization_id, branch_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_poi_org_prod
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_poi_org_pkg
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_poi_org_id UNIQUE (organization_id, id)
);

CREATE INDEX IF NOT EXISTS idx_poi_org_po ON purchase_order_items (organization_id, purchase_order_id);

-- 6. PURCHASE RECEIPTS (GRN linked to Phase 2 stock_transactions)
CREATE TABLE IF NOT EXISTS purchase_receipts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    purchase_order_id UUID NOT NULL,
    supplier_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    receipt_number VARCHAR(80) NOT NULL,
    idempotency_key VARCHAR(120),
    receipt_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    supplier_invoice_ref VARCHAR(120),
    vehicle_number VARCHAR(60),
    stock_transaction_id UUID,
    total_received_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (total_received_kg >= 0),
    total_rejected_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (total_rejected_kg >= 0),
    notes TEXT,
    received_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_prc_org_branch_po
        FOREIGN KEY (organization_id, branch_id, purchase_order_id)
        REFERENCES purchase_orders(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_prc_org_supplier
        FOREIGN KEY (organization_id, supplier_id)
        REFERENCES suppliers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_prc_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_prc_org_tx
        FOREIGN KEY (organization_id, stock_transaction_id)
        REFERENCES stock_transactions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_prc_org_received_by
        FOREIGN KEY (organization_id, received_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_prc_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_prc_org_number UNIQUE (organization_id, receipt_number)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_prc_org_idempotency
    ON purchase_receipts (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_prc_org_po ON purchase_receipts (organization_id, purchase_order_id, receipt_date DESC);

-- 7. PURCHASE RECEIPT ITEMS
CREATE TABLE IF NOT EXISTS purchase_receipt_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    receipt_id UUID NOT NULL,
    purchase_order_item_id UUID NOT NULL,
    product_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity >= 0),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4) CHECK (kg_per_bag_snapshot IS NULL OR kg_per_bag_snapshot > 0),
    bag_quantity NUMERIC(18, 4),
    received_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (received_kg >= 0),
    rejected_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (rejected_kg >= 0),
    rejection_reason VARCHAR(200),
    unit_cost_per_kg NUMERIC(18, 4) NOT NULL CHECK (unit_cost_per_kg >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_prci_has_qty CHECK (received_kg > 0 OR rejected_kg > 0),
    CONSTRAINT fk_prci_org_receipt
        FOREIGN KEY (organization_id, receipt_id)
        REFERENCES purchase_receipts(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_prci_org_poi
        FOREIGN KEY (organization_id, purchase_order_item_id)
        REFERENCES purchase_order_items(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_prci_org_prod
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_prci_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT
);

-- 8. CUSTOMERS
CREATE TABLE IF NOT EXISTS customers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID,
    customer_code VARCHAR(60) NOT NULL,
    business_name VARCHAR(180) NOT NULL,
    contact_person VARCHAR(140),
    phone VARCHAR(40),
    email VARCHAR(160),
    billing_address TEXT,
    delivery_address TEXT,
    city VARCHAR(100),
    ntn_number VARCHAR(60),
    category VARCHAR(40) NOT NULL DEFAULT 'poultry_farm'
        CHECK (category IN ('poultry_farm', 'dairy_farm', 'distributor', 'dealer', 'retailer', 'direct_farmer', 'other')),
    notes TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_cust_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_cust_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_cust_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_cust_org_code UNIQUE (organization_id, customer_code)
);

CREATE INDEX IF NOT EXISTS idx_cust_org_active ON customers (organization_id, is_active, business_name);

-- 9. SALES QUOTATIONS
CREATE TABLE IF NOT EXISTS sales_quotations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    customer_id UUID NOT NULL,
    quotation_number VARCHAR(80) NOT NULL,
    quotation_date DATE NOT NULL DEFAULT CURRENT_DATE,
    valid_until DATE,
    status VARCHAR(24) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'sent', 'accepted', 'converted', 'expired', 'cancelled')),
    subtotal_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (subtotal_amount >= 0),
    discount_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (discount_amount >= 0),
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    notes TEXT,
    created_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_sq_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sq_org_customer
        FOREIGN KEY (organization_id, customer_id)
        REFERENCES customers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sq_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_sq_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_sq_org_branch_id UNIQUE (organization_id, branch_id, id),
    CONSTRAINT uq_sq_org_number UNIQUE (organization_id, quotation_number)
);

-- 10. SALES QUOTATION ITEMS
CREATE TABLE IF NOT EXISTS sales_quotation_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    quotation_id UUID NOT NULL,
    product_id UUID NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity > 0),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4) CHECK (kg_per_bag_snapshot IS NULL OR kg_per_bag_snapshot > 0),
    bag_quantity NUMERIC(18, 4),
    quantity_kg NUMERIC(18, 4) NOT NULL CHECK (quantity_kg > 0),
    unit_price_per_kg NUMERIC(18, 4) NOT NULL CHECK (unit_price_per_kg >= 0),
    discount_pct NUMERIC(6, 2) NOT NULL DEFAULT 0 CHECK (discount_pct >= 0 AND discount_pct <= 100),
    tax_pct NUMERIC(6, 2) NOT NULL DEFAULT 0 CHECK (tax_pct >= 0 AND tax_pct <= 100),
    line_total NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (line_total >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_sqi_org_branch_sq
        FOREIGN KEY (organization_id, branch_id, quotation_id)
        REFERENCES sales_quotations(organization_id, branch_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_sqi_org_prod
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sqi_org_pkg
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT
);

-- 11. SALES ORDERS
CREATE TABLE IF NOT EXISTS sales_orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    customer_id UUID NOT NULL,
    quotation_id UUID,
    so_number VARCHAR(80) NOT NULL,
    idempotency_key VARCHAR(120),
    order_date DATE NOT NULL DEFAULT CURRENT_DATE,
    expected_delivery_date DATE,
    delivery_address TEXT,
    status VARCHAR(24) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'pending_approval', 'confirmed', 'partially_fulfilled', 'fulfilled', 'cancelled')),
    subtotal_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (subtotal_amount >= 0),
    discount_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (discount_amount >= 0),
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    notes TEXT,
    created_by UUID NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    cancelled_by UUID,
    cancelled_at TIMESTAMPTZ,
    cancel_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_so_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_so_org_customer
        FOREIGN KEY (organization_id, customer_id)
        REFERENCES customers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_so_org_branch_sq
        FOREIGN KEY (organization_id, branch_id, quotation_id)
        REFERENCES sales_quotations(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_so_org_created_by
        FOREIGN KEY (organization_id, created_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_so_org_approved_by
        FOREIGN KEY (organization_id, approved_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_so_org_cancelled_by
        FOREIGN KEY (organization_id, cancelled_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_so_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_so_org_branch_id UNIQUE (organization_id, branch_id, id),
    CONSTRAINT uq_so_org_number UNIQUE (organization_id, so_number)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_so_org_idempotency
    ON sales_orders (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_so_org_branch_status
    ON sales_orders (organization_id, branch_id, status, order_date DESC);

-- 12. SALES ORDER ITEMS
CREATE TABLE IF NOT EXISTS sales_order_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    sales_order_id UUID NOT NULL,
    product_id UUID NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity > 0),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4) CHECK (kg_per_bag_snapshot IS NULL OR kg_per_bag_snapshot > 0),
    bag_quantity NUMERIC(18, 4),
    ordered_kg NUMERIC(18, 4) NOT NULL CHECK (ordered_kg > 0),
    dispatched_kg NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (dispatched_kg >= 0),
    unit_price_per_kg NUMERIC(18, 4) NOT NULL CHECK (unit_price_per_kg >= 0),
    discount_pct NUMERIC(6, 2) NOT NULL DEFAULT 0 CHECK (discount_pct >= 0 AND discount_pct <= 100),
    tax_pct NUMERIC(6, 2) NOT NULL DEFAULT 0 CHECK (tax_pct >= 0 AND tax_pct <= 100),
    line_subtotal NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (line_subtotal >= 0),
    line_discount NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (line_discount >= 0),
    line_tax NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (line_tax >= 0),
    line_total NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (line_total >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_soi_org_branch_so
        FOREIGN KEY (organization_id, branch_id, sales_order_id)
        REFERENCES sales_orders(organization_id, branch_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_soi_org_prod
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_soi_org_pkg
        FOREIGN KEY (organization_id, packaging_id)
        REFERENCES product_packaging(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_soi_org_id UNIQUE (organization_id, id)
);

CREATE INDEX IF NOT EXISTS idx_soi_org_so ON sales_order_items (organization_id, sales_order_id);

-- 13. SALES DISPATCHES (Linked to Phase 2 stock_transactions)
CREATE TABLE IF NOT EXISTS sales_dispatches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    sales_order_id UUID NOT NULL,
    customer_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    dispatch_number VARCHAR(80) NOT NULL,
    idempotency_key VARCHAR(120),
    dispatch_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    delivery_status VARCHAR(24) NOT NULL DEFAULT 'dispatched'
        CHECK (delivery_status IN ('dispatched', 'in_transit', 'delivered')),
    vehicle_number VARCHAR(60),
    driver_name VARCHAR(120),
    delivery_address TEXT,
    stock_transaction_id UUID NOT NULL,
    total_dispatched_kg NUMERIC(18, 4) NOT NULL CHECK (total_dispatched_kg > 0),
    notes TEXT,
    dispatched_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_sd_org_branch_so
        FOREIGN KEY (organization_id, branch_id, sales_order_id)
        REFERENCES sales_orders(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sd_org_customer
        FOREIGN KEY (organization_id, customer_id)
        REFERENCES customers(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sd_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sd_org_tx
        FOREIGN KEY (organization_id, stock_transaction_id)
        REFERENCES stock_transactions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sd_org_dispatched_by
        FOREIGN KEY (organization_id, dispatched_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_sd_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_sd_org_number UNIQUE (organization_id, dispatch_number)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_sd_org_idempotency
    ON sales_dispatches (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_sd_org_so ON sales_dispatches (organization_id, sales_order_id, dispatch_date DESC);

-- 14. SALES DISPATCH ITEMS
CREATE TABLE IF NOT EXISTS sales_dispatch_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    branch_id UUID NOT NULL,
    dispatch_id UUID NOT NULL,
    sales_order_item_id UUID NOT NULL,
    product_id UUID NOT NULL,
    warehouse_id UUID NOT NULL,
    input_unit VARCHAR(16) NOT NULL CHECK (input_unit IN ('KG', 'BAG')),
    input_quantity NUMERIC(18, 4) NOT NULL CHECK (input_quantity > 0),
    packaging_id UUID,
    packaging_label_snapshot VARCHAR(80),
    kg_per_bag_snapshot NUMERIC(12, 4) CHECK (kg_per_bag_snapshot IS NULL OR kg_per_bag_snapshot > 0),
    bag_quantity NUMERIC(18, 4),
    dispatched_kg NUMERIC(18, 4) NOT NULL CHECK (dispatched_kg > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_sdi_org_dispatch
        FOREIGN KEY (organization_id, dispatch_id)
        REFERENCES sales_dispatches(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_sdi_org_soi
        FOREIGN KEY (organization_id, sales_order_item_id)
        REFERENCES sales_order_items(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sdi_org_prod
        FOREIGN KEY (organization_id, product_id)
        REFERENCES inventory_products(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_sdi_org_branch_wh
        FOREIGN KEY (organization_id, branch_id, warehouse_id)
        REFERENCES warehouses(organization_id, branch_id, id) ON DELETE RESTRICT
);

-- Extend Phase 2 stock_transactions cleanly for Purchase Receipts & Sales Dispatches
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
            'production_reversal',
            'purchase_receipt',
            'sales_dispatch'
        ));

ALTER TABLE stock_transactions
    ADD COLUMN IF NOT EXISTS source_purchase_receipt_id UUID,
    ADD COLUMN IF NOT EXISTS source_sales_dispatch_id UUID;

CREATE INDEX IF NOT EXISTS idx_stock_tx_org_pr
    ON stock_transactions (organization_id, source_purchase_receipt_id)
    WHERE source_purchase_receipt_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_stock_tx_org_sd
    ON stock_transactions (organization_id, source_sales_dispatch_id)
    WHERE source_sales_dispatch_id IS NOT NULL;

-- Attach updated_at triggers to all 14 Phase 4 tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'suppliers',
        'purchase_requisitions',
        'purchase_requisition_items',
        'purchase_orders',
        'purchase_order_items',
        'purchase_receipts',
        'purchase_receipt_items',
        'customers',
        'sales_quotations',
        'sales_quotation_items',
        'sales_orders',
        'sales_order_items',
        'sales_dispatches',
        'sales_dispatch_items'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%I_updated_at ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at();',
            tbl, tbl
        );
    END LOOP;
END $$;
