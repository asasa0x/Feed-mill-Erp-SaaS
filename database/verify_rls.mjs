import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const require = createRequire(
  path.resolve(__dirname, '../tools/pglite-server/package.json')
);
const { PGlite } = require('@electric-sql/pglite');

async function run() {
  const db = new PGlite({ initialMemory: 128 * 1024 * 1024 });
  await db.waitReady;

  const migrationsDir = path.join(__dirname, 'migrations');
  for (const file of [
    '001_phase1_schema.sql',
    '002_phase1_rls.sql',
    '003_seed_permissions.sql',
    '004_phase2_inventory_schema.sql',
    '005_phase2_inventory_rls.sql',
    '006_phase2_seed_inventory_permissions.sql',
    '007_phase3_production_schema.sql',
    '008_phase3_production_rls.sql',
    '009_phase3_seed_production_permissions.sql',
    '010_phase4_commercial_schema.sql',
    '011_phase4_commercial_rls.sql',
    '012_phase4_seed_commercial_permissions.sql',
    '013_phase5_accounting_finance_payroll_schema.sql',
    '014_phase5_accounting_finance_payroll_rls.sql',
    '015_phase5_seed_accounting_finance_payroll_permissions.sql',
    '016_phase6_saas_subscriptions_billing_schema.sql',
    '017_phase6_saas_rls.sql',
    '018_phase6_seed_saas_permissions.sql',
  ]) {
    const sql = fs.readFileSync(path.join(migrationsDir, file), 'utf8');
    await db.exec(sql);
    console.log(`[PASS] Executed migration ${file}`);
  }

  // 1. Verify all 85 tables exist (10 P1 + 13 P2 + 13 P3 + 14 P4 + 26 P5 + 9 P6)
  const tablesRes = await db.query(
    `SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name;`
  );
  const actualTables = tablesRes.rows.map((r) => r.table_name);
  const expectedTables = [
    'accounting_mappings',
    'accounting_periods',
    'audit_logs',
    'branches',
    'cash_bank_accounts',
    'cash_bank_transactions',
    'chart_of_accounts',
    'customer_credit_notes',
    'customer_invoice_items',
    'customer_invoices',
    'customer_payments',
    'customers',
    'districts',
    'employee_salary_structure_items',
    'employee_salary_structures',
    'employees',
    'expense_categories',
    'expenses',
    'fiscal_years',
    'inventory_alerts',
    'inventory_balances',
    'inventory_products',
    'journal_entries',
    'journal_entry_lines',
    'organization_usage_snapshots',
    'organizations',
    'payment_transactions',
    'payment_webhook_events',
    'payroll_payments',
    'payroll_run_items',
    'payroll_runs',
    'permissions',
    'platform_audit_logs',
    'platform_notifications',
    'platform_settings',
    'product_categories',
    'product_packaging',
    'product_units',
    'production_audit_logs',
    'production_batches',
    'production_cost_records',
    'production_formula_items',
    'production_formulas',
    'production_material_issue_items',
    'production_material_issues',
    'production_outputs',
    'production_plan_items',
    'production_plans',
    'production_quality_checks',
    'production_quality_parameters',
    'production_wastage',
    'purchase_order_items',
    'purchase_orders',
    'purchase_receipt_items',
    'purchase_receipts',
    'purchase_requisition_items',
    'purchase_requisitions',
    'role_permissions',
    'roles',
    'salary_components',
    'sales_dispatch_items',
    'sales_dispatches',
    'sales_order_items',
    'sales_orders',
    'sales_quotation_items',
    'sales_quotations',
    'stock_adjustments',
    'stock_opening_balances',
    'stock_transaction_items',
    'stock_transactions',
    'stock_transfer_items',
    'stock_transfers',
    'subscription_history',
    'subscription_invoices',
    'subscription_plans',
    'subscriptions',
    'supplier_credit_notes',
    'supplier_invoice_items',
    'supplier_invoices',
    'supplier_payments',
    'suppliers',
    'tax_rates',
    'user_branch_assignments',
    'user_profiles',
    'warehouses',
  ];
  assert.deepEqual(actualTables, expectedTables, 'Expected exact 85 Phase 1-6 tables');
  console.log('[PASS] Verified exact 85 Phase 1-6 PostgreSQL tables exist');

  // 2. Verify permissions seeded (22 P1 + 14 P2 + 17 P3 + 20 P4 + 42 P5 + 10 P6 = 125)
  const permCount = await db.query(`SELECT COUNT(*)::int AS cnt FROM permissions;`);
  assert.equal(permCount.rows[0].cnt, 125, 'Expected exact 125 canonical permissions across Phases 1-6');
  console.log('[PASS] Verified exact 125 canonical permissions seeded');
  const planCount = await db.query(`SELECT COUNT(*)::int AS cnt FROM subscription_plans;`);
  assert.equal(planCount.rows[0].cnt, 4, 'Expected 4 default configurable subscription plans');
  console.log('[PASS] Verified 4 default configurable subscription plans seeded');
  console.log(`[PASS] Seeded ${permCount.rows[0].cnt} canonical permissions`);

  // 3. Seed Org A (District A1/A2, Branch A1/A2, Warehouses WA1/WA2, Product PA1, Balance BA1/BA2) & Org B (DB1, BB1, WB1, PB1)
  const ids = await db.transaction(async (tx) => {
    await tx.exec(`SET LOCAL app.system_bootstrap = 'true';`);

    const orgA = (await tx.query(
      `INSERT INTO organizations (name, slug, contact_email) VALUES ('Alpha Feeds Ltd', 'alpha-feeds', 'owner@alpha.com') RETURNING id;`
    )).rows[0].id;
    const orgB = (await tx.query(
      `INSERT INTO organizations (name, slug, contact_email) VALUES ('Beta Mills Ltd', 'beta-mills', 'owner@beta.com') RETURNING id;`
    )).rows[0].id;

    const distA1 = (await tx.query(
      `INSERT INTO districts (organization_id, name, code) VALUES ($1, 'District A1', 'DA1') RETURNING id;`,
      [orgA]
    )).rows[0].id;
    const distA2 = (await tx.query(
      `INSERT INTO districts (organization_id, name, code) VALUES ($1, 'District A2', 'DA2') RETURNING id;`,
      [orgA]
    )).rows[0].id;
    const distB1 = (await tx.query(
      `INSERT INTO districts (organization_id, name, code) VALUES ($1, 'District B1', 'DB1') RETURNING id;`,
      [orgB]
    )).rows[0].id;

    const branchA1 = (await tx.query(
      `INSERT INTO branches (organization_id, district_id, name, code) VALUES ($1, $2, 'Branch A1', 'BA1') RETURNING id;`,
      [orgA, distA1]
    )).rows[0].id;
    const branchA2 = (await tx.query(
      `INSERT INTO branches (organization_id, district_id, name, code) VALUES ($1, $2, 'Branch A2', 'BA2') RETURNING id;`,
      [orgA, distA2]
    )).rows[0].id;
    const branchB1 = (await tx.query(
      `INSERT INTO branches (organization_id, district_id, name, code) VALUES ($1, $2, 'Branch B1', 'BB1') RETURNING id;`,
      [orgB, distB1]
    )).rows[0].id;

    const roleA = (await tx.query(
      `INSERT INTO roles (organization_id, code, name, module, scope_level) VALUES ($1, 'branch_manager', 'Branch Manager', 'admin', 'branch') RETURNING id;`,
      [orgA]
    )).rows[0].id;

    const userA1 = (await tx.query(
      `INSERT INTO user_profiles (organization_id, auth_user_id, role_id, email, full_name)
       VALUES ($1, gen_random_uuid(), $2, 'bm.a1@alpha.com', 'Branch Manager A1') RETURNING id;`,
      [orgA, roleA]
    )).rows[0].id;

    await tx.query(
      `INSERT INTO user_branch_assignments (organization_id, user_id, branch_id, is_primary)
       VALUES ($1, $2, $3, TRUE);`,
      [orgA, userA1, branchA1]
    );

    const catA = (await tx.query(
      `INSERT INTO product_categories (organization_id, name, code, product_type) VALUES ($1, 'Grains', 'GRN', 'raw_material') RETURNING id;`,
      [orgA]
    )).rows[0].id;
    const catB = (await tx.query(
      `INSERT INTO product_categories (organization_id, name, code, product_type) VALUES ($1, 'Grains', 'GRN', 'raw_material') RETURNING id;`,
      [orgB]
    )).rows[0].id;

    const prodA = (await tx.query(
      `INSERT INTO inventory_products (organization_id, category_id, product_type, sku, name) VALUES ($1, $2, 'raw_material', 'RM-001', 'Maize') RETURNING id;`,
      [orgA, catA]
    )).rows[0].id;
    const prodB = (await tx.query(
      `INSERT INTO inventory_products (organization_id, category_id, product_type, sku, name) VALUES ($1, $2, 'raw_material', 'RM-001', 'Maize') RETURNING id;`,
      [orgB, catB]
    )).rows[0].id;

    const whA1 = (await tx.query(
      `INSERT INTO warehouses (organization_id, branch_id, code, name, warehouse_type) VALUES ($1, $2, 'WHA1', 'Raw WH A1', 'raw_material') RETURNING id;`,
      [orgA, branchA1]
    )).rows[0].id;
    const whA2 = (await tx.query(
      `INSERT INTO warehouses (organization_id, branch_id, code, name, warehouse_type) VALUES ($1, $2, 'WHA2', 'Raw WH A2', 'raw_material') RETURNING id;`,
      [orgA, branchA2]
    )).rows[0].id;
    const whB1 = (await tx.query(
      `INSERT INTO warehouses (organization_id, branch_id, code, name, warehouse_type) VALUES ($1, $2, 'WHB1', 'Raw WH B1', 'raw_material') RETURNING id;`,
      [orgB, branchB1]
    )).rows[0].id;

    const balA1 = (await tx.query(
      `INSERT INTO inventory_balances (organization_id, branch_id, warehouse_id, product_id, available_kg, loose_kg) VALUES ($1, $2, $3, $4, 1500.0000, 1500.0000) RETURNING id;`,
      [orgA, branchA1, whA1, prodA]
    )).rows[0].id;
    const balA2 = (await tx.query(
      `INSERT INTO inventory_balances (organization_id, branch_id, warehouse_id, product_id, available_kg, loose_kg) VALUES ($1, $2, $3, $4, 2500.0000, 2500.0000) RETURNING id;`,
      [orgA, branchA2, whA2, prodA]
    )).rows[0].id;
    const balB1 = (await tx.query(
      `INSERT INTO inventory_balances (organization_id, branch_id, warehouse_id, product_id, available_kg, loose_kg) VALUES ($1, $2, $3, $4, 9000.0000, 9000.0000) RETURNING id;`,
      [orgB, branchB1, whB1, prodB]
    )).rows[0].id;

    const roleB = (await tx.query(
      `INSERT INTO roles (organization_id, code, name, module, scope_level) VALUES ($1, 'company_owner', 'Owner', 'admin', 'organization') RETURNING id;`,
      [orgB]
    )).rows[0].id;
    const userB1 = (await tx.query(
      `INSERT INTO user_profiles (organization_id, auth_user_id, role_id, email, full_name)
       VALUES ($1, gen_random_uuid(), $2, 'owner@beta.com', 'Owner B') RETURNING id;`,
      [orgB, roleB]
    )).rows[0].id;

    const fpCatA = (await tx.query(
      `INSERT INTO product_categories (organization_id, name, code, product_type) VALUES ($1, 'Poultry Feed', 'PLF', 'finished_product') RETURNING id;`,
      [orgA]
    )).rows[0].id;
    const fpCatB = (await tx.query(
      `INSERT INTO product_categories (organization_id, name, code, product_type) VALUES ($1, 'Poultry Feed', 'PLF', 'finished_product') RETURNING id;`,
      [orgB]
    )).rows[0].id;
    const fpA = (await tx.query(
      `INSERT INTO inventory_products (organization_id, category_id, product_type, sku, name) VALUES ($1, $2, 'finished_product', 'FP-001', 'Broiler Starter') RETURNING id;`,
      [orgA, fpCatA]
    )).rows[0].id;
    const fpB = (await tx.query(
      `INSERT INTO inventory_products (organization_id, category_id, product_type, sku, name) VALUES ($1, $2, 'finished_product', 'FP-001', 'Broiler Starter') RETURNING id;`,
      [orgB, fpCatB]
    )).rows[0].id;

    const formA = (await tx.query(
      `INSERT INTO production_formulas (organization_id, finished_product_id, formula_code, name, version_number, batch_size_kg, status, created_by)
       VALUES ($1, $2, 'FRM-A1', 'Starter v1', 1, 1000, 'active', $3) RETURNING id;`,
      [orgA, fpA, userA1]
    )).rows[0].id;
    const formB = (await tx.query(
      `INSERT INTO production_formulas (organization_id, finished_product_id, formula_code, name, version_number, batch_size_kg, status, created_by)
       VALUES ($1, $2, 'FRM-B1', 'Starter B', 1, 1000, 'active', $3) RETURNING id;`,
      [orgB, fpB, userB1]
    )).rows[0].id;

    const batchA1 = (await tx.query(
      `INSERT INTO production_batches (organization_id, branch_id, production_warehouse_id, finished_product_id, formula_id, formula_version_snapshot, formula_snapshot_json, batch_number, planned_quantity_kg, created_by)
       VALUES ($1, $2, $3, $4, $5, 1, '{}'::jsonb, 'B-A1-001', 1000, $6) RETURNING id;`,
      [orgA, branchA1, whA1, fpA, formA, userA1]
    )).rows[0].id;
    const batchA2 = (await tx.query(
      `INSERT INTO production_batches (organization_id, branch_id, production_warehouse_id, finished_product_id, formula_id, formula_version_snapshot, formula_snapshot_json, batch_number, planned_quantity_kg, created_by)
       VALUES ($1, $2, $3, $4, $5, 1, '{}'::jsonb, 'B-A2-001', 1000, $6) RETURNING id;`,
      [orgA, branchA2, whA2, fpA, formA, userA1]
    )).rows[0].id;
    const batchB1 = (await tx.query(
      `INSERT INTO production_batches (organization_id, branch_id, production_warehouse_id, finished_product_id, formula_id, formula_version_snapshot, formula_snapshot_json, batch_number, planned_quantity_kg, created_by)
       VALUES ($1, $2, $3, $4, $5, 1, '{}'::jsonb, 'B-B1-001', 1000, $6) RETURNING id;`,
      [orgB, branchB1, whB1, fpB, formB, userB1]
    )).rows[0].id;

    const supA = (await tx.query(
      `INSERT INTO suppliers (organization_id, supplier_code, company_name, created_by) VALUES ($1, 'SUP-A1', 'Grain Co A', $2) RETURNING id;`,
      [orgA, userA1]
    )).rows[0].id;
    const supB = (await tx.query(
      `INSERT INTO suppliers (organization_id, supplier_code, company_name, created_by) VALUES ($1, 'SUP-B1', 'Grain Co B', $2) RETURNING id;`,
      [orgB, userB1]
    )).rows[0].id;
    const custA = (await tx.query(
      `INSERT INTO customers (organization_id, customer_code, business_name, created_by) VALUES ($1, 'CUST-A1', 'Poultry Farm A', $2) RETURNING id;`,
      [orgA, userA1]
    )).rows[0].id;
    const custB = (await tx.query(
      `INSERT INTO customers (organization_id, customer_code, business_name, created_by) VALUES ($1, 'CUST-B1', 'Poultry Farm B', $2) RETURNING id;`,
      [orgB, userB1]
    )).rows[0].id;

    const poA1 = (await tx.query(
      `INSERT INTO purchase_orders (organization_id, branch_id, supplier_id, po_number, created_by) VALUES ($1, $2, $3, 'PO-A1-001', $4) RETURNING id;`,
      [orgA, branchA1, supA, userA1]
    )).rows[0].id;
    const poA2 = (await tx.query(
      `INSERT INTO purchase_orders (organization_id, branch_id, supplier_id, po_number, created_by) VALUES ($1, $2, $3, 'PO-A2-001', $4) RETURNING id;`,
      [orgA, branchA2, supA, userA1]
    )).rows[0].id;
    const poB1 = (await tx.query(
      `INSERT INTO purchase_orders (organization_id, branch_id, supplier_id, po_number, created_by) VALUES ($1, $2, $3, 'PO-B1-001', $4) RETURNING id;`,
      [orgB, branchB1, supB, userB1]
    )).rows[0].id;
    const soA1 = (await tx.query(
      `INSERT INTO sales_orders (organization_id, branch_id, customer_id, so_number, created_by) VALUES ($1, $2, $3, 'SO-A1-001', $4) RETURNING id;`,
      [orgA, branchA1, custA, userA1]
    )).rows[0].id;
    const soA2 = (await tx.query(
      `INSERT INTO sales_orders (organization_id, branch_id, customer_id, so_number, created_by) VALUES ($1, $2, $3, 'SO-A2-001', $4) RETURNING id;`,
      [orgA, branchA2, custA, userA1]
    )).rows[0].id;
    const soB1 = (await tx.query(
      `INSERT INTO sales_orders (organization_id, branch_id, customer_id, so_number, created_by) VALUES ($1, $2, $3, 'SO-B1-001', $4) RETURNING id;`,
      [orgB, branchB1, custB, userB1]
    )).rows[0].id;

    // Phase 5 seed rows for Org A (Branches A1 & A2) and Org B (Branch B1)
    const coaA = (await tx.query(
      `INSERT INTO chart_of_accounts (organization_id, code, name, category, normal_balance, created_by) VALUES ($1, '1010', 'Cash A', 'assets', 'debit', $2) RETURNING id;`,
      [orgA, userA1]
    )).rows[0].id;
    const coaB = (await tx.query(
      `INSERT INTO chart_of_accounts (organization_id, code, name, category, normal_balance, created_by) VALUES ($1, '1010', 'Cash B', 'assets', 'debit', $2) RETURNING id;`,
      [orgB, userB1]
    )).rows[0].id;
    const jeA1 = (await tx.query(
      `INSERT INTO journal_entries (organization_id, branch_id, journal_number, entry_date, description, status, total_debit, total_credit, created_by) VALUES ($1, $2, 'JE-A1-001', '2026-12-01', 'Opening A1', 'posted', 1000, 1000, $3) RETURNING id;`,
      [orgA, branchA1, userA1]
    )).rows[0].id;
    const jeA2 = (await tx.query(
      `INSERT INTO journal_entries (organization_id, branch_id, journal_number, entry_date, description, status, total_debit, total_credit, created_by) VALUES ($1, $2, 'JE-A2-001', '2026-12-01', 'Opening A2', 'posted', 500, 500, $3) RETURNING id;`,
      [orgA, branchA2, userA1]
    )).rows[0].id;
    const jeB1 = (await tx.query(
      `INSERT INTO journal_entries (organization_id, branch_id, journal_number, entry_date, description, status, total_debit, total_credit, created_by) VALUES ($1, $2, 'JE-B1-001', '2026-12-01', 'Opening B1', 'posted', 800, 800, $3) RETURNING id;`,
      [orgB, branchB1, userB1]
    )).rows[0].id;
    const sinvA1 = (await tx.query(
      `INSERT INTO supplier_invoices (organization_id, branch_id, supplier_id, invoice_number, invoice_date, due_date, total_amount, balance_due, status, created_by) VALUES ($1, $2, $3, 'SINV-A1', '2026-12-01', '2026-12-31', 5000, 5000, 'unpaid', $4) RETURNING id;`,
      [orgA, branchA1, supA, userA1]
    )).rows[0].id;
    const sinvA2 = (await tx.query(
      `INSERT INTO supplier_invoices (organization_id, branch_id, supplier_id, invoice_number, invoice_date, due_date, total_amount, balance_due, status, created_by) VALUES ($1, $2, $3, 'SINV-A2', '2026-12-01', '2026-12-31', 3000, 3000, 'unpaid', $4) RETURNING id;`,
      [orgA, branchA2, supA, userA1]
    )).rows[0].id;
    const sinvB1 = (await tx.query(
      `INSERT INTO supplier_invoices (organization_id, branch_id, supplier_id, invoice_number, invoice_date, due_date, total_amount, balance_due, status, created_by) VALUES ($1, $2, $3, 'SINV-B1', '2026-12-01', '2026-12-31', 4000, 4000, 'unpaid', $4) RETURNING id;`,
      [orgB, branchB1, supB, userB1]
    )).rows[0].id;
    const empA1 = (await tx.query(
      `INSERT INTO employees (organization_id, branch_id, employee_code, full_name, joining_date, created_by) VALUES ($1, $2, 'EMP-A1', 'Ali A1', '2026-01-01', $3) RETURNING id;`,
      [orgA, branchA1, userA1]
    )).rows[0].id;
    const empA2 = (await tx.query(
      `INSERT INTO employees (organization_id, branch_id, employee_code, full_name, joining_date, created_by) VALUES ($1, $2, 'EMP-A2', 'Bilal A2', '2026-01-01', $3) RETURNING id;`,
      [orgA, branchA2, userA1]
    )).rows[0].id;
    const empB1 = (await tx.query(
      `INSERT INTO employees (organization_id, branch_id, employee_code, full_name, joining_date, created_by) VALUES ($1, $2, 'EMP-B1', 'Omar B1', '2026-01-01', $3) RETURNING id;`,
      [orgB, branchB1, userB1]
    )).rows[0].id;

    return { orgA, orgB, distA1, distA2, distB1, branchA1, branchA2, branchB1, userA1, userB1, prodA, prodB, fpA, fpB, whA1, whA2, whB1, balA1, balA2, balB1, formA, formB, batchA1, batchA2, batchB1, supA, supB, custA, custB, poA1, poA2, poB1, soA1, soA2, soB1, coaA, coaB, jeA1, jeA2, jeB1, sinvA1, sinvA2, sinvB1, empA1, empA2, empB1 };
  });

  // 4. Composite FK & Check Constraint tests (Phase 1-5 cross-org & cross-branch prevention)
  for (const [label, sql, params] of [
    ['branch->district cross-org', `INSERT INTO branches (organization_id, district_id, name, code) VALUES ($1, $2, 'Bad', 'BAD1');`, [ids.orgA, ids.distB1]],
    ['warehouse->branch cross-org', `INSERT INTO warehouses (organization_id, branch_id, code, name) VALUES ($1, $2, 'BADW', 'Cross WH');`, [ids.orgA, ids.branchB1]],
    ['balance->warehouse mismatched branch', `INSERT INTO inventory_balances (organization_id, branch_id, warehouse_id, product_id, available_kg) VALUES ($1, $2, $3, $4, 10);`, [ids.orgA, ids.branchA2, ids.whA1, ids.prodA]],
    ['balance->product cross-org', `INSERT INTO inventory_balances (organization_id, branch_id, warehouse_id, product_id, available_kg) VALUES ($1, $2, $3, $4, 10);`, [ids.orgA, ids.branchA1, ids.whA1, ids.prodB]],
    ['formula->finished_product cross-org', `INSERT INTO production_formulas (organization_id, finished_product_id, formula_code, name, version_number, batch_size_kg, created_by) VALUES ($1, $2, 'BADF', 'Bad', 1, 1000, $3);`, [ids.orgA, ids.fpB, ids.userA1]],
    ['batch->warehouse mismatched branch', `INSERT INTO production_batches (organization_id, branch_id, production_warehouse_id, finished_product_id, formula_id, formula_version_snapshot, formula_snapshot_json, batch_number, planned_quantity_kg, created_by) VALUES ($1, $2, $3, $4, $5, 1, '{}'::jsonb, 'BAD-B1', 100, $6);`, [ids.orgA, ids.branchA2, ids.whA1, ids.fpA, ids.formA, ids.userA1]],
    ['po->supplier cross-org', `INSERT INTO purchase_orders (organization_id, branch_id, supplier_id, po_number, created_by) VALUES ($1, $2, $3, 'BAD-PO', $4);`, [ids.orgA, ids.branchA1, ids.supB, ids.userA1]],
    ['so->customer cross-org', `INSERT INTO sales_orders (organization_id, branch_id, customer_id, so_number, created_by) VALUES ($1, $2, $3, 'BAD-SO', $4);`, [ids.orgA, ids.branchA1, ids.custB, ids.userA1]],
    ['journal->branch cross-org', `INSERT INTO journal_entries (organization_id, branch_id, journal_number, entry_date, description, created_by) VALUES ($1, $2, 'BAD-JE', '2026-12-01', 'Cross', $3);`, [ids.orgA, ids.branchB1, ids.userA1]],
    ['unbalanced posted journal rejected by DB constraint', `INSERT INTO journal_entries (organization_id, branch_id, journal_number, entry_date, description, status, total_debit, total_credit, created_by) VALUES ($1, $2, 'UNBAL-JE', '2026-12-01', 'Bad', 'posted', 100, 90, $3);`, [ids.orgA, ids.branchA1, ids.userA1]],
    ['supplier_invoice->supplier cross-org', `INSERT INTO supplier_invoices (organization_id, branch_id, supplier_id, invoice_number, invoice_date, due_date, created_by) VALUES ($1, $2, $3, 'BAD-SI', '2026-12-01', '2026-12-31', $4);`, [ids.orgA, ids.branchA1, ids.supB, ids.userA1]],
    ['employee->branch cross-org', `INSERT INTO employees (organization_id, branch_id, employee_code, full_name, joining_date, created_by) VALUES ($1, $2, 'BAD-EMP', 'Cross', '2026-01-01', $3);`, [ids.orgA, ids.branchB1, ids.userA1]],
  ]) {
    let failed = false;
    try {
      await db.transaction(async (tx) => {
        await tx.exec(`SET LOCAL app.system_bootstrap = 'true';`);
        await tx.query(sql, params);
      });
    } catch {
      failed = true;
    }
    assert.equal(failed, true, `Composite FK must reject: ${label}`);
  }
  console.log('[PASS] Composite FKs rejected cross-org & cross-branch links across Phases 1-4');

  // 5. Fail-closed RLS with unset tenant context
  await db.transaction(async (tx) => {
    await tx.exec(`SET LOCAL ROLE erp_app_user;`);
    assert.equal((await tx.query(`SELECT id FROM organizations;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM inventory_balances;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM production_batches;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM suppliers;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM purchase_orders;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM customers;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM sales_orders;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM chart_of_accounts;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM journal_entries;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM supplier_invoices;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM employees;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM subscription_invoices;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM payment_transactions;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM payment_webhook_events;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM platform_audit_logs;`)).rows.length, 0);
    assert.equal((await tx.query(`SELECT id FROM platform_settings;`)).rows.length, 0);
  });
  console.log('[PASS] RLS fail-closed verified for Phase 1-6 tables');

  // 6. Org A cannot read/update/delete Org B commercial, accounting, finance & payroll records
  await db.transaction(async (tx) => {
    await tx.exec(`SET LOCAL ROLE erp_app_user;`);
    await tx.exec(`SET LOCAL app.current_organization_id = '${ids.orgA}';`);
    await tx.exec(`SET LOCAL app.current_scope_level = 'organization';`);

    const visPOs = (await tx.query(`SELECT id FROM purchase_orders;`)).rows.map((r) => r.id);
    assert.ok(visPOs.includes(ids.poA1) && visPOs.includes(ids.poA2));
    assert.ok(!visPOs.includes(ids.poB1), 'Org A must not see Org B PO');

    const visSOs = (await tx.query(`SELECT id FROM sales_orders;`)).rows.map((r) => r.id);
    assert.ok(visSOs.includes(ids.soA1) && visSOs.includes(ids.soA2));
    assert.ok(!visSOs.includes(ids.soB1), 'Org A must not see Org B SO');

    const visCoa = (await tx.query(`SELECT id FROM chart_of_accounts;`)).rows.map((r) => r.id);
    assert.deepEqual(visCoa, [ids.coaA], 'Org A must only see Org A COA');
    const visJe = (await tx.query(`SELECT id FROM journal_entries;`)).rows.map((r) => r.id);
    assert.ok(visJe.includes(ids.jeA1) && visJe.includes(ids.jeA2) && !visJe.includes(ids.jeB1));
    const visEmp = (await tx.query(`SELECT id FROM employees;`)).rows.map((r) => r.id);
    assert.ok(visEmp.includes(ids.empA1) && visEmp.includes(ids.empA2) && !visEmp.includes(ids.empB1));

    const upd = await tx.query(`UPDATE purchase_orders SET notes = 'hack' WHERE id = $1 RETURNING id;`, [ids.poB1]);
    assert.equal(upd.rows.length, 0, 'Org A must not update Org B PO');

    const updJe = await tx.query(`UPDATE journal_entries SET description = 'hack' WHERE id = $1 RETURNING id;`, [ids.jeB1]);
    assert.equal(updJe.rows.length, 0, 'Org A must not update Org B journal');

    const del = await tx.query(`DELETE FROM customers WHERE id = $1 RETURNING id;`, [ids.custB]);
    assert.equal(del.rows.length, 0, 'Org A must not delete Org B customer');
  });
  console.log('[PASS] RLS tenant isolation verified on Phase 2, Phase 3, Phase 4 & Phase 5 tables');

  // 7. Branch A1 user sees ONLY Branch A1 records across Phases 2-5 (blocked from Branch A2!)
  await db.transaction(async (tx) => {
    await tx.exec(`SET LOCAL ROLE erp_app_user;`);
    await tx.exec(`SET LOCAL app.current_organization_id = '${ids.orgA}';`);
    await tx.exec(`SET LOCAL app.current_user_id = '${ids.userA1}';`);
    await tx.exec(`SET LOCAL app.current_scope_level = 'branch';`);

    assert.deepEqual((await tx.query(`SELECT id FROM inventory_balances;`)).rows.map((r) => r.id), [ids.balA1]);
    assert.deepEqual((await tx.query(`SELECT id FROM production_batches;`)).rows.map((r) => r.id), [ids.batchA1]);
    assert.deepEqual((await tx.query(`SELECT id FROM purchase_orders;`)).rows.map((r) => r.id), [ids.poA1]);
    assert.deepEqual((await tx.query(`SELECT id FROM sales_orders;`)).rows.map((r) => r.id), [ids.soA1]);
    assert.deepEqual((await tx.query(`SELECT id FROM journal_entries;`)).rows.map((r) => r.id), [ids.jeA1]);
    assert.deepEqual((await tx.query(`SELECT id FROM supplier_invoices;`)).rows.map((r) => r.id), [ids.sinvA1]);
    assert.deepEqual((await tx.query(`SELECT id FROM employees;`)).rows.map((r) => r.id), [ids.empA1]);

    let writeA2EmpFailed = false;
    await tx.exec(`SAVEPOINT sp_write_emp_a2;`);
    try {
      await tx.query(
        `INSERT INTO employees (organization_id, branch_id, employee_code, full_name, joining_date, created_by)
         VALUES ($1, $2, 'BAD-RLS-EMP', 'Unauthorized', '2026-01-01', $3);`,
        [ids.orgA, ids.branchA2, ids.userA1]
      );
    } catch {
      writeA2EmpFailed = true;
      await tx.exec(`ROLLBACK TO SAVEPOINT sp_write_emp_a2;`);
    }
    assert.equal(writeA2EmpFailed, true, 'Branch A1 user must be blocked by RLS from writing employee to Branch A2');
  });
  console.log('[PASS] RLS branch-level isolation verified on Phase 2, Phase 3, Phase 4 & Phase 5 tables');

  // 8. Phase 6 SaaS Platform Super Admin isolation: ordinary org CANNOT see platform_settings/audit_logs or mutate plans; Super Admin CAN
  await db.transaction(async (tx) => {
    await tx.exec(`SET LOCAL ROLE erp_app_user;`);
    await tx.exec(`SET LOCAL app.current_organization_id = '${ids.orgA}';`);
    await tx.exec(`SET LOCAL app.current_scope_level = 'organization';`);
    await tx.exec(`SET LOCAL app.is_platform_super_admin = 'false';`);

    assert.equal((await tx.query(`SELECT id FROM platform_settings;`)).rows.length, 0, 'Ordinary tenant must not read platform_settings');
    assert.equal((await tx.query(`SELECT id FROM platform_audit_logs;`)).rows.length, 0, 'Ordinary tenant must not read platform_audit_logs');
    assert.equal((await tx.query(`SELECT id FROM subscription_plans;`)).rows.length, 4, 'Authenticated tenant can browse active plan catalog');

    let planHackFailed = false;
    await tx.exec(`SAVEPOINT sp_plan_hack;`);
    try {
      await tx.query(`INSERT INTO subscription_plans (code, name) VALUES ('hack', 'Hack Plan');`);
    } catch {
      planHackFailed = true;
      await tx.exec(`ROLLBACK TO SAVEPOINT sp_plan_hack;`);
    }
    assert.equal(planHackFailed, true, 'Ordinary tenant must be blocked by RLS from creating subscription plans');
  });

  await db.transaction(async (tx) => {
    await tx.exec(`SET LOCAL ROLE erp_app_user;`);
    await tx.exec(`SET LOCAL app.is_platform_super_admin = 'true';`);
    assert.ok((await tx.query(`SELECT id FROM organizations;`)).rows.length >= 2, 'Platform Super Admin sees all orgs');
    assert.equal((await tx.query(`SELECT id FROM platform_settings;`)).rows.length, 1, 'Platform Super Admin sees platform settings');
  });
  console.log('[PASS] RLS Platform Super Admin isolation verified on Phase 6 tables');

  await db.close();
  console.log('ALL PHASE 1-6 POSTGRESQL SCHEMA & RLS CHECKS PASSED');
}

run().catch((err) => {
  console.error('RLS VERIFICATION FAILED:', err);
  process.exit(1);
});
