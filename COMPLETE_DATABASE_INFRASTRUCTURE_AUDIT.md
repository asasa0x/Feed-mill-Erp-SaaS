# Complete Database Infrastructure & Security Audit — Feed Mill ERP SaaS

**Audit Date:** 2026-12-10
**Audit Mode:** Strictly Read-Only (Zero code, schema, configuration, or production data modified)
**Target Workspace:** `<PROJECT_ROOT>`

---

## 1. Executive Summary

This audit inspected the live connected database, all environment/deployment configurations, all 18 SQL migration files, all 6 Alembic revisions, the SQLAlchemy/RLS security layer, host disk storage, and executed isolated read-only/disposable security and restore tests.

### Key Findings at a Glance
- **Actual Active Database:** The application is currently running **locally on this Windows workstation** using **PGlite `0.6.1` (`@electric-sql/pglite`, PostgreSQL 19.0 compiled to 32-bit WebAssembly)** served via `@electric-sql/pglite-socket` on `127.0.0.1:54329` with data persisted on disk at `tools/pglite-server/.pgdata` (**62.22 MB** on disk; **15 MB** logical DB size; **971 rows** across **86 tables**).
- **Production Cloud Database Status:** **NOT PROVISIONED / NOT CONNECTED.** While `render.yaml` and `backend/app/config.py` are architected for managed cloud PostgreSQL (Supabase / Render), `DATABASE_URL` in `render.yaml` is `sync: false`, `backend/.env` points to `127.0.0.1:54329/postgres`, and no live cloud database credentials or staging/production endpoints are connected.
- **Multi-Tenant Security & RLS (Strong):** **85 of 85 application tables** have both `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` enabled (`95` RLS policies enforced via non-superuser `erp_app_user` role with `SET LOCAL ROLE`). Only `alembic_version` has no RLS. All 4 multi-tenant RLS/RBAC security pytest suites passed (`4/4`).
- **Backup & Disaster Recovery (CRITICAL GAP — FAIL):** **Zero automated backups, zero WAL archiving (`archive_mode = off`), zero PITR, zero backup scripts, and `pg_dump`/`psql` are not installed on the host.** All current business data (`3` organizations, `8` users, `1` branch, `1` warehouse, `1` employee, `2` payroll runs, `50` audit logs) exists **solely in a single unbacked-up local directory (`tools/pglite-server/.pgdata`) on a disk with only `2.49 GB` free space remaining**.
- **Isolated Restore Verification (PASSED):** A full logical export-and-restore test between two disposable `memory://` PostgreSQL instances succeeded (`388` rows restored 1:1, `85` `FORCE RLS` tables, `95` policies, `erp_app_user` intact, and Flask reconnected and authenticated cleanly).

---

## 2. Exact Database Technology

| Attribute | Verified Value |
|---|---|
| **Active Database Engine** | **PGlite `0.6.1`** (`@electric-sql/pglite`) via `@electric-sql/pglite-socket` `^0.3.1` |
| **PostgreSQL Core Version** | `PostgreSQL 19.0 (PGlite 0.6.1) on wasm32-unknown-emscripten` (32-bit WebAssembly) |
| **Installed Extensions** | `plpgsql` (`1.0`) — no `pgcrypto`, `pg_stat_statements`, or `uuid-ossp` required (UUIDs generated via native `gen_random_uuid()`) |
| **ORM & Migration Framework** | `SQLAlchemy 2.0.51`, `Flask-SQLAlchemy 3.1.1`, `Flask-Migrate 4.1.0`, `Alembic 1.20.1` |
| **PostgreSQL Driver** | `psycopg2-binary 2.9.13` (`postgresql+psycopg2://`) |
| **Connection Architecture** | Flask app (`:5000`) → SQLAlchemy (`StaticPool` for local `:54329`, `pool_pre_ping=True` for external PostgreSQL) → TCP wire protocol → PGlite Socket Server (`127.0.0.1:54329`, `maxConnections=20`) |
| **Target Production Engine (Configured, Not Provisioned)** | Standard managed PostgreSQL (Supabase PostgreSQL / Render PostgreSQL) via `DATABASE_URL` |

---

## 3. Development vs Testing vs Production Database

| Environment | Actual Database | Storage Location | Active Now? | Stores Real Business Data? |
|---|---|---|---|---|
| **Development (Current Active)** | PGlite `0.6.1` (PostgreSQL 19.0 WASM) on `127.0.0.1:54329` | Local Windows disk: `tools/pglite-server/.pgdata` (`62.22 MB`) | **YES** (`backend/.env` points here) | **YES** (`3` organizations: *[REDACTED_TENANT_3]*, *[REDACTED_TENANT_1]*, *[REDACTED_TENANT_2]*, `8` users, `50` audit logs) |
| **Testing (`pytest` & `verify_e2e.py`)** | Disposable PGlite `0.6.1` on random ephemeral port | Ephemeral RAM (`PG_DATA_DIR=memory://`) | Spun up per test run & destroyed on exit | **NO** (disposable isolated test data only) |
| **Staging** | None configured | N/A | **NO** | **NO** |
| **Production** | Intended: Managed PostgreSQL (Supabase / Render per `render.yaml`) | **NOT PROVISIONED / NOT VERIFIED** | **NO** (`DATABASE_URL: sync: false` in `render.yaml`) | **NO** |

> **Critical Distinction:** Although `render.yaml`, `backend/.env.example`, and `backend/app/security/auth_provider.py` include Supabase and Redis integration code, **neither Supabase PostgreSQL nor Redis is connected in the active environment**. `backend/.env` runs `FLASK_ENV=development`, `AUTH_PROVIDER=local_jwt`, and connects exclusively to local `127.0.0.1:54329`. Only **one** database instance stores actual business data today.

---

## 4. Database Hosting Details

