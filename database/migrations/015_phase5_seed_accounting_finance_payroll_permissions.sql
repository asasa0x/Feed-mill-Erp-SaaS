-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 5 Permissions
-- Migration: 015_phase5_seed_accounting_finance_payroll_permissions.sql
-- Seeds 42 granular Accounting, Finance & Payroll permissions (+27 admin,
-- +15 accountant -> 115 canonical permissions total).
-- ============================================================================

INSERT INTO permissions (code, name, module, category, description) VALUES
    -- Admin Module: Accounting Core (9)
    ('accounting.coa.view', 'View Chart of Accounts', 'admin', 'accounting', 'View chart of accounts hierarchy and opening balances'),
    ('accounting.coa.manage', 'Manage Chart of Accounts', 'admin', 'accounting', 'Create, edit, and deactivate accounts in the chart of accounts'),
    ('accounting.periods.manage', 'Manage Fiscal Years & Periods', 'admin', 'accounting', 'Configure fiscal years and open, close, lock, or reopen accounting periods'),
    ('accounting.journals.view', 'View Journal Entries', 'admin', 'accounting', 'View manual and system-generated journal entries and PDF vouchers'),
    ('accounting.journals.create', 'Create Journal Entries', 'admin', 'accounting', 'Create and edit draft manual journal entries and submit for approval'),
    ('accounting.journals.approve', 'Approve Journal Entries', 'admin', 'accounting', 'Approve or reject pending manual journal entries'),
    ('accounting.journals.post', 'Post & Reverse Journal Entries', 'admin', 'accounting', 'Post approved journals to the General Ledger and create reversal entries'),
    ('accounting.ledger.view', 'View General Ledger', 'admin', 'accounting', 'View General Ledger transactions, running balances, and account statements'),
    ('accounting.mappings.manage', 'Manage Accounting Mappings', 'admin', 'accounting', 'Configure GL account mappings for inventory, production, sales, purchases, and payroll'),

    -- Admin Module: Finance (11)
    ('finance.taxes.manage', 'Manage Tax Settings', 'admin', 'finance', 'Configure organization tax rates, effective dates, and tax GL accounts'),
    ('finance.ap.view', 'View Accounts Payable', 'admin', 'finance', 'View supplier invoices, credit notes, statements, and supplier payment history'),
    ('finance.ap.manage', 'Manage Accounts Payable', 'admin', 'finance', 'Register supplier invoices, issue supplier credit notes, and record supplier payments'),
    ('finance.ar.view', 'View Accounts Receivable', 'admin', 'finance', 'View customer invoices, credit notes, statements, and customer payment history'),
    ('finance.ar.manage', 'Manage Accounts Receivable', 'admin', 'finance', 'Create customer invoices, issue customer credit notes, and record customer receipts'),
    ('finance.cash_bank.view', 'View Cash & Bank Books', 'admin', 'finance', 'View cash accounts, bank accounts, cash book, and bank book'),
    ('finance.cash_bank.manage', 'Manage Cash, Bank & Reconciliation', 'admin', 'finance', 'Manage cash/bank accounts, receipts, payments, internal transfers, and reconciliation'),
    ('finance.expenses.view', 'View Expenses', 'admin', 'finance', 'View expense categories and branch expense records'),
    ('finance.expenses.manage', 'Manage Expenses', 'admin', 'finance', 'Create and edit expense categories and branch expense claims'),
    ('finance.expenses.approve', 'Approve & Post Expenses', 'admin', 'finance', 'Approve, reject, and post expenses to the General Ledger'),
    ('finance.reports.view', 'View & Export Financial Reports', 'admin', 'finance', 'Access and export Trial Balance, P&L, Balance Sheet, Cash Flow, and all 18 financial reports'),

    -- Admin Module: Payroll (7)
    ('payroll.employees.view', 'View Employees', 'admin', 'payroll', 'View employee directory and non-salary employment profiles'),
    ('payroll.employees.manage', 'Manage Employees', 'admin', 'payroll', 'Register and update employee profiles and branch assignments'),
    ('payroll.salaries.view', 'View Employee Salaries', 'admin', 'payroll', 'Access confidential employee salary structures, components, and payslips'),
    ('payroll.runs.manage', 'Manage Payroll Processing', 'admin', 'payroll', 'Configure salary components, structures, and calculate monthly payroll runs'),
    ('payroll.runs.approve', 'Approve Payroll Runs', 'admin', 'payroll', 'Approve calculated payroll runs before ledger posting'),
    ('payroll.runs.post', 'Post Payroll to General Ledger', 'admin', 'payroll', 'Post approved payroll runs to the General Ledger'),
    ('payroll.payments.manage', 'Disburse Payroll Payments', 'admin', 'payroll', 'Process individual and bulk employee salary payments'),

    -- Accountant Module: Granular Accounting, Finance & Payroll Permissions (15)
    ('accountant.coa.view', 'View Chart of Accounts (Accountant)', 'accountant', 'accounting', 'View organization chart of accounts'),
    ('accountant.coa.manage', 'Manage Chart of Accounts (Accountant)', 'accountant', 'accounting', 'Create and update chart of accounts entries'),
    ('accountant.periods.manage', 'Manage Accounting Periods (Accountant)', 'accountant', 'accounting', 'Open, close, lock, or reopen fiscal years and accounting periods'),
    ('accountant.journals.view', 'View Journal Entries (Accountant)', 'accountant', 'accounting', 'View journal entries, vouchers, and approvals'),
    ('accountant.journals.create', 'Create Journal Entries (Accountant)', 'accountant', 'accounting', 'Create draft journal entries and submit for approval'),
    ('accountant.journals.approve', 'Approve Journal Entries (Accountant)', 'accountant', 'accounting', 'Approve or reject submitted journal entries'),
    ('accountant.journals.post', 'Post & Reverse Journals (Accountant)', 'accountant', 'accounting', 'Post approved journals to GL and create reversal entries'),
    ('accountant.ledger.view', 'View General Ledger (Accountant)', 'accountant', 'accounting', 'View General Ledger accounts and running balances'),
    ('accountant.reports.view', 'View Financial Reports (Accountant)', 'accountant', 'finance', 'View and export all 18 financial reports (CSV & PDF)'),
    ('accountant.invoices.manage', 'Manage AP/AR Invoices (Accountant)', 'accountant', 'finance', 'Register supplier/customer invoices and credit notes'),
    ('accountant.payments.record', 'Record Payments & Expenses (Accountant)', 'accountant', 'finance', 'Record supplier/customer payments, cash/bank transactions, reconciliation, and expenses'),
    ('accountant.taxes.manage', 'Manage Tax Settings (Accountant)', 'accountant', 'finance', 'Configure tax rates and accounting mappings'),
    ('accountant.payroll.manage', 'Manage Payroll (Accountant)', 'accountant', 'payroll', 'Manage employees, salary structures, payroll calculations, posting, and salary payments'),
    ('accountant.payroll.salaries.view', 'View Employee Salaries (Accountant)', 'accountant', 'payroll', 'Access confidential employee salary details and payslips'),
    ('accountant.payroll.approve', 'Approve Payroll (Accountant)', 'accountant', 'payroll', 'Approve calculated monthly payroll runs')
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    module = EXCLUDED.module,
    category = EXCLUDED.category,
    description = EXCLUDED.description;

