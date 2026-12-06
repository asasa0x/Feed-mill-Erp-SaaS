-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Canonical Permission Catalog
-- Migration: 003_seed_permissions.sql
-- ============================================================================

INSERT INTO permissions (code, name, module, category, description) VALUES
    -- ADMIN MODULE: Organization
    ('org.read', 'View Organization Profile', 'admin', 'organization', 'View organization profile, status, and settings'),
    ('org.update', 'Manage Organization Settings', 'admin', 'organization', 'Edit organization profile, settings, and status'),

    -- ADMIN MODULE: Districts
    ('district.read', 'View Districts', 'admin', 'districts', 'View authorized districts in the organization'),
    ('district.create', 'Create District', 'admin', 'districts', 'Create new districts in the organization'),
    ('district.update', 'Edit District', 'admin', 'districts', 'Update existing district information'),
    ('district.deactivate', 'Deactivate District', 'admin', 'districts', 'Deactivate or reactivate districts'),

    -- ADMIN MODULE: Branches
    ('branch.read', 'View Branches', 'admin', 'branches', 'View authorized feed mill branches'),
    ('branch.create', 'Create Branch', 'admin', 'branches', 'Create new branches and assign them to districts'),
    ('branch.update', 'Edit Branch', 'admin', 'branches', 'Edit branch information and district assignment'),
    ('branch.deactivate', 'Deactivate Branch', 'admin', 'branches', 'Deactivate or reactivate branches'),

    -- ADMIN MODULE: Users & Assignments
    ('user.read', 'View Users', 'admin', 'users', 'View users within authorized scope'),
    ('user.create', 'Create Users', 'admin', 'users', 'Create new staff and accountant user accounts'),
    ('user.update', 'Edit Users', 'admin', 'users', 'Update user profile details and role within authorized scope'),
    ('user.deactivate', 'Deactivate Users', 'admin', 'users', 'Deactivate or reactivate user accounts'),
    ('branch_assignment.manage', 'Manage Branch Assignments', 'admin', 'users', 'Assign or unassign employees to branches'),

    -- ADMIN MODULE: Permissions & Audit
    ('permission.read', 'View Role Permissions', 'admin', 'permissions', 'Inspect role permission configurations'),
    ('permission.manage', 'Configure Role Permissions', 'admin', 'permissions', 'Modify configurable role permissions for the organization'),
    ('audit.read', 'View Audit Logs', 'admin', 'audit', 'View organization security and activity audit logs'),

    -- ADMIN MODULE: Dashboard
    ('admin.dashboard.read', 'View Admin Dashboard', 'admin', 'dashboard', 'Access Admin module overview dashboard'),

    -- ACCOUNTANT MODULE (Phase 1 read-only org & branch visibility; no financial transactions)
    ('accountant.dashboard.read', 'View Accountant Dashboard', 'accountant', 'dashboard', 'Access Accountant module dashboard'),
    ('accountant.org.read', 'View Assigned Organization', 'accountant', 'organization', 'View assigned organization summary in Accountant module'),
    ('accountant.branch.read', 'View Authorized Branches', 'accountant', 'branches', 'View authorized branch details in Accountant module')
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    module = EXCLUDED.module,
    category = EXCLUDED.category,
    description = EXCLUDED.description;