| Infrastructure Parameter | Current Active Environment (Local Host) | Target Cloud Production (`render.yaml`) |
|---|---|---|
| **Hosting Provider** | Local Windows workstation (self-hosted local process) | Render (API web service) + Supabase/Managed PostgreSQL (**NOT VERIFIED / Not Provisioned**) |
| **Region / Location** | Local PC (`127.0.0.1`, loopback only) | **NOT VERIFIED** |
| **Hosting Plan & Limits** | Local OS resources | **NOT VERIFIED** |
| **Current DB Size** | `15 MB` logical (`pg_database_size`); `62.22 MB` on disk (`.pgdata`, 284 files) | **NOT VERIFIED** |
| **Available Disk Storage** | **2.49 GB free** out of host drive (**WARNING: critically low headroom**) | **NOT VERIFIED** |
| **CPU / RAM Limits** | Host RAM ~8 GB total (~1.1 GB free observed); PGlite `initialMemory = 128 MB`, `shared_buffers = 128MB` | **NOT VERIFIED** |
| **Connection Limits** | PGlite socket `maxConnections = 20`; PG `max_connections = 100`; SQLAlchemy `StaticPool` (1 shared connection on `:54329`) | Gunicorn `2 workers × 4 threads`; SQLAlchemy default QueuePool (`5 + 10 overflow`) with `pool_pre_ping=True` |
| **Network Access** | Bound to `127.0.0.1:54329` (not exposed externally) | **NOT VERIFIED** |
| **SSL / TLS Encryption** | `ssl = off` (unencrypted loopback TCP) | **NOT VERIFIED** (must enforce `sslmode=require` in production `DATABASE_URL`) |
| **High Availability / Uptime / Auto-Scaling** | **None** — single local Node.js process; stops on reboot/crash | **NOT VERIFIED** |

---

## 5. Complete Database Architecture

```mermaid
flowchart LR
    Browser["Browser Client<br/>Next.js Frontend (:3000)"]
    API["Flask API (:5000)<br/>SQLAlchemy 2.0 + psycopg2"]
    RLS["RLS Hook (rls.py)<br/>SET LOCAL ROLE erp_app_user<br/>set_config(org, user, scope, district)"]
    PGlite["Local Active DB (:54329)<br/>PGlite 0.6.1 (PG 19.0 WASM)<br/>maxConnections=20, SSL=off"]
    Disk[("Local Disk Storage<br/>tools/pglite-server/.pgdata<br/>62.22 MB (2.49 GB disk free)")]
    Cloud[("Future Production Target<br/>Managed PostgreSQL + WAL/PITR<br/>NOT YET PROVISIONED")]

    Browser -->|"HTTP / JSON + JWT"| API
    API -->|"after_begin hook"| RLS
    RLS -->|"Local TCP (StaticPool)"| PGlite
    PGlite -->|"Read / Write"| Disk
    API -.->|"Production DATABASE_URL<br/>(sync: false in render.yaml)"| Cloud
```

---

## 6. Complete Schema Inventory

### Schema Summary Metrics (Verified via Live Read-Only Catalog Introspection)
- **Total Tables:** `86` (`85` business/platform tables + `1` `alembic_version`)
- **Total Rows Currently Stored:** `971`
- **Primary Keys:** `86` (UUID v4 via `gen_random_uuid()` on all application tables)
- **Foreign Keys:** `329` (including composite `(organization_id, <fk_id>)` tenant-safe FKs)
- **Unique Constraints:** `118`
- **Check Constraints:** `321`
- **NOT NULL Constraints:** `1,044`
- **Indexes:** `305`
- **Triggers:** `84` (primarily `set_updated_at()` BEFORE UPDATE triggers)
- **Functions (`public` schema):** `9` — `app_current_org_id()`, `app_current_user_id()`, `app_current_scope_level()`, `app_current_district_id()`, `app_is_system_bootstrap()`, `app_is_platform_super_admin()`, `app_branch_authorized(uuid, uuid)`, `fn_clear_source_in_transit(uuid, uuid, uuid, numeric)`, `set_updated_at()`
- **Views / Materialized Views / Sequences:** `0` views, `0` materialized views, `0` sequences (UUID PKs eliminate sequence contention)
- **Alembic Head Revision:** `20261206_0006`

### Core Multi-Tenant Entity-Relationship Diagram

```mermaid
erDiagram
    organizations ||--o{ districts : has
    organizations ||--o{ branches : owns
    districts ||--o{ branches : groups
    organizations ||--o{ roles : defines
    roles ||--o{ role_permissions : grants
    permissions ||--o{ role_permissions : referenced_by
    organizations ||--o{ user_profiles : employs
    roles ||--o{ user_profiles : assigned_to
    user_profiles ||--o{ user_branch_assignments : scoped_to
    branches ||--o{ user_branch_assignments : authorizes
    branches ||--o{ warehouses : operates
    warehouses ||--o{ inventory_balances : tracks
    products ||--o{ inventory_balances : stocked_as
    organizations ||--o{ production_batches : manufactures
    organizations ||--o{ purchase_orders : procures
    organizations ||--o{ sales_orders : sells
    organizations ||--o{ journal_entries : posts
    journal_entries ||--o{ journal_entry_lines : contains
    organizations ||--o{ employees : manages
    organizations ||--o{ payroll_runs : pays
    organizations ||--|| subscriptions : billed_under
    subscription_plans ||--o{ subscriptions : defines_limits
```

### Complete 86-Table Inventory

