-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 6 SaaS Permissions
-- Migration: 018_phase6_seed_saas_permissions.sql
-- Seeds 10 granular SaaS Subscription, Billing, Usage & Notification permissions
-- (+8 admin, +2 accountant -> 125 canonical permissions total).
-- ============================================================================

INSERT INTO permissions (code, name, module, category, description) VALUES
    -- Admin Module (8)
    ('subscription.view', 'View Organization Subscription', 'admin', 'saas_billing', 'View active subscription plan, status, renewal dates, and subscription history'),
    ('subscription.manage', 'Manage Subscription & Plan Changes', 'admin', 'saas_billing', 'Upgrade, downgrade, renew, or cancel the organization subscription'),
    ('billing.view', 'View SaaS Invoices & Payments', 'admin', 'saas_billing', 'View subscription invoices, PDF downloads, and payment history'),
    ('billing.manage', 'Manage Billing Profile & Invoices', 'admin', 'saas_billing', 'Update organization billing profile and generate subscription invoices'),
    ('billing.pay', 'Initiate Subscription Payments', 'admin', 'saas_billing', 'Create payment checkout sessions and verify subscription payments'),
    ('usage.view', 'View Plan Usage & Limits', 'admin', 'saas_billing', 'View current user, branch, district, storage, and transaction usage against plan limits'),
    ('notifications.view', 'View Platform Notifications', 'admin', 'saas_billing', 'View in-app trial, renewal, payment, and usage limit notifications'),
    ('notifications.manage', 'Manage Platform Notifications', 'admin', 'saas_billing', 'Mark notifications as read and trigger notification retries'),

    -- Accountant Module (2 — read-only billing visibility)
    ('accountant.billing.view', 'View SaaS Billing & Invoices (Read-Only)', 'accountant', 'saas_billing', 'Read-only access to organization subscription status, PDF invoices, and payment history'),
    ('accountant.notifications.view', 'View Platform Notifications (Read-Only)', 'accountant', 'saas_billing', 'Read-only access to subscription and billing notifications')
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    module = EXCLUDED.module,
    category = EXCLUDED.category,
    description = EXCLUDED.description;

-- Backfill Phase 6 permissions onto existing organizations' roles
INSERT INTO role_permissions (organization_id, role_id, permission_id)
SELECT r.organization_id, r.id, p.id
FROM roles r
JOIN permissions p ON (
    (r.code = 'company_owner' AND p.code IN (
        'subscription.view', 'subscription.manage',
        'billing.view', 'billing.manage', 'billing.pay',
        'usage.view', 'notifications.view', 'notifications.manage'
    ))
    OR (r.code = 'district_manager' AND p.code IN (
        'subscription.view', 'usage.view', 'notifications.view'
    ))
    OR (r.code = 'accountant' AND p.code IN (
        'accountant.billing.view', 'accountant.notifications.view'
    ))
)
ON CONFLICT (organization_id, role_id, permission_id) DO NOTHING;
