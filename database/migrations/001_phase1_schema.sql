-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 1 Database Schema
-- Migration: 001_phase1_schema.sql
-- Target: PostgreSQL 15+ (Supabase / Standard PostgreSQL)
-- Tables (10):
--   organizations, districts, branches, roles, permissions, role_permissions,
--   user_profiles, user_branch_assignments, subscriptions, audit_logs
-- ============================================================================

CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 1. ORGANIZATIONS
CREATE TABLE IF NOT EXISTS organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(160) NOT NULL,
    slug VARCHAR(120) NOT NULL,
    legal_name VARCHAR(200),
    registration_number VARCHAR(100),
    tax_id VARCHAR(100),
    contact_email VARCHAR(255) NOT NULL,
    contact_phone VARCHAR(50),
    address TEXT,
    country VARCHAR(80) NOT NULL DEFAULT 'Pakistan',
    currency VARCHAR(10) NOT NULL DEFAULT 'PKR',
    timezone VARCHAR(64) NOT NULL DEFAULT 'Asia/Karachi',
    status VARCHAR(24) NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'suspended', 'inactive')),
    owner_user_id UUID,
    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_organizations_slug UNIQUE (slug)
);

CREATE INDEX IF NOT EXISTS idx_organizations_status ON organizations (status);

-- 2. DISTRICTS
CREATE TABLE IF NOT EXISTS districts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    name VARCHAR(140) NOT NULL,
    code VARCHAR(40) NOT NULL,
    region VARCHAR(120),
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_districts_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_districts_org_code UNIQUE (organization_id, code)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_districts_org_name_lower
    ON districts (organization_id, LOWER(name));
CREATE INDEX IF NOT EXISTS idx_districts_org_active
    ON districts (organization_id, is_active);

-- 3. BRANCHES
CREATE TABLE IF NOT EXISTS branches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    district_id UUID NOT NULL,
    name VARCHAR(160) NOT NULL,
    code VARCHAR(40) NOT NULL,
    address TEXT,
    phone VARCHAR(50),
    email VARCHAR(255),
    branch_type VARCHAR(40) NOT NULL DEFAULT 'mill_branch'
        CHECK (branch_type IN ('mill_branch', 'warehouse', 'distribution_depot', 'head_office')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_branches_org_district
        FOREIGN KEY (organization_id, district_id)
        REFERENCES districts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_branches_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_branches_org_code UNIQUE (organization_id, code)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_branches_org_name_lower
    ON branches (organization_id, LOWER(name));
CREATE INDEX IF NOT EXISTS idx_branches_org_district
    ON branches (organization_id, district_id);
CREATE INDEX IF NOT EXISTS idx_branches_org_active
    ON branches (organization_id, is_active);

-- 4. ROLES (Organization-scoped configurable roles within Admin & Accountant modules)
CREATE TABLE IF NOT EXISTS roles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    code VARCHAR(64) NOT NULL,
    name VARCHAR(120) NOT NULL,
    module VARCHAR(24) NOT NULL CHECK (module IN ('admin', 'accountant')),
    scope_level VARCHAR(24) NOT NULL CHECK (scope_level IN ('organization', 'district', 'branch')),
    description TEXT,
    is_system BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_roles_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_roles_org_code UNIQUE (organization_id, code)
);

CREATE INDEX IF NOT EXISTS idx_roles_org_module ON roles (organization_id, module);

-- 5. PERMISSIONS (Canonical permission catalog)
CREATE TABLE IF NOT EXISTS permissions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code VARCHAR(100) NOT NULL,
    name VARCHAR(160) NOT NULL,
    module VARCHAR(24) NOT NULL CHECK (module IN ('admin', 'accountant')),
    category VARCHAR(64) NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_permissions_code UNIQUE (code)
);

CREATE INDEX IF NOT EXISTS idx_permissions_module ON permissions (module, category);

-- 6. ROLE_PERMISSIONS (Tenant-scoped configurable role -> permission mappings)
CREATE TABLE IF NOT EXISTS role_permissions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    role_id UUID NOT NULL,
    permission_id UUID NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_role_permissions_org_role
        FOREIGN KEY (organization_id, role_id)
        REFERENCES roles(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT uq_role_permissions_unique
        UNIQUE (organization_id, role_id, permission_id)
);

CREATE INDEX IF NOT EXISTS idx_role_permissions_org_role
    ON role_permissions (organization_id, role_id);