| # | Table Name | Cols | Rows | Indexes | RLS Status (Policies) | Size | Purpose |
|---:|---|---:|---:|---:|---|---:|---|
| 1 | `accounting_mappings` | 9 | 0 | 3 | ENABLED + FORCED (1) | 32 kB | Application domain table |
| 2 | `accounting_periods` | 15 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Application domain table |
| 3 | `alembic_version` | 1 | 1 | 1 | OFF (System) (0) | 24 kB | Alembic schema migration version tracker (non-tenant system metadata) |
| 4 | `audit_logs` | 12 | 50 | 4 | ENABLED + FORCED (2) | 128 kB | Immutable tenant-scoped security and operational audit trail |
| 5 | `branches` | 12 | 1 | 6 | ENABLED + FORCED (2) | 112 kB | Operational mill/warehouse/office locations scoped to organization & district |
| 6 | `cash_bank_accounts` | 17 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Organization cash boxes and bank accounts linked to GL |
| 7 | `cash_bank_transactions` | 25 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Cash and bank inflows/outflows and inter-account transfers |
| 8 | `chart_of_accounts` | 16 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Application domain table |
| 9 | `customer_credit_notes` | 19 | 0 | 3 | ENABLED + FORCED (1) | 32 kB | Application domain table |
| 10 | `customer_invoice_items` | 17 | 0 | 1 | ENABLED + FORCED (1) | 8192 bytes | Line items on customer invoices |
| 11 | `customer_invoices` | 26 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Accounts Receivable customer invoices linked to sales and GL |
| 12 | `customer_payments` | 22 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Inbound customer receipts reducing AR balance |
| 13 | `customers` | 18 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Customer/dealer master directory with credit limits and contact details |
| 14 | `districts` | 9 | 1 | 5 | ENABLED + FORCED (2) | 96 kB | Regional grouping of branches within an organization |
| 15 | `employee_salary_structure_items` | 9 | 0 | 1 | ENABLED + FORCED (1) | 8192 bytes | Earnings and deduction components per salary structure |
| 16 | `employee_salary_structures` | 14 | 1 | 3 | ENABLED + FORCED (1) | 64 kB | Active salary structure headers per employee |
| 17 | `employees` | 19 | 1 | 4 | ENABLED + FORCED (1) | 80 kB | Branch-scoped employee master records for payroll |
| 18 | `expense_categories` | 9 | 0 | 3 | ENABLED + FORCED (1) | 32 kB | Operating expense categories mapped to GL expense accounts |
| 19 | `expenses` | 25 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Operating expense vouchers with approval and payment tracking |
| 20 | `fiscal_years` | 13 | 0 | 4 | ENABLED + FORCED (1) | 32 kB | Application domain table |
| 21 | `inventory_alerts` | 15 | 0 | 3 | ENABLED + FORCED (1) | 24 kB | Low-stock and reorder threshold alerts per warehouse and product |
| 22 | `inventory_balances` | 14 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Current per-warehouse, per-product on-hand KG, in-transit KG, and WAC valuation |
| 23 | `inventory_products` | 18 | 0 | 6 | ENABLED + FORCED (1) | 56 kB | Application domain table |
| 24 | `journal_entries` | 25 | 0 | 7 | ENABLED + FORCED (1) | 64 kB | Double-entry General Ledger journal headers (draft -> approved -> posted) |
| 25 | `journal_entry_lines` | 14 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Balanced debit/credit lines per journal entry |
| 26 | `organization_usage_snapshots` | 12 | 0 | 2 | ENABLED + FORCED (1) | 16 kB | Monthly tenant usage snapshots (users, branches, txns, storage) |
| 27 | `organizations` | 17 | 3 | 3 | ENABLED + FORCED (2) | 64 kB | Multi-tenant root entity storing company profile, fiscal settings, and owner link |
| 28 | `payment_transactions` | 23 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | SaaS subscription payment gateway attempts and verifications |
| 29 | `payment_webhook_events` | 13 | 0 | 2 | ENABLED + FORCED (1) | 24 kB | Idempotent inbound webhook event log for Stripe/sandbox gateways |
| 30 | `payroll_payments` | 19 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Salary disbursement vouchers linked to cash/bank and GL |
| 31 | `payroll_run_items` | 22 | 2 | 3 | ENABLED + FORCED (1) | 64 kB | Per-employee gross, deductions, net salary, and payslip data |
| 32 | `payroll_runs` | 23 | 2 | 4 | ENABLED + FORCED (1) | 80 kB | Monthly payroll processing run headers (draft -> approved -> posted) |
| 33 | `permissions` | 8 | 125 | 3 | ENABLED + FORCED (1) | 112 kB | Global canonical RBAC permission catalog (125 permissions across Phases 1–6) |
| 34 | `platform_audit_logs` | 12 | 0 | 2 | ENABLED + FORCED (1) | 24 kB | Super-admin cross-tenant platform governance audit trail |
| 35 | `platform_notifications` | 15 | 5 | 2 | ENABLED + FORCED (1) | 48 kB | In-app and email platform billing/trial notification queue |
| 36 | `platform_settings` | 7 | 1 | 2 | ENABLED + FORCED (1) | 48 kB | Global SaaS platform configuration key-value table |
| 37 | `product_categories` | 9 | 1 | 5 | ENABLED + FORCED (1) | 96 kB | Hierarchical categories for raw materials and finished feed products |
| 38 | `product_packaging` | 9 | 0 | 4 | ENABLED + FORCED (1) | 32 kB | Application domain table |
| 39 | `product_units` | 10 | 6 | 3 | ENABLED + FORCED (1) | 56 kB | Measurement units (KG base unit, BAG packaging, custom units) |
| 40 | `production_audit_logs` | 10 | 0 | 2 | ENABLED + FORCED (1) | 24 kB | Application domain table |
| 41 | `production_batches` | 36 | 0 | 6 | ENABLED + FORCED (1) | 56 kB | Live manufacturing batch execution records (draft -> issued -> completed -> QC) |
| 42 | `production_cost_records` | 13 | 0 | 2 | ENABLED + FORCED (1) | 24 kB | Application domain table |
| 43 | `production_formula_items` | 11 | 0 | 3 | ENABLED + FORCED (1) | 32 kB | Application domain table |
| 44 | `production_formulas` | 18 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Application domain table |
| 45 | `production_material_issue_items` | 19 | 0 | 2 | ENABLED + FORCED (1) | 16 kB | Raw material quantities and WAC costs issued to a batch |
| 46 | `production_material_issues` | 18 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Raw material issue headers from warehouse to production batch |
| 47 | `production_outputs` | 23 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Finished feed output produced and received into finished-goods warehouse |
| 48 | `production_plan_items` | 12 | 0 | 3 | ENABLED + FORCED (1) | 24 kB | Target output quantities per product within a production plan |
| 49 | `production_plans` | 25 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Scheduled feed manufacturing plans per branch |
| 50 | `production_quality_checks` | 21 | 0 | 3 | ENABLED + FORCED (1) | 32 kB | QC inspection parameters and pass/fail verdicts per batch |
| 51 | `production_quality_parameters` | 12 | 0 | 2 | ENABLED + FORCED (1) | 16 kB | Application domain table |
| 52 | `production_wastage` | 12 | 0 | 2 | ENABLED + FORCED (1) | 24 kB | Application domain table |
| 53 | `purchase_order_items` | 23 | 0 | 3 | ENABLED + FORCED (1) | 24 kB | Ordered material quantities and agreed unit prices |
| 54 | `purchase_orders` | 23 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Approved vendor purchase order headers |
| 55 | `purchase_receipt_items` | 19 | 0 | 1 | ENABLED + FORCED (1) | 8192 bytes | Received line quantities and landed costs on GRNs |
| 56 | `purchase_receipts` | 18 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Goods Received Notes (GRN) posting received stock into inventory |
| 57 | `purchase_requisition_items` | 16 | 0 | 1 | ENABLED + FORCED (1) | 16 kB | Requested material quantities on purchase requisitions |
| 58 | `purchase_requisitions` | 13 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Internal material purchase request headers |
| 59 | `role_permissions` | 6 | 735 | 3 | ENABLED + FORCED (1) | 320 kB | Many-to-many mapping of organization roles to canonical permissions |
| 60 | `roles` | 11 | 15 | 4 | ENABLED + FORCED (1) | 80 kB | Organization-scoped RBAC roles (company_owner, district_manager, branch_manager, data_entry_operator, accountant) |
| 61 | `salary_components` | 11 | 0 | 3 | ENABLED + FORCED (1) | 24 kB | Application domain table |
| 62 | `sales_dispatch_items` | 16 | 0 | 1 | ENABLED + FORCED (1) | 8192 bytes | Dispatched quantities and COGS tracking per line |
| 63 | `sales_dispatches` | 19 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Outbound delivery/fulfillment headers deducting finished stock |
| 64 | `sales_order_items` | 22 | 0 | 3 | ENABLED + FORCED (1) | 24 kB | Ordered finished feed quantities and prices |
| 65 | `sales_orders` | 24 | 0 | 6 | ENABLED + FORCED (1) | 56 kB | Confirmed customer sales order headers |
| 66 | `sales_quotation_items` | 18 | 0 | 1 | ENABLED + FORCED (1) | 8192 bytes | Quoted finished feed products and prices |
| 67 | `sales_quotations` | 16 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Price quotations issued to customers |
| 68 | `stock_adjustments` | 27 | 0 | 3 | ENABLED + FORCED (1) | 32 kB | Manual stock gain/loss adjustments with approval and reason tracking |
| 69 | `stock_opening_balances` | 18 | 0 | 2 | ENABLED + FORCED (1) | 16 kB | Initial opening stock entries per warehouse and product |
| 70 | `stock_transaction_items` | 19 | 0 | 4 | ENABLED + FORCED (1) | 32 kB | Line-level KG/unit quantities and unit cost for each stock transaction |
| 71 | `stock_transactions` | 22 | 0 | 9 | ENABLED + FORCED (1) | 80 kB | Immutable stock movement header ledger (receipt, issue, transfer, adjustment, production) |
| 72 | `stock_transfer_items` | 19 | 0 | 2 | ENABLED + FORCED (1) | 16 kB | Line items for inter-warehouse stock transfers |
| 73 | `stock_transfers` | 19 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Inter-warehouse/inter-branch stock transfer headers (dispatch -> receive) |
| 74 | `subscription_history` | 14 | 3 | 2 | ENABLED + FORCED (1) | 48 kB | Lifecycle audit trail of plan changes, trials, renewals, and cancellations |
| 75 | `subscription_invoices` | 25 | 1 | 4 | ENABLED + FORCED (1) | 72 kB | SaaS platform billing invoices issued to tenant organizations |
| 76 | `subscription_plans` | 22 | 4 | 2 | ENABLED + FORCED (2) | 48 kB | SaaS subscription tier catalog (starter_trial, basic, professional, enterprise) |
| 77 | `subscriptions` | 26 | 3 | 2 | ENABLED + FORCED (2) | 48 kB | Tenant SaaS subscription state, limits, trial/billing dates, and billing profile |
| 78 | `supplier_credit_notes` | 19 | 0 | 3 | ENABLED + FORCED (1) | 32 kB | Application domain table |
| 79 | `supplier_invoice_items` | 17 | 0 | 1 | ENABLED + FORCED (1) | 8192 bytes | Line items on supplier invoices |
| 80 | `supplier_invoices` | 26 | 0 | 5 | ENABLED + FORCED (1) | 48 kB | Accounts Payable vendor bills linked to purchases and GL |
| 81 | `supplier_payments` | 22 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Outbound vendor payment vouchers reducing AP balance |
| 82 | `suppliers` | 19 | 0 | 4 | ENABLED + FORCED (1) | 40 kB | Vendor/supplier master directory with credit terms and tax info |
| 83 | `tax_rates` | 15 | 0 | 3 | ENABLED + FORCED (1) | 32 kB | Configurable GST/withholding/sales tax rates |
| 84 | `user_branch_assignments` | 9 | 1 | 4 | ENABLED + FORCED (1) | 72 kB | Branch-level authorization assignments for branch-scoped users |
| 85 | `user_profiles` | 16 | 8 | 7 | ENABLED + FORCED (2) | 160 kB | Organization staff user accounts, Argon2id hashes, role links, and active status |
| 86 | `warehouses` | 11 | 1 | 6 | ENABLED + FORCED (4) | 112 kB | Physical storage warehouses scoped to organization and branch |

