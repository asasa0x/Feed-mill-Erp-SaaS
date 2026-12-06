-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 1 PostgreSQL RLS
-- Migration: 002_phase1_rls.sql
-- Enforces strict tenant isolation + district/branch scope isolation at DB level
-- ============================================================================

-- Dedicated non-superuser application role (cannot bypass RLS)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app_user') THEN
        CREATE ROLE erp_app_user NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO erp_app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON
    organizations,
    districts,
    branches,
    roles,
    role_permissions,
    user_profiles,
    user_branch_assignments,
    subscriptions,
    audit_logs
TO erp_app_user;
GRANT SELECT ON permissions TO erp_app_user;

-- Session-context helper functions (safe against empty strings / missing settings)
CREATE OR REPLACE FUNCTION app_current_org_id()
RETURNS UUID AS $$
DECLARE
    val TEXT;
BEGIN
    val := current_setting('app.current_organization_id', true);
    IF val IS NULL OR val = '' THEN
        RETURN NULL;
    END IF;
    RETURN val::uuid;
EXCEPTION WHEN invalid_text_representation THEN
    RETURN NULL;
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION app_current_user_id()
RETURNS UUID AS $$
DECLARE
    val TEXT;
BEGIN
    val := current_setting('app.current_user_id', true);
    IF val IS NULL OR val = '' THEN
        RETURN NULL;
    END IF;
    RETURN val::uuid;
EXCEPTION WHEN invalid_text_representation THEN
    RETURN NULL;
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION app_current_district_id()
RETURNS UUID AS $$
DECLARE
    val TEXT;
BEGIN
    val := current_setting('app.current_district_id', true);
    IF val IS NULL OR val = '' THEN
        RETURN NULL;
    END IF;
    RETURN val::uuid;
EXCEPTION WHEN invalid_text_representation THEN
    RETURN NULL;
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION app_current_scope_level()
RETURNS TEXT AS $$
BEGIN
    RETURN COALESCE(NULLIF(current_setting('app.current_scope_level', true), ''), 'organization');
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION app_is_system_bootstrap()
RETURNS BOOLEAN AS $$
BEGIN
    RETURN COALESCE(current_setting('app.system_bootstrap', true), 'false') = 'true';
END;
$$ LANGUAGE plpgsql STABLE;

-- Enable & FORCE RLS on all tenant tables so even table owners cannot accidentally bypass
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations FORCE ROW LEVEL SECURITY;

ALTER TABLE districts ENABLE ROW LEVEL SECURITY;
ALTER TABLE districts FORCE ROW LEVEL SECURITY;

ALTER TABLE branches ENABLE ROW LEVEL SECURITY;
ALTER TABLE branches FORCE ROW LEVEL SECURITY;

ALTER TABLE roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE roles FORCE ROW LEVEL SECURITY;

ALTER TABLE permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE permissions FORCE ROW LEVEL SECURITY;

ALTER TABLE role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE role_permissions FORCE ROW LEVEL SECURITY;

ALTER TABLE user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_profiles FORCE ROW LEVEL SECURITY;

ALTER TABLE user_branch_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_branch_assignments FORCE ROW LEVEL SECURITY;

ALTER TABLE subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE subscriptions FORCE ROW LEVEL SECURITY;

ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY;

-- Drop existing policies for idempotency
DROP POLICY IF EXISTS p_organizations_tenant ON organizations;
DROP POLICY IF EXISTS p_districts_tenant_scope ON districts;
DROP POLICY IF EXISTS p_branches_tenant_scope ON branches;
DROP POLICY IF EXISTS p_roles_tenant ON roles;
DROP POLICY IF EXISTS p_permissions_read ON permissions;
DROP POLICY IF EXISTS p_role_permissions_tenant ON role_permissions;
DROP POLICY IF EXISTS p_user_profiles_tenant ON user_profiles;
DROP POLICY IF EXISTS p_uba_tenant ON user_branch_assignments;
DROP POLICY IF EXISTS p_subscriptions_tenant ON subscriptions;
DROP POLICY IF EXISTS p_audit_logs_tenant ON audit_logs;