-- 7. USER_PROFILES
CREATE TABLE IF NOT EXISTS user_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    auth_user_id UUID NOT NULL,
    role_id UUID NOT NULL,
    district_id UUID,
    email VARCHAR(255) NOT NULL,
    full_name VARCHAR(160) NOT NULL,
    phone VARCHAR(50),
    job_title VARCHAR(120),
    password_hash TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_login_at TIMESTAMPTZ,
    token_revoked_before TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_user_profiles_auth_user_id UNIQUE (auth_user_id),
    CONSTRAINT uq_user_profiles_org_id UNIQUE (organization_id, id),
    CONSTRAINT fk_user_profiles_org_role
        FOREIGN KEY (organization_id, role_id)
        REFERENCES roles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_user_profiles_org_district
        FOREIGN KEY (organization_id, district_id)
        REFERENCES districts(organization_id, id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_user_profiles_email_lower
    ON user_profiles (LOWER(email));
CREATE INDEX IF NOT EXISTS idx_user_profiles_org_active
    ON user_profiles (organization_id, is_active);
CREATE INDEX IF NOT EXISTS idx_user_profiles_org_role
    ON user_profiles (organization_id, role_id);
CREATE INDEX IF NOT EXISTS idx_user_profiles_org_district
    ON user_profiles (organization_id, district_id);

-- Enforce that organizations.owner_user_id belongs to the same organization
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_organizations_owner_same_org'
    ) THEN
        ALTER TABLE organizations
            ADD CONSTRAINT fk_organizations_owner_same_org
            FOREIGN KEY (id, owner_user_id)
            REFERENCES user_profiles(organization_id, id)
            DEFERRABLE INITIALLY DEFERRED;
    END IF;
END $$;

-- 8. USER_BRANCH_ASSIGNMENTS
CREATE TABLE IF NOT EXISTS user_branch_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL,
    branch_id UUID NOT NULL,
    assigned_by UUID,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_uba_org_user
        FOREIGN KEY (organization_id, user_id)
        REFERENCES user_profiles(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_uba_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_uba_org_assigned_by
        FOREIGN KEY (organization_id, assigned_by)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_uba_org_user_branch
        UNIQUE (organization_id, user_id, branch_id)
);

CREATE INDEX IF NOT EXISTS idx_uba_org_user_active
    ON user_branch_assignments (organization_id, user_id, is_active);
CREATE INDEX IF NOT EXISTS idx_uba_org_branch_active
    ON user_branch_assignments (organization_id, branch_id, is_active);

-- 9. SUBSCRIPTIONS (Schema foundation only; billing not implemented in Phase 1)
CREATE TABLE IF NOT EXISTS subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    plan_code VARCHAR(40) NOT NULL DEFAULT 'starter_trial'
        CHECK (plan_code IN ('starter_trial', 'standard', 'professional', 'enterprise')),
    status VARCHAR(24) NOT NULL DEFAULT 'trialing'
        CHECK (status IN ('trialing', 'active', 'past_due', 'canceled', 'paused')),
    max_branches INTEGER NOT NULL DEFAULT 10 CHECK (max_branches > 0),
    max_users INTEGER NOT NULL DEFAULT 50 CHECK (max_users > 0),
    trial_ends_at TIMESTAMPTZ,
    current_period_start TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    current_period_end TIMESTAMPTZ,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_subscriptions_org UNIQUE (organization_id)
);

-- 10. AUDIT_LOGS
CREATE TABLE IF NOT EXISTS audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    actor_user_id UUID,
    branch_id UUID,
    action VARCHAR(120) NOT NULL,
    resource_type VARCHAR(80) NOT NULL,
    resource_id UUID,
    ip_address VARCHAR(64),
    user_agent VARCHAR(300),
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_audit_org_actor
        FOREIGN KEY (organization_id, actor_user_id)
        REFERENCES user_profiles(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_audit_org_branch
        FOREIGN KEY (organization_id, branch_id)
        REFERENCES branches(organization_id, id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_org_created
    ON audit_logs (organization_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_org_action
    ON audit_logs (organization_id, action);
CREATE INDEX IF NOT EXISTS idx_audit_logs_org_branch
    ON audit_logs (organization_id, branch_id);

-- Attach updated_at triggers to all 10 tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'organizations',
        'districts',
        'branches',
        'roles',
        'permissions',
        'role_permissions',
        'user_profiles',
        'user_branch_assignments',
        'subscriptions',
        'audit_logs'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%I_updated_at ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at();',
            tbl, tbl
        );
    END LOOP;
END $$;
