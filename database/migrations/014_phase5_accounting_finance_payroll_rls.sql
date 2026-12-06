-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 5 RLS Policies
-- Migration: 014_phase5_accounting_finance_payroll_rls.sql
-- Enforces fail-closed ENABLE + FORCE ROW LEVEL SECURITY on all 26 Phase 5 tables.
-- ============================================================================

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
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO erp_app_user;', tbl);
    END LOOP;
END $$;

-- 1. Organization-scoped configuration & master tables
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
        'expense_categories',
        'salary_components'
    ]
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_org ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_org ON %I FOR ALL USING (app_is_system_bootstrap() OR organization_id = app_current_org_id()) WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());',
            tbl, tbl
        );
    END LOOP;
END $$;

-- 2. Organization + optional branch-scoped tables (org-wide when branch_id IS NULL, else branch-isolated)
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'journal_entries',
        'journal_entry_lines',
        'cash_bank_accounts'
    ]
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_scope ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_scope ON %I FOR ALL USING (app_is_system_bootstrap() OR (organization_id = app_current_org_id() AND (branch_id IS NULL OR app_branch_authorized(organization_id, branch_id)))) WITH CHECK (app_is_system_bootstrap() OR (organization_id = app_current_org_id() AND (branch_id IS NULL OR app_branch_authorized(organization_id, branch_id))));',
            tbl, tbl
        );
    END LOOP;
END $$;

-- 3. Strictly branch-scoped financial & payroll tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'cash_bank_transactions',
        'supplier_invoices',
        'supplier_invoice_items',
        'supplier_credit_notes',
        'supplier_payments',
        'customer_invoices',
        'customer_invoice_items',
        'customer_credit_notes',
        'customer_payments',
        'expenses',
        'employees',
        'employee_salary_structures',
        'employee_salary_structure_items',
        'payroll_runs',
        'payroll_run_items',
        'payroll_payments'
    ]
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_branch ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_branch ON %I FOR ALL USING (app_is_system_bootstrap() OR app_branch_authorized(organization_id, branch_id)) WITH CHECK (app_is_system_bootstrap() OR app_branch_authorized(organization_id, branch_id));',
            tbl, tbl
        );
    END LOOP;
END $$;
