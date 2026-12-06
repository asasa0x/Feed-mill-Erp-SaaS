-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 2 PostgreSQL RLS
-- Migration: 005_phase2_inventory_rls.sql
-- Enforces strict tenant isolation + district/branch scope isolation across
-- all 13 inventory tables under non-superuser role erp_app_user.
-- ============================================================================

GRANT SELECT, INSERT, UPDATE, DELETE ON
    product_categories,
    product_units,
    inventory_products,
    product_packaging,
    warehouses,
    inventory_balances,
    stock_transactions,
    stock_transaction_items,
    stock_opening_balances,
    stock_adjustments,
    stock_transfers,
    stock_transfer_items,
    inventory_alerts
TO erp_app_user;

-- Reusable branch authorization predicate for PostgreSQL RLS
CREATE OR REPLACE FUNCTION app_branch_authorized(p_org_id UUID, p_branch_id UUID)
RETURNS BOOLEAN AS $$
BEGIN
    IF app_is_system_bootstrap() THEN
        RETURN TRUE;
    END IF;
    IF p_org_id IS DISTINCT FROM app_current_org_id() THEN
        RETURN FALSE;
    END IF;
    IF app_current_scope_level() = 'organization' THEN
        RETURN TRUE;
    END IF;
    IF app_current_scope_level() = 'district' THEN
        RETURN EXISTS (
            SELECT 1 FROM branches b
            WHERE b.organization_id = p_org_id
              AND b.id = p_branch_id
              AND b.district_id = app_current_district_id()
        );
    END IF;
    IF app_current_scope_level() = 'branch' THEN
        RETURN EXISTS (
            SELECT 1 FROM user_branch_assignments uba
            WHERE uba.organization_id = p_org_id
              AND uba.branch_id = p_branch_id
              AND uba.user_id = app_current_user_id()
              AND uba.is_active = TRUE
        );
    END IF;
    RETURN FALSE;
END;
$$ LANGUAGE plpgsql STABLE;

-- Audited helper for clearing source warehouse in_transit_out_kg upon destination receipt
-- Runs as owner only after verifying caller belongs to the exact same organization.
CREATE OR REPLACE FUNCTION fn_clear_source_in_transit(
    p_org_id UUID,
    p_source_warehouse_id UUID,
    p_product_id UUID,
    p_cleared_kg NUMERIC
)
RETURNS VOID AS $$
BEGIN
    IF p_org_id IS DISTINCT FROM app_current_org_id() THEN
        RAISE EXCEPTION 'Cross-tenant in-transit update denied';
    END IF;
    UPDATE inventory_balances
       SET in_transit_out_kg = GREATEST(0, in_transit_out_kg - p_cleared_kg)
     WHERE organization_id = p_org_id
       AND warehouse_id = p_source_warehouse_id
       AND product_id = p_product_id;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

GRANT EXECUTE ON FUNCTION fn_clear_source_in_transit(UUID, UUID, UUID, NUMERIC) TO erp_app_user;

-- Enable & FORCE RLS on all 13 Phase 2 tables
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
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
    END LOOP;
END $$;

-- Drop policies for idempotency
DROP POLICY IF EXISTS p_product_categories_tenant ON product_categories;
DROP POLICY IF EXISTS p_product_units_tenant ON product_units;
DROP POLICY IF EXISTS p_inventory_products_tenant ON inventory_products;
DROP POLICY IF EXISTS p_product_packaging_tenant ON product_packaging;
DROP POLICY IF EXISTS p_warehouses_branch_scope ON warehouses;
DROP POLICY IF EXISTS p_inventory_balances_branch_scope ON inventory_balances;
DROP POLICY IF EXISTS p_stock_transactions_branch_scope ON stock_transactions;
DROP POLICY IF EXISTS p_stock_tx_items_branch_scope ON stock_transaction_items;
DROP POLICY IF EXISTS p_stock_opening_branch_scope ON stock_opening_balances;
DROP POLICY IF EXISTS p_stock_adjustments_branch_scope ON stock_adjustments;
DROP POLICY IF EXISTS p_stock_transfers_scope ON stock_transfers;
DROP POLICY IF EXISTS p_stock_transfer_items_scope ON stock_transfer_items;
DROP POLICY IF EXISTS p_inventory_alerts_branch_scope ON inventory_alerts;

