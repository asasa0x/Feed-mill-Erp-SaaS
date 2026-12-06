-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 3 Production Permissions
-- Migration: 009_phase3_seed_production_permissions.sql
-- Seeds granular production RBAC permissions (53 total) & backfills org roles.
-- ============================================================================

INSERT INTO permissions (code, name, module, category, description) VALUES
    ('production.view', 'View Production', 'admin', 'production', 'View production dashboard, formulas, plans, batches, schedule, QC, and history'),
    ('production.manage_formulas', 'Manage Feed Formulas (BOM)', 'admin', 'production', 'Create, edit, version, activate, and archive feed formulations'),
    ('production.create_plan', 'Create Production Plans', 'admin', 'production', 'Create, edit, and cancel draft production plans'),
    ('production.approve_plan', 'Approve Production Plans', 'admin', 'production', 'Approve planned production orders for batch execution'),
    ('production.create_batch', 'Create Production Batches', 'admin', 'production', 'Create and approve manufacturing batches from approved plans'),
    ('production.start_batch', 'Start & Pause Batches', 'admin', 'production', 'Start, pause, resume, and cancel production batches'),
    ('production.issue_materials', 'Issue & Return Materials', 'admin', 'production', 'Issue raw materials, authorize additional issues, and return unused materials to inventory'),
    ('production.record_consumption', 'Record Material Consumption', 'admin', 'production', 'Record actual consumed raw material quantities per production batch'),
    ('production.record_output', 'Record Production Output', 'admin', 'production', 'Record finished feed output (KG/bags/loose/rejected) into finished goods warehouse'),
    ('production.record_wastage', 'Record Production Wastage', 'admin', 'production', 'Log raw material, processing, and packaging wastage on batches'),
    ('production.manage_quality', 'Manage Quality Inspections', 'admin', 'production', 'Configure QC parameters and log batch quality inspection results'),
    ('production.approve_quality', 'Approve Quality Inspections', 'admin', 'production', 'Approve or reject QC inspections required for batch completion and release'),
    ('production.complete_batch', 'Complete Production Batches', 'admin', 'production', 'Finalize and lock completed production batches and variance snapshots'),
    ('production.view_reports', 'View Production Reports', 'admin', 'production', 'Access daily, monthly, variance, wastage, yield, QC, and batch reports'),
    ('production.export_reports', 'Export Production Reports', 'admin', 'production', 'Export production reports in CSV format'),
    ('production.view_costs', 'View & Manage Production Costs', 'admin', 'production', 'View verified material cost snapshots and record additional production expenses'),

    -- Optional explicitly assignable Accountant read-only production visibility
    ('accountant.production.view', 'View Production Summary (Read-Only)', 'accountant', 'production', 'Optional read-only visibility into authorized branch production outputs and verified cost summaries')
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    module = EXCLUDED.module,
    category = EXCLUDED.category,
    description = EXCLUDED.description;

-- Backfill Phase 3 default permissions onto existing organizations' roles
-- Least privilege: Branch Manager cannot manage formulas or approve plans/QC by default;
-- Data Entry Operator only views and records operational consumption/output/wastage;
-- Accountant receives ZERO automatic production permissions.
INSERT INTO role_permissions (organization_id, role_id, permission_id)
SELECT r.organization_id, r.id, p.id
FROM roles r
JOIN permissions p ON (
    (r.code = 'company_owner' AND p.code IN (
        'production.view', 'production.manage_formulas',
        'production.create_plan', 'production.approve_plan',
        'production.create_batch', 'production.start_batch',
        'production.issue_materials', 'production.record_consumption',
        'production.record_output', 'production.record_wastage',
        'production.manage_quality', 'production.approve_quality',
        'production.complete_batch', 'production.view_reports',
        'production.export_reports', 'production.view_costs'
    ))
    OR (r.code = 'district_manager' AND p.code IN (
        'production.view', 'production.create_plan', 'production.approve_plan',
        'production.create_batch', 'production.start_batch',
        'production.issue_materials', 'production.record_consumption',
        'production.record_output', 'production.record_wastage',
        'production.manage_quality', 'production.approve_quality',
        'production.complete_batch', 'production.view_reports',
        'production.export_reports', 'production.view_costs'
    ))
    OR (r.code = 'branch_manager' AND p.code IN (
        'production.view', 'production.create_plan',
        'production.create_batch', 'production.start_batch',
        'production.issue_materials', 'production.record_consumption',
        'production.record_output', 'production.record_wastage',
        'production.manage_quality', 'production.complete_batch',
        'production.view_reports', 'production.view_costs'
    ))
    OR (r.code = 'data_entry_operator' AND p.code IN (
        'production.view', 'production.record_consumption',
        'production.record_output', 'production.record_wastage'
    ))
)
ON CONFLICT (organization_id, role_id, permission_id) DO NOTHING;
