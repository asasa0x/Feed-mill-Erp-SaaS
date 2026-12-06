-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 4 Commercial RLS Policies
-- Migration: 011_phase4_commercial_rls.sql
-- Enforces fail-closed multi-tenant & branch-level Row Level Security on all
-- 14 Phase 4 tables.
-- ============================================================================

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
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO erp_app_user;', tbl);
    END LOOP;
END $$;

-- Suppliers & Customers: organization-scoped (plus branch-scoped when branch_id is set)
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY['suppliers', 'customers']
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_scope ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_scope ON %I FOR ALL USING (app_is_system_bootstrap() OR (organization_id = app_current_org_id() AND (branch_id IS NULL OR app_branch_authorized(organization_id, branch_id)))) WITH CHECK (app_is_system_bootstrap() OR (organization_id = app_current_org_id() AND (branch_id IS NULL OR app_branch_authorized(organization_id, branch_id))));',
            tbl, tbl
        );
    END LOOP;
END $$;

-- Branch-scoped purchase & sales workflow tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'purchase_requisitions',
        'purchase_requisition_items',
        'purchase_orders',
        'purchase_order_items',
        'purchase_receipts',
        'purchase_receipt_items',
        'sales_quotations',
        'sales_quotation_items',
        'sales_orders',
        'sales_order_items',
        'sales_dispatches',
        'sales_dispatch_items'
    ]
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_branch ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_branch ON %I FOR ALL USING (app_is_system_bootstrap() OR app_branch_authorized(organization_id, branch_id)) WITH CHECK (app_is_system_bootstrap() OR app_branch_authorized(organization_id, branch_id));',
            tbl, tbl
        );
    END LOOP;
END $$;