-- Organization-scoped catalog tables
CREATE POLICY p_product_categories_tenant ON product_categories
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());

CREATE POLICY p_product_units_tenant ON product_units
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());

CREATE POLICY p_inventory_products_tenant ON inventory_products
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());

CREATE POLICY p_product_packaging_tenant ON product_packaging
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());

-- Branch-scoped warehouse & inventory tables
-- Note: warehouses SELECT allows same-org visibility for transfer destination selection,
-- while INSERT/UPDATE/DELETE require branch authorization.
CREATE POLICY p_warehouses_branch_scope ON warehouses
    FOR SELECT
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id());

DROP POLICY IF EXISTS p_warehouses_branch_write ON warehouses;
CREATE POLICY p_warehouses_branch_write ON warehouses
    FOR INSERT
    WITH CHECK (app_branch_authorized(organization_id, branch_id));

DROP POLICY IF EXISTS p_warehouses_branch_update ON warehouses;
CREATE POLICY p_warehouses_branch_update ON warehouses
    FOR UPDATE
    USING (app_branch_authorized(organization_id, branch_id))
    WITH CHECK (app_branch_authorized(organization_id, branch_id));

DROP POLICY IF EXISTS p_warehouses_branch_delete ON warehouses;
CREATE POLICY p_warehouses_branch_delete ON warehouses
    FOR DELETE
    USING (app_branch_authorized(organization_id, branch_id));

CREATE POLICY p_inventory_balances_branch_scope ON inventory_balances
    FOR ALL
    USING (app_branch_authorized(organization_id, branch_id))
    WITH CHECK (app_branch_authorized(organization_id, branch_id));

CREATE POLICY p_stock_transactions_branch_scope ON stock_transactions
    FOR ALL
    USING (app_branch_authorized(organization_id, branch_id))
    WITH CHECK (app_branch_authorized(organization_id, branch_id));

CREATE POLICY p_stock_tx_items_branch_scope ON stock_transaction_items
    FOR ALL
    USING (app_branch_authorized(organization_id, branch_id))
    WITH CHECK (app_branch_authorized(organization_id, branch_id));

CREATE POLICY p_stock_opening_branch_scope ON stock_opening_balances
    FOR ALL
    USING (app_branch_authorized(organization_id, branch_id))
    WITH CHECK (app_branch_authorized(organization_id, branch_id));

CREATE POLICY p_stock_adjustments_branch_scope ON stock_adjustments
    FOR ALL
    USING (app_branch_authorized(organization_id, branch_id))
    WITH CHECK (app_branch_authorized(organization_id, branch_id));

CREATE POLICY p_inventory_alerts_branch_scope ON inventory_alerts
    FOR ALL
    USING (app_branch_authorized(organization_id, branch_id))
    WITH CHECK (app_branch_authorized(organization_id, branch_id));

-- Transfers: accessible when authorized for either source_branch_id OR destination_branch_id in same org
CREATE POLICY p_stock_transfers_scope ON stock_transfers
    FOR ALL
    USING (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND (
                app_branch_authorized(organization_id, source_branch_id)
                OR app_branch_authorized(organization_id, destination_branch_id)
            )
        )
    )
    WITH CHECK (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND (
                app_branch_authorized(organization_id, source_branch_id)
                OR app_branch_authorized(organization_id, destination_branch_id)
            )
        )
    );

CREATE POLICY p_stock_transfer_items_scope ON stock_transfer_items
    FOR ALL
    USING (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND EXISTS (
                SELECT 1 FROM stock_transfers st
                WHERE st.organization_id = stock_transfer_items.organization_id
                  AND st.id = stock_transfer_items.transfer_id
            )
        )
    )
    WITH CHECK (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND EXISTS (
                SELECT 1 FROM stock_transfers st
                WHERE st.organization_id = stock_transfer_items.organization_id
                  AND st.id = stock_transfer_items.transfer_id
            )
        )
    );