---

## 7. Multi-Tenant Security Audit

### Tenant, District & Branch Isolation Architecture
1. **Database-Enforced Isolation:** Every tenant-owned table includes `organization_id UUID NOT NULL` and composite foreign keys `(organization_id, <child_id>)` preventing cross-tenant references even if an attacker guesses another tenant's UUID.
2. **Branch & District Scoping:** `app_branch_authorized(p_org_id, p_branch_id)` verifies that organization-scoped users see all branches in their org, district-scoped users see only branches in `app.current_district_id`, and branch-scoped users (including `branch_manager`, `data_entry_operator`, `accountant`) see only rows linked in `user_branch_assignments`.
3. **Fail-Closed Default:** In `backend/app/security/rls.py`, unauthenticated transactions set `app.system_bootstrap = 'false'`, `app.current_organization_id = ''`, and `app.current_scope_level = 'branch'`, causing all tenant RLS policies to return `0` rows by default.
4. **Live Isolated Verification Results:**
   - `tests/test_tenant_isolation_rls.py`: **PASSED** (cross-org & cross-branch read/write blocked at DB and API layers)
   - `tests/test_inventory_tenant_security.py`: **PASSED** (warehouse/stock cross-tenant & cross-branch isolation enforced)
   - `tests/test_production_tenant_security.py`: **PASSED** (formulas, batches, and accountant read-only boundaries enforced)
   - `tests/test_payroll_and_phase5_security.py`: **PASSED** (salary privacy, accountant payroll restriction, GL tenant isolation enforced)

