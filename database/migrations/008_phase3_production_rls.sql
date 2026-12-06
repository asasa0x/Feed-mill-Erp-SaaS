-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 3 Production RLS Policies
-- Migration: 008_phase3_production_rls.sql
-- Enforces fail-closed multi-tenant & branch-level Row Level Security on all
-- 13 Phase 3 manufacturing tables.
-- ============================================================================

-- Enable and FORCE RLS on all 13 Phase 3 tables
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
        'production_cost_records',
        'production_audit_logs'
    ]
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO erp_app_user;', tbl);
    END LOOP;
END $$;

-- Org-scoped catalog / BOM / QC parameter tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'production_formulas',
        'production_formula_items',
        'production_quality_parameters'
    ]
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_tenant ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_tenant ON %I FOR ALL USING (app_is_system_bootstrap() OR organization_id = app_current_org_id()) WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());',
            tbl, tbl
        );
    END LOOP;
END $$;

-- Branch-scoped manufacturing tables (Plans, Batches, Issues, Outputs, Wastage, QC, Costs)
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'production_plans',
        'production_plan_items',
        'production_batches',
        'production_material_issues',
        'production_material_issue_items',
        'production_outputs',
        'production_wastage',
        'production_quality_checks',
        'production_cost_records'
    ]
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_branch ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_branch ON %I FOR ALL USING (app_is_system_bootstrap() OR app_branch_authorized(organization_id, branch_id)) WITH CHECK (app_is_system_bootstrap() OR app_branch_authorized(organization_id, branch_id));',
            tbl, tbl
        );
    END LOOP;
END $$;

-- Production Audit Logs: org-scoped (plus branch-scoped when branch_id is populated)
DROP POLICY IF EXISTS p_production_audit_logs_branch ON production_audit_logs;
CREATE POLICY p_production_audit_logs_branch ON production_audit_logs
    FOR ALL
    USING (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND (branch_id IS NULL OR app_branch_authorized(organization_id, branch_id))
        )
    )
    WITH CHECK (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND (branch_id IS NULL OR app_branch_authorized(organization_id, branch_id))
        )
    );
