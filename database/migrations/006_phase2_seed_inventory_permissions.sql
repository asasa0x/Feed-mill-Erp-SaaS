-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 2 Inventory Permissions
-- Migration: 006_phase2_seed_inventory_permissions.sql
-- Seeds configurable inventory RBAC permissions & backfills existing org roles.
-- ============================================================================

INSERT INTO permissions (code, name, module, category, description) VALUES
    ('inventory.view', 'View Inventory', 'admin', 'inventory', 'View inventory dashboard, stock balances, warehouses, products, ledger, and alerts'),
    ('inventory.create', 'Create Inventory Entries', 'admin', 'inventory', 'Create draft inventory records and operational entries'),
    ('inventory.update', 'Update Inventory Entries', 'admin', 'inventory', 'Edit draft inventory records and acknowledge alerts'),
    ('inventory.manage_products', 'Manage Products & Packaging', 'admin', 'inventory', 'Create, edit, and deactivate categories, raw materials, finished feed products, units, and bag packaging'),
    ('inventory.manage_warehouses', 'Manage Warehouses', 'admin', 'inventory', 'Create, edit, and deactivate branch warehouses'),
    ('inventory.opening_stock', 'Record Opening Stock', 'admin', 'inventory', 'Post initial opening stock balances for products in warehouses'),
    ('inventory.stock_in', 'Post Stock In', 'admin', 'inventory', 'Create and post stock receipt transactions'),
    ('inventory.stock_out', 'Post Stock Out', 'admin', 'inventory', 'Create and post stock issue transactions'),
    ('inventory.adjust', 'Create Stock Adjustments', 'admin', 'inventory', 'Create and post controlled stock adjustments'),
    ('inventory.transfer', 'Manage Stock Transfers', 'admin', 'inventory', 'Create, dispatch, receive, and cancel branch-to-branch stock transfers'),
    ('inventory.approve', 'Approve & Reverse Adjustments', 'admin', 'inventory', 'Approve pending adjustments and post reversal transactions'),
    ('inventory.reports', 'View Inventory Reports', 'admin', 'inventory', 'Access current stock, movement, adjustment, transfer, and valuation reports'),
    ('inventory.export', 'Export Inventory Data', 'admin', 'inventory', 'Export inventory reports and ledger data'),

    -- Optional explicitly assignable Accountant read-only visibility permission
    ('accountant.inventory.view', 'View Inventory Summary (Read-Only)', 'accountant', 'inventory', 'Optional read-only visibility into authorized branch inventory balances and verified cost reports')
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    module = EXCLUDED.module,
    category = EXCLUDED.category,
    description = EXCLUDED.description;

-- Backfill Phase 2 default permissions onto any existing organizations' roles
-- (Accountant intentionally does NOT receive any automatic inventory permissions)
INSERT INTO role_permissions (organization_id, role_id, permission_id)
SELECT r.organization_id, r.id, p.id
FROM roles r
JOIN permissions p ON (
    (r.code = 'company_owner' AND p.code IN (
        'inventory.view', 'inventory.create', 'inventory.update',
        'inventory.manage_products', 'inventory.manage_warehouses',
        'inventory.opening_stock', 'inventory.stock_in', 'inventory.stock_out',
        'inventory.adjust', 'inventory.transfer', 'inventory.approve',
        'inventory.reports', 'inventory.export'
    ))
    OR (r.code = 'district_manager' AND p.code IN (
        'inventory.view', 'inventory.create', 'inventory.update',
        'inventory.manage_warehouses', 'inventory.opening_stock',
        'inventory.stock_in', 'inventory.stock_out', 'inventory.adjust',
        'inventory.transfer', 'inventory.approve', 'inventory.reports', 'inventory.export'
    ))
    OR (r.code = 'branch_manager' AND p.code IN (
        'inventory.view', 'inventory.create', 'inventory.update',
        'inventory.opening_stock', 'inventory.stock_in', 'inventory.stock_out',
        'inventory.adjust', 'inventory.transfer', 'inventory.reports'
    ))
    OR (r.code = 'data_entry_operator' AND p.code IN (
        'inventory.view', 'inventory.stock_in', 'inventory.stock_out'
    ))
)
ON CONFLICT (organization_id, role_id, permission_id) DO NOTHING;

-- Backfill default KG and BAG units for any existing organizations
INSERT INTO product_units (organization_id, code, name, unit_type, base_factor_kg, is_system, is_active)
SELECT o.id, u.code, u.name, u.unit_type, u.base_factor_kg, TRUE, TRUE
FROM organizations o
CROSS JOIN (VALUES
    ('KG', 'Kilogram', 'weight', 1.0000::numeric),
    ('BAG', 'Bag (Configured Packaging)', 'package', NULL::numeric)
) AS u(code, name, unit_type, base_factor_kg)
ON CONFLICT (organization_id, code) DO NOTHING;