### Identified Privilege & Direct-Access Risks
- **Connection Role is Superuser (`postgres`):** The SQLAlchemy connection connects as `postgres` (`rolsuper = true`, `rolbypassrls = true`) and relies on the SQLAlchemy `after_begin` hook executing `SET LOCAL ROLE erp_app_user`. While tested and working for all HTTP requests, any direct DB access, background script, or code running outside Flask request context bypasses RLS unless it explicitly drops privileges to `erp_app_user`.
- **Recommendation:** In production, connect the application using a dedicated non-superuser login role (`BYPASSRLS = false`) or enforce least-privilege grants directly on the login user so RLS cannot be bypassed even if a hook is missed.

---

## 8. RLS and RBAC Audit

- **RLS Coverage:** **85 / 85 application tables** have both `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` (`95` active policies in `pg_policies`). Only `alembic_version` (migration metadata) has RLS disabled.
- **Database Roles:**
  - `postgres`: `rolsuper=true`, `rolbypassrls=true`, `rolcanlogin=true` (migration/admin role)
  - `erp_app_user`: `rolsuper=false`, `rolcreaterole=false`, `rolcreatedb=false`, `rolcanlogin=false`, `rolbypassrls=false` (runtime enforcement role via `SET LOCAL ROLE`)
- **RBAC Enforcement:** `125` canonical permissions seeded in `permissions`, mapped across `5` system roles per organization (`735` active `role_permissions` rows across 3 organizations). API routes enforce `@require_permission(...)` + module guards (`admin` vs `accountant` vs `super_admin`).
- **Bootstrap Guard:** `activate_system_bootstrap()` is scoped only to login, registration, password reset, and super-admin lookup paths, and resets transaction-locally (`set_config(..., true)`).

---

## 9. Backup Configuration Audit (CRITICAL)

| Backup Control | Current Status | Verified Evidence |
|---|---|---|
| **Automatic Backups** | **NOT ENABLED (FAIL)** | No backup scheduler, cron job, or cloud managed backup configured |
| **Manual Backup Scripts** | **NONE (FAIL)** | Repository search found `0` backup/restore scripts |
| **`pg_dump` / `psql` Availability** | **NOT INSTALLED** | `Get-Command pg_dump, psql` returned empty on host |
| **WAL Archiving** | **DISABLED** | Live DB `SHOW archive_mode` = `off` (`wal_level = replica`) |
| **Point-in-Time Recovery (PITR)** | **NOT AVAILABLE** | Unsupported in local PGlite WASM without external WAL archival |
| **Backup Storage & Off-Site Copy** | **NONE** | Data exists in one local folder (`tools/pglite-server/.pgdata`, `62.22 MB`) |
| **Encryption at Rest / In Transit** | **NOT ENABLED** | Local unencrypted disk folder; `ssl = off` on loopback TCP |
| **Backup Monitoring / Failure Alerts** | **NONE** | No alerting or verification pipeline exists |
| **Uploaded Business Documents** | **N/A (In-Memory PDFs)** | Invoices and receipts are generated dynamically in memory (`pdf_service.py`); no separate upload bucket exists yet |

**Conclusion:** Current backup posture is **provider-unmanaged and application-unmanaged (zero active backups)**. A disk failure, accidental deletion of `.pgdata`, or ransomware event on this PC would cause **100% permanent data loss**.

---

## 10. Backup and Restore Strategy (Recommended Production Design)

> **Separation of Current vs Recommended:** Everything below represents the **recommended production target**; none of these automated backup controls are currently active.

### Recommended Production Targets
- **Daily Automated Full Backup:** Encrypted logical (`pg_dump --format=custom --no-owner`) + provider-managed daily snapshots.
- **Continuous WAL Archiving & PITR:** Enable managed PostgreSQL PITR (e.g., Supabase Pro / AWS RDS / Neon / Render PostgreSQL) with 7–30 day PITR window.
- **Pre-Migration Mandatory Snapshot:** Always take a verified snapshot immediately before running `alembic upgrade head`.
- **Off-Site Encrypted Storage:** Store independent daily encrypted dumps in separate object storage (e.g., S3 / Cloudflare R2 / Backblaze B2) with SSE-KMS or client-side AES-256 encryption and separate write-only backup credentials (immutable Object Lock / versioning enabled).
- **Retention Policy:** 7 daily + 4 weekly + 12 monthly encrypted archives.
- **Automated Integrity & Restore Drill:** Weekly automated restore into an ephemeral staging PostgreSQL instance verifying row counts, RLS policy counts, and smoke-test login.

### Backup & Disaster Recovery Workflow