-- Backfill Phase 5 permissions onto existing organizations' roles
INSERT INTO role_permissions (organization_id, role_id, permission_id)
SELECT r.organization_id, r.id, p.id
FROM roles r
JOIN permissions p ON (
    (r.code = 'company_owner' AND p.code IN (
        'accounting.coa.view', 'accounting.coa.manage', 'accounting.periods.manage',
        'accounting.journals.view', 'accounting.journals.create', 'accounting.journals.approve',
        'accounting.journals.post', 'accounting.ledger.view', 'accounting.mappings.manage',
        'finance.taxes.manage', 'finance.ap.view', 'finance.ap.manage',
        'finance.ar.view', 'finance.ar.manage', 'finance.cash_bank.view', 'finance.cash_bank.manage',
        'finance.expenses.view', 'finance.expenses.manage', 'finance.expenses.approve',
        'finance.reports.view',
        'payroll.employees.view', 'payroll.employees.manage', 'payroll.salaries.view',
        'payroll.runs.manage', 'payroll.runs.approve', 'payroll.runs.post', 'payroll.payments.manage'
    ))
    OR (r.code = 'district_manager' AND p.code IN (
        'accounting.coa.view', 'accounting.journals.view', 'accounting.ledger.view',
        'finance.ap.view', 'finance.ar.view', 'finance.cash_bank.view',
        'finance.expenses.view', 'finance.expenses.manage', 'finance.expenses.approve',
        'finance.reports.view', 'payroll.employees.view'
    ))
    OR (r.code = 'branch_manager' AND p.code IN (
        'finance.expenses.view', 'finance.expenses.manage', 'payroll.employees.view'
    ))
    OR (r.code = 'accountant' AND p.code IN (
        'accountant.coa.view', 'accountant.ledger.view',
        'accountant.journals.view', 'accountant.journals.create',
        'accountant.reports.view', 'accountant.invoices.manage', 'accountant.payments.record'
    ))
)
ON CONFLICT (organization_id, role_id, permission_id) DO NOTHING;
