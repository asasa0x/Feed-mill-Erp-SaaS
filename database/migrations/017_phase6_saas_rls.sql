-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 6 SaaS & Super Admin RLS
-- Migration: 017_phase6_saas_rls.sql
-- Enforces ENABLE + FORCE ROW LEVEL SECURITY on all 9 Phase 6 tables and adds
-- strict backend-verified Platform Super Admin RLS helper.
-- ============================================================================

CREATE OR REPLACE FUNCTION app_is_platform_super_admin() RETURNS BOOLEAN
LANGUAGE sql STABLE AS $$
    SELECT COALESCE(current_setting('app.is_platform_super_admin', true), 'false') = 'true';
$$;

GRANT EXECUTE ON FUNCTION app_is_platform_super_admin() TO erp_app_user;

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'subscription_plans',
        'subscription_history',
        'subscription_invoices',
        'payment_transactions',
        'payment_webhook_events',
        'organization_usage_snapshots',
        'platform_notifications',
        'platform_audit_logs',
        'platform_settings'
    ]
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO erp_app_user;', tbl);
    END LOOP;
END $$;

-- 1. Subscription Plans: readable by all authenticated tenants (catalog), writable ONLY by bootstrap or Platform Super Admin
DROP POLICY IF EXISTS p_subscription_plans_read ON subscription_plans;
CREATE POLICY p_subscription_plans_read ON subscription_plans
    FOR SELECT
    USING (
        app_is_system_bootstrap()
        OR app_is_platform_super_admin()
        OR (app_current_org_id() IS NOT NULL AND is_active = TRUE)
    );

DROP POLICY IF EXISTS p_subscription_plans_write ON subscription_plans;
CREATE POLICY p_subscription_plans_write ON subscription_plans
    FOR ALL
    USING (app_is_system_bootstrap() OR app_is_platform_super_admin())
    WITH CHECK (app_is_system_bootstrap() OR app_is_platform_super_admin());

-- 2. Tenant-owned Phase 6 tables (strict org isolation + Super Admin platform oversight)
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'subscription_history',
        'subscription_invoices',
        'payment_transactions',
        'organization_usage_snapshots',
        'platform_notifications'
    ]
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_org ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_org ON %I FOR ALL USING (app_is_system_bootstrap() OR app_is_platform_super_admin() OR organization_id = app_current_org_id()) WITH CHECK (app_is_system_bootstrap() OR app_is_platform_super_admin() OR organization_id = app_current_org_id());',
            tbl, tbl
        );
    END LOOP;
END $$;

-- 3. Platform-only governance & webhook tables (ZERO ordinary tenant visibility!)
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'payment_webhook_events',
        'platform_audit_logs',
        'platform_settings'
    ]
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_platform ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_platform ON %I FOR ALL USING (app_is_system_bootstrap() OR app_is_platform_super_admin()) WITH CHECK (app_is_system_bootstrap() OR app_is_platform_super_admin());',
            tbl, tbl
        );
    END LOOP;
END $$;

-- 4. Grant Platform Super Admin controlled RLS visibility on existing tenant governance tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'organizations',
        'subscriptions',
        'districts',
        'branches',
        'user_profiles',
        'audit_logs'
    ]
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS p_%I_super_admin ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY p_%I_super_admin ON %I FOR ALL USING (app_is_platform_super_admin()) WITH CHECK (app_is_platform_super_admin());',
            tbl, tbl
        );
    END LOOP;
END $$;