```mermaid
flowchart TD
    ProdDB[("Production Managed PostgreSQL<br/>SSL Required + WAL Enabled")]
    WAL["Continuous WAL Archiving<br/>(PITR 5-min RPO)"]
    DailyDump["Scheduled Daily Full Backup<br/>pg_dump -Fc + SHA-256 Checksum"]
    Offsite[("Encrypted Off-Site Storage<br/>S3 / R2 with Object Lock<br/>Separate IAM Credentials")]
    PreMig["Pre-Migration Snapshot<br/>(Before every alembic upgrade)"]
    Drill["Weekly Automated Restore Drill<br/>Ephemeral Staging DB Verification"]
    Alert["Backup Failure / Integrity Alert<br/>Email + Slack / Pager"]

    ProdDB --> WAL
    ProdDB --> DailyDump
    ProdDB --> PreMig
    DailyDump -->|"TLS + AES-256"| Offsite
    PreMig -->|"TLS + AES-256"| Offsite
    Offsite --> Drill
    DailyDump -.->|"On Failure"| Alert
    Drill -.->|"On Mismatch"| Alert
```

### Isolated Restore Verification (Executed Safely on Disposable Environment)
- **Test Method:** Provisioned two isolated `memory://` PGlite instances (`Source #1` and `Target #2`). Registered a test organization in `Source #1`, exported all populated tables (`12` tables, `388` rows), ran `alembic upgrade head` on `Target #2`, restored all `388` rows, and verified integrity.
- **Verified Results:**
  - Schema, roles (`erp_app_user`, `rolsuper=False, rolbypassrls=False`), `85` `FORCE RLS` tables, and `95` RLS policies restored cleanly.
  - All `388` rows matched `1:1` with zero foreign-key violations.
  - Flask application reconnected to restored `Target #2` and passed `POST /api/v1/auth/login` (`200`) and `GET /api/v1/organizations/current` (`200`).
  - **Real local database (`:54329`) was never touched.**

---

## 11. Disaster Recovery Plan

| Target Metric | Recommended Production Objective | Current Local Capability |
|---|---|---|
| **RPO (Recovery Point Objective)** | **≤ 5 minutes** (with managed PostgreSQL WAL/PITR) or **≤ 24 hours** (daily dump minimum) | **Infinite / Total Loss** (no backups configured) |
| **RTO (Recovery Time Objective)** | **≤ 30 minutes** (managed failover/PITR restore + Render redeploy) | **Not Achievable** without backup |

### Recovery Runbooks (Target Production)
1. **Accidental Data Deletion:** Identify timestamp from `audit_logs` → spin up PITR clone to `T - 1 min` → extract deleted tenant/table rows → re-insert transactionally → verify FK & GL balances.
2. **Database Corruption:** Stop write traffic (maintenance mode) → promote clean PITR / latest verified snapshot to new PostgreSQL instance → update `DATABASE_URL` → run integrity checks (`organizations`, `journal_entry_lines` balance, `inventory_balances`) → resume traffic.
3. **Hosting Provider Outage:** Provision PostgreSQL on secondary provider (standard PostgreSQL 15/16+ — zero vendor-specific extensions used) → run `alembic upgrade head` → restore latest encrypted off-site `pg_dump` → point API `DATABASE_URL` & DNS.
4. **Complete Server Failure:** Redeploy stateless Flask API (`render.yaml`) and Next.js frontend (`vercel.json`) from Git → connect to restored PostgreSQL instance → rotate secrets if compromise suspected.

---

## 12. Performance and Scalability

### Verified Findings
- **Current Size & Growth:** `15 MB` logical (`971` rows). Very lightweight today, but PGlite WASM (single-process, 32-bit memory ceiling, `128 MB` initial memory, `maxConnections=20`, SQLAlchemy `StaticPool`) is **strictly unsuitable for multi-tenant production concurrency**.
- **Missing Foreign-Key Indexes (WARNING):** Catalog introspection found **`223` of `329` foreign keys without a leading index**. While negligible at 971 rows, unindexed foreign keys cause sequential scans during parent `DELETE`/`UPDATE` validation and multi-tenant joins at scale (100k+ stock/journal rows). Sample unindexed FKs:
- `accounting_mappings` — `fk_acc_map_account` on `(organization_id, account_id)`
- `audit_logs` — `fk_audit_org_actor` on `(organization_id, actor_user_id)`
- `cash_bank_accounts` — `fk_cba_branch` on `(organization_id, branch_id)`
- `cash_bank_accounts` — `fk_cba_gl_account` on `(organization_id, gl_account_id)`
- `cash_bank_transactions` — `fk_cbt_branch` on `(organization_id, branch_id)`
- `cash_bank_transactions` — `fk_cbt_counter_account` on `(organization_id, counter_cash_bank_account_id)`
- `cash_bank_transactions` — `fk_cbt_counter_gl` on `(organization_id, counter_gl_account_id)`
- `cash_bank_transactions` — `fk_cbt_journal` on `(organization_id, journal_entry_id)`
- `chart_of_accounts` — `fk_coa_creator` on `(organization_id, created_by)`
- `chart_of_accounts` — `fk_coa_parent` on `(organization_id, parent_account_id)`
- `customer_credit_notes` — `fk_ccn_branch` on `(organization_id, branch_id)`
- `customer_credit_notes` — `fk_ccn_customer` on `(organization_id, customer_id)`
- `customer_credit_notes` — `fk_ccn_inv` on `(organization_id, customer_invoice_id)`
- `customer_credit_notes` — `fk_ccn_journal` on `(organization_id, journal_entry_id)`
- `customer_invoice_items` — `customer_invoice_items_organization_id_fkey` on `(organization_id)`
- **Concurrency & Locking (PASS):** Backend uses **`39` explicit row-level locks (`with_for_update()` / `FOR UPDATE`)** across inventory stock movements, production material issues, AP/AR payments, and billing to prevent race conditions and negative stock.
- **Connection Pooling:** Local `:54329` intentionally uses `StaticPool`; production uses SQLAlchemy's default `QueuePool` with `pool_pre_ping=True`. Under Render (`2 workers × 4 threads` = 8 concurrent threads per instance), production should configure explicit `pool_size`, `max_overflow`, `pool_recycle`, and a transaction pooler (PgBouncer / Supabase Supavisor) — noting that `SET LOCAL ROLE` and `set_config(..., true)` are transaction-scoped and therefore **compatible with PgBouncer transaction pooling**.
- **N+1 & Slow Query Visibility:** `pg_stat_statements` is not installed; no slow-query logging threshold (`log_min_duration_statement`) is configured.

