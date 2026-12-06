-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 4 Commercial Permissions
-- Migration: 012_phase4_seed_commercial_permissions.sql
-- Seeds granular Supplier, Purchase, Customer, Sales & Accountant Read-Only
-- permissions (+20 -> 73 canonical permissions total).
-- ============================================================================

INSERT INTO permissions (code, name, module, category, description) VALUES
    ('suppliers.view', 'View Suppliers', 'admin', 'purchases', 'View supplier profiles, categories, and purchase history'),
    ('suppliers.manage', 'Manage Suppliers', 'admin', 'purchases', 'Create, edit, and activate/deactivate supplier profiles'),
    ('purchases.view', 'View Purchases', 'admin', 'purchases', 'View purchase requisitions, purchase orders, receiving records, and PO documents'),
    ('purchases.create', 'Create Purchase Requisitions & Orders', 'admin', 'purchases', 'Create and edit draft requisitions and purchase orders'),
    ('purchases.approve', 'Approve Purchase Orders', 'admin', 'purchases', 'Approve purchase requisitions and purchase orders'),
    ('purchases.receive', 'Receive Purchased Goods', 'admin', 'purchases', 'Post partial or full goods receiving records into authorized warehouses'),
    ('purchases.cancel', 'Cancel Purchase Orders', 'admin', 'purchases', 'Cancel draft or unreceived purchase orders'),
    ('purchases.reports', 'View & Export Purchase Reports', 'admin', 'purchases', 'Access and export purchase analytics and receiving reports'),

    ('customers.view', 'View Customers', 'admin', 'sales', 'View customer profiles, categories, and sales history'),
    ('customers.manage', 'Manage Customers', 'admin', 'sales', 'Create, edit, and activate/deactivate customer profiles'),
    ('sales.view', 'View Sales', 'admin', 'sales', 'View sales quotations, sales orders, dispatches, and SO documents'),
    ('sales.create', 'Create Quotations & Sales Orders', 'admin', 'sales', 'Create and edit draft sales quotations and sales orders'),
    ('sales.approve', 'Approve & Confirm Sales Orders', 'admin', 'sales', 'Approve and confirm sales orders for warehouse dispatch'),
    ('sales.dispatch', 'Fulfill & Dispatch Sales Orders', 'admin', 'sales', 'Dispatch finished goods from authorized warehouses to fulfill sales orders'),
    ('sales.cancel', 'Cancel Sales Orders', 'admin', 'sales', 'Cancel draft or unfulfilled sales orders'),
    ('sales.reports', 'View & Export Sales Reports', 'admin', 'sales', 'Access and export sales and dispatch analytics reports'),

    -- Phase 4 Accountant Read-Only Permissions (strictly zero create/edit/approve/cancel/delete rights)
    ('accountant.parties.view', 'View Suppliers & Customers (Read-Only)', 'accountant', 'commercial', 'Read-only access to authorized organization and branch suppliers and customers'),
    ('accountant.purchases.view', 'View Purchases & Receiving (Read-Only)', 'accountant', 'commercial', 'Read-only access to authorized branch purchase orders and goods receipts'),
    ('accountant.sales.view', 'View Sales & Dispatches (Read-Only)', 'accountant', 'commercial', 'Read-only access to authorized branch sales orders and dispatches'),
    ('accountant.commercial_reports.view', 'View Purchase & Sales Reports (Read-Only)', 'accountant', 'commercial', 'Read-only access to authorized purchase and sales reports and CSV exports')
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    module = EXCLUDED.module,
    category = EXCLUDED.category,
    description = EXCLUDED.description;

-- Backfill Phase 4 permissions onto existing organizations' roles
INSERT INTO role_permissions (organization_id, role_id, permission_id)
SELECT r.organization_id, r.id, p.id
FROM roles r
JOIN permissions p ON (
    (r.code = 'company_owner' AND p.code IN (
        'suppliers.view', 'suppliers.manage',
        'purchases.view', 'purchases.create', 'purchases.approve', 'purchases.receive', 'purchases.cancel', 'purchases.reports',
        'customers.view', 'customers.manage',
        'sales.view', 'sales.create', 'sales.approve', 'sales.dispatch', 'sales.cancel', 'sales.reports'
    ))
    OR (r.code = 'district_manager' AND p.code IN (
        'suppliers.view', 'suppliers.manage',
        'purchases.view', 'purchases.create', 'purchases.approve', 'purchases.receive', 'purchases.cancel', 'purchases.reports',
        'customers.view', 'customers.manage',
        'sales.view', 'sales.create', 'sales.approve', 'sales.dispatch', 'sales.cancel', 'sales.reports'
    ))
    OR (r.code = 'branch_manager' AND p.code IN (
        'suppliers.view', 'suppliers.manage',
        'purchases.view', 'purchases.create', 'purchases.receive', 'purchases.reports',
        'customers.view', 'customers.manage',
        'sales.view', 'sales.create', 'sales.dispatch', 'sales.reports'
    ))
    OR (r.code = 'data_entry_operator' AND p.code IN (
        'suppliers.view', 'purchases.view', 'purchases.create', 'purchases.receive',
        'customers.view', 'sales.view', 'sales.create', 'sales.dispatch'
    ))
    OR (r.code = 'accountant' AND p.code IN (
        'accountant.parties.view',
        'accountant.purchases.view',
        'accountant.sales.view',
        'accountant.commercial_reports.view'
    ))
)
ON CONFLICT (organization_id, role_id, permission_id) DO NOTHING;