-- 1. Organizations: only current tenant (or controlled registration/auth bootstrap)
CREATE POLICY p_organizations_tenant ON organizations
    FOR ALL
    USING (app_is_system_bootstrap() OR id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR id = app_current_org_id());

-- 2. Districts: strict tenant isolation + district scope enforcement
CREATE POLICY p_districts_tenant_scope ON districts
    FOR ALL
    USING (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND (
                app_current_scope_level() = 'organization'
                OR (
                    app_current_scope_level() = 'district'
                    AND id = app_current_district_id()
                )
                OR (
                    app_current_scope_level() = 'branch'
                    AND EXISTS (
                        SELECT 1
                        FROM branches b
                        JOIN user_branch_assignments uba
                          ON uba.organization_id = b.organization_id
                         AND uba.branch_id = b.id
                        WHERE b.organization_id = districts.organization_id
                          AND b.district_id = districts.id
                          AND uba.user_id = app_current_user_id()
                          AND uba.is_active = TRUE
                    )
                )
            )
        )
    )
    WITH CHECK (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND (
                app_current_scope_level() = 'organization'
                OR (app_current_scope_level() = 'district' AND id = app_current_district_id())
            )
        )
    );

-- 3. Branches: strict tenant isolation + district & branch scope isolation
CREATE POLICY p_branches_tenant_scope ON branches
    FOR ALL
    USING (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND (
                app_current_scope_level() = 'organization'
                OR (
                    app_current_scope_level() = 'district'
                    AND district_id = app_current_district_id()
                )
                OR (
                    app_current_scope_level() = 'branch'
                    AND EXISTS (
                        SELECT 1
                        FROM user_branch_assignments uba
                        WHERE uba.organization_id = branches.organization_id
                          AND uba.branch_id = branches.id
                          AND uba.user_id = app_current_user_id()
                          AND uba.is_active = TRUE
                    )
                )
            )
        )
    )
    WITH CHECK (
        app_is_system_bootstrap()
        OR (
            organization_id = app_current_org_id()
            AND (
                app_current_scope_level() = 'organization'
                OR (
                    app_current_scope_level() = 'district'
                    AND district_id = app_current_district_id()
                )
                OR (
                    app_current_scope_level() = 'branch'
                    AND EXISTS (
                        SELECT 1
                        FROM user_branch_assignments uba
                        WHERE uba.organization_id = branches.organization_id
                          AND uba.branch_id = branches.id
                          AND uba.user_id = app_current_user_id()
                          AND uba.is_active = TRUE
                    )
                )
            )
        )
    );

-- 4. Roles: strict tenant isolation
CREATE POLICY p_roles_tenant ON roles
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());

-- 5. Permissions catalog: read-only for authenticated users; writes require system bootstrap
CREATE POLICY p_permissions_read ON permissions
    FOR SELECT
    USING (TRUE);

-- 6. Role Permissions: strict tenant isolation
CREATE POLICY p_role_permissions_tenant ON role_permissions
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());

-- 7. User Profiles: strict tenant isolation
CREATE POLICY p_user_profiles_tenant ON user_profiles
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());

-- 8. User Branch Assignments: strict tenant isolation
CREATE POLICY p_uba_tenant ON user_branch_assignments
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());

-- 9. Subscriptions: strict tenant isolation
CREATE POLICY p_subscriptions_tenant ON subscriptions
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());

-- 10. Audit Logs: strict tenant isolation
CREATE POLICY p_audit_logs_tenant ON audit_logs
    FOR ALL
    USING (app_is_system_bootstrap() OR organization_id = app_current_org_id())
    WITH CHECK (app_is_system_bootstrap() OR organization_id = app_current_org_id());