---

## 13. Data Integrity

Live read-only checks against the connected database (`127.0.0.1:54329`):

| Business Entity / Check | Verified Count / Result | Status |
|---|---:|---|
| Organizations (`organizations`) | `3` | PASS |
| Users (`user_profiles`) | `8` | PASS |
| Roles / Permissions / Role-Permissions | `15` / `125` / `735` | PASS |
| Districts / Branches / Warehouses | `1` / `1` / `1` | PASS |
| Employees / Salary Structures / Payroll Runs / Items | `1` / `1` / `2` / `2` | PASS |
| Subscriptions / Plans / History / Invoices | `3` / `4` / `3` / `1` | PASS |
| Audit Logs (`audit_logs`) | `50` | PASS |
| Orphan users without organization | `0` | PASS |
| Orphan branches without district | `0` | PASS |
| Orphan warehouses without branch | `0` | PASS |
| Duplicate user emails (case-insensitive) | `0` | PASS |
| Duplicate organization slugs | `0` | PASS |
| Organizations without subscription or owner | `0` / `0` | PASS |
| Unbalanced posted journal entries (`ABS(debit - credit) > 0.005`) | `0` | PASS |

All relational foreign keys, unique constraints, and accounting balance invariants are **100% clean** with zero orphan or corrupted records.

---

## 14. Database Security

| Security Area | Finding | Status |
|---|---|---|
| **Secrets in Source Code** | No live credentials hardcoded in code; `.env` is gitignored; `BaseConfig.validate_production()` blocks startup if production secrets or `JWT_SECRET_KEY` are weak/missing | PASS |
| **Password Hashing** | Argon2id (`argon2-cffi 25.1.0`), verified `$argon2...` hashes in `user_profiles` | PASS |
| **SQL Injection Protection** | SQLAlchemy parameterized ORM/Core queries across entire backend; only 1 `text(f"...")` (`rls.py:32` for config-sanitized role identifier, never user input) | PASS |
| **SSL/TLS Enforcement** | `ssl = off` on local PGlite; production `DATABASE_URL` must enforce `sslmode=require` | WARNING |
| **Least-Privilege DB Login** | App connects as `postgres` superuser and drops to `erp_app_user` via `SET LOCAL ROLE`; production should use a non-superuser login role | WARNING |
| **Supabase Service Role Key** | Placeholder present in `backend/.env` (redacted); unused while `AUTH_PROVIDER=local_jwt`; strictly server-side only (never exposed to `frontend/`) | PASS |
| **Audit Logging** | `50` tenant audit logs recorded in `audit_logs` + `platform_audit_logs` table ready for super-admin governance | PASS |

---

## 15. Migration and Deployment

- **Migration History:** Clean, linear 6-step Alembic chain (`20261203_0001` → `20261204_0002` → `20261204_0003` → `20261205_0004` → `20261206_0005` → `20261206_0006`), backed by 18 modular SQL files (`database/migrations/001`–`018`). Live DB is at `head` (`20261206_0006`).
- **Phase 2 & Phase 3 Migrations Verified:**
  - `20261204_0002_phase2_inventory.py` cleanly provisions all 13 inventory tables, composite FKs, RLS policies, and permissions; `downgrade()` drops Phase 2 tables in reverse dependency order.
  - `20261204_0003_phase3_production.py` cleanly adds production tables and alters `stock_transactions` with `source_batch_id` + `fk_stock_tx_org_batch`; `downgrade()` explicitly drops constraints/columns before dropping Phase 3 tables.
- **Deployment Gaps:**
  - `render.yaml` `buildCommand` (`pip install -r requirements.txt`) does **not** automatically run `alembic upgrade head` (nor take a pre-migration backup). A controlled release-phase migration step with pre-migration snapshot is required before production go-live.
  - `downgrade()` functions are destructive (`DROP TABLE ... CASCADE`) and therefore suitable for dev/test only—production rollback must rely on pre-migration backups / forward-fix migrations.

---

## 16. Monitoring and Maintenance

| Capability | Current Status | Evidence |
|---|---|---|
| **Health Endpoint** | **PRESENT (Basic)** | `GET /api/v1/health` executes `SELECT 1` and returns `200 ok` / `503 degraded` + DB/auth/rate-limiter/payment status |
| **Autovacuum** | **ENABLED** | Live DB `SHOW autovacuum` = `on` |
| **Connection / Pool Monitoring** | **MISSING** | No metrics exporter (Prometheus/Datadog/pg_stat_activity alerts) |
| **Storage / CPU / RAM Alerts** | **MISSING** | Host disk is at `2.49 GB` free with zero automated warning |
| **Slow Query Monitoring** | **MISSING** | `pg_stat_statements` not enabled; no `log_min_duration_statement` |
| **Backup Failure Alerts** | **MISSING** | No backup system to monitor |
| **Log Aggregation & Uptime Checks** | **MISSING** | Local console logs only; no external uptime monitor configured |

---

## 17. Hosting Costs & Vendor Lock-In

| Cost / Portability Item | Status |
|---|---|
| **Current Hosting Provider & Monthly Cost** | `$0` (local Windows PC); **Cloud Production Billing: NOT VERIFIED** (no cloud provider account/plan provisioned) |
| **Storage / Backup / Bandwidth / Scaling Pricing** | **NOT VERIFIED** (depends on selected cloud PostgreSQL tier — e.g., Supabase Pro, Render Managed Postgres, Neon, or AWS RDS) |
| **Vendor Lock-In Risk** | **LOW** — Schema uses 100% standard PostgreSQL (`plpgsql`, `gen_random_uuid()`, standard RLS, JSONB, Alembic). No proprietary Supabase-only SQL extensions are required, enabling straightforward migration to any PostgreSQL 15+ host. |

---

## 18. Critical Risks

1. **[CRITICAL] Zero Backups & Single Local Storage Point of Failure:** All business data resides exclusively in `tools/pglite-server/.pgdata` on a single local machine with no automated or off-site backups.
2. **[CRITICAL] Critically Low Host Disk Space (`2.49 GB` Free):** Disk exhaustion will immediately halt PostgreSQL writes and risk `.pgdata` corruption.
3. **[CRITICAL] PGlite WASM Is Not a Production Server:** 32-bit WebAssembly, `128 MB` memory baseline, `ssl=off`, `archive_mode=off`, and single-process `StaticPool` cannot safely serve production multi-tenant traffic.
4. **[HIGH] Superuser Runtime Connection Role (`postgres`):** Any code path outside Flask's request-scoped `SET LOCAL ROLE erp_app_user` hook has full superuser/BYPASSRLS privileges.
5. **[MEDIUM] `223` Unindexed Foreign Keys:** Will degrade join and delete/update performance as multi-tenant transaction volumes scale.
6. **[MEDIUM] No Automated Monitoring, Alerting, or Pre-Migration Backup Gate:** Outages, slow queries, or failed migrations would go undetected.

---

## 19. Recommended Improvements (Prioritized)

1. **Immediate (Today):** Free disk space on `C:` and back up `tools/pglite-server/.pgdata` (after clean server stop) to an external/cloud location immediately.
2. **Before Production Launch (Mandatory):**
   - Provision managed cloud PostgreSQL (PostgreSQL 16+ with SSL `sslmode=require`, daily automated backups, continuous WAL/PITR, and encrypted off-site `pg_dump` archival).
   - Create a dedicated **non-superuser** database login role (`NOSUPERUSER NOBYPASSRLS`) for runtime API traffic while reserving the admin role strictly for Alembic migrations.
   - Add an automated pre-migration backup + `alembic upgrade head` release step.
   - Enable `pg_stat_statements`, storage/CPU/connection/backup-failure alerts, and external uptime checks on `/api/v1/health`.
3. **Post-Launch Scalability:**
   - Add targeted composite `(organization_id, <fk_col>)` indexes on high-traffic transactional tables (`stock_transaction_items`, `journal_entry_lines`, `supplier_invoices`, `customer_invoices`, `production_batches`, `payroll_run_items`).
   - Configure explicit SQLAlchemy `pool_size`, `max_overflow`, `pool_recycle`, and PgBouncer transaction pooling.

---

## 20. Production Readiness Score

| # | Category | Rating | Evidence Summary |
|---:|---|---|---|
| 1 | **Database Architecture** | **PASS** | Clean 86-table normalized relational schema, UUID PKs, composite tenant FKs, 6 linear Alembic revisions |
| 2 | **Hosting Infrastructure** | **FAIL** | Running on local PGlite WASM (`:54329`, `ssl=off`, `2.49 GB` disk free); cloud production DB not provisioned |
| 3 | **Data Integrity** | **PASS** | `0` orphans, `0` duplicates, `0` unbalanced posted journals across all 86 tables and 971 rows |
| 4 | **Multi-Tenant Security** | **PASS** | Strict org/district/branch isolation verified by 4/4 live RLS/security pytest suites |
| 5 | **RLS and Permissions** | **PASS** | 85/85 application tables have `ENABLE + FORCE RLS`, 95 policies, 125 canonical RBAC permissions (`WARNING`: runtime login uses `postgres` + `SET LOCAL ROLE`) |
| 6 | **Backup Reliability** | **FAIL** | Zero automated backups, `archive_mode=off`, no PITR, no off-site copies, `pg_dump` not installed |
| 7 | **Restore Capability** | **WARNING** | Isolated logical restore test **PASSED** (`388/388` rows, RLS & login verified), but no production backup artifacts or automated restore drill exist yet |
| 8 | **Disaster Recovery** | **FAIL** | No RPO/RTO enforcement, no off-site replicas, no tested cloud failover |
| 9 | **Performance** | **WARNING** | 39 row-level `FOR UPDATE` locks prevent race conditions, but 223 FKs lack leading indexes and PGlite WASM is single-process |
| 10 | **Scalability** | **WARNING** | Schema scales cleanly (UUIDs, PgBouncer-compatible transaction-local RLS), but local PGlite runtime does not scale |
| 11 | **Monitoring** | **FAIL** | Basic `/api/v1/health` only; zero storage, slow-query, connection, or backup-failure alerting |
| 12 | **Cost Management** | **NOT VERIFIED** | Cloud production hosting & backup tiers not yet provisioned |

**Overall Production Infrastructure Verdict:** **NOT READY FOR LIVE PRODUCTION CUTOVER** until migrated from local PGlite to managed cloud PostgreSQL with SSL, non-superuser runtime credentials, automated encrypted backups/PITR, and monitoring. **Schema & Multi-Tenant Security Design:** **PRODUCTION-GRADE**.

---

## 21. Final Recommendations

1. **Keep the PostgreSQL Schema & RLS Design As-Is:** The 86-table schema, composite tenant FKs, 85 `FORCE RLS` tables, 95 policies, and 39 concurrency locks are commercially sound and require no structural redesign.
2. **Migrate Off Local PGlite Immediately Before Onboarding Real Customers:** Provision managed PostgreSQL (Supabase Pro / Render Managed Postgres / AWS RDS) with `sslmode=require`, daily snapshots + WAL/PITR, and off-site encrypted `pg_dump` copies.
3. **Protect Current Local Data Today:** Free up host disk space (`2.49 GB` remaining) and take a cold copy of `tools/pglite-server/.pgdata` before doing any further heavy testing.
4. **Operationalize Backups & Monitoring Before Launch:** Enforce non-superuser runtime DB login, pre-migration backups, weekly automated restore drills, and storage/backup/uptime alerting.
