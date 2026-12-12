# Feed Mill ERP & Multi-Branch Inventory SaaS — Master Report (Phases 1–6)

**Last Updated:** 2026-12-10
**Scope:** Phase 1 Foundation + Phase 2 Inventory Management + Phase 3 Production & Manufacturing + Phase 4 Sales, Purchases & Order Management + Phase 5 Accounting, Finance & Payroll + Phase 6 SaaS Subscriptions, Billing, Deployment & Production Readiness + Local Stabilization & Professional UI/UX Cleanup & Sidebar Navigation Improvements
**Status:** Phases 1–6, Local Stabilization & Professional UI/UX Cleanup + Persistent Sidebar Navigation Implemented and Verified Locally (External Cloud Credentials for Supabase, Render, Vercel, Redis, Live Payment Gateway & SMTP Pending Authorization)

> **Part I (Sections 1–17):** Phase 1 Foundation
> **Part II (Sections 18–27):** Phase 2 — Complete Inventory Management System
> **Part III (Sections 28–34):** Phase 3 — Production & Manufacturing Management System
> **Part IV (Sections 35–44):** Phase 4 — Sales, Purchases & Order Management
> **Part V (Sections 45–54):** Phase 5 — Accounting, Finance & Payroll
> **Part VI (Sections 55–66):** Phase 6 — SaaS Subscriptions, Billing, Deployment & Final Production Readiness
> **Part VII (Sections 67–76):** Full-Stack Audit, AP/AR Invoice Lifecycle, Security Hardening & E2E Stabilization
> **Latest Updates (Bottom Sections):** `## Professional UI/UX Cleanup & Sidebar Navigation Improvements` (2026-12-08) · `## Final Registration Validation Verification` (2026-12-10) · `## Final VPS Compatibility & Zero-Redesign Readiness Audit` (2026-12-10) · `## Windows Server VPS Deployment Readiness Audit` (2026-12-10)

---

## 1. Original Project Architecture

Workspace inspection (`<PROJECT_ROOT>`) before any changes confirmed:
- **Project state:** Greenfield empty workspace (no existing source files, no migrations, no `.env` files, and no `.git` repository).
- **Host tooling detected:**
  - Node.js `v24.20.0`, npm `11.19.0` (Windows PowerShell execution policy requires `npm.cmd` / `npx.cmd`).
  - Python `3.14.7`, pip `26.2.1` with Flask `3.1.3`, SQLAlchemy `2.0.51`, Alembic `1.20.1`, psycopg2-binary `2.9.13`, Pydantic `2.14.3`, PyJWT `2.15.1`, argon2-cffi `25.1.0`, supabase `2.34.1`, pytest `9.1.1`, and Playwright `1.62.0`.
  - Git `2.56.0.windows.4`.
  - No local PostgreSQL server, Docker daemon, WSL distro, or external Supabase environment variables were preconfigured.

---

## 2. Final Project Architecture

The application strictly separates Frontend, Backend API, Database/RLS, and Verification Tooling:

```
SaaS inventory software/
├── .gitignore
├── render.yaml                                    # Render backend deployment manifest
├── FEED_MILL_ERP_SAAS_MASTER_REPORT.md            # This consolidated master report
├── database/
│   ├── migrations/
│   │   ├── 001_phase1_schema.sql                  # 10 PostgreSQL tables, UUID PKs, composite FKs, indexes, triggers
│   │   ├── 002_phase1_rls.sql                     # FORCE RLS policies + non-superuser erp_app_user role
│   │   └── 003_seed_permissions.sql               # 22 canonical Admin & Accountant permissions
│   └── verify_rls.mjs                             # Real PostgreSQL (PGlite) schema & RLS verification suite
├── backend/
│   ├── wsgi.py                                    # Gunicorn WSGI entry point for Render
│   ├── requirements.txt
│   ├── .env.example
│   ├── migrations/                                # Alembic migrations executing Phase 1 SQL against PostgreSQL
│   │   ├── alembic.ini
│   │   ├── env.py
│   │   └── versions/20261203_0001_phase1_foundation.py
│   ├── app/
│   │   ├── __init__.py                            # Flask app factory, CORS, security headers, CSRF & request-context reset
│   │   ├── config.py                              # Environment & production secret validation
│   │   ├── extensions.py                          # SQLAlchemy & Flask-Migrate
│   │   ├── models/entities.py                     # 10 SQLAlchemy ORM models matching PostgreSQL schema 1:1
│   │   ├── schemas/payloads.py                    # Strict Pydantic schemas (extra="forbid") + XSS sanitization
│   │   ├── security/
│   │   │   ├── auth_provider.py                   # Supabase Auth adapter + Argon2id local/test provider
│   │   │   ├── csrf.py                            # Double-submit CSRF + Origin validation for cookie auth
│   │   │   ├── jwt_utils.py                       # JWT verification (HS256) + server-side JTI revocation store
│   │   │   ├── rate_limit.py                      # Sliding-window auth endpoint rate limiter
│   │   │   ├── rbac.py                            # Role definitions, scope resolution, @require_permission decorators
│   │   │   ├── rls.py                             # SQLAlchemy after_begin hook applying SET LOCAL ROLE & session vars
│   │   │   └── sanitize.py                        # HTML/script/control-character sanitization
│   │   ├── services/
│   │   │   ├── audit_service.py                   # Structured tenant-scoped audit log recorder
│   │   │   └── provisioning_service.py            # Transactional org signup + default roles + owner + trial subscription
│   │   └── api/
│   │       ├── health.py, auth.py, organizations.py, districts.py,
│   │       │   branches.py, users.py, permissions.py, dashboard.py, accountant.py
│   └── tests/                                     # 10 pytest integration/security/RLS suites on live PostgreSQL
├── frontend/
│   ├── next.config.ts, vercel.json, tsconfig.json, postcss.config.mjs, .env.example
│   └── src/
│       ├── middleware.ts                          # Next.js route guard for /admin, /accountant, /profile
│       ├── lib/                                   # Typed API client, AuthContext, Supabase anon client, TS types
│       ├── components/                            # AppShell, native <dialog> ConfirmDialog & ModalDialog, ToastProvider, StatusBadge
│       └── app/                                   # Login, Register, Reset Password, Admin (6 screens), Accountant (1 screen), Profile
└── tools/
    ├── pglite-server/                             # Local PostgreSQL TCP wire-protocol runtime for migrations & testing
    └── verify_e2e.py                              # Full-stack Playwright E2E + responsive verification harness
```

**Technology Stack:**
- **Frontend:** Next.js `15.5.29` (App Router) + React `19` + TypeScript `5.8` + Tailwind CSS `4.1` (Vercel-ready).
- **Backend:** Python `3.14` + Flask `3.1` + SQLAlchemy `2.0` + Alembic `1.20` + Pydantic `2.14` + Gunicorn (Render-ready).
- **Database:** PostgreSQL with `FORCE ROW LEVEL SECURITY` and dedicated non-superuser role `erp_app_user`.
- **Authentication:** Supabase Auth integration (`AUTH_PROVIDER=supabase` for production) with Argon2id + HS256 JWT local/test provider (`AUTH_PROVIDER=local_jwt`) for offline development and automated testing.

---

## 3. Database Schema

Exact 10 Phase 1 PostgreSQL tables (UUID primary keys via `gen_random_uuid()`, `created_at` & `updated_at` `TIMESTAMPTZ` with `set_updated_at()` BEFORE UPDATE triggers, check constraints, and composite indexes):

| # | Table | Tenant Key | Key Columns & Constraints |
|---|-------|-----------|---------------------------|
| 1 | `organizations` | `id` (PK) | `name`, `slug` (UNIQUE), `legal_name`, `registration_number`, `tax_id`, `contact_email`, `country`, `currency`, `timezone`, `status` (`active\|suspended\|inactive`), `owner_user_id`, `settings` (`JSONB`) |
| 2 | `districts` | `organization_id` | `name`, `code`, `region`, `description`, `is_active`; `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, code)`, `UNIQUE (organization_id, LOWER(name))` |
| 3 | `branches` | `organization_id` | `district_id`, `name`, `code`, `address`, `phone`, `email`, `branch_type`, `is_active`; `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, code)`, `UNIQUE (organization_id, LOWER(name))` |
| 4 | `roles` | `organization_id` | `code`, `name`, `module` (`admin\|accountant`), `scope_level` (`organization\|district\|branch`), `is_system`, `is_active`; `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, code)` |
| 5 | `permissions` | Global catalog | `code` (UNIQUE), `name`, `module` (`admin\|accountant`), `category`, `description` (22 canonical permissions seeded) |
| 6 | `role_permissions` | `organization_id` | `role_id`, `permission_id`; `UNIQUE (organization_id, role_id, permission_id)` |
| 7 | `user_profiles` | `organization_id` | `auth_user_id` (UNIQUE), `role_id`, `district_id` (nullable), `email` (UNIQUE lower), `full_name`, `phone`, `job_title`, `password_hash` (Argon2id in local/test mode; NULL with Supabase Auth), `is_active`, `last_login_at`, `token_revoked_before` |
| 8 | `user_branch_assignments` | `organization_id` | `user_id`, `branch_id`, `assigned_by`, `is_primary`, `is_active`; `UNIQUE (organization_id, user_id, branch_id)` |
| 9 | `subscriptions` | `organization_id` (UNIQUE) | `plan_code`, `status`, `max_branches`, `max_users`, `trial_ends_at`, `current_period_start`, `current_period_end`, `metadata` (`JSONB`) — schema foundation only |
| 10 | `audit_logs` | `organization_id` | `actor_user_id`, `branch_id`, `action`, `resource_type`, `resource_id`, `ip_address`, `user_agent`, `details` (`JSONB`) |

---

## 4. Database Relationships

Composite foreign keys enforce **cross-organization referential integrity directly inside PostgreSQL**, making cross-tenant links physically impossible even at the SQL layer:

- `organizations (id, owner_user_id)` -> `user_profiles (organization_id, id)` (`DEFERRABLE INITIALLY DEFERRED`)
- `districts (organization_id)` -> `organizations (id)`
- `branches (organization_id, district_id)` -> `districts (organization_id, id)`
- `roles (organization_id)` -> `organizations (id)`
- `role_permissions (organization_id, role_id)` -> `roles (organization_id, id)` and `(permission_id)` -> `permissions (id)`
- `user_profiles (organization_id, role_id)` -> `roles (organization_id, id)` and `(organization_id, district_id)` -> `districts (organization_id, id)`
- `user_branch_assignments (organization_id, user_id)` -> `user_profiles (organization_id, id)` and `(organization_id, branch_id)` -> `branches (organization_id, id)` and `(organization_id, assigned_by)` -> `user_profiles (organization_id, id)`
- `subscriptions (organization_id)` -> `organizations (id)` (1:1)
- `audit_logs (organization_id, actor_user_id)` -> `user_profiles (organization_id, id)` and `(organization_id, branch_id)` -> `branches (organization_id, id)`

---

## 5. API Endpoints

All endpoints are prefixed with `/api/v1`, validate payloads strictly with Pydantic (`extra="forbid"`), and return consistent JSON errors (`{"error": {"code", "message", "details?"}}`).

| Category | Method & Path | Authorization | Purpose |
|----------|--------------|---------------|---------|
| Health | `GET /api/v1/health` | Public | API & PostgreSQL connectivity status |
| Auth | `GET /api/v1/auth/csrf-token` | Public | Issue CSRF token cookie + JSON token |
| Auth | `POST /api/v1/auth/register` | Public (Rate limited) | Transactional organization + Company Owner + default RBAC + trial subscription |
| Auth | `POST /api/v1/auth/login` | Public (Rate limited) | Authenticate user (Bearer or optional HttpOnly cookie + CSRF) |
| Auth | `POST /api/v1/auth/logout` | Authenticated | Revoke JWT JTI, advance `token_revoked_before`, clear cookies |
| Auth | `POST /api/v1/auth/forgot-password` | Public (Rate limited) | Initiate password recovery (non-enumerating) |
| Auth | `POST /api/v1/auth/reset-password` | Public (Rate limited) | Complete password reset (single-use token) |
| Auth | `GET /api/v1/auth/me` | Authenticated | Return verified user, organization, module, scope, permissions, branches |
| Auth | `PATCH /api/v1/auth/profile` | Authenticated | Update own profile (`full_name`, `phone`, `job_title`) |
| Org | `GET /api/v1/organizations/current` | Admin + `org.read` | View current organization & subscription summary |
| Org | `PATCH /api/v1/organizations/current` | Admin (org scope) + `org.update` | Update profile, status, settings |
| Org | `GET/PATCH /api/v1/organizations/<id>` | Authenticated / Admin | Rejects cross-tenant `<id>` with `403 CROSS_TENANT_FORBIDDEN` + audit log |
| Districts | `GET /api/v1/districts` | Admin + `district.read` | List authorized districts (org/district/branch scoped) |
| Districts | `POST /api/v1/districts` | Admin (org scope) + `district.create` | Create district in authenticated org |
| Districts | `GET /api/v1/districts/<id>` | Admin + `district.read` | View authorized district |
| Districts | `PATCH /api/v1/districts/<id>` | Admin + `district.update` | Edit authorized district |
| Districts | `POST /api/v1/districts/<id>/deactivate` | Admin (org scope) + `district.deactivate` | Deactivate district |
| Districts | `POST /api/v1/districts/<id>/activate` | Admin (org scope) + `district.deactivate` | Reactivate district |
| Branches | `GET /api/v1/branches` | Admin + `branch.read` | List authorized branches (filterable by `district_id`) |
| Branches | `POST /api/v1/branches` | Admin + `branch.create` | Create branch (validates district belongs to same org & active scope) |
| Branches | `GET /api/v1/branches/<id>` | Admin + `branch.read` | View authorized branch |
| Branches | `PATCH /api/v1/branches/<id>` | Admin + `branch.update` | Edit branch / reassign district (validates same org) |
| Branches | `POST /api/v1/branches/<id>/deactivate` | Admin + `branch.deactivate` | Deactivate authorized branch |
| Branches | `POST /api/v1/branches/<id>/activate` | Admin + `branch.deactivate` | Reactivate authorized branch |
| Users | `GET /api/v1/users` | Admin + `user.read` | List users within authorized org/district/branch scope |
| Users | `POST /api/v1/users` | Admin + `user.create` | Create user & branch assignments (enforces role hierarchy & scope) |
| Users | `GET /api/v1/users/<id>` | Admin + `user.read` | View authorized user |
| Users | `PATCH /api/v1/users/<id>` | Admin + `user.update` | Edit authorized user (prevents role escalation & owner demotion) |
| Users | `POST /api/v1/users/<id>/deactivate` | Admin + `user.deactivate` | Deactivate user (blocks self/owner deactivation) |
| Users | `PUT /api/v1/users/<id>/branches` | Admin + `branch_assignment.manage` | Transactionally update employee branch assignments (org & scope validated) |
| RBAC | `GET /api/v1/permissions` | Admin + `permission.read` | List canonical permission catalog |
| RBAC | `GET /api/v1/roles` | Admin + (`permission.read`\|`user.read`\|`user.create`) | List organization roles with current permissions |
| RBAC | `PUT /api/v1/roles/<id>/permissions` | Admin (org scope) + `permission.manage` | Configure org-scoped role permissions (enforces module boundary & owner protection) |
| Dashboard | `GET /api/v1/dashboard/admin` | Admin + `admin.dashboard.read` | Scoped Admin KPIs, branches, recent audit logs |
| Audit | `GET /api/v1/audit-logs` | Admin + `audit.read` | List tenant audit events |
| Accountant | `GET /api/v1/accountant/dashboard` | Accountant + `accountant.dashboard.read` | Assigned organization + authorized branches (Phase 1 read-only) |
| Accountant | `GET /api/v1/accountant/organization` | Accountant + `accountant.org.read` | Assigned organization summary |
| Accountant | `GET /api/v1/accountant/branches` | Accountant + `accountant.branch.read` | List ONLY accountant's assigned branches |
| Accountant | `GET /api/v1/accountant/branches/<id>` | Accountant + `accountant.branch.read` | View assigned branch detail (`403` for unassigned branch) |

---

## 6. Authentication Flow

1. **Registration (`POST /api/v1/auth/register`):** Creates auth identity via `AuthProvider` (`Supabase Auth` in production; `Argon2id` hash in local/test mode), then in a single database transaction creates the organization, 5 default org-scoped roles, `role_permissions`, Company Owner `user_profiles`, trial `subscriptions` row, and `organization.registered` audit log. On DB error, rolls back DB and deletes auth user best-effort.
2. **Login (`POST /api/v1/auth/login`):** Rate-limited. Verifies credentials via `AuthProvider`, checks `user.is_active` and `org.status == 'active'`, resolves verified role, permissions, district, and branch assignments from PostgreSQL, records `auth.login_success` (or `auth.login_failed`), and issues a signed JWT (plus optional `HttpOnly` session cookie + `X-CSRF-Token`).
3. **Request Verification (`authenticate_request`):** Every request resets `g.auth` / `g.rls_context` / `g.rls_bootstrap` in `@app.before_request`, verifies JWT signature/audience/`exp`/`iat`, checks server-side revoked JTIs and `user_profiles.token_revoked_before`, loads verified tenant & branch assignments from PostgreSQL, and immediately binds PostgreSQL RLS session variables (`SET LOCAL ROLE erp_app_user`, `app.current_organization_id`, `app.current_user_id`, `app.current_scope_level`, `app.current_district_id`).
4. **Logout (`POST /api/v1/auth/logout`):** Immediately revokes the token's `jti`, updates `user_profiles.token_revoked_before`, calls Supabase admin `sign_out` best-effort when on Supabase, clears cookies, and writes an `auth.logout` audit event.
5. **Password Reset:** `POST /api/v1/auth/forgot-password` triggers Supabase `reset_password_for_email` (or issues a short-lived single-use `password_reset` token in local/test mode that cannot be used as an API access token); `POST /api/v1/auth/reset-password` hashes the new password and immediately revokes the reset token JTI.
6. **Frontend Protection:** `frontend/src/middleware.ts` gates `/admin/*`, `/accountant/*`, and `/profile/*`; `(app)/layout.tsx` verifies `/api/v1/auth/me` and enforces Admin vs Accountant module route boundaries without flashing unauthorized views.

---

## 7. Admin Permissions

Admin is one of the two main modules (`module = 'admin'`) containing four hierarchical permission levels:

| Role Code | Scope Level | Default Capabilities | Restrictions |
|-----------|-------------|----------------------|--------------|
| `company_owner` | `organization` | Full organization settings, districts CRUD/deactivate, branches CRUD/deactivate, users CRUD/deactivate, branch assignments, configurable role permissions, audit logs | Cannot access Accountant module endpoints; cannot strip core owner permissions |
| `district_manager` | `district` | View org, view assigned district, create/edit/deactivate branches in assigned district, create/edit/assign `branch_manager`/`data_entry_operator`/`accountant` within assigned district | Cannot edit org settings, create districts, touch other districts, manage permissions, or create higher roles |
| `branch_manager` | `branch` | View org & assigned branch(es), view/create/edit/assign `data_entry_operator` users within assigned branch(es) | Cannot create districts/branches, access unassigned branches, manage permissions, or escalate roles |
| `data_entry_operator` | `branch` | View Admin dashboard & assigned branch(es) (Phase 1 read-only operational scope) | Cannot create/modify/deactivate districts, branches, users, assignments, org settings, or permissions |

Permissions are configurable per organization via `PUT /api/v1/roles/<role_id>/permissions`. Changes in Organization A never affect Organization B, and the backend blocks assigning `accountant` permissions to `admin` roles or vice-versa.

---

## 8. Accountant Permissions

Accountant is the second main module (`module = 'accountant'`):
- **Role:** `accountant` (`scope_level = 'branch'`)
- **Permissions:** `accountant.dashboard.read`, `accountant.org.read`, `accountant.branch.read` ONLY.
- **Capabilities in Phase 1:** Secure login, Accountant Dashboard, view assigned organization details (read-only), view authorized assigned branches (read-only), and update own profile (`/profile`).
- **Enforced Restrictions:** All Admin endpoints (`/dashboard/admin`, `/districts`, `/branches`, `/users`, `/roles`, `/permissions`, `/audit-logs`, `/organizations/current`) return `403 MODULE_FORBIDDEN`. Unassigned branches return `403 BRANCH_NOT_AUTHORIZED`. No financial transactions are implemented in Phase 1.

---

## 9. Tenant Isolation Implementation

Defense-in-depth across three independent layers:
1. **PostgreSQL Row Level Security (`002_phase1_rls.sql` + `rls.py`):**
   - `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` on all 10 tables.
   - Dedicated non-superuser role `erp_app_user` (`NOBYPASSRLS`) activated per transaction via SQLAlchemy's `after_begin` hook (`SET LOCAL ROLE erp_app_user`).
   - Fail-closed default: if `app.current_organization_id` is unset, queries return 0 rows and writes fail.
   - Policies enforce tenant isolation (`organization_id = app_current_org_id()`) PLUS district-level and branch-level visibility on `districts` and `branches`.
2. **PostgreSQL Composite Foreign Keys (`001_phase1_schema.sql`):**
   - Cross-organization relationships (e.g., attaching Org A's branch to Org B's district or assigning Org A's user to Org B's branch) are rejected by the database schema itself.
3. **Explicit Backend Application Scoping (`api/*.py` + `rbac.py`):**
   - Even if deployed with a privileged/service-role DB connection that can bypass RLS, every SQLAlchemy query explicitly filters by `organization_id == g.auth.organization_id` and verified `district_id` / `branch_ids` derived exclusively from the authenticated DB profile (never trusting frontend-submitted `organization_id`, `branch_id`, or `role`).

---

## 10. Security Implementation

- **Zero plain-text passwords:** Supabase Auth handles hashing in production; local/test mode uses Argon2id (`$argon2id$...`) and never returns `password_hash` in API payloads.
- **Zero exposed service-role keys:** Static scan verified `SERVICE_ROLE` does not exist anywhere in `frontend/src/`. Frontend Supabase client uses only `NEXT_PUBLIC_SUPABASE_ANON_KEY`.
- **Input validation & mass-assignment defense:** Pydantic `StrictModel` with `extra="forbid"` rejects unexpected fields (e.g., injected `organization_id` or `role_id`) with HTTP `422`.
- **SQL injection protection:** Parameterized SQLAlchemy ORM queries throughout; UUID path/query parameters strictly validated.
- **XSS sanitization:** `sanitize.py` strips `<script>` blocks, HTML tags, and control characters from text inputs.
- **CSRF protection:** `csrf.py` enforces double-submit `X-CSRF-Token` header matching the CSRF cookie plus allowed `Origin` validation on all mutating cookie-authenticated requests.
- **Auth rate limiting:** Sliding-window rate limiter returns `429 RATE_LIMITED` with `Retry-After` on auth endpoints.
- **CORS & Security Headers:** Strict `CORS_ALLOWED_ORIGINS` allowlist; every response includes `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Content-Security-Policy`, and `Cache-Control: no-store` (plus `HSTS` in production).
- **Audit Logging:** Records registration, login success/failure, logout, password reset requests, org/district/branch/user/assignment/permission changes, and blocked cross-tenant access attempts.

---

## 11. Files Created and Modified

*(All files were newly created in this greenfield workspace.)*

- **Root & Deployment:** `.gitignore`, `render.yaml`, `FEED_MILL_ERP_SAAS_MASTER_REPORT.md`
- **Database & RLS:** `database/migrations/001_phase1_schema.sql`, `database/migrations/002_phase1_rls.sql`, `database/migrations/003_seed_permissions.sql`, `database/verify_rls.mjs`
- **Backend Core:** `backend/requirements.txt`, `backend/.env.example`, `backend/wsgi.py`, `backend/app/__init__.py`, `backend/app/config.py`, `backend/app/extensions.py`, `backend/app/models/__init__.py`, `backend/app/models/entities.py`, `backend/app/schemas/__init__.py`, `backend/app/schemas/payloads.py`
- **Backend Security & Services:** `backend/app/security/__init__.py`, `auth_provider.py`, `csrf.py`, `jwt_utils.py`, `rate_limit.py`, `rbac.py`, `rls.py`, `sanitize.py`, `backend/app/services/__init__.py`, `audit_service.py`, `provisioning_service.py`
- **Backend API Blueprints:** `backend/app/api/__init__.py`, `helpers.py`, `health.py`, `auth.py`, `organizations.py`, `districts.py`, `branches.py`, `users.py`, `permissions.py`, `dashboard.py`, `accountant.py`
- **Backend Migrations & Tests:** `backend/migrations/alembic.ini`, `env.py`, `versions/20261203_0001_phase1_foundation.py`; `backend/tests/conftest.py`, `test_auth.py`, `test_organizations.py`, `test_districts_branches.py`, `test_permissions_rbac.py`, `test_tenant_isolation_rls.py`, `test_security.py`
- **Frontend Config & Libs:** `frontend/package.json`, `next.config.ts`, `tsconfig.json`, `postcss.config.mjs`, `vercel.json`, `.env.example`, `src/middleware.ts`, `src/app/globals.css`, `src/app/layout.tsx`, `src/app/page.tsx`, `src/lib/types.ts`, `src/lib/supabase.ts`, `src/lib/api.ts`, `src/lib/auth-context.tsx`
- **Frontend Components & Screens:** `src/components/AppShell.tsx`, `ConfirmDialog.tsx`, `ModalDialog.tsx`, `StatusBadge.tsx`, `ToastProvider.tsx`; `src/app/login/page.tsx`, `register/page.tsx`, `reset-password/page.tsx`, `(app)/layout.tsx`, `(app)/admin/page.tsx`, `(app)/admin/organization/page.tsx`, `(app)/admin/districts/page.tsx`, `(app)/admin/branches/page.tsx`, `(app)/admin/users/page.tsx`, `(app)/admin/permissions/page.tsx`, `(app)/accountant/page.tsx`, `(app)/profile/page.tsx`
- **Local Verification Tooling:** `tools/pglite-server/package.json`, `tools/pglite-server/server.mjs`, `tools/verify_e2e.py`

---

## 12. Tests Executed

1. **Direct PostgreSQL Schema, Composite FK & RLS Verification (`node database/verify_rls.mjs`)** — real PostgreSQL (PGlite WASM).
2. **Backend Pytest Suite (`python -u -m pytest -v --tb=short`)** — 10 comprehensive end-to-end tests running against a live PostgreSQL TCP wire server, real `alembic upgrade head`, and real `SET LOCAL ROLE erp_app_user` RLS policies:
   - `test_auth.py`: valid login, invalid password, unauthenticated requests, expired token, tampered signature token, logout/session invalidation, password reset flow, profile update, auth rate limiting.
   - `test_organizations.py`: org registration, duplicate email rejection, org profile/settings update, cross-org read/write rejection.
   - `test_districts_branches.py`: district create/update/deactivate/activate, cross-org code isolation, branch create/update/reassign/deactivate/activate, cross-org district rejection, inactive district rejection.
   - `test_permissions_rbac.py`: Company Owner, District Manager, Branch Manager, Data Entry Operator, Accountant module isolation, configurable org-scoped role permissions, module boundary violation rejection, owner lockout prevention.
   - `test_tenant_isolation_rls.py`: Org A (District A1, Branch A1/A2) vs Org B (District B1, Branch B1) read/modify/delete/assign isolation + Branch A1 vs Branch A2/B1 isolation + direct SQL `erp_app_user` RLS verification.
   - `test_security.py`: SQL injection attempts, XSS sanitization, payload tampering (`organization_id` injection -> 422), Argon2id password hash verification, security headers, CORS allowlist, cookie-auth CSRF validation, audit log verification.
3. **Frontend Static Secret-Leak Scan** — verified zero `SERVICE_ROLE` references in `frontend/src`.
4. **Full-Stack Live E2E & Responsive Playwright Suite (`python tools/verify_e2e.py`)** — live PostgreSQL + Alembic + live Flask API (`:5000`) + live Next.js production server (`:3000`) tested in headless Chromium across Desktop (`1280×800`), Tablet (`768×1024`), and Mobile (`375×812`).
5. **Blocked / Not Executed Against Live Cloud Credentials:** Live external Supabase Auth cloud API calls (`AUTH_PROVIDER=supabase`) and remote Vercel/Render deployment smoke tests were **not executed** because no external Supabase/Vercel/Render credentials are configured in this workspace.

---

## 13. Actual Test Results

| Suite | Command | Result | Details |
|-------|---------|--------|---------|
| PostgreSQL Schema & RLS | `node database/verify_rls.mjs` | **PASSED (10/10 assertions)** | Verified 10 tables, 22 permissions, composite FK cross-org block, fail-closed RLS, Org A vs B isolation, district & branch RLS isolation |
| Backend Pytest (Live PG + Alembic + RLS) | `python -u -m pytest -v --tb=short` | **PASSED (10/10 tests in 6.80s)** | 0 failures, 0 errors, 0 warnings |
| Frontend Secret Exposure Scan | PowerShell `Select-String SERVICE_ROLE` | **PASSED (Clean)** | `SECRET_SCAN_CLEAN` |
| Full-Stack Live E2E + Responsive | `python tools/verify_e2e.py` | **PASSED (12/12 checks)** | Live Postgres + Flask + Next.js; middleware redirect, org registration, district/branch/user creation, permissions/settings/profile pages, 0px horizontal overflow on Desktop/Tablet/Mobile + mobile drawer, logout, Accountant login & Admin route blocking |
| External Supabase Cloud Auth | N/A (No cloud credentials) | **BLOCKED (External creds absent)** | Implemented in `auth_provider.py` & `jwt_utils.py`, awaiting live Supabase project env vars for cloud verification |

**Bugs Discovered and Fixed During Verification:**
1. **`alembic.ini` logger `qualname` missing:** Fixed missing `qualname` keys and `path_separator = os`.
2. **Alembic `exec_driver_sql` + `psycopg2` `%I` interpolation crash:** Switched `20261203_0001_phase1_foundation.py` to execute raw multi-statement DDL through `driver_connection.cursor().execute(sql)`.
3. **Critical Auth Context Persistence Bug (`rbac.py` / `app/__init__.py`):** Running multi-tenant tests revealed that `require_permission` reused `g.auth` if already set on a shared request context (e.g., under `pytest-flask`), which leaked Organization A's `AuthContext` into a subsequent Organization B request. Fixed by resetting `g.auth`, `g.rls_context`, and `g.rls_bootstrap` in `@app.before_request` AND binding `g._auth_request_id` to `id(request._get_current_object())`, plus building `AuthContext` before `db.session.rollback()` in `authenticate_request()`.
4. **Module Layout Flash on Unauthorized Direct URL:** Updated `frontend/src/app/(app)/layout.tsx` to return `null` immediately during client-side redirect if an Accountant visits `/admin/*` or an Admin visits `/accountant/*` (while backend independently enforces `403`).

---

## 14. Build Results

- **TypeScript Typecheck (`npm.cmd run typecheck`):** PASSED (0 errors).
- **Next.js Production Build (`npm.cmd run build`):** PASSED (`Next.js 15.5.29`, 15/15 routes compiled, Middleware `34.3 kB`, shared first-load JS `103 kB`).
- **Alembic Database Migration (`alembic upgrade head`):** PASSED (`-> 20261203_0001` cleanly applied against live PostgreSQL).
- **Flask Backend Startup:** PASSED (`/api/v1/health` returned HTTP `200`, `{"database": "connected", "status": "ok"}`).

---

## 15. Known Bugs

- **No open critical, high, or medium bugs** remain in the verified Phase 1 codebase.
- **Minor UX/Operational Note:** In local dev without Supabase (`AUTH_PROVIDER=local_jwt`), password reset tokens are only surfaced in API responses when `TESTING=True` (production/non-test local dev intentionally suppresses the token to prevent email enumeration; production relies on Supabase Auth recovery emails).

---

## 16. Remaining Work

Before production cloud cutover (external infrastructure setup, outside local workspace):
1. Provision a live **Supabase** project, apply `alembic upgrade head` (or execute `database/migrations/001`–`003`), and run a smoke test with `AUTH_PROVIDER=supabase`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_JWT_SECRET`.
2. Configure **Render** (`render.yaml`) and **Vercel** (`frontend/vercel.json`) environment variables (`NEXT_PUBLIC_API_BASE_URL`, `CORS_ALLOWED_ORIGINS`, `COOKIE_SECURE=true`, strong 64-byte `JWT_SECRET_KEY`).
3. Replace the in-memory `SlidingWindowRateLimiter` and `RevokedTokenStore` with Redis when scaling Flask beyond a single worker/instance (note: `user_profiles.token_revoked_before` is already persisted in PostgreSQL across restarts/workers).
4. Optional: Initialize a Git repository and add CI workflows running `verify_rls.mjs`, `pytest`, and `npm run build` on pull requests.

---

## 17. Phase 2 Readiness Assessment

**Assessment: READY FOR PHASE 2** (conditional on completing the one-time live Supabase Auth credential smoke test before production deployment).

**Rationale:**
- All 10 foundation PostgreSQL tables, composite cross-tenant foreign keys, indexes, triggers, and `FORCE ROW LEVEL SECURITY` policies are implemented and verified on real PostgreSQL.
- Organization isolation, District & Branch management, configurable 5-role RBAC across the exact two modules (Admin & Accountant), backend enforcement, security hardening, and all 10 responsive frontend screens are implemented and verified end-to-end.
- No Phase 2 features (financial transactions, inventory movements, production formulas) were prematurely introduced, keeping the Phase 1 boundary clean and maintainable.

---
---

# PART II — PHASE 2: COMPLETE INVENTORY MANAGEMENT SYSTEM

**Date:** 2026-12-04
**Scope:** Raw Materials, Finished Feed Products, KG ↔ Bag Packaging Conversion, Multi-Branch Warehouses, Opening Stock, Stock In/Out, Controlled Adjustments & Reversals, Branch-to-Branch Stock Transfers, Immutable Stock Ledger, Inventory Reports, Low Stock Alerts, RBAC & RLS Enforcement.
**Non-Scope Preserved:** No production/manufacturing formulas or full accounting/P&L transactions were added; all Phase 1 tables, routes, and security guarantees remain intact.

---

## 18. Phase 2 Database Schema Changes & New Tables

Phase 2 extends the PostgreSQL schema via 3 SQL migrations (`database/migrations/004_phase2_inventory_schema.sql`, `005_phase2_inventory_rls.sql`, `006_phase2_seed_inventory_permissions.sql`) wrapped in Alembic revision `20261204_0002` (`backend/migrations/versions/20261204_0002_phase2_inventory.py`, depending on `20261203_0001`).

**Total database tables:** 23 (10 Phase 1 + 13 Phase 2).
All quantity columns use `NUMERIC(18, 4)` (exact decimal arithmetic; zero IEEE-754 float drift). Every tenant-owned table includes `organization_id`, UUID primary keys, `created_at` / `updated_at` triggers, and composite foreign keys (`(organization_id, id)` and `(organization_id, branch_id)`) that make cross-organization and cross-branch references structurally impossible at the database level.

| # | Table | Scope | Key Relationships & Uniqueness Constraints |
|---|-------|-------|--------------------------------------------|
| 11 | `product_categories` | Org | `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, code)`, `product_type IN ('raw_material', 'finished_product')` |
| 12 | `product_units` | Org | `UNIQUE (organization_id, code)`; default `KG` & `BAG` seeded on organization provisioning |
| 13 | `inventory_products` | Org | Composite FK to `product_categories(organization_id, id)`; `UNIQUE (organization_id, sku)` + `UNIQUE (organization_id, id)`; stores `default_unit_code`, `default_bag_weight_kg`, `min_stock_kg`, `max_stock_kg`, `reorder_level_kg`, `allow_loose_kg` |
| 14 | `product_packaging` | Org | Composite FK to `inventory_products(organization_id, id)`; `UNIQUE (organization_id, product_id, kg_per_bag)` (supports multiple bag weights per SKU, e.g., 25 KG, 40 KG, 50 KG) |
| 15 | `warehouses` | Org + Branch | Composite FK to `branches(organization_id, id)`; `UNIQUE (organization_id, branch_id, code)` + `UNIQUE (organization_id, id)` + `UNIQUE (organization_id, branch_id, id)`; `warehouse_type IN ('raw_material', 'finished_feed', 'packaging', 'general', 'quarantine')` |
| 16 | `inventory_balances` | Org + Branch + Warehouse | Composite FKs to `warehouses(organization_id, branch_id, id)` and `inventory_products(organization_id, id)`; `UNIQUE (organization_id, warehouse_id, product_id)` (prevents duplicate balance rows); stores `available_kg`, `reserved_kg`, `in_transit_out_kg`, `physical_bag_count`, `loose_kg`, `weighted_avg_cost_per_kg` |
| 17 | `stock_transactions` | Org + Branch + Warehouse | Immutable stock ledger header; `UNIQUE (organization_id, id)` and partial `UNIQUE (organization_id, idempotency_key)` (duplicate submission protection); tracks `transaction_type`, `status ('draft','posted','reversed')`, `reference_number`, `supplier_reference`, `transfer_id`, `adjustment_id`, `reversal_of_id` |
| 18 | `stock_transaction_items` | Org + Branch + Warehouse | Immutable stock ledger line items; stores `input_unit`, `input_quantity`, `packaging_id`, **`packaging_label_snapshot`**, **`kg_per_bag_snapshot`**, `bag_quantity`, `signed_quantity_kg`, `running_balance_kg`, `unit_cost_per_kg`, `total_cost` |
| 19 | `stock_opening_balances` | Org + Branch + Warehouse | `UNIQUE (organization_id, warehouse_id, product_id)` (strictly enforces one opening stock entry per product per warehouse); linked to immutable ledger `transaction_id` |
| 20 | `stock_adjustments` | Org + Branch + Warehouse | Controlled increase/decrease adjustments; `reason IN ('counting_difference','damaged_goods','spoilage','moisture_loss','shrinkage','audit_correction','other')`, `status IN ('pending_approval','posted','reversed','rejected')`, tracks `previous_stock_kg`, `adjustment_kg`, `new_stock_kg`, `approved_by`, `reversed_by`, `reversal_transaction_id` |
| 21 | `stock_transfers` | Org + Source Branch + Dest Branch | Same-org composite FKs to both source & destination branches and warehouses (`CHECK (source_warehouse_id <> destination_warehouse_id)`); `status IN ('draft','in_transit','partially_received','received','cancelled')`, timestamps for dispatch, receipt, and cancellation |
| 22 | `stock_transfer_items` | Org | Line items per transfer; tracks `requested_kg`, `dispatched_kg`, `received_kg`, `damaged_kg`, `shortage_kg`, packaging snapshot (`kg_per_bag_snapshot`, `bag_quantity`), `CHECK (received_kg + damaged_kg + shortage_kg <= dispatched_kg)` |
| 23 | `inventory_alerts` | Org + Branch + Warehouse | Partial `UNIQUE (organization_id, warehouse_id, product_id, alert_type) WHERE status IN ('active','acknowledged')` prevents duplicate active alerts; supports `low_stock`, `out_of_stock`, `overstock` with acknowledge and automatic resolution when stock recovers |

---

## 19. Inventory Calculations & Ledger Reconciliation Formula

- **Authoritative Unit of Storage:** Every stock balance and movement is stored in **Kilograms (`NUMERIC(18, 4)`)**.
- **Exact Ledger Reconciliation Formula:**
  $$\text{Balance}_{\text{available\_kg}}(w, p) = \sum_{i \in \text{PostedLedger}(w, p)} \text{signed\_quantity\_kg}_i$$
  Specifically:
  $$\text{Opening Stock} + \text{Stock In} - \text{Stock Out} + \text{Adjustments (incl. Reversals)} - \text{Transfers Out} + \text{Transfers In} + \text{Transfer Cancel Returns} = \text{inventory\_balances.available\_kg}$$
- **Row-Level Concurrency Control:** Every balance mutation locks the target `inventory_balances` row using PostgreSQL `SELECT ... FOR UPDATE` inside a single database transaction (using a `SAVEPOINT` on first-time balance creation to safely handle concurrent inserts).
- **Negative Stock Protection:** By default (`organization.settings.allow_negative_inventory = false`), any stock issue, decrease adjustment, or transfer dispatch that would drop `available_kg` below `0` raises `400 INSUFFICIENT_STOCK` and rolls back the entire multi-line transaction atomically.
- **Verified-Cost-Only Weighted Average Cost (WAC):**
  - Stock valuation reports **never invent or estimate costs**.
  - When a verified `unit_cost_per_kg` is supplied on Opening Stock or Stock In, `weighted_avg_cost_per_kg` is updated using:
    $$\text{WAC}_{\text{new}} = \frac{(\text{Old KG} \times \text{Old WAC}) + (\text{In KG} \times \text{Unit Cost})}{\text{Old KG} + \text{In KG}}$$
  - Items with no recorded purchase/opening unit cost report `cost_verified = false` and `total_value = null` (`Unverified`).
- **Live Reconciliation Endpoint:** `GET /api/v1/inventory/reconcile` verifies every authorized `(warehouse_id, product_id)` pair against the sum of all posted `stock_transaction_items.signed_quantity_kg` and reports `reconciled: true` or exact discrepancies.

---

## 20. KG & Bag Conversion Rules and Packaging Configuration

- **Multi-Size Packaging Per Product:** Each raw material or finished feed SKU can define multiple active bag packaging weights in `product_packaging` (e.g., `25 KG Bag`, `40 KG Bag`, `50 KG Bag`) with one default packaging.
- **Deterministic Decimal Conversion (`inventory_service.convert_quantity`):**
  - **BAG → KG:** `total_kg = quantize_4dp(bag_quantity × kg_per_bag)` (e.g., `100 bags × 50 KG = 5,000.0000 KG`; `10 bags × 25 KG = 250.0000 KG`).
  - **KG → BAG Display:**
    - Physical bags tracked (`physical_bag_count`) increment/decrement on bagged movements, while loose KG movements adjust `loose_kg` separately (so `25 KG` bags and `50 KG` bags and loose KG never silently corrupt each other).
    - Reference equivalent bags (`equivalent_default_bags`) are computed dynamically from `available_kg / default_bag_weight_kg` for dashboard and report summaries.
- **Historical Packaging Immutability:** Every `stock_transaction_items`, `stock_opening_balances`, `stock_adjustments`, and `stock_transfer_items` row snapshots `packaging_label_snapshot` and `kg_per_bag_snapshot` at transaction time. Editing or deactivating a product's packaging weight later **never** alters historical ledger quantities.
- **Validation:** Zero or negative quantities, `BAG` transactions on products without active packaging, mismatched packaging IDs, and loose `KG` transactions on products with `allow_loose_kg = false` are rejected with HTTP `400`.

---

## 21. Warehouse Architecture & Stock Transaction Lifecycles

### Warehouse Architecture
- Each warehouse belongs strictly to one `(organization_id, branch_id)` via composite FK.
- Supports 5 feed mill warehouse types: `raw_material`, `finished_feed`, `packaging`, `general`, `quarantine`.
- Warehouse capacity (`capacity_kg`), active/inactive toggle, and branch-scoped write access are enforced in both Flask and PostgreSQL RLS.

### Stock Transaction Lifecycle
1. **Opening Stock (`POST /api/v1/inventory/opening-stock`):** One-time immutable opening entry per `(warehouse_id, product_id)` (`409 OPENING_STOCK_EXISTS` on duplicate). Posts an `opening_stock` ledger transaction, updates balance/WAC, and syncs alerts.
2. **Stock In (`POST /api/v1/inventory/stock-in` & `POST .../stock-in/<id>/post`):** Supports `draft` (does not alter balances) or immediate `posted`; idempotency key deduplication (`409 DUPLICATE_IDEMPOTENCY_KEY`); double-posting blocked (`409 ALREADY_POSTED`).
3. **Stock Out (`POST /api/v1/inventory/stock-out` & `POST .../stock-out/<id>/post`):** Supports `draft` or `posted`; enforces row-locked availability check and negative-stock guard.
4. **Controlled Stock Adjustments (`POST /api/v1/inventory/adjustments`, `.../approve`, `.../reverse`):**
   - Requires mandatory reason category; supports immediate posting or `pending_approval` → manager approval workflow.
   - Posted adjustments and posted stock transactions **cannot be deleted** (`DELETE` returns `405 TRANSACTION_IMMUTABLE` / `405 ADJUSTMENT_IMMUTABLE`).
   - Corrections must be performed via `POST /api/v1/inventory/adjustments/<id>/reverse`, which posts a compensating ledger entry (`adjustment_reversal`) and marks the adjustment `reversed` (double reversal returns `409`).

### Branch-to-Branch Stock Transfer Lifecycle
1. **`draft` (`POST /api/v1/inventory/transfers`):** Validates both source and destination warehouses belong to the same organization (`source != destination`) and the creator is authorized on the source branch. No stock moves yet.
2. **`in_transit` (`POST /api/v1/inventory/transfers/<id>/dispatch`):** Locks source balance, deducts `available_kg`, increments `in_transit_out_kg`, and posts an immutable `transfer_out` ledger entry.
3. **`partially_received` / `received` (`POST /api/v1/inventory/transfers/<id>/receive`):** Authorized by the destination branch; records `received_kg`, optional `damaged_kg`, and optional `shortage_kg` (`received + damaged + shortage <= remaining`). Posts `transfer_in` into destination warehouse, clears `in_transit_out_kg` on the source warehouse via `SECURITY DEFINER` function `fn_clear_source_in_transit`, and records damage/shortage audit metadata.
4. **`cancelled` (`POST /api/v1/inventory/transfers/<id>/cancel`):** Cancels a `draft` transfer cleanly, or if `in_transit` / `partially_received` (with unreceived balance), posts an immutable `transfer_cancel_return` back to the source warehouse and clears remaining `in_transit_out_kg`.

---

## 22. Phase 2 REST API Endpoints

All endpoints require valid authenticated JWT, enforce PostgreSQL RLS session context, derive `organization_id` exclusively from verified auth context, and validate JSON payloads via strict `extra="forbid"` Pydantic schemas.

| Area | Endpoints |
|------|-----------|
| **Categories** | `GET/POST /api/v1/inventory/categories`, `PATCH /api/v1/inventory/categories/<id>` |
| **Units & Packaging** | `GET/POST /api/v1/inventory/units`, `POST /api/v1/inventory/products/<id>/packagings`, `PATCH /api/v1/inventory/packagings/<id>`, `POST /api/v1/inventory/convert` |
| **Products (Raw & Finished)** | `GET/POST /api/v1/inventory/products`, `GET/PATCH /api/v1/inventory/products/<id>`, `POST /api/v1/inventory/products/<id>/(activate\|deactivate)` |
| **Warehouses** | `GET/POST /api/v1/inventory/warehouses`, `GET/PATCH /api/v1/inventory/warehouses/<id>`, `POST /api/v1/inventory/warehouses/<id>/(activate\|deactivate)` |
| **Balances & Reconcile** | `GET /api/v1/inventory/balances`, `GET /api/v1/inventory/reconcile` |
| **Opening Stock** | `GET/POST /api/v1/inventory/opening-stock` |
| **Stock In / Out** | `GET/POST /api/v1/inventory/stock-in`, `POST /api/v1/inventory/stock-in/<id>/post`, `GET/POST /api/v1/inventory/stock-out`, `POST /api/v1/inventory/stock-out/<id>/post`, `DELETE /api/v1/inventory/transactions/<id>` (`405` immutable guard) |
| **Stock Adjustments** | `GET/POST /api/v1/inventory/adjustments`, `POST /api/v1/inventory/adjustments/<id>/approve`, `POST /api/v1/inventory/adjustments/<id>/reverse`, `DELETE /api/v1/inventory/adjustments/<id>` (`405` immutable guard) |
| **Stock Transfers** | `GET/POST /api/v1/inventory/transfers`, `GET /api/v1/inventory/transfers/<id>`, `POST /api/v1/inventory/transfers/<id>/(dispatch\|receive\|cancel)` |
| **Ledger & Alerts** | `GET /api/v1/inventory/ledger`, `GET /api/v1/inventory/alerts`, `POST /api/v1/inventory/alerts/<id>/acknowledge` |
| **Inventory Reports (10)** | `GET /api/v1/inventory/reports/summary`, `.../stock-by-branch`, `.../stock-by-warehouse`, `.../raw-materials`, `.../finished-products`, `.../low-stock`, `.../movements`, `.../adjustments`, `.../transfers`, `.../valuation` |
| **Accountant Read-Only** | `GET /api/v1/accountant/inventory` (requires explicit `accountant.inventory.view` grant; strictly read-only, scoped to assigned branches) |

---

## 23. Permission Changes & RLS Policies

### Canonical Permissions Added (+14 → 36 Total)
`inventory.view`, `inventory.manage_products`, `inventory.manage_warehouses`, `inventory.opening_stock`, `inventory.stock_in`, `inventory.stock_out`, `inventory.adjust_request`, `inventory.adjust_approve`, `inventory.adjust_reverse`, `inventory.transfer_create`, `inventory.transfer_dispatch`, `inventory.transfer_receive`, `inventory.reports_view`, and `accountant.inventory.view`.

- **Company Owner:** Full org-wide inventory permissions.
- **District Manager:** Full inventory operations scoped strictly to their assigned district's branches.
- **Branch Manager:** Warehouse/stock/adjustment/transfer operations scoped strictly to their assigned branches.
- **Data Entry Operator:** Scoped to `inventory.view`, `inventory.stock_in`, `inventory.stock_out`, `inventory.transfer_create` on assigned branches only (blocked from product master edits, warehouse management, adjustments, approvals, and transfers dispatch/receive).
- **Accountant:** **Zero** inventory permissions by default (`403` on all `/api/v1/inventory/*` and `/api/v1/accountant/inventory`). When an Admin explicitly grants `accountant.inventory.view`, the Accountant gains read-only visibility via `/api/v1/accountant/inventory` scoped to assigned branches — and still holds zero write privileges.

### PostgreSQL RLS Policies (`005_phase2_inventory_rls.sql`)
- `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` applied to all 13 Phase 2 tables.
- Org-scoped catalog tables (`product_categories`, `product_units`, `inventory_products`, `product_packaging`, `stock_transfer_items`) enforce `organization_id = app_current_org_id()`.
- Branch-scoped inventory tables (`inventory_balances`, `stock_transactions`, `stock_transaction_items`, `stock_opening_balances`, `stock_adjustments`, `inventory_alerts`) enforce `app_branch_authorized(organization_id, branch_id)` on all operations.
- `warehouses` allows same-org `SELECT` (enabling cross-branch transfer destination selection) while enforcing `app_branch_authorized(organization_id, branch_id)` on `INSERT`, `UPDATE`, and `DELETE`.
- `stock_transfers` allows access when the user is authorized on either `source_branch_id` or `destination_branch_id` within `app_current_org_id()`.
- `fn_clear_source_in_transit(p_org_id, p_source_warehouse_id, p_product_id, p_cleared_kg)` (`SECURITY DEFINER`) explicitly checks `p_org_id = app_current_org_id()` so a destination branch manager confirming a receipt can clear `in_transit_out_kg` on the source warehouse without weakening branch RLS on `inventory_balances`.

---

## 24. Phase 2 Frontend ERP Inventory Screens (14 Screens)

All 14 inventory routes were built in Next.js 15 + TypeScript + Tailwind CSS under `/admin/inventory/*`, permission-gated in `AppShell.tsx` (grouped under **Inventory Catalog**, **Stock Operations**, and **Tracking & Reports**), using native `<dialog>` confirmation/form modals, live KG ↔ Bag calculation banners, container-query responsive tables (`.erp-table-wrapper`), and accessible toasts:

1. `/admin/inventory` — Inventory Dashboard (KPI cards, low-stock banner, live branch/warehouse stock balances in KG, physical bags, and loose KG)
2. `/admin/inventory/raw-materials` — Raw Materials Catalog (search, category filter, SKU auto-gen, packaging modal, activate/deactivate)
3. `/admin/inventory/finished-products` — Finished Feed Products Catalog (feed type, multi-bag packaging e.g. 25/40/50 KG, thresholds)
4. `/admin/inventory/categories` — Product Categories Management (Raw Material & Finished Product)
5. `/admin/inventory/units-packaging` — Units, Packaging Directory & Live Backend KG ↔ Bag Conversion Calculator
6. `/admin/inventory/warehouses` — Warehouse Management (branch assignment, type, capacity, status)
7. `/admin/inventory/opening-stock` — Opening Stock Entry (live KG preview, confirmation modal, immutable history)
8. `/admin/inventory/stock-in` — Stock In Receipts (KG or Bag packaging, optional verified unit cost, draft & post workflow)
9. `/admin/inventory/stock-out` — Stock Out Issues (live warehouse availability banner, negative-stock protection, draft & post workflow)
10. `/admin/inventory/adjustments` — Controlled Stock Adjustments (reason dropdown, immediate or approval workflow, approve & reverse actions)
11. `/admin/inventory/transfers` — Branch-to-Branch Stock Transfers (create draft, dispatch, partial/full receipt with damaged & shortage inputs, cancel return)
12. `/admin/inventory/ledger` — Immutable Stock Ledger (multi-filter by branch, warehouse, product, type, date range, search; running balance KG)
13. `/admin/inventory/reports` — Inventory Reports Suite (10 report tabs + live `Ledger Reconciled` verification badge)
14. `/admin/inventory/alerts` — Low Stock Alerts Center (status filter, severity badges, acknowledge workflow)

---

## 25. Phase 2 & Regression Tests Executed — Actual Results

All suites below were executed sequentially against real PostgreSQL (PGlite WASM wire server) + Alembic migrations (`20261203_0001` → `20261204_0002`) + real Flask REST API + real Next.js production build:

| Suite | Command | Result | Details |
|-------|---------|--------|---------|
| **PostgreSQL Schema & RLS (Phase 1 + 2)** | `node --liftoff-only database/verify_rls.mjs` | **PASSED (12/12 assertions)** | Verified all 6 SQL migrations (`001`–`006`), exact 23 tables, 36 canonical permissions, composite FK cross-org & cross-branch rejection, fail-closed RLS, Org A vs B inventory isolation, and Branch A1 vs A2 inventory RLS isolation |
| **Full Backend Pytest Suite (Phase 1 + 2)** | `python -u -m pytest -v --tb=short` (in `backend/`) | **PASSED (15/15 tests in 9.73s)** | **10/10 Phase 1 regression tests PASSED** + **5/5 Phase 2 inventory suites PASSED** (`test_inventory_products_units.py`, `test_inventory_stock_ops.py`, `test_inventory_transfers.py`, `test_inventory_tenant_security.py`, `test_inventory_ledger_reports.py`); 0 failures, 0 errors, 0 warnings |
| **Frontend TypeScript Typecheck** | `npm.cmd run typecheck` (in `frontend/`) | **PASSED (0 errors)** | Clean `tsc --noEmit` across all Phase 1 + Phase 2 pages and components |
| **Frontend Production Build** | `npm.cmd run build` (in `frontend/`) | **PASSED (29/29 routes)** | `Next.js 15.5.29` compiled in `9.3s`, ESLint clean, all 14 inventory routes + all Phase 1 routes + middleware (`34.3 kB`) built cleanly |
| **Frontend Secret Exposure Scan** | PowerShell `Select-String` on `frontend/src` | **PASSED (0 leaks)** | Zero references to `SERVICE_ROLE`, `SUPABASE_JWT_SECRET`, `DATABASE_URL`, or `SECRET_KEY` |
| **Full-Stack Playwright E2E & Responsive** | `python -u tools/verify_e2e.py` | **PASSED (100% checks green)** | Verified live Postgres + Alembic + Flask + Next.js: all Phase 1 flows + Phase 2 categories, raw material, finished feed (25/40/50 KG), multi-branch warehouses, opening stock (`10 × 50 KG = 500 KG`), stock in (`+500 KG`), stock out (`-600 KG`), UI negative-stock rejection (`999 KG` blocked), Dashboard (`400 KG`), Ledger, `Ledger Reconciled` Reports, Low Stock Alert trigger, 0px horizontal overflow across Desktop (`1280×800`), Tablet (`768×1024`), Mobile (`375×812`) + mobile drawer, and Accountant Admin + Inventory route isolation |
| **External Supabase Cloud Auth / Live Deploy** | N/A (No cloud credentials in workspace) | **NOT EXECUTED (External creds absent)** | Same external cloud prerequisite as Phase 1; local verification ran on real PostgreSQL + `AUTH_PROVIDER=local_jwt` |

---

## 26. Bugs Discovered & Fixed During Phase 2 Verification

1. **Out-of-Scope Branch Manager Status Code (`backend/app/services/inventory_service.py`):**
   - **Finding:** During `test_inventory_tenant_security.py`, when Branch A1 Manager attempted `POST /api/v1/inventory/stock-out` against Branch A2's warehouse (`wha2`), PostgreSQL RLS on `branches` hid `ba2`, causing `ensure_branch_authorized()` to return `404 BRANCH_NOT_FOUND` instead of an explicit `403 BRANCH_SCOPE_FORBIDDEN`.
   - **Fix:** Added an explicit `if ctx.scope_level == "branch" and branch_id not in ctx.branch_ids: raise InventoryError("BRANCH_SCOPE_FORBIDDEN", ..., 403)` guard inside `ensure_branch_authorized()` while preserving `404` for cross-organization warehouses (checked first via same-org warehouse lookup). Re-ran full 15-test pytest suite → **15/15 PASSED**.
2. **Orphaned Windows Child Node Process in E2E Runner (`tools/verify_e2e.py`):**
   - **Finding:** `npm.cmd run start` spawns a child `node.exe` process under Windows `cmd.exe`, so `proc.terminate()` did not terminate the child Next.js process after earlier runs, leaving port `3000` occupied.
   - **Fix:** Updated `tools/verify_e2e.py` `finally` cleanup to invoke `taskkill /F /T /PID <pid>` on Windows so full process trees tear down cleanly on exit. Re-ran `verify_e2e.py` → **ALL CHECKS PASSED**.

---

## 27. Known Bugs, Remaining Limitations & Phase 3 Readiness

- **Open Bugs:** Zero open critical, high, or medium bugs in verified Phase 1 or Phase 2 code.
- **Known Limitations:**
  1. **External Cloud Verification Pending:** Live cloud Supabase Auth (`AUTH_PROVIDER=supabase`), Render, and Vercel deployments were not executed because no external cloud credentials exist in the local workspace.
  2. **Multi-Worker Rate Limiting:** The in-memory `SlidingWindowRateLimiter` should be backed by Redis when scaling Flask beyond a single worker instance.
  3. **Valuation Cost Coverage:** Stock Valuation intentionally marks products without recorded purchase/opening costs as `Unverified` (`total_value = null`) rather than estimating costs. Full supplier purchase invoicing and accounting GL posting belong to future phases.
  4. **Playwright E2E Console Note:** The single logged Chromium `400 (BAD REQUEST)` resource entry during `verify_e2e.py` corresponds directly to the intentional negative-stock over-issue rejection test (`999 KG > 400 KG`); zero JavaScript runtime errors, page errors, or `5xx` errors occurred.

### Phase 3 Readiness Assessment
**Assessment: READY FOR PHASE 3** (conditional on completing the one-time cloud Supabase/Render/Vercel cutover smoke test prior to production launch).

- All 23 PostgreSQL tables, composite same-org & same-branch foreign keys, `FORCE ROW LEVEL SECURITY` policies, and Alembic migrations (`0001` → `0002`) are verified cleanly.
- All 15 backend tests (10 Phase 1 regression + 5 Phase 2 inventory suites), frontend typecheck, 29-route Next.js production build, secret scan, and full-stack Playwright E2E + responsive checks passed with 100% reconciliation accuracy.
- Phase 2 strictly honors scope boundaries — ready for Phase 3 (Feed Production / Formulation / Batch Manufacturing) or Purchasing/Accounting extensions without schema refactoring.

---
---

# PART III — PHASE 3: PRODUCTION & MANUFACTURING MANAGEMENT SYSTEM

**Date:** 2026-12-04
**Scope:** Feed Formulas / Bill of Materials (BOM) with Versioning & Snapshots, Production Planning & Live Raw Material Requirements, Production Batches, Controlled Material Issue / Consumption / Returns / Reversals integrated directly with Phase 2 Inventory, Finished Feed Output Receipt (Bags + Loose KG + Rejected), Wastage & Variance Tracking, Quality Control (QC) Inspection & Release Gate, Verified Production Cost Tracking, 11 Production Reports + Secure CSV Export, Database-Backed Dashboard, and 16 Responsive Frontend Screens.
**Non-Scope Preserved:** No Phase 4 features (full accounting/GL/P&L, sales/purchasing invoicing) were introduced; all Phase 1 and Phase 2 tables, routes, and security boundaries remain intact.

---

## 28. Phase 3 Database Schema & Alembic Migration

Phase 3 extends the PostgreSQL schema via 3 SQL migrations (`database/migrations/007_phase3_production_schema.sql`, `008_phase3_production_rls.sql`, `009_phase3_seed_production_permissions.sql`) wrapped in Alembic revision `20261204_0003` (`backend/migrations/versions/20261204_0003_phase3_production.py`, depending on `20261204_0002`, with full rollback `downgrade()`).

**Total database tables:** 36 (10 Phase 1 + 13 Phase 2 + 13 Phase 3). Zero duplicated inventory balance tables. All quantities and costs use PostgreSQL `NUMERIC(18, 4)`.

| # | Table | Scope | Key Constraints & Role |
|---|-------|-------|------------------------|
| 24 | `production_formulas` | Org | Versioned BOM header (`UNIQUE (organization_id, formula_code, version_number)`), `status IN ('draft','active','archived')`, `acceptable_variance_pct`, `requires_qc` |
| 25 | `production_formula_items` | Org | Raw material BOM lines (`UNIQUE (organization_id, formula_id, raw_material_id)`), `quantity_kg`, `percentage`, `wastage_allowance_pct` |
| 26 | `production_plans` | Org + Branch + Warehouse | Production plan header with immutable `formula_snapshot_json`, `priority`, `scheduled_date`, `status IN ('planned','approved','in_progress','completed','cancelled')`; never deducts/reserves stock on creation |
| 27 | `production_plan_items` | Org + Branch | Computed raw material requirement lines per plan (`required_kg`, `wastage_allowance_kg`, `total_required_kg`) |
| 28 | `production_batches` | Org + Branch + Warehouse | Unique `batch_number` per org, partial unique `idempotency_key`, immutable `formula_snapshot_json`, `status IN ('draft','approved','in_progress','paused','completed','cancelled')`, `requires_qc`, `qc_status`, `variance_flagged`, operator & supervisor tracking |
| 29 | `production_material_issues` | Org + Branch + Warehouse | Links batch material `issue`, `additional_issue`, and `return` directly to Phase 2 `stock_transactions(organization_id, id)` with idempotency key and immutable reversal tracking |
| 30 | `production_material_issue_items` | Org + Branch + Warehouse | Line items with packaging snapshot, `actual_consumed_kg`, and verified WAC snapshot (`unit_cost_per_kg_snapshot`, `total_cost_snapshot`) — never invented |
| 31 | `production_outputs` | Org + Branch + Warehouse | Finished feed receipts tracking physical `bag_quantity`, `packaging_label_snapshot`, `loose_kg`, `good_quantity_kg`, `rejected_quantity_kg`, `is_partial`, linked to Phase 2 `stock_transactions` |
| 32 | `production_wastage` | Org + Branch | Stage-tagged wastage (`raw_material`, `processing`, `packaging`, `output_reject`) linked to batch & product |
| 33 | `production_quality_parameters` | Org | Configurable QC parameter specs (`min_value`, `max_value`, `unit`, `is_mandatory`) per finished feed product |
| 34 | `production_quality_checks` | Org + Branch | Multi-round QC inspections (`inspection_round`, `status IN ('pending','passed','failed')`, `moisture_pct`, `protein_pct`, `fat_pct`, `fiber_pct`, `custom_parameters_json`, `attachments_json`, `inspector_id`, `approved_by`) |
| 35 | `production_cost_records` | Org + Branch | Separates `material_estimated`, `material_actual`, and additional direct expenses (`labor`, `electricity`, `packaging_expense`, `overhead`, `other`) with `is_verified_cost` and `is_estimated` flags |
| 36 | `production_audit_logs` | Org + Branch | Immutable manufacturing event trail per batch/entity (mirrored into Phase 1 `audit_logs`) |

**Phase 2 `stock_transactions` Extension:**
- Extended `transaction_type` CHECK constraint to include `production_issue`, `production_return`, `production_output`, and `production_reversal`.
- Added nullable `source_batch_id` column with composite FK `(organization_id, source_batch_id) REFERENCES production_batches(organization_id, id) ON DELETE RESTRICT` so every manufacturing movement reconciles inside Phase 2's stock ledger (`GET /api/v1/inventory/reconcile`).

---

## 29. Formula, Planning, Batch, Inventory, QC & Cost Guarantees

- **Formulas & Snapshots:** Enforces sum of ingredient percentages = `100%` (±0.05% rounding tolerance), batch size = sum of ingredient KG, active finished product & raw material validation, and immutable active formulas (editing an active formula requires creating a new version `v2`, `v3`, etc.). Every plan and batch captures an immutable `formula_snapshot_json` so future formula edits never alter historical batches.
- **Inventory Synchronization (Zero Duplication):**
  - Material requirement previews and plans query live Phase 2 `inventory_balances` directly.
  - Material issues, additional issues, returns, reversals, and finished goods outputs execute strictly through Phase 2's `convert_quantity()`, `lock_or_create_balance()` (`SELECT ... FOR UPDATE`), and `apply_stock_movement()`.
  - Atomic rollback prevents partial deductions when any line fails `INSUFFICIENT_STOCK`.
  - Posted material movements cannot be deleted (`DELETE` returns `405 MOVEMENT_IMMUTABLE`); corrections post a compensating `production_reversal` transaction.
  - Finished output tracks physical bags (`BAG` packaging) and bulk `loose_kg` independently, plus logs `rejected_quantity_kg` into `production_wastage` without adding rejected goods to sellable stock.
- **Wastage, Yield & Variance:** Computes ingredient-wise planned vs actual variance, output variance, yield % (`actual_output_kg / net_material_input_kg × 100`), and efficiency % (`actual_output_kg / planned_quantity_kg × 100`), automatically flagging `variance_flagged = true` when any variance exceeds `acceptable_variance_pct` without modifying formula quantities.
- **Quality Control Gate:** Batches with `requires_qc = true` cannot transition to `completed` (`400 QC_APPROVAL_REQUIRED`) until the latest inspection round is explicitly marked `passed` by a user with `production.approve_quality`. Failed inspections support multi-round reinspection history.
- **Verified Cost Tracking:** Captures verified WAC snapshots at material issue time (`actual_material_cost_verified`), distinguishes estimated vs actual costs, supports direct production expenses, computes `actual_cost_per_kg` only when verified cost and positive output exist, and never invents missing raw material costs.

---

## 30. Phase 3 REST APIs, Permissions & RLS Policies

### Canonical Permissions (+17 → 53 Total)
`production.view`, `production.manage_formulas`, `production.create_plan`, `production.approve_plan`, `production.create_batch`, `production.start_batch`, `production.issue_materials`, `production.record_consumption`, `production.record_output`, `production.record_wastage`, `production.manage_quality`, `production.approve_quality`, `production.complete_batch`, `production.view_reports`, `production.export_reports`, `production.view_costs`, and optional read-only `accountant.production.view`.

- **Least-Privilege Defaults:** Branch Manager cannot manage org formulas or approve plans/QC by default; Data Entry Operator only views and logs operational consumption/output/wastage; Accountant has **zero** production permissions by default (and strictly read-only `/api/v1/accountant/production` only if explicitly granted).

### PostgreSQL RLS Policies (`008_phase3_production_rls.sql`)
- `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, and `GRANT SELECT, INSERT, UPDATE, DELETE TO erp_app_user` applied to all 13 Phase 3 tables.
- Org-scoped tables (`production_formulas`, `production_formula_items`, `production_quality_parameters`) enforce `organization_id = app_current_org_id()`.
- Branch-scoped tables (`production_plans`, `production_plan_items`, `production_batches`, `production_material_issues`, `production_material_issue_items`, `production_outputs`, `production_wastage`, `production_quality_checks`, `production_cost_records`, `production_audit_logs`) enforce `app_branch_authorized(organization_id, branch_id)`.

### API Blueprints Added
- `backend/app/api/production_formulas.py`: Formula CRUD/versioning/activate/archive, `/requirements/preview`, Production Plan CRUD/approve/cancel.
- `backend/app/api/production_batches.py`: Batch CRUD & lifecycle (`approve`, `start`, `pause`, `complete`, `cancel`), material issues/returns/reversals/consumption, outputs, wastage, variance, QC parameters/checks/decisions, and cost records.
- `backend/app/api/production_reports.py`: Database-backed `/api/v1/production/dashboard` + all 11 reports (`daily`, `monthly`, `by-product`, `by-branch`, `batch-history`, `raw-material-consumption`, `variance`, `wastage`, `yield-efficiency`, `quality-control`, `costs`) + formula-injection-safe `?format=csv` export.
- `backend/app/api/accountant.py`: Optional read-only `GET /api/v1/accountant/production`.

---

## 31. Phase 3 Frontend ERP Screens (16 Screens)

All 16 manufacturing screens were added under `/admin/production/*` inside the existing Admin module (preserving the exact two-module architecture):
1. `/admin/production` — Production Dashboard (100% live DB metrics, active plan shortage table, output by product, recent activity)
2. `/admin/production/formulas` — Formula / BOM Management
3. `/admin/production/formulas/[id]` — Formula Details & Version History
4. `/admin/production/plans` — Production Planning
5. `/admin/production/requirements` — Material Requirements & Live Stock Availability
6. `/admin/production/schedule` — Production Schedule
7. `/admin/production/batches` — Production Batches
8. `/admin/production/batches/[id]` — Batch Details (lifecycle controls, variance table, audit trail)
9. `/admin/production/material-issues` — Material Issue & Reversal
10. `/admin/production/consumption` — Material Consumption
11. `/admin/production/material-returns` — Material Returns
12. `/admin/production/outputs` — Production Output Receipt (bags + loose KG + rejected)
13. `/admin/production/wastage-variance` — Wastage & Production Variance
14. `/admin/production/quality-control` — Quality Control (QC) Inspections & Approvals
15. `/admin/production/reports` — Production Reports (11 report tabs + authenticated CSV download)
16. `/admin/production/costs` — Production Cost Details (estimated vs actual verified cost + direct expenses)

---

## 32. Phase 3 & Full Regression Verification Results

| Suite | Command | Result | Details |
|-------|---------|--------|---------|
| **PostgreSQL Schema & RLS (Phase 1–3)** | `node --liftoff-only database/verify_rls.mjs` | **PASSED (All assertions)** | Verified all 9 migrations (`001`–`009`), exact 36 tables, 53 canonical permissions, composite FK cross-org & cross-branch rejection across Phase 1/2/3, fail-closed RLS, Org A vs B isolation, and Branch A1 vs A2 production & inventory RLS isolation |
| **Full Backend Pytest Suite (Phase 1–3)** | `python -u -m pytest -v --tb=short` (in `backend/`) | **PASSED (19/19 in 14.22s)** | **10/10 Phase 1** + **5/5 Phase 2** + **4/4 Phase 3** (`test_production_formulas_plans.py`, `test_production_batches_inventory.py`, `test_production_qc_variance_costs_reports.py`, `test_production_tenant_security.py`); 0 failures, 0 errors, 0 warnings |
| **Frontend TypeScript Typecheck** | `npm.cmd run typecheck` (in `frontend/`) | **PASSED (0 errors)** | Clean `tsc --noEmit` across all Phase 1–3 pages and components |
| **Frontend Production Build** | `npm.cmd run build` (in `frontend/`) | **PASSED (45 routes)** | `Next.js 15.5.29` compiled in `21.4s`, ESLint clean, 43 static + 2 dynamic routes + middleware (`34.3 kB`) |
| **Frontend Secret Exposure Scan** | PowerShell `Select-String` on `frontend/src` | **PASSED (0 leaks)** | Zero references to `SERVICE_ROLE`, `SUPABASE_JWT_SECRET`, `DATABASE_URL`, or `SECRET_KEY` |
| **Full-Stack Playwright E2E & Responsive** | `python -u tools/verify_e2e.py` | **PASSED (All checks green)** | Live PostgreSQL + Alembic (`0001`→`0003`) + Flask + Next.js: verified all Phase 1 + Phase 2 flows + Phase 3 formula creation, formula details/versions, plan approval, batch launch, material issue (deducting Phase 2 stock), finished output receipt, batch completion, all 16 production screens, post-production Phase 2 `Ledger Reconciled` badge, 0px horizontal overflow across Desktop/Tablet/Mobile + mobile drawer, and Accountant Admin/Inventory/Production isolation |
| **External Supabase Cloud Auth / Live Deploy** | N/A (No cloud credentials in workspace) | **NOT EXECUTED (External creds absent)** | Local verification executed on real PostgreSQL + `AUTH_PROVIDER=local_jwt`; cloud cutover requires live Supabase/Render/Vercel env vars |

---

## 33. Bugs Discovered & Fixed During Phase 3 Verification

1. **Updated-At Trigger Function Name (`database/migrations/007_phase3_production_schema.sql`):** Initial migration referenced `fn_set_updated_at()` instead of Phase 1's `set_updated_at()`. Fixed and verified via `verify_rls.mjs`.
2. **Missing Table Privileges for `erp_app_user` (`database/migrations/008_phase3_production_rls.sql`):** Initial RLS verification raised `42501 permission denied for table production_formulas` under `SET LOCAL ROLE erp_app_user`. Added `GRANT SELECT, INSERT, UPDATE, DELETE ON <tbl> TO erp_app_user` for all 13 Phase 3 tables; `verify_rls.mjs` passed 100%.
3. **Audit Event Parameter Mismatch (`backend/app/services/production_service.py`):** Initial pytest run raised `TypeError: record_audit_event() got an unexpected keyword argument 'entity_type'`. Updated `log_production_event()` to pass `resource_type`, `resource_id`, and `details`.
4. **CSV Report Export Auth & `API_BASE` Export (`frontend/src/lib/api.ts`, `frontend/src/app/(app)/admin/production/reports/page.tsx`):** `tsc --noEmit` caught missing `API_BASE_URL` export; exported `API_BASE` and upgraded CSV export to authenticated `fetch` + `Blob` download (`Authorization` header + HttpOnly cookies). Re-ran `typecheck` + `next build` → 0 errors.

---

## 34. Known Limitations & Phase 4 Readiness

- **Open Bugs:** Zero open critical, high, or medium bugs in verified Phase 1, Phase 2, or Phase 3 code.
- **Known Limitations:**
  1. External live cloud Supabase Auth (`AUTH_PROVIDER=supabase`), Render, and Vercel deployments remain pending external credentials outside the local workspace.
  2. Multi-worker horizontal scaling requires replacing the in-memory `SlidingWindowRateLimiter` with Redis.
  3. Production cost tracking strictly reports verified WAC and entered direct expenses (`Unverified` when raw material costs are missing); full supplier purchasing, sales invoicing, and financial general ledger belong to Phase 4.

**Assessment: PHASE 3 COMPLETE & READY FOR PHASE 4** (conditional on the one-time cloud Supabase/Render/Vercel smoke test before production launch).

---

# PART IV — PHASE 4: SALES, PURCHASES & ORDER MANAGEMENT

## 35. Step 0 — Local Registration / Login 500 Error Root-Cause Analysis & Permanent Fix

Before implementing any Phase 4 feature, the reported `500` error (`An unexpected server error occurred.`) during local organization registration and sign-in was traced end-to-end across frontend API calls, Flask logs, SQLAlchemy engine configuration, and PostgreSQL connectivity:

1. **Confirmed Root Causes:**
   - **Database server not running locally:** The local PostgreSQL wire-protocol PGlite daemon (`127.0.0.1:54329`) was stopped while the Flask backend remained running or restarted without it, causing SQLAlchemy `OperationalError` on the first DB query during `/api/v1/auth/register` and `/api/v1/auth/login`.
   - **Opaque 500 error masking:** Flask's global `Exception` handler in `backend/app/__init__.py` caught `OperationalError` / `InterfaceError` and returned a generic `500 INTERNAL_ERROR` while suppressing stack traces outside `TESTING` mode.
   - **Single-socket PGlite concurrency contention:** Using SQLAlchemy's default `QueuePool` + Flask's threaded server (`threaded=True`) against the single-socket local PGlite proxy (`:54329`) could contend on concurrent connections.
   - **Alembic CLI `.env` loading:** `backend/migrations/env.py` did not call `load_dotenv()`, so standalone `alembic upgrade head` could fail to pick up `DATABASE_URL` from `backend/.env`.
2. **Implemented Fixes (Security Unchanged):**
   - `backend/app/__init__.py`: Added structured server-side exception logging and explicit handling of SQLAlchemy `OperationalError` / `InterfaceError` returning clean HTTP `503 DATABASE_UNAVAILABLE` (`"Database service is currently unavailable. Verify PostgreSQL is running and reachable."`) instead of opaque `500`.
   - `backend/app/config.py`: Automatically applies `StaticPool` when `DATABASE_URL` targets local PGlite `:54329/`.
   - `backend/wsgi.py`: Automatically sets `threaded=False, use_reloader=False` when targeting local PGlite `:54329/`.
   - `backend/migrations/env.py`: Calls `load_dotenv()` on startup so CLI migrations resolve `backend/.env`.
   - `tools/start_local_dev.ps1`: Created a single-command PowerShell launcher that starts persistent local PostgreSQL PGlite (`tools/pglite-server/.pgdata`), runs `alembic upgrade head`, starts Flask on `:5000`, and starts Next.js on `:3000`.
3. **Live Verification:** Executed against persistent PGlite + Alembic (`0001`→`0004`) + Flask `:5000`:
   - `GET /api/v1/health` → `200 {"database":"connected","status":"ok"}`
   - `POST /api/v1/auth/register` → `201` (org, owner, default roles, and subscription created transactionally)
   - `POST /api/v1/auth/login` → `200` (JWT + HttpOnly cookies + CSRF token issued)

---

## 36. Phase 4 Implemented Functionality

Phase 4 extends Phases 1–3 with a complete multi-tenant, branch-isolated Commercial Operations suite while strictly preserving the 2-module architecture (**Admin** + **Accountant**) and deferring Phase 5 financial accounting/GL/payroll:

- **Supplier Management:** Organization- and branch-scoped supplier registration, contact details, company address, NTN/tax registration number, supplier categories (`raw_material`, `packaging`, `additives`, `logistics`, `general`, etc.), active/inactive lifecycle, search/filters/pagination, full supplier profile & transaction history (POs + Goods Receipts + totals).
- **Purchase Requisitions & Purchase Orders:**
  - Requisition workflow (`draft` → `submitted` → `approved` / `rejected` → `converted_to_po` / `cancelled`) with multi-item raw material lines and direct one-click conversion to a draft PO.
  - Multi-item Purchase Orders selecting raw materials from the existing Phase 2 product catalog, supporting KG and Bags (with bag-weight conversion via Phase 2 `convert_quantity`), per-line and order-level discounts and taxes, expected delivery dates, notes, and permission-gated lifecycle (`draft` → `pending_approval` → `approved` → `partially_received` → `received`, plus `cancelled`).
  - Deterministic, pure-Python `%PDF-1.4` Purchase Order document download (`backend/app/services/pdf_service.py`) with `Content-Type: application/pdf`.
- **Goods Receiving (Strictly Integrated with Phase 2 Inventory):**
  - Partial and full receiving against approved/partially-received POs into an authorized branch warehouse.
  - Tracks received quantity, accepted quantity, and rejected/damaged quantity per line; validates over-receipt protection (`received_qty + new_received <= ordered_qty`).
  - Atomically posts accepted stock into Phase 2 `stock_transactions` (`transaction_type = 'purchase_receipt'`, linked via `source_purchase_receipt_id`) and updates `stock_balances` and weighted-average cost via Phase 2's `lock_or_create_balance` and `apply_stock_movement`, with idempotency keys and full rollback on failure.
  - Automatic PO status transitions (`approved` → `partially_received` → `received`).
- **Customer Management:** Organization- and branch-scoped customer registration, contact info, business/delivery address, tax/registration number, customer categories (`distributor`, `dealer`, `farm`, `retail`, `corporate`, etc.), active/inactive status, search/filters/pagination, full customer profile & sales/dispatch history.
- **Sales Quotations & Sales Orders:**
  - Quotation workflow (`draft` → `sent` → `accepted` / `rejected` / `expired` → `converted_to_so`) with validity dates and direct conversion to a draft Sales Order.
  - Multi-item Sales Orders selecting finished feed products from Phase 2 inventory, supporting KG and Bags packaging, configurable discounts and taxes, delivery address/notes, and permission-gated workflow (`draft` → `confirmed` → `partially_dispatched` → `dispatched` → `completed`, plus `cancelled`).
  - Deterministic, pure-Python `%PDF-1.4` Sales Order document download (`Content-Type: application/pdf`).
- **Sales Fulfillment & Dispatch (Strictly Integrated with Phase 2 Inventory):**
  - Partial and full dispatch against confirmed/partially-dispatched SOs from an authorized branch warehouse, capturing delivery/vehicle/driver reference details and over-dispatch protection.
  - Atomically deducts dispatched finished goods via Phase 2 `apply_stock_movement(..., allow_negative=False)` (`transaction_type = 'sales_dispatch'`, linked via `source_sales_dispatch_id`) — **strictly prohibiting negative stock** and rolling back cleanly if any line has insufficient stock.
  - Automatic SO status transitions (`confirmed` → `partially_dispatched` → `dispatched`, plus explicit `completed` action).
- **Accountant Read-Only Commercial Review:**
  - Dedicated read-only endpoints and `/accountant/commercial` workspace exposing authorized Suppliers, Customers, Purchase Orders, Goods Receipts, Sales Orders, Dispatches, and all 15 Commercial Reports (plus CSV export).
  - Strictly enforces zero create, update, approve, confirm, receive, dispatch, cancel, or delete permissions (server-side RBAC returns HTTP `403` and Admin routes redirect Accountants).
- **15 Commercial Reports & Secure CSV Export:**
  - **Purchase Reports (7):** `purchase-summary`, `purchases-by-supplier`, `purchases-by-material`, `pending-purchase-orders`, `received-goods`, `purchase-cost-analysis`, `branch-purchase-comparison`.
  - **Sales Reports (8):** `sales-summary`, `sales-by-customer`, `sales-by-product`, `pending-sales-orders`, `dispatched-sales`, `sales-revenue`, `branch-sales-comparison`, `top-selling-products`.
  - All reports support date range, branch, supplier/customer, product, and status filters, pagination, and authenticated CSV export with CSV formula-injection neutralization (`=`, `+`, `-`, `@`, `\t`, `\r` prefix sanitization).

---

## 37. Phase 4 Database Schema, Migrations & Table Count (50 Tables Total)

### Migrations Added
- `database/migrations/010_phase4_commercial_schema.sql` — 14 new commercial tables, composite cross-org/cross-branch foreign keys, `NUMERIC(18,4)` monetary/quantity precision, `updated_at` triggers (`set_updated_at()`), and `stock_transactions` extension (`purchase_receipt`, `sales_dispatch`, `source_purchase_receipt_id`, `source_sales_dispatch_id`).
- `database/migrations/011_phase4_commercial_rls.sql` — `ENABLE` + `FORCE ROW LEVEL SECURITY` on all 14 new tables, tenant/branch policies (`app.current_org_id`, `app.current_branch_ids`, `app.is_org_admin`), and `GRANT SELECT, INSERT, UPDATE, DELETE` to `erp_app_user`.
- `database/migrations/012_phase4_seed_commercial_permissions.sql` — Seeds 20 granular Phase 4 permissions (bringing total canonical permissions from **53 → 73**).
- `backend/migrations/versions/20261205_0004_phase4_commercial.py` — Alembic revision `20261205_0004` (with clean `downgrade()`).

### 14 New Phase 4 Tables (10 Phase 1 + 13 Phase 2 + 13 Phase 3 + 14 Phase 4 = **50 Tables Total**)
1. `suppliers`
2. `purchase_requisitions`
3. `purchase_requisition_items`
4. `purchase_orders`
5. `purchase_order_items`
6. `goods_receipts`
7. `goods_receipt_items`
8. `customers`
9. `sales_quotations`
10. `sales_quotation_items`
11. `sales_orders`
12. `sales_order_items`
13. `sales_dispatches`
14. `sales_dispatch_items`

---

## 38. Phase 4 Permissions & RBAC Matrix (73 Canonical Permissions Total)

Added **20 granular permissions** (`012_phase4_seed_commercial_permissions.sql` & `backend/app/security/rbac.py`):
- **Purchases (8):** `suppliers.view`, `suppliers.manage`, `purchases.requisitions.view`, `purchases.requisitions.manage`, `purchases.orders.view`, `purchases.orders.manage`, `purchases.orders.approve`, `purchases.receiving.manage`
- **Sales (8):** `customers.view`, `customers.manage`, `sales.quotations.view`, `sales.quotations.manage`, `sales.orders.view`, `sales.orders.manage`, `sales.orders.confirm`, `sales.dispatch.manage`
- **Accountant Read-Only Commercial (4):** `accountant.parties.view`, `accountant.purchases.view`, `accountant.sales.view`, `accountant.commercial_reports.view`

Role assignments in `DEFAULT_ORG_ROLES`:
- **Organization Owner / Admin:** All 16 Admin commercial management/approval permissions + existing Phase 1–3 Admin permissions.
- **Branch Manager:** Scoped commercial view/manage permissions within assigned branches.
- **Accountant:** Exclusively the 4 read-only `accountant.*` commercial permissions (plus existing Phase 1–3 Accountant read-only permissions); **zero** commercial write/approve/cancel permissions.

---

## 39. Phase 4 Backend API Endpoints (169 Total `/api/*` Routes)

Registered 3 new blueprints (`backend/app/api/purchases.py`, `backend/app/api/sales.py`, `backend/app/api/commercial_reports.py`) and extended `backend/app/api/accountant.py`, bringing the Flask application to **169 exact `/api/*` routes** verified via `app.url_map`:

- **Suppliers & Purchases (`/api/v1/purchases/*`):**
  - Suppliers: `GET/POST /suppliers`, `GET/PATCH /suppliers/<id>`, `POST /suppliers/<id>/status`
  - Purchase Requisitions: `GET/POST /requisitions`, `GET /requisitions/<id>`, `POST /requisitions/<id>/submit`, `POST /requisitions/<id>/approve`, `POST /requisitions/<id>/reject`, `POST /requisitions/<id>/convert-to-po`, `POST /requisitions/<id>/cancel`
  - Purchase Orders: `GET/POST /orders`, `GET/PATCH /orders/<id>`, `POST /orders/<id>/submit`, `POST /orders/<id>/approve`, `POST /orders/<id>/cancel`, `GET /orders/<id>/pdf`
  - Goods Receiving: `GET/POST /receipts`, `GET /receipts/<id>`
- **Customers & Sales (`/api/v1/sales/*`):**
  - Customers: `GET/POST /customers`, `GET/PATCH /customers/<id>`, `POST /customers/<id>/status`
  - Sales Quotations: `GET/POST /quotations`, `GET /quotations/<id>`, `POST /quotations/<id>/send`, `POST /quotations/<id>/accept`, `POST /quotations/<id>/reject`, `POST /quotations/<id>/convert-to-so`
  - Sales Orders: `GET/POST /orders`, `GET/PATCH /orders/<id>`, `POST /orders/<id>/confirm`, `POST /orders/<id>/complete`, `POST /orders/<id>/cancel`, `GET /orders/<id>/pdf`
  - Sales Dispatches / Fulfillment: `GET/POST /dispatches`, `GET /dispatches/<id>`
- **Commercial Reports (`/api/v1/commercial-reports/*`):**
  - `GET /<report_type>` (supports all 15 report keys + `?format=csv` for authenticated formula-safe CSV downloads)
- **Accountant Read-Only Commercial (`/api/v1/accountant/*`):**
  - `GET /suppliers`, `GET /customers`, `GET /purchases`, `GET /sales`, `GET /commercial-reports/<report_type>` (with `?format=csv`)

---

## 40. Phase 4 Frontend Screens & Routes (60 Total Next.js App Routes)

Added **15 new frontend routes** (14 Admin commercial pages + 1 Accountant read-only commercial workspace) and updated `frontend/src/components/AppShell.tsx` navigation groups (`Purchases & Suppliers`, `Sales & Customers`, and Accountant `Purchases & Sales`), bringing the compiled Next.js build to **60 routes total** (56 static + 4 dynamic `[id]` routes + middleware `34.3 kB`):

### Admin Purchase & Supplier Screens (7)
1. `/admin/purchases/suppliers` — Suppliers Directory & Registration
2. `/admin/purchases/suppliers/[id]` — Supplier Profile & Transaction History
3. `/admin/purchases/requisitions` — Purchase Requisitions & Convert-to-PO
4. `/admin/purchases/orders` — Purchase Orders, Approval Workflow & PDF Download
5. `/admin/purchases/receiving` — Goods Receiving (Partial/Full + Rejected Qty → Phase 2 Inventory)
6. `/admin/purchases/history` — Purchase & Receipt History
7. `/admin/purchases/reports` — Purchase Reports (7 tabs + CSV export)

### Admin Sales & Customer Screens (7)
8. `/admin/sales/customers` — Customers Directory & Registration
9. `/admin/sales/customers/[id]` — Customer Profile & Sales/Dispatch History
10. `/admin/sales/quotations` — Sales Quotations & Convert-to-SO
11. `/admin/sales/orders` — Sales Orders, Confirmation Workflow & PDF Download
12. `/admin/sales/fulfillment` — Sales Fulfillment & Dispatch (Negative-Stock Blocked)
13. `/admin/sales/dispatches` — Dispatches & Delivery History
14. `/admin/sales/reports` — Sales Reports (8 tabs + CSV export)

### Accountant Read-Only Commercial Screen (1)
15. `/accountant/commercial` — Read-Only Suppliers, Customers, POs, Sales Orders & All 15 Commercial Reports (+ CSV export, zero write controls)

---

## 41. Phase 2 Inventory Integration & Reconciliation Guarantees

- **Zero Duplicate Stock Logic:** Goods Receiving and Sales Dispatch exclusively call Phase 2's `convert_quantity`, `lock_or_create_balance`, and `apply_stock_movement` inside the same database transaction as the commercial header/line writes.
- **Strict Negative-Stock Prohibition:** `dispatch_sales_order` invokes `apply_stock_movement(..., allow_negative=False)`; attempting to dispatch more finished feed than currently held in the selected branch warehouse returns HTTP `400 INSUFFICIENT_STOCK` and rolls back the entire dispatch cleanly.
- **Full Ledger Traceability & Reconciliation:** Every receipt/dispatch writes immutable `stock_transactions` rows (`purchase_receipt` / `sales_dispatch`) linked via `source_purchase_receipt_id` / `source_sales_dispatch_id`. Post-Phase-4 stock ledger reconciliation was verified both in backend pytest (`reconcile_stock_ledger`) and live in the Playwright E2E suite (`Ledger Reconciled` badge in `/admin/inventory/ledger`).
- **Idempotency:** Both `receive_purchase_order` and `dispatch_sales_order` honor client `idempotency_key` values to prevent double stock posting on network retries.

---

## 42. Phase 4 & Full Regression Verification Results

| Suite | Command | Result | Details |
|-------|---------|--------|---------|
| **Step 0 Live Local Health/Register/Login** | Persistent PGlite + Alembic (`0001`→`0004`) + Flask `:5000` | **PASSED** | `GET /api/v1/health` → `200 connected`, `POST /api/v1/auth/register` → `201`, `POST /api/v1/auth/login` → `200` |
| **PostgreSQL Schema & RLS (Phases 1–4)** | `node --liftoff-only database/verify_rls.mjs` | **PASSED (All assertions)** | Verified all 12 migrations (`001`–`012`), exact **50 tables**, **73 canonical permissions**, composite cross-org & cross-branch FK enforcement across Phases 1–4, fail-closed RLS, Org A vs B isolation, and Branch A1 vs A2 isolation |
| **Full Backend Pytest Suite (Phases 1–4)** | `python -u -m pytest -v --tb=short` (in `backend/`) | **PASSED (22/22 in 16.71s)** | **10/10 Phase 1** + **5/5 Phase 2** + **4/4 Phase 3** + **3/3 Phase 4** (`test_commercial_purchases.py`, `test_commercial_sales.py`, `test_commercial_reports_accountant_security.py`); 0 failures, 0 errors (2 benign `PyJWT` `InsecureKeyLengthWarning` warnings from a 24-byte test-only key in `tests/test_auth.py`) |
| **Frontend TypeScript Typecheck** | `npm.cmd run typecheck` (in `frontend/`) | **PASSED (0 errors)** | Clean `tsc --noEmit` across all Phases 1–4 pages, types, and components |
| **Frontend Production Build** | `npm.cmd run build` (in `frontend/`) | **PASSED (60 routes)** | `Next.js 15.5.29` build clean, 0 ESLint errors, 56 static + 4 dynamic `[id]` routes + middleware (`34.3 kB`) |
| **Frontend Secret Exposure Scan** | PowerShell `Select-String` on `frontend/src` | **PASSED (0 leaks)** | Zero references to `SERVICE_ROLE`, `SUPABASE_JWT_SECRET`, `DATABASE_URL`, or `SECRET_KEY` |
| **Full-Stack Playwright E2E & Responsive** | `python -u tools/verify_e2e.py` | **PASSED (1m23s, all checks green)** | Live PostgreSQL + Alembic (`0001`→`0004`) + Flask `:5000` + Next.js `:3000`: verified all Phase 1–3 flows + Phase 4 Supplier create/details, PO create/approve, Goods Receiving (`+300 KG`), Customer create/details, SO create/confirm, Sales Fulfillment (`-100 KG`), Requisitions/History/Quotations/Dispatches/Purchase & Sales Reports, post-Phase-4 `Ledger Reconciled` badge, 0px horizontal overflow on Desktop/Tablet/Mobile + mobile drawer, and Accountant read-only `/accountant/commercial` access with strict Admin/Purchases/Sales redirect blocking |
| **External Supabase Cloud Auth / Live Deploy** | N/A (No cloud credentials in workspace) | **NOT EXECUTED (External creds absent)** | Local verification ran on real PostgreSQL + `AUTH_PROVIDER=local_jwt`; cloud cutover requires live Supabase/Render/Vercel env vars |

---

## 43. Bugs Discovered & Fixed During Phase 4 Implementation

1. **Local Registration/Login `500` Error (Step 0):** Root-caused to stopped local PGlite daemon + opaque `500` masking of `OperationalError` + `QueuePool`/`threaded=True` single-socket contention. Fixed in `backend/app/__init__.py`, `backend/app/config.py`, `backend/wsgi.py`, `backend/migrations/env.py`, and `tools/start_local_dev.ps1`.
2. **Cookie-Jar CSRF Regression on `POST /api/v1/auth/register`:** Attaching session cookies on the register endpoint caused `FlaskClient` test sessions without `X-CSRF-Token` to fail `CSRF_VALIDATION_FAILED` across 14 existing tests. Reverted `backend/app/api/auth.py` register response to return JSON `201` without setting session cookies until login; full regression suite returned to **22/22 PASSED**.

---

## 44. Known Limitations, Deployment Requirements & Phase 5 Readiness

- **Open Bugs:** Zero open critical, high, or medium bugs in verified Phase 1–4 code.
- **Known Limitations:**
  1. External live cloud Supabase Auth (`AUTH_PROVIDER=supabase`), Render, and Vercel deployments were not executed because no external cloud credentials exist in the local workspace.
  2. In-memory `SlidingWindowRateLimiter` is suitable for single-worker dev/staging; horizontal multi-worker production scaling requires a shared Redis store.
  3. Two pre-existing benign `PyJWT` `InsecureKeyLengthWarning` warnings appear in `backend/tests/test_auth.py` due to a 24-byte test-only secret string.
  4. Phase 5 Financial Accounting (Chart of Accounts, General Ledger, Journal Entries, Accounts Payable/Receivable, Bank/Cash Ledgers, Payments/Collections, Payroll) is intentionally deferred to Phase 5.
- **Production Deployment Prerequisites (Before Cloud Launch):**
  - Provision PostgreSQL (e.g., Supabase Postgres) with `erp_app_user` non-superuser role for enforced RLS, run `alembic upgrade head`, set `AUTH_PROVIDER=supabase`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `SECRET_KEY` (>=32 bytes), and `CORS_ORIGINS` on Render; set `NEXT_PUBLIC_API_BASE_URL` on Vercel.

**Assessment: PHASE 4 COMPLETE & READY FOR PHASE 5** (pending external cloud Supabase/Render/Vercel credentials for live production deployment).

---

# PART V — PHASE 5: ACCOUNTING, FINANCE & PAYROLL

## 45. Phase 5 Implemented Modules & Accounting Workflows

Phase 5 extends Phases 1–4 with a full double-entry Accounting, Finance, Tax, Cash/Bank, Expense, and Payroll suite while strictly preserving the 2-module (`admin` + `accountant`) architecture, existing inventory/production/commercial tables, and zero-fabrication financial integrity:

- **Chart of Accounts (Configurable per Organization):** Hierarchical Assets, Liabilities, Equity, Revenue, Cost of Goods Sold (COGS), and Expenses with opening balances, live posted balances, parent-category validation, circular hierarchy prevention, and an optional org-triggered Feed Mill starter template (`POST /api/v1/accounting/accounts/seed-template`) rather than hardcoding one COA for all tenants.
- **Fiscal Years & Accounting Periods:** Configurable fiscal years with auto-generated monthly periods, period closing/locking, audited period reopening (mandatory reason), locked-period posting prohibition, and automated year-end P&L closing entry to Retained Earnings with duplicate closing prevention.
- **Double-Entry General Ledger & Journal Entries:**
  - Multi-line manual journals and system-generated ledger entries with strict `NUMERIC(18,4)` arithmetic (zero floating-point money calculations).
  - Enforces `total_debit == total_credit AND total_debit > 0` at both service and PostgreSQL `CHECK` constraint levels.
  - Full approval & posting lifecycle: `draft` → `pending_approval` → `approved` → `posted` / `rejected` / `reversed`.
  - Posted journals are strictly immutable; corrections create balanced reversal entries.
  - Partial unique index on `(organization_id, source_type, source_id)` prevents duplicate GL posting for the same source document.
  - Pure-Python `%PDF-1.4` Journal Voucher export and account-wise General Ledger with opening, running, and closing balances.
- **Accounts Payable (Supplier Finance):** Integrates directly with Phase 4 `suppliers`, `purchase_orders`, and `purchase_receipts` via composite FKs. Supports draft/posted supplier invoices, tax rate snapshots, discounts, partial & multiple payments against one invoice, overpayment protection, duplicate payment idempotency blocking (`409 DUPLICATE_PAYMENT`), supplier credit notes, automatic overdue computation, and supplier statements. Never treats a PO as a paid invoice.
- **Accounts Receivable (Customer Finance):** Integrates directly with Phase 4 `customers`, `sales_orders`, and `sales_dispatches`. Prevents invoicing draft/cancelled sales orders, supports line taxes/discounts, partial & multiple customer receipts, customer credit notes, automatic overdue computation, and customer statements.
- **Cash & Bank Management + Bank Reconciliation:** Configurable branch/org cash boxes and bank accounts linked to GL accounts; cash receipts, cash payments, bank receipts, bank payments, and internal fund transfers with cheque tracking, atomic balance + GL posting, idempotency keys, and audited bank statement reconciliation (`statement_reference`, `reconciled_by`, `reconciled_at`).
- **Expense Management:** Configurable expense categories with default GL accounts, branch expense registration, approval workflow, and GL posting with cash/bank balance deduction.
- **Tax Management:** Organization-configurable tax rates (`gst`, `sales_tax`, `purchase_tax`, `withholding`, `vat`, `other`) with effective dates, input/output GL accounts, historical rate snapshots on posted invoices, and dedicated Tax Summary reporting.
- **Inventory, Production & Sales Dispatch Cost Accounting Integrations:**
  - Configurable `accounting_mappings` covering 23 GL keys (`raw_material_inventory`, `finished_goods_inventory`, `grni_accrual`, `production_wip`, `production_consumption`, `finished_goods_production`, `cost_of_goods_sold`, `inventory_adjustment`, `inventory_wastage`, `purchase_returns`, `sales_returns`, `accounts_payable`, `accounts_receivable`, `sales_revenue`, `purchase_discount`, `sales_discount`, `salary_expense`, `salary_payable`, `allowance_expense`, `payroll_deduction_payable`, `default_cash`, `default_bank`, `retained_earnings`).
  - Reuses Phase 2 `StockTransactionItem.total_cost` / `InventoryBalance.weighted_avg_cost_per_kg` and Phase 3 `compute_batch_costs()`. Flags missing mappings (`ACCOUNTING_MAPPING_MISSING`) or missing cost valuations (`MISSING_COST_VALUATION` / `UNVERIFIED_PRODUCTION_COST` / `MISSING_COGS_VALUATION`) instead of inventing arbitrary amounts.
- **Payroll & Employee Management:**
  - Employee profiles with branch isolation and bank-detail masking unless salary-view permission is granted.
  - Configurable earning & deduction `salary_components` (fixed or `% of basic`) and employee salary structures.
  - Monthly payroll run calculation with attendance proration, allowances, overtime, bonuses, and deductions; lifecycle `draft` → `calculated` → `pending_approval` → `approved` → `posted` → `paid` / `cancelled`.
  - GL accrual posting (`Dr Salary Expense`, `Cr Salary Payable + Payroll Deductions Payable`) with strict double-posting prevention.
  - Individual and bulk salary disbursements integrated with Cash/Bank + GL, confidential `%PDF-1.4` employee payslips, and Payroll Summary reports (JSON/CSV/PDF).
- **18 Financial Reports (Strictly from Posted Ledger & Verified Sub-Ledgers):**
  1. `trial-balance`, 2. `general-ledger`, 3. `balance-sheet`, 4. `profit-and-loss`, 5. `cash-flow`, 6. `cash-book`, 7. `bank-book`, 8. `accounts-payable`, 9. `accounts-receivable`, 10. `supplier-ledger`, 11. `customer-ledger`, 12. `journal-register`, 13. `expense-summary`, 14. `revenue-summary`, 15. `branch-financial-summary`, 16. `account-transactions`, 17. `tax-summary`, 18. `outstanding-overdue` — all supporting date/fiscal-year/branch/account/party/search filters, pagination, formula-injection-safe **CSV export**, and **PDF export**.
- **Upgraded Accountant Dashboard (`/accountant`):** Live authorized database KPIs for Total Receivables, Total Payables, Outstanding & Overdue Invoices, Cash & Bank Balances, Current-Month Revenue/COGS/Expenses/Net Profit, Pending Approvals, Branch-Wise Financial Overview, and Recent Journal Entries.

---

## 46. Phase 5 Database Schema, Migrations & Table Count (**76 Tables Total**)

### Migrations Added
- `database/migrations/013_phase5_accounting_finance_payroll_schema.sql` — 26 new tables, composite cross-org/cross-branch FKs, `NUMERIC(18,4)` money columns, double-entry `CHECK` constraints, deduplication partial unique indexes, and `set_updated_at()` triggers.
- `database/migrations/014_phase5_accounting_finance_payroll_rls.sql` — `ENABLE` + `FORCE ROW LEVEL SECURITY` and `erp_app_user` table grants on all 26 new tables.
- `database/migrations/015_phase5_seed_accounting_finance_payroll_permissions.sql` — Seeds **42** new permissions (**73 → 115 canonical permissions total**).
- `backend/migrations/versions/20261206_0005_phase5_accounting_finance_payroll.py` — Alembic revision `20261206_0005` (with clean `downgrade()`).

### 26 New Phase 5 Tables (10 P1 + 13 P2 + 13 P3 + 14 P4 + 26 P5 = **76 Tables Total**)
1. `chart_of_accounts`, 2. `fiscal_years`, 3. `accounting_periods`, 4. `tax_rates`, 5. `accounting_mappings`, 6. `journal_entries`, 7. `journal_entry_lines`, 8. `cash_bank_accounts`, 9. `cash_bank_transactions`, 10. `supplier_invoices`, 11. `supplier_invoice_items`, 12. `supplier_credit_notes`, 13. `supplier_payments`, 14. `customer_invoices`, 15. `customer_invoice_items`, 16. `customer_credit_notes`, 17. `customer_payments`, 18. `expense_categories`, 19. `expenses`, 20. `employees`, 21. `salary_components`, 22. `employee_salary_structures`, 23. `employee_salary_structure_items`, 24. `payroll_runs`, 25. `payroll_run_items`, 26. `payroll_payments`.

---

## 47. Phase 5 Permissions & RBAC Matrix (**115 Canonical Permissions Total**)

Added **42 granular permissions** (`+27 admin`, `+15 accountant`) strictly honoring the existing module boundary rule (`permissions.module IN ('admin', 'accountant')`), bridged cleanly at API level via `require_any_permission(...)` in `backend/app/security/rbac.py`:
- **Admin Phase 5 (27):** `accounting.coa.view`, `accounting.coa.manage`, `accounting.periods.manage`, `accounting.journals.view`, `accounting.journals.create`, `accounting.journals.approve`, `accounting.journals.post`, `accounting.ledger.view`, `accounting.mappings.manage`, `finance.taxes.manage`, `finance.ap.view`, `finance.ap.manage`, `finance.ar.view`, `finance.ar.manage`, `finance.cash_bank.view`, `finance.cash_bank.manage`, `finance.expenses.view`, `finance.expenses.manage`, `finance.expenses.approve`, `finance.reports.view`, `payroll.employees.view`, `payroll.employees.manage`, `payroll.salaries.view`, `payroll.runs.manage`, `payroll.runs.approve`, `payroll.runs.post`, `payroll.payments.manage`.
- **Accountant Phase 5 (15):** `accountant.coa.view`, `accountant.coa.manage`, `accountant.periods.manage`, `accountant.journals.view`, `accountant.journals.create`, `accountant.journals.approve`, `accountant.journals.post`, `accountant.ledger.view`, `accountant.reports.view`, `accountant.invoices.manage`, `accountant.payments.record`, `accountant.taxes.manage`, `accountant.payroll.manage`, `accountant.payroll.salaries.view`, `accountant.payroll.approve`.
- **Separation of Duties & Salary Privacy by Default:** Default Accountant receives `accountant.coa.view`, `accountant.ledger.view`, `accountant.journals.view`, `accountant.journals.create`, `accountant.reports.view`, `accountant.invoices.manage`, `accountant.payments.record` — and does **not** hold journal posting, period locking, payroll approval, or employee salary viewing unless explicitly granted by the Company Owner. Operational modules (Inventory, Production, Purchases, Sales) remain strictly read-only for Accountants.

---

## 48. Phase 5 Backend API Endpoints (**240 Total `/api/*` Routes**)

Registered 4 new blueprints (`accounting_bp`, `finance_bp`, `financial_reports_bp`, `payroll_bp`) in `backend/app/api/__init__.py` and upgraded `/api/v1/accountant/dashboard`, bringing the Flask application to **240 exact `/api/*` routes** verified via `app.url_map`:
- **Accounting (`/api/v1/accounting/*`):** `/accounts`, `/accounts/<id>`, `/accounts/seed-template`, `/fiscal-years`, `/fiscal-years/<id>/close`, `/periods/<id>/<action>`, `/tax-rates`, `/tax-rates/<id>`, `/mappings`, `/journals`, `/journals/<id>`, `/journals/<id>/(submit|approve|reject|post|reverse|pdf)`, `/ledger`, `/integrations/inventory/<id>/post`, `/integrations/production/<id>/post`, `/integrations/sales-dispatch/<id>/post-cogs`.
- **Finance (`/api/v1/finance/*`):** `/ap/invoices`, `/ap/invoices/<id>/post`, `/ap/payments`, `/ap/credit-notes`, `/ap/suppliers/<id>/statement`, `/ar/invoices`, `/ar/invoices/<id>/post`, `/ar/payments`, `/ar/credit-notes`, `/ar/customers/<id>/statement`, `/cash-bank/accounts`, `/cash-bank/transactions`, `/cash-bank/transactions/<id>/reconcile`, `/expense-categories`, `/expenses`, `/expenses/<id>/(approve|post)`.
- **Financial Reports (`/api/v1/finance/reports/<report_type>`):** All 18 reports supporting JSON pagination, `?format=csv`, and `?format=pdf`.
- **Payroll (`/api/v1/payroll/*`):** `/employees`, `/employees/<id>`, `/salary-components`, `/salary-structures`, `/runs`, `/runs/<id>/(submit|approve|post|payments)`, `/payments`, `/runs/<run_id>/items/<item_id>/payslip.pdf`, `/reports/summary`.

---

## 49. Phase 5 Frontend Screens & Routes (**112 Total Next.js App Routes**)

Built 9 modular Phase 5 client workspace components in `frontend/src/components/phase5/`, upgraded `/accountant` dashboard, updated `AppShell.tsx` with permission-gated `Accounting & GL`, `Finance (AP / AR / Cash)`, and `Payroll & HR` navigation groups, and mounted **52 new Next.js routes** (26 under `/admin/*` + 26 mirrored under `/accountant/*`), bringing the production build to **112 routes total** (108 static + 4 dynamic `[id]` + middleware `34.3 kB`):
- **Accounting (8 each):** `chart-of-accounts`, `general-ledger`, `journals`, `journal-approvals`, `trial-balance`, `balance-sheet`, `profit-and-loss`, `cash-flow`.
- **Finance (11 each):** `payables`, `supplier-invoices`, `supplier-payments`, `receivables`, `customer-invoices`, `customer-payments`, `cash-bank`, `bank-reconciliation`, `expenses`, `taxes`, `reports` (all 18 reports hub).
- **Payroll (7 each):** `employees`, `salary-structures`, `processing`, `approvals`, `payments`, `payslips`, `reports`.

---

## 50. Phase 5 & Full Regression Verification Results

| Suite | Command | Result | Details |
|-------|---------|--------|---------|
| **PostgreSQL Schema & RLS (Phases 1–5)** | `node --liftoff-only database/verify_rls.mjs` | **PASSED (All assertions)** | Verified all 15 migrations (`001`–`015`), exact **76 tables**, **115 canonical permissions**, composite cross-org/cross-branch FK rejection, DB unbalanced-journal CHECK rejection, fail-closed RLS, Org A vs B isolation, and Branch A1 vs A2 isolation |
| **Full Backend Pytest Suite (Phases 1–5)** | `python -u -m pytest -v --tb=short` (in `backend/`) | **PASSED (25/25 in 29.81s)** | **10 P1 + 5 P2 + 4 P3 + 3 P4 + 3 P5** (`test_accounting_core.py`, `test_finance_ap_ar_cash_expenses.py`, `test_payroll_and_phase5_security.py`); 0 failures, 0 errors (2 benign pre-existing `PyJWT` `InsecureKeyLengthWarning` warnings in `test_auth.py`) |
| **Frontend TypeScript Typecheck** | `npm.cmd run typecheck` (in `frontend/`) | **PASSED (0 errors)** | Clean `tsc --noEmit` across all Phases 1–5 components and 112 routes |
| **Frontend Production Build** | `npm.cmd run build` (in `frontend/`) | **PASSED (112 routes)** | `Next.js 15.5.29` compiled in `10.5s`, 0 ESLint errors, 108 static + 4 dynamic `[id]` routes + middleware (`34.3 kB`) |
| **Frontend Secret Exposure Scan** | PowerShell `Select-String` on `frontend/src` | **PASSED (0 leaks)** | Zero references to `SERVICE_ROLE`, `SUPABASE_JWT_SECRET`, `DATABASE_URL`, or `SECRET_KEY` |
| **Full-Stack Playwright E2E & Responsive** | `python -u tools/verify_e2e.py` | **PASSED (1m48s, all checks green)** | Live PostgreSQL + Alembic (`0001`→`0005`) + Flask `:5000` + Next.js `:3000`: verified Phases 1–4 + Phase 5 COA template, manual journal creation & posting, all Accounting/Finance/Payroll screens, Payroll employee → salary structure → calculation → approval → GL posting, Desktop/Tablet/Mobile `0px` overflow + mobile drawer, and Accountant upgraded dashboard KPIs, Trial Balance, Commercial Review & strict Admin/Payroll redirect isolation |
| **External Supabase Cloud Auth / Live Deploy** | N/A (No cloud credentials in workspace) | **NOT EXECUTED (External creds absent)** | Local verification ran on real PostgreSQL + `AUTH_PROVIDER=local_jwt`; cloud cutover requires live Supabase/Render/Vercel env vars |

---

## 51. Bugs Discovered & Fixed During Phase 5 Verification

1. **Inventory Cost GL Reference Attribute (`backend/app/services/accounting_service.py`):** `post_inventory_transaction_to_gl` referenced `tx.transaction_number` instead of `StockTransaction.reference_number`. Fixed and verified.
2. **Sales Dispatch COGS WAC Fallback (`backend/app/services/accounting_service.py`):** When `StockTransactionItem.total_cost` is null on a sales dispatch outflow, `post_sales_dispatch_cogs_to_gl` now looks up authoritative Phase 2 `InventoryBalance.weighted_avg_cost_per_kg` before flagging `MISSING_COGS_VALUATION`. Verified exact `20,000` COGS (`200 KG * 100 WAC`).
3. **Production Batch Cost Key Mapping (`backend/app/services/accounting_service.py`):** Aligned `post_production_batch_to_gl` with exact Phase 3 `compute_batch_costs()` keys (`actual_material_cost_verified`, `actual_material_cost`, `additional_actual_expenses`, `total_actual_cost`). Verified exact `8,000` absorption (`100 KG * 80 WAC`).
4. **SQLAlchemy 2.0 Empty-Set `.where(..., False)` Clause (`backend/app/api/{accountant,accounting,finance,financial_reports,payroll}.py`):** Replaced Python `else False` with SQLAlchemy `else false()` across 16 clauses so org-wide journals (`branch_id IS NULL`) and empty branch/account sets never raise `ArgumentError`.
5. **Double JSON Stringification & Token Lookup in Phase 5 Frontend Components (`frontend/src/components/phase5/*.tsx`):** Live Playwright E2E caught that `apiRequest()` already calls `JSON.stringify(body)` and stores tokens via `getStoredToken()` (`sessionStorage`). Fixed across all 7 Phase 5 UI components; full-stack E2E immediately passed 100%.

---

## 52. Security Audit Summary (Phase 5)

- **Multi-Tenant & Branch Isolation:** Confirmed at both PostgreSQL RLS (`ENABLE + FORCE ROW LEVEL SECURITY` on all 76 tables) and Flask service authorization layers. Cross-org access to COA, journals, AP/AR invoices, employees, and PDF payslips returns `404`; cross-branch writes fail RLS and RBAC checks.
- **Double-Entry & Period Integrity:** Unbalanced journals rejected by both Pydantic/service validation and PostgreSQL `CHECK` constraint; locked accounting periods block posting unless explicitly reopened with an audited reason; posted entries cannot be edited directly.
- **Payroll Salary Privacy:** Confidential salary structures, PDF payslips, and employee bank account details are strictly gated by `payroll.salaries.view` / `accountant.payroll.salaries.view` (verified via automated tests for Branch Manager and default Accountant roles).
- **CSV Formula Injection & XSS/CSRF Protection:** All 18 Financial Reports + Payroll CSV exports sanitize leading `=`, `+`, `-`, `@`, `\t`, `\r` characters; HttpOnly cookies + CSRF validation + rate limiting + audit logging remain intact across all 240 API routes.

---

## 53. Known Limitations & Deployment Requirements

- **Open Bugs:** Zero open critical, high, or medium bugs in verified Phase 1–5 code.
- **Remaining Limitations:**
  1. Live external cloud Supabase Auth (`AUTH_PROVIDER=supabase`), Render, and Vercel deployments were not executed because no external cloud credentials exist in the local workspace (Phase 6 SaaS subscriptions & cloud deployment intentionally deferred).
  2. Multi-worker horizontal production scaling requires replacing the in-memory `SlidingWindowRateLimiter` with Redis.
  3. Two pre-existing benign `PyJWT` `InsecureKeyLengthWarning` warnings remain in `backend/tests/test_auth.py` (test-only 24-byte key).
  4. Bank reconciliation currently matches recorded transactions against entered statement references; automated bank-statement CSV/OFX import parsing can be layered on top in a future enhancement.

---

## 54. Assessment

**PHASE 5 COMPLETE & VERIFIED END-TO-END — READY FOR PHASE 6 (SAAS SUBSCRIPTIONS, BILLING & PRODUCTION DEPLOYMENT)** (pending external cloud Supabase/Render/Vercel credentials).

---
---

# PART VI — PHASE 6: SAAS SUBSCRIPTIONS, BILLING, DEPLOYMENT & FINAL PRODUCTION READINESS

---

## 55. Phase 6 Pre-Implementation Audit & Scope

Baseline verification of the repository prior to Phase 6 confirmed exact Phase 1–5 counts (**76** PostgreSQL tables, **115** canonical permissions, **240** Flask `/api/*` routes, **112** Next.js App Router routes), existing Phase 1 `subscriptions` table (`id`, `organization_id`, `plan_code`, `status`, `trial_ends_at`, `max_branches`, `max_users`), and existing deployment manifests (`render.yaml`, `frontend/vercel.json`, `backend/.env.example`, `frontend/.env.example`).

Phase 6 extended the existing `subscriptions` table (no duplicate subscription table created) and added full multi-tenant SaaS monetization, backend-enforced quotas/feature flags, provider-independent checkout & signed webhooks, SaaS billing/PDFs with Phase 5 GL posting, Platform Super Admin console, Redis distributed rate limiting, platform notifications, and production deployment preparation — preserving 100% of Phases 1–5 with zero regressions.

---

## 56. Phase 6 Database Schema, Migrations & RLS (**85 Total Tables**, **125 Canonical Permissions**)

### SQL & Alembic Migrations Added
- `database/migrations/016_phase6_saas_subscriptions_billing_schema.sql` — Extends `subscriptions` (plan FK, billing cycle, current period dates, grace period, cancellation metadata, billing profile fields), adds `user_profiles.is_platform_super_admin`, extends `journal_entries.source_type` (`subscription_invoice`, `subscription_payment`), adds **9 new tables** (`subscription_plans`, `subscription_plan_features`, `subscription_history`, `usage_tracking`, `subscription_invoices`, `subscription_invoice_items`, `payment_transactions`, `webhook_events`, `platform_notifications`, `platform_audit_logs` — total **85 tables** across Phases 1–6, accounting for existing `subscriptions`), and seeds 4 configurable default plans (`free_trial`, `basic`, `professional`, `enterprise`).
- `database/migrations/017_phase6_saas_rls.sql` — Adds `app_is_platform_super_admin()` session helper, enables `ENABLE + FORCE ROW LEVEL SECURITY` on all 9 new tables, grants least-privilege access to `erp_app_user`, and scopes tenant tables strictly by `organization_id` while restricting `platform_audit_logs` and cross-tenant oversight strictly to verified Platform Super Admins.
- `database/migrations/018_phase6_seed_saas_permissions.sql` — Adds **+10 canonical permissions** (`subscription.view`, `subscription.manage`, `billing.view`, `billing.manage`, `billing.pay`, `usage.view`, `notifications.view`, `notifications.manage`, `accountant.billing.view`, `platform.super_admin`), bringing the platform total to **125 canonical permissions**.
- `backend/migrations/versions/20261206_0006_phase6_saas_billing_production.py` — Reversible Alembic revision (`0005 → 0006`) with full `downgrade()` support.

---

## 57. Configurable SaaS Plans, Lifecycle & Backend-Enforced Usage Limits

Implemented in `backend/app/services/subscription_service.py` and `backend/app/models/saas.py`:
- **4 Seeded Configurable Plans:** `free_trial` (PKR 0, 14-day trial, 5 users, 2 branches, 2 districts), `basic` (PKR 9,900/mo or 99,000/yr, 15 users, 4 branches), `professional` (PKR 24,900/mo or 249,000/yr, 50 users, 15 branches, payroll/production/reports enabled), `enterprise` (PKR 59,900/mo or 599,000/yr, 500 users, 100 branches, all features enabled). All limits, prices, trial days, grace periods, and feature flags are database-driven (`subscription_plans` + `subscription_plan_features`), never hardcoded.
- **Full Subscription Lifecycle:** `trial`, `active`, `past_due`, `suspended`, `cancelled`, `expired`, with grace-period evaluation, upgrade/downgrade/renewal invoice generation, immediate or period-end cancellation, and immutable `subscription_history` records. **Zero historical ERP data is ever deleted on cancellation or expiry.**
- **Row-Locked Backend Quota & Feature Enforcement:**
  - `enforce_resource_limit()` locks the organization's `subscriptions` row (`FOR UPDATE`) to prevent race-condition quota bypasses and is wired into `backend/app/api/users.py` (`users`), `branches.py` (`branches`), and `districts.py` (`districts`), returning structured HTTP `402`/`403` `PLAN_LIMIT_EXCEEDED` responses with live usage vs limit metadata.
  - `enforce_feature_access()` enforces plan feature gating (e.g., `payroll` module wired into `backend/app/api/payroll.py`), returning `FEATURE_NOT_IN_PLAN`.
  - Organization registration (`backend/app/services/provisioning_service.py`) automatically binds the initial `free_trial` plan, logs `trial_started` in `subscription_history`, and emits a `trial_starting` platform notification.

---

## 58. Provider-Independent Payment Gateway, Webhooks, SaaS Invoicing & GL Posting

Implemented in `backend/app/services/payment_gateway.py` and `backend/app/services/billing_service.py`:
- **Provider Abstraction:** `SandboxPaymentProvider` (active default for local/staging verification) and `StripeCompatibleProvider` (ready for real `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` without hardcoding credentials).
- **Security Rules Enforced:**
  - Never stores raw card numbers, CVV, or bank credentials — stores only sanitized method summaries (`Visa •••• 4242`) and provider session/transaction IDs.
  - Never marks an invoice paid on a bare frontend redirect — requires server-side payment verification (`/api/v1/saas/payments/verify`) or HMAC-SHA256 signed webhook verification (`/api/v1/saas/webhooks/<provider>`).
  - Webhook processing is strictly idempotent (`webhook_events` unique `(provider, provider_event_id)`), rejects invalid/missing signatures (`401`), and is safely exempted from browser CSRF cookie validation in `backend/app/security/csrf.py`.
- **SaaS Invoicing & PDF Generation:** Separate `subscription_invoices` & `subscription_invoice_items` tables (distinct from Phase 4/5 customer sales invoices) with org-scoped unique invoice numbering (`SAAS-INV-YYYYMM-<ORG6>-NNNN`), downloadable PDF invoices (`/api/v1/saas/invoices/<id>/pdf`), downloadable PDF payment receipts (`/api/v1/saas/payments/<id>/receipt.pdf`), and refund handling.
- **Phase 5 Double-Entry GL Integration:** When an organization has initialized its Chart of Accounts, issuing or paying a SaaS subscription invoice automatically posts balanced double-entry journal entries (`source_type='subscription_invoice'` / `'subscription_payment'`) into Phase 5 GL without breaking organizations that have not yet enabled COA.

---

## 59. Platform Super Admin, Audit Trail & Notifications

- **Strict Backend Super Admin Isolation:** `@require_super_admin` decorator (`backend/app/security/rbac.py`) verifies `user_profiles.is_platform_super_admin` directly from PostgreSQL (never trusting client headers or frontend claims) and binds `app.is_platform_super_admin = 'true'` in the transaction RLS context. Ordinary Org Admins and Accountants receive `403 FORBIDDEN` on `/api/v1/super-admin/*` and are redirected away from `/super-admin/*` by Next.js middleware & layout guards.
- **Super Admin Capabilities (`/api/v1/super-admin/*`):** Platform KPIs (total orgs, active/trial/past_due/expired/suspended counts, MRR, ARR, payment totals, active rate limiter backend), organization listing/search, audited org suspend/activate with mandatory reason, manual plan assignment, subscription plan CRUD, and immutable `platform_audit_logs` viewer.
- **Platform Notifications:** Persists in-app notifications (`trial_starting`, `invoice_generated`, `payment_succeeded`, `payment_failed`, `subscription_cancelled`, `organization_suspended`, `organization_activated`) with read tracking (`POST /api/v1/saas/notifications/<id>/read`) and retry support. When `EMAIL_PROVIDER=unconfigured` (default without SMTP credentials), email channel logs honestly record `delivery_status='skipped_unconfigured'` rather than faking email delivery.

---

## 60. Redis Distributed Rate Limiting & Production Security Hardening

- **Redis Sliding-Window Rate Limiter (`backend/app/security/rate_limit.py`):** Upgraded `SlidingWindowRateLimiter` to use atomic Redis sorted-set pipelines (`ZREMRANGEBYSCORE`, `ZCARD`, `ZADD`, `EXPIRE`) across Gunicorn workers whenever `REDIS_URL` is configured (or an injected client is bound), with safe configurable fail-open/fail-closed behavior and automatic in-memory fallback for local single-process development. Added `redis>=5.0.0` to `backend/requirements.txt` and verified multi-worker atomic throttling via `fakeredis` in `test_super_admin_and_redis_ratelimit.py`.
- **Dual Rate-Limit Tiers:** Dedicated auth rate limiting (`RATE_LIMIT_AUTH_MAX_REQUESTS=15 / 60s`) plus global API rate limiting (`RATE_LIMIT_API_MAX_REQUESTS=300 / 60s`) registered in `backend/app/__init__.py`.
- **Health Endpoint (`/api/v1/health`):** Updated to report `"phase": 6`, live DB connectivity, `auth_provider`, `rate_limiter_backend` (`redis` or `in_memory`), and `payment_provider` (`sandbox` or `stripe`) without exposing secrets.
- **Production Config Validation (`backend/app/config.py`):** Blocks production startup if `JWT_SECRET_KEY` is weak/default or required Supabase variables are missing when `AUTH_PROVIDER=supabase`.

---

## 61. Phase 6 API & Frontend Surface (**271 API Routes**, **123 Frontend Routes**)

- **Backend API (+31 routes → 271 total `/api/*` routes):**
  - `backend/app/api/subscriptions.py` (`/api/v1/saas/*`): plans, current subscription & usage, plan change, renew, cancel, billing profile, subscription history, invoices, invoice PDF, checkout session, server-side payment verify, payments list, payment receipt PDF, refund, signed webhooks (`/api/v1/saas/webhooks/<provider>`), notifications list/mark-read/retry, payment provider status.
  - `backend/app/api/super_admin.py` (`/api/v1/super-admin/*`): platform dashboard KPIs/MRR/ARR, organizations list/suspend/activate, subscriptions list/assign-plan, plans CRUD, platform audit logs.
- **Frontend Routes (+11 routes → 123 total Next.js App Routes: 119 static + 4 dynamic `[id]`):**
  - Shared client workspaces: `frontend/src/components/phase6/BillingPortalView.tsx` and `SuperAdminView.tsx`; updated `AppShell.tsx`, `middleware.ts`, `(app)/layout.tsx`, and `lib/types.ts`.
  - **Admin Billing (6):** `/admin/billing`, `/admin/billing/plans`, `/admin/billing/subscription`, `/admin/billing/invoices`, `/admin/billing/usage`, `/admin/billing/notifications`.
  - **Accountant Read-Only Billing (1):** `/accountant/billing`.
  - **Platform Super Admin (4):** `/super-admin`, `/super-admin/organizations`, `/super-admin/subscriptions`, `/super-admin/audit-logs`.

---

## 62. Production Deployment, Backup & Disaster Recovery Runbook

Updated deployment manifests (without executing unauthorized live deployments or injecting fake credentials):
- `render.yaml` — Gunicorn (`--workers 2 --threads 4 --timeout 120 wsgi:app`), `/api/v1/health`, `FLASK_ENV=production`, `AUTH_PROVIDER=supabase`, `COOKIE_SECURE=true`, `COOKIE_SAMESITE=None`, `DB_ENFORCE_RLS_ROLE=erp_app_user`, and sync-false placeholders for `DATABASE_URL`, Supabase secrets, `CORS_ALLOWED_ORIGINS`, `REDIS_URL`, Stripe keys, `PAYMENT_WEBHOOK_SECRET`, and `SMTP_HOST`.
- `backend/.env.example` & `frontend/.env.example` — Complete documented Phase 6 environment variable templates.
- `frontend/vercel.json` & `frontend/next.config.ts` — Next.js build settings and hardened security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `poweredByHeader: false`).

### Database Backup, Restore & Cutover Checklist
1. **Managed Backups & PITR (Supabase PostgreSQL):** Enable automated daily backups + Point-in-Time Recovery (PITR) on the production Supabase project before onboarding paying tenants.
2. **Logical Encrypted Exports:** Schedule automated `pg_dump --format=custom --no-owner --no-privileges` snapshots encrypted at rest in off-site object storage with 30-day retention.
3. **Migration Safety Protocol:** Always take a pre-migration snapshot, run `alembic upgrade head` in staging first, verify `alembic current`, and keep `downgrade()` tested before production rollout.
4. **Quarterly Restore Drill:** Restore the latest `pg_dump` / PITR snapshot into an isolated staging database and run `node --liftoff-only database/verify_rls.mjs` plus smoke checks to confirm RLS, row counts, and ledger balances survive restoration intact.
5. **Cutover Sequence:** Provision Supabase DB + Auth → apply migrations `001`–`018` (`alembic upgrade head`) → provision managed Redis (`REDIS_URL`) → deploy Render backend with `COOKIE_SECURE=true`, `COOKIE_SAMESITE=None`, `CORS_ALLOWED_ORIGINS=https://<vercel-domain>` → deploy Vercel frontend with `NEXT_PUBLIC_API_BASE_URL=https://<render-domain>` → configure Stripe live webhook endpoint (`https://<render-domain>/api/v1/saas/webhooks/stripe`) and verified SMTP provider → promote initial platform owner with `is_platform_super_admin=true` via SQL migration/console.

---

## 63. Phase 6 & Full Regression Verification Results

| Suite | Command | Result | Details |
|-------|---------|--------|---------|
| **PostgreSQL Schema & RLS (Phases 1–6)** | `node --liftoff-only database/verify_rls.mjs` | **PASSED (exit 0)** | Verified all 18 SQL migrations (`001`–`018`), exact **85 tables**, **125 canonical permissions**, **4 default SaaS plans**, fail-closed RLS, Org A/B & Branch A1/A2 isolation, and Platform Super Admin RLS isolation |
| **Full Backend Pytest Suite (Phases 1–6)** | `python -u -m pytest -v --tb=short` (in `backend/`) | **PASSED (28/28 in 70.75s)** | **10 P1 + 5 P2 + 4 P3 + 3 P4 + 3 P5 + 3 P6** (`test_saas_subscriptions_usage.py`, `test_saas_billing_payments_webhooks.py`, `test_super_admin_and_redis_ratelimit.py`); 0 failures, 0 errors (2 benign pre-existing `PyJWT` key-length warnings in `test_auth.py`) |
| **Backend API Route Count Audit** | Flask `app.url_map` inspection | **VERIFIED (271 routes)** | Exact count of registered `/api/*` endpoints across Phases 1–6 (`+31` in Phase 6) |
| **Frontend TypeScript Typecheck** | `npm.cmd run typecheck` (in `frontend/`) | **PASSED (0 errors)** | Clean `tsc --noEmit` across all Phases 1–6 components and 123 routes |
| **Frontend Production Build** | `npm.cmd run build` (in `frontend/`) | **PASSED (123 routes)** | `Next.js 15.5.29` compiled in `64s`, 0 ESLint errors, **119 static + 4 dynamic `[id]` routes** + middleware (`34 kB`) |
| **Frontend Secret Exposure Scan** | PowerShell `Select-String` on `frontend/src` | **PASSED (0 leaks)** | Zero references to `SERVICE_ROLE`, `SUPABASE_JWT_SECRET`, `DATABASE_URL`, `STRIPE_SECRET_KEY`, `PAYMENT_WEBHOOK_SECRET`, or `JWT_SECRET_KEY` |
| **Full-Stack Playwright E2E & Responsive** | `python -u tools/verify_e2e.py` | **PASSED (3m47s, exit 0)** | Live PostgreSQL + Alembic (`0001`→`0006`) + Flask `:5000` + Next.js `:3000`: verified Phases 1–5 end-to-end + Phase 6 `/admin/billing`, `/admin/billing/plans` switch to Professional, `/admin/billing/invoices` Sandbox checkout & server-side verify (`paid`/`succeeded`), usage, notifications, non-super-admin redirect from `/super-admin`, Accountant read-only `/accountant/billing` (no pay button) & `/super-admin` block, and Desktop/Tablet/Mobile `0px` overflow + mobile drawer across Phases 1–6 |

---

## 64. Bugs Discovered & Fixed During Phase 6 Verification

1. **Multi-Tenant Global Invoice Number Collision under RLS (`backend/app/services/billing_service.py`):** `_next_saas_number()` initially counted only RLS-visible rows for the caller's tenant (`0` for Org B), generating a duplicate `SAAS-INV-YYYYMM-00001` that violated global `uq_sub_inv_num`. Fixed by embedding a 6-character tenant prefix (`SAAS-INV-YYYYMM-<ORG6>-0001`). Verified across multi-org billing tests.
2. **Cross-Org `audit_logs` Composite FK Violation on Super Admin Actions (`backend/app/services/subscription_service.py`):** When a Platform Super Admin (belonging to Platform HQ) suspended or reassigned a target tenant's subscription, inserting the Super Admin's `actor_user_id` into the target tenant's `audit_logs` violated `fk_audit_org_actor`. Fixed by setting `actor_user_id=None` on tenant `audit_logs` when `is_platform_action=True` while preserving `platform_actor_user_id` in `details` and logging full actor identity in `platform_audit_logs`.
3. **Health Endpoint Rate-Limiter Attribute (`backend/app/api/health.py`):** `/api/v1/health` called `rate_limiter.backend_name()` instead of reading the `@property` `rate_limiter.backend_mode`, caught immediately by live `verify_e2e.py` startup. Fixed and verified (`200 OK` + full E2E green).

---

## 65. Honest Production Readiness Matrix

| Category | Status & Verified Scope |
|----------|-------------------------|
| **1. Locally Implemented & Tested** | Complete Phases 1–6 ERP & SaaS platform: **85 PostgreSQL tables** with `FORCE RLS`, **125 permissions**, **271 Flask API routes**, **123 Next.js routes**, configurable subscription plans, lifecycle, row-locked quota/feature enforcement, Sandbox + Stripe-compatible payment gateway, HMAC-signed idempotent webhooks, PDF invoices/receipts, Phase 5 GL auto-posting, Platform Super Admin console, Redis distributed rate limiter (verified via `fakeredis`), platform notifications, `verify_rls.mjs`, `28/28` pytest tests, `tsc --noEmit`, `next build`, secret scan, and full-stack Playwright E2E + responsive checks. |
| **2. Externally Configured** | **None in workspace.** Deployment manifests (`render.yaml`, `frontend/vercel.json`, `backend/.env.example`, `frontend/.env.example`) are prepared with all required keys, but no external cloud accounts or API keys are provisioned in this local environment. |
| **3. Live Production Verified** | **Not yet executed.** Live cloud Supabase Auth (`AUTH_PROVIDER=supabase`), managed Redis (`REDIS_URL`), Render backend, Vercel frontend, live Stripe webhooks, and live SMTP email delivery have **not** been tested against external cloud infrastructure. |
| **4. Still Pending Before Live Go-Live** | 1. Provision production Supabase PostgreSQL + Auth, run `alembic upgrade head`, and enable daily backups + PITR.<br>2. Provision managed Redis (`REDIS_URL`) for multi-worker rate limiting.<br>3. Deploy backend to Render (`COOKIE_SECURE=true`, `COOKIE_SAMESITE=None`, strong `JWT_SECRET_KEY`, exact `CORS_ALLOWED_ORIGINS`) and frontend to Vercel.<br>4. Provision real Stripe merchant keys (`STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`), register live webhook URL, and set `PAYMENT_PROVIDER=stripe`.<br>5. Configure transactional SMTP/email provider credentials to replace `EMAIL_PROVIDER=unconfigured`.<br>6. Execute live post-deploy smoke test (HTTPS cookie auth, Supabase JWT verification, Stripe test-mode webhook delivery, and PITR restore drill). |

---

## 66. Final Assessment

**PHASES 1–6 COMPLETE & VERIFIED END-TO-END LOCALLY — PRODUCTION DEPLOYMENT READY** (awaiting authorized external cloud provisioning for Supabase, Redis, Render, Vercel, Stripe, and SMTP).

---

## 67. Post-Phase 6 Dummy / Auto-Generated Data Audit, Cleanup & Performance Hardening

### 67.1 Full Project & Database Audit Classification

An exhaustive inspection was performed across all 18 SQL migrations (`database/migrations/`), backend provisioning/API services (`backend/app/`), frontend screens (`frontend/src/`), and the local persistent PostgreSQL database (`tools/pglite-server/.pgdata`).

| Classification | Source | Items Found | Action Taken |
|----------------|--------|-------------|--------------|
| **Confirmed Dummy / Automated Test Record** | Local DB (`tools/pglite-server/.pgdata`) | Automated smoke-test organization **`Step0 Smoke Mill`** (`<REDACTED_TEST_ORG_UUID>`, `step0-smoke@example.com`, created during Phase 4 Step 0 smoke test) + its 257 dependent rows (`1` owner user `Smoke Owner`, `1` auto-created `starter_trial` subscription, `5` roles, `245` role-permissions, `2` `product_units`, `2` `audit_logs`) | **SAFELY REMOVED** in an atomic FK-ordered transaction (`UPDATE organizations SET owner_user_id = NULL` → ordered deletes across child tables → `DELETE FROM organizations`), leaving zero broken FKs |
| **Prefilled Sample Form Values** | Frontend UI (`frontend/src/components/`) | Pre-populated sample business values in 6 views: `ProductCatalogView.tsx` (`"Broiler Starter"`, `"500"`, `"25, 40, 50"`), `PayrollView.tsx` (`"Production"`, `"Mill Operator"`, `"45000"`, `"400"`, `"5000"`), `PayablesView.tsx` (`"100"`, `"80"`), `ReceivablesView.tsx` (`"100"`, `"150"`), `ExpensesAndTaxesView.tsx` (`"10"`, `"FY 2026"`, `"FY2026"`), `SuperAdminView.tsx` (`"25000"`, `"250000"`, `"50"`, `"15"`) | **CLEARED** to empty strings `""` (or `"0"` for optional thresholds/OT rate) with non-submitting HTML `placeholder` hints only; `tools/verify_e2e.py` updated to enter values explicitly |
| **Genuine User-Created Business Data** | Local DB (`tools/pglite-server/.pgdata`) | 2 genuine user-registered organizations: **`[REDACTED_TENANT_1]`** (`[REDACTED_EMAIL]`) and **`[REDACTED_TENANT_2]`** (`[REDACTED_EMAIL]`), their 6 user accounts, active trial subscriptions, subscription history, notifications, audit logs, and user-created product category `Grain` | **PRESERVED 100% UNTOUCHED** |
| **Legitimate System Catalogs & Configuration** | SQL Migrations (`003`–`018`) & Local DB | **125** canonical RBAC `permissions`, **4** configurable SaaS `subscription_plans` (`starter_trial`, `basic`, `professional`, `enterprise`), **1** `platform_settings` (`billing_defaults`), `alembic_version`, and `KG`/`BAG` standard measurement units provisioned on genuine user registration | **PRESERVED 100% UNTOUCHED** |
| **On-Demand User-Triggered Templates & Live Dashboards** | Backend Services & APIs | Optional `seed_feedmill_coa_template()` (only executes when an admin explicitly clicks *"Apply Feed Mill Starter Template"*); all Admin, Accountant, Inventory, Production, Commercial, Financial, and Super Admin dashboards/reports query live PostgreSQL rows (zero fake or hardcoded statistics found); `backend/tests/` and `tools/verify_e2e.py` use ephemeral `memory://` DB instances only | **PRESERVED & VERIFIED** |

### 67.2 Additional Fixes & Full-Stack Performance Hardening Applied
- **User Creation Validation UX (`backend/app/api/helpers.py`, `backend/app/schemas/payloads.py`, `frontend/src/lib/api.ts`, `frontend/src/app/(app)/admin/users/page.tsx`):** Surfaced specific field-level validation messages instead of generic `"Request payload validation failed."`, normalized optional empty strings to `None`, and added inline error banners + password guidance inside the Add User modal.
- **Backend RLS & Auth Query Optimization (`backend/app/security/rls.py`, `backend/app/security/rbac.py`, `backend/app/api/dashboard.py`, `backend/app/__init__.py`):** Consolidated 6 separate `set_config` calls into 1 SQL query, eliminated duplicate `apply_rls_to_connection` invocations per transaction, merged 5 sequential auth lookup queries into 1 joined PostgreSQL query (cutting per-request pre-handler round-trips from ~34 down to 6), removed duplicate dashboard branch query, and added stdlib `gzip` compression for API responses ≥ 1 KB.
- **Frontend Speed Optimization (`frontend/package.json`, `frontend/next.config.ts`, `frontend/src/components/AppShell.tsx`, `frontend/src/lib/auth-context.tsx`):** Enabled Next.js 15 `--turbopack` in `dev`, added `optimizePackageImports: ["lucide-react"]`, disabled aggressive 70-link sidebar prefetch storm (`prefetch={false}`), lazy-mounted mobile drawer nav items, converted permission checks to O(1) `Set`, and added instant `sessionStorage` hydration with background `/api/v1/auth/me` revalidation.

### 67.3 Post-Cleanup Verification Results
- `node --liftoff-only database/verify_rls.mjs` — **PASSED** (18 migrations, 85 tables, 125 permissions, 4 subscription plans, fail-closed tenant/branch/Super Admin RLS).
- `python -u -m pytest -v --tb=short` (in `backend/`) — **PASSED (28/28, 0 failures)** across Phases 1–6.
- `npm.cmd run typecheck` (in `frontend/`) — **PASSED (0 TypeScript errors)**.


---

# PART VII — COMPLETE FUNCTIONAL AUDIT, FIXES & END-TO-END VERIFICATION

## 68. Executive Summary of Audit Findings

A comprehensive, code-level and live full-stack functional audit was performed across all **8 modules (A–H)**, **85 PostgreSQL tables**, **125 canonical permissions**, **281 backend Flask API routes** (`+10` business invoice/receipt endpoints added during this audit), and **123 Next.js App Router pages**.

### Audit Outcome Summary
- **Backend Security & Scope Isolation Hardened:** Closed critical `?branch_id=` authorization bypasses in General Ledger (`GET /api/v1/accounting/ledger`), all 18 Financial Reports (`GET /api/v1/reports/financial/*`), Payroll endpoints (`PUT /employees/:id`, run submit/approve/post/pay, payslip PDF, list filters), Inventory Transfers/Dashboard pending transfers, and AP/AR branch filters (including district-level scope support and safe UUID validation returning `400` on malformed UUIDs and `403` on unauthorized branches).
- **Reporting & Date-Filter Accuracy Fixed:** Fixed same-day `date_to` exclusion in Inventory Reports (`end_of_day=True`), wired missing `date_from`/`date_to` filters and out-of-window PO/SO number hydration in Commercial Receiving/Dispatch reports, stripped internal `*_id` UUID columns from Financial/Production tables and Financial PDF exports, and removed `.slice(0, 8)` column truncation in Inventory Reports.
- **Complete Business & SaaS Invoice & Payment Lifecycle Delivered:** Added full Draft/Post, View Detail Modal, Edit Draft, Cancel with automatic GL reversal, Download PDF, Print Invoice/Receipt, Multi-Line Items, Discount, Row-level Pay/Collect, Client & Server Overpayment Protection, Duplicate Payment Prevention, Overdue Detection, Payment Receipt/Voucher PDFs, and live Supplier/Customer outstanding balances.
- **Missing UI Controls, CRUD Gaps & Role Bugs Fixed:** Added Edit User & Reactivate User, Edit Supplier & Edit Customer with full fields/categories, Edit Employee & status transitions, interactive Payroll Allowance/Deduction & Attendance/Overtime/Bonus capture, Journal line removal & line preview modal, Expense GL fallback & Tax Rate toggle & Fiscal Year Close, Cash/Bank reconciliation filter, Production Output KG fallback, Transfer partial-receipt bag math (`kg_per_bag_snapshot`), Billing permission gating (`subscription.manage` vs `billing.manage`), Auto-Renew toggle, Refund & Notification Retry buttons, and Super Admin Edit/Toggle Plan & Assign Plan controls.
- **Full Automated Verification Passed:** `database/verify_rls.mjs` (**PASSED**), Backend `pytest` (**30/30 PASSED** in `60.96s`), Frontend `tsc --noEmit` (**PASSED, 0 errors**), Frontend `next build` (**PASSED, 123 routes, 0 ESLint errors**), Secret Exposure Scan (**PASSED, 0 leaks**), and Full-Stack Playwright E2E + Responsive Suite (`tools/verify_e2e.py`, **PASSED, exit code 0**).

---

## 69. Missing UI Controls & Data-Entry Gaps Found and Fixed

| Module / Screen | Gap Discovered in Audit | Fix Implemented | Status |
|---|---|---|---|
| **Users (`/admin/users`)** | Missing Edit User form, missing Reactivate User button for deactivated accounts, and missing `phone`/`job_title` inputs | Added Edit User modal (`PATCH /api/v1/users/:id`), Reactivate button, and `phone`/`job_title` inputs | **FIXED & VERIFIED** |
| **Permissions (`/admin/permissions`)** | Clicking a role triggered full loading flash due to `useEffect` dependency on `selectedRole` | Decoupled role selection from initial fetch | **FIXED & VERIFIED** |
| **Organization Settings (`/admin/organization`)** | Stale "future phase" placeholder text for Billing | Replaced with active navigation link to `/admin/billing` | **FIXED & VERIFIED** |
| **Inventory Ledger (`/admin/inventory/ledger`)** | Missing 6 transaction types (`production_issue`, `production_output`, `production_return`, `purchase_receipt`, `sales_dispatch`, `transfer_cancel`) and unlinked warehouse dropdown | Added all missing transaction types and linked warehouse filter to selected branch | **FIXED & VERIFIED** |
| **Inventory Transfers (`/admin/inventory/transfers`)** | Partial-receipt BAG pre-fill ignored `in_transit_remaining_kg` and referenced wrong field | Fixed to compute `Math.floor(in_transit_remaining_kg / kg_per_bag_snapshot)` | **FIXED & VERIFIED** |
| **Inventory Reports (`/admin/inventory/reports`)** | Table truncated columns after 8 (`Object.keys(...).slice(0, 8)`) | Removed `.slice(0, 8)` cap so all report columns render | **FIXED & VERIFIED** |
| **Production Outputs (`/admin/production/outputs`)** | Finished products with zero active packagings left `input_unit="BAG"` blocking submission | Auto-switches `input_unit` to `"KG"` when no active packagings exist | **FIXED & VERIFIED** |
| **Production Reports (`/admin/production/reports`)** | Displayed raw `*_id` UUID columns in report tables | Filtered out internal `*_id` UUID columns | **FIXED & VERIFIED** |
| **Suppliers (`/admin/purchases/suppliers` & `[id]`)** | Missing Edit Supplier modal, missing `email`/`city`/`address` fields, missing `equipment` category, no live AP balance on detail page | Added Edit Supplier modal, full fields/categories, and live AP Balance Due card | **FIXED & VERIFIED** |
| **Customers (`/admin/sales/customers` & `[id]`)** | Missing Edit Customer modal, missing `email`/`city`/`address` fields, missing `retailer`/`other` categories, no live AR balance on detail page | Added Edit Customer modal, full fields/categories, and live AR Balance Due card | **FIXED & VERIFIED** |
| **Accountant Commercial (`/accountant/commercial`)** | Unhandled `Promise.all` failed whole page for partial-permission accountants; fetched `/api/v1/branches` instead of `/api/v1/accountant/branches` | Guarded optional calls with `.catch()` and switched to `/api/v1/accountant/branches` | **FIXED & VERIFIED** |
| **Journals (`/admin/accounting/journals`)** | Missing Remove Line button and missing Journal Lines detail view | Added Remove Line action and Journal Lines preview modal | **FIXED & VERIFIED** |
| **Cash & Bank (`/admin/finance/bank-reconciliation`)** | Dead ternary rendered all accounts instead of bank accounts in reconciliation mode | Filtered reconciliation selector to `account_type === "bank"` | **FIXED & VERIFIED** |
| **Expenses & Taxes (`/admin/finance/expenses`, `/taxes`)** | Expense categories allowed empty GL account; Post GL failed without fallback cash/bank; missing Tax active toggle and Close Fiscal Year button | Required default Expense GL, passed fallback `cash_bank_account_id`, added Tax Rate toggle and Close Fiscal Year action | **FIXED & VERIFIED** |
| **Financial Reports (`/admin/finance/reports` & all 18)** | Displayed raw internal `*_id` UUID columns in UI tables and exported UUIDs in PDFs | Filtered `*_id` columns in UI and backend `_pdf_response` | **FIXED & VERIFIED** |
| **Payroll (`/admin/payroll/*`)** | Users with `payroll.approve`/`payroll.pay` (without `payroll.process`) loaded empty runs; missing Edit Employee & status change; hardcoded `components.slice(0, 2)`; missing attendance/overtime/bonus capture; missing payment method/date/reference inputs | Fixed permission-based loading, added Edit Employee + status transitions, interactive Allowance/Deduction selector, Attendance/Overtime/Bonus override grid wired to `POST /api/v1/payroll/runs`, and full payment metadata inputs | **FIXED & VERIFIED** |
| **SaaS Billing (`/admin/billing/*`)** | Renew/Cancel gated on `billing.manage` instead of `subscription.manage`; sub-pages 403'd without `subscription.view`; missing Print, Auto-Renew toggle, Refund, Notification Retry, and `markRead` error handling | Fixed permission gates, added `/usage` fallback, added Print Invoice/Receipt, Auto-Renew toggle, Refund action, Notification Retry, `try/catch` on `markRead`, and gateway-aware checkout redirect | **FIXED & VERIFIED** |
| **Platform Super Admin (`/super-admin/*`)** | Missing Edit Plan, Activate/Deactivate Plan, Assign Plan to Org, org status filter, and audit reason length validation | Added Edit Plan, Activate/Deactivate Plan, Assign Plan modal, org status filter, and min-3-char audit reason guard | **FIXED & VERIFIED** |

---

## 70. Complete Invoice & Payment System Audit & Fixes

Both **Business Invoices (AP Supplier Bills & AR Customer Invoices)** and **SaaS Subscription Invoices** were audited end-to-end against every lifecycle requirement:

### New Business Invoice & Receipt Endpoints Added (`+10` routes -> **281 total Flask `/api/*` routes**)
1. `GET /api/v1/finance/ap/invoices/<invoice_id>` — Full AP invoice detail (org info, supplier details, itemized lines, subtotal/discount/tax/total/paid/balance, linked payments)
2. `PATCH /api/v1/finance/ap/invoices/<invoice_id>` — Edit draft AP invoice (strictly blocked with `400` once posted/paid/cancelled)
3. `POST /api/v1/finance/ap/invoices/<invoice_id>/cancel` — Cancel draft or posted AP invoice (auto-generates GL reversal journal for posted invoices; blocks cancellation if payments exist)
4. `GET /api/v1/finance/ap/invoices/<invoice_id>/pdf` — Server-generated branded PDF Supplier Bill
5. `GET /api/v1/finance/ap/payments/<payment_id>/receipt.pdf` — Server-generated PDF Supplier Payment Voucher
6. `GET /api/v1/finance/ar/invoices/<invoice_id>` — Full AR invoice detail (org info, customer details, itemized lines, financial totals, linked receipts)
7. `PATCH /api/v1/finance/ar/invoices/<invoice_id>` — Edit draft AR invoice (strictly blocked once posted)
8. `POST /api/v1/finance/ar/invoices/<invoice_id>/cancel` — Cancel draft or posted AR invoice with automatic GL reversal
9. `GET /api/v1/finance/ar/invoices/<invoice_id>/pdf` — Server-generated branded PDF Customer Invoice
10. `GET /api/v1/finance/ar/payments/<payment_id>/receipt.pdf` — Server-generated PDF Customer Payment Receipt

### Verified Invoice & Payment Controls (`PASSED` via Pytest + Playwright)
- **Multi-line creation, discount, tax calculation & Draft vs Post Immediately** (`PayablesView.tsx`, `ReceivablesView.tsx`, `finance_service.py`) — **PASSED**
- **Invoice Status Transitions:** `draft` -> `posted` -> `partially_paid` -> `paid`; `overdue` detection when `due_date < today` and `balance_due > 0`; `cancelled` with GL reversal — **PASSED**
- **Partial & Multiple Payments:** Tested splitting a 10,000 invoice into 6,000 (`partially_paid`, balance `4,000`) + 4,000 (`paid`, balance `0`) via both pytest and live Playwright UI — **PASSED**
- **Overpayment Prevention:** Client-side guard + server-side atomic check rejecting payments exceeding `balance_due` (`400`) — **PASSED**
- **Duplicate Payment Prevention:** Idempotency key enforcement rejecting duplicate payment replay (`409` / idempotent return) — **PASSED**
- **PDF & Print Support:** Download Invoice PDF, Download Receipt/Voucher PDF, and clean browser Print view for AP, AR, and SaaS invoices/receipts — **PASSED**
- **Live Supplier/Customer Outstanding Balances:** `GET /api/v1/purchases/suppliers/:id` and `GET /api/v1/sales/customers/:id` now return live `outstanding_balance` aggregated from active AP/AR invoices and rendered on both detail pages — **PASSED**
- **SaaS Payment Gateway & Webhooks:** Sandbox checkout + server-side verification, HMAC-SHA256 webhook signature enforcement, replay idempotency, auto-renew toggle, and refund support — **PASSED**

---

## 71. Module-by-Module Functional Audit Results (Modules A–H)

| Module | Scope Verified | Result |
|---|---|---|
| **A. Organization & User Management** | Org registration, settings, districts, branches, user creation/edit/deactivate/reactivate, role & branch assignment, RBAC enforcement | **PASSED** |
| **B. Inventory Management** | Categories, raw materials, finished products, packagings (`KG`/`BAG`), warehouses, opening stock, receipts, issues, negative-stock prevention, adjustments, transfers (including partial receipt bag math), ledger (all transaction types), alerts, reports | **PASSED** |
| **C. Production & Manufacturing** | Formulas/BOMs & versions, plans, material requirements, material issues & stock deduction, returns, outputs (KG & BAG), wastage/variance, QC, costs, batch traceability, 16 UI screens | **PASSED** |
| **D. Purchases & Suppliers** | Supplier CRUD (incl. edit/contact/category/live AP balance), requisitions, POs, goods receiving (`+300 KG` -> inventory), purchase history & reports with date filtering | **PASSED** |
| **E. Sales & Customers** | Customer CRUD (incl. edit/contact/category/live AR balance), quotations, sales orders, fulfillment, dispatches (`-100 KG` -> inventory), sales reports with date filtering | **PASSED** |
| **F. Accounting & Finance** | CoA & starter template, fiscal years & close, periods, balanced double-entry journals (remove line + preview modal), GL with branch authorization, Cash/Bank & reconciliation filter, AP/AR full invoice & payment lifecycle, expenses, tax rates, all 18 financial reports + PDF/CSV | **PASSED** |
| **G. Payroll** | Employees CRUD (incl. edit & status), salary components & interactive structure builder, attendance/overtime/bonus per-run overrides, run submit/approve/post GL/pay, payslip PDF, branch/district isolation | **PASSED** |
| **H. SaaS Subscriptions, Billing & Super Admin** | Configurable plans (create/edit/toggle), org plan assignment, plan switching, quota enforcement, Sandbox payment verify, webhooks, auto-renew, refunds, notifications + retry, Super Admin audit logs & tenant isolation | **PASSED** |

---

## 72. Accounting, Integration, RBAC, Security & Dummy-Data Verification

- **Accounting & Financial Calculation Verification (`PASSED`):** Double-entry balance enforcement (`total_debit == total_credit`), Trial Balance, Profit & Loss, Balance Sheet, Cash Flow, AP/AR aging, GL reversal on invoice cancel, and Payroll GL posting verified via `test_accounting_finance_payroll.py` and `test_audit_invoices_security_and_fixes.py`.
- **Inventory, Production, Purchase & Sales Integration Verification (`PASSED`):** Confirmed stock increases on Opening Stock, Stock In, Purchase Receiving (`+300 KG`), and Production Output; confirmed stock decreases on Stock Out, Production Material Issue, and Sales Dispatch (`-100 KG`), with negative-stock prevention and full ledger reconciliation verified live in `tools/verify_e2e.py`.
- **Role, Permission & Access Control Verification (`PASSED`):** Verified 125 canonical permissions across Admin, Accountant (read-only billing, commercial review, strict redirect from `/admin/*` & `/super-admin`), Branch Manager, Production/Inventory roles, and Platform Super Admin.
- **Security, Tenant Isolation & Validation Verification (`PASSED`):**
  - `database/verify_rls.mjs`: Verified **85 tables** with `ENABLE + FORCE ROW LEVEL SECURITY`, fail-closed behavior, Org A/B isolation, Branch A1/A2 isolation, and Platform Super Admin isolation.
  - `test_audit_invoices_security_and_fixes.py`: Verified `?branch_id=<unauthorized>` returns **403**, malformed UUID returns **400**, across GL, Financial Reports, Payroll, and Finance APIs.
  - Frontend secret exposure scan (`frontend/src`): **0 leaks**.
- **Dummy / Auto-Generated Data Verification (`PASSED`):** Local DB (`tools/pglite-server/.pgdata`) contains zero dummy/smoke-test organizations (`Step0 Smoke Mill` removed in §67), frontend forms contain zero prefilled dummy values, and genuine user organizations (`[REDACTED_TENANT_1]`, `[REDACTED_TENANT_2]`), 4 SaaS subscription plans, and 125 permissions are preserved intact.

---

## 73. Test Execution Results Matrix

| Verification Suite | Command Executed | Status | Verified Result |
|---|---|---|---|
| **PostgreSQL Schema & RLS (85 Tables)** | `node --liftoff-only database/verify_rls.mjs` | **PASSED** | Exit 0; 18 migrations, 85 tables, 125 permissions, 4 SaaS plans, fail-closed tenant/branch/Super Admin RLS |
| **Full Backend Pytest Suite** | `python -u -m pytest -v --tb=short` (in `backend/`) | **PASSED** | **30/30 PASSED** in `60.96s` (0 failures; includes new `test_audit_invoices_security_and_fixes.py`) |
| **Backend Flask Route Count** | Flask `app.url_map` inspection | **PASSED** | Exact **281** `/api/*` routes (`+10` AP/AR invoice & receipt endpoints) |
| **Frontend TypeScript Typecheck** | `npm.cmd run typecheck` (`tsc --noEmit`) | **PASSED** | Exit 0; **0 TypeScript errors** |
| **Frontend Production Build & Lint** | `npm.cmd run build` (`next build`) | **PASSED** | Exit 0; **123 routes** (`119` static + `4` dynamic `[id]` + `34 kB` middleware), 0 ESLint/type errors |
| **Frontend Secret Leak Scan** | PowerShell `Select-String` across `frontend/src` | **PASSED** | **0 matches** for secrets/service keys |
| **Full-Stack Playwright E2E + Responsive** | `python -u tools/verify_e2e.py` | **PASSED** | Exit 0 (`7m53s`); live PGlite + Alembic + Flask + Next.js production server; all Phases 1–6 + Customer Invoice Create/View/Partial Pay/Settle + Desktop (`1280px`), Tablet (`768px`), Mobile (`375px` + drawer) `0px` overflow + Accountant isolation |
| **Live External Cloud Services** | Supabase Auth, Render, Vercel, live Stripe, managed Redis, live SMTP | **NOT TESTED** | No external cloud accounts or API keys provisioned in this local workspace |

---

## 74. Complete List of Files Modified / Added During Functional Audit

### Backend (`17` files: `16` modified, `1` added)
- `backend/app/__init__.py`, `backend/app/api/helpers.py`, `backend/app/schemas/payloads.py`, `backend/app/security/rbac.py`, `backend/app/security/rls.py`, `backend/app/api/dashboard.py` (validation UX + auth/RLS/gzip performance)
- `backend/app/api/accounting.py` (GL `?branch_id=` authorization fix)
- `backend/app/api/financial_reports.py` (18-report `?branch_id=` authorization, district filtering, PDF column cleanup)
- `backend/app/api/payroll.py` (branch/district scope enforcement across employee/run/payslip endpoints)
- `backend/app/api/inventory_reports.py` (`end_of_day=True` date_to fix + pending transfer scope filtering)
- `backend/app/api/commercial_reports.py` (receiving/dispatch date filters + PO/SO number hydration)
- `backend/app/schemas/accounting.py`, `backend/app/services/finance_service.py`, `backend/app/api/finance.py` (10 new AP/AR invoice detail/edit/cancel/PDF/receipt endpoints + district/UUID scope hardening)
- `backend/app/api/purchases.py`, `backend/app/api/sales.py` (live AP/AR `outstanding_balance` on supplier/customer detail)
- `backend/tests/test_audit_invoices_security_and_fixes.py` (**NEW** — comprehensive AP/AR invoice lifecycle, PDFs, balances, branch-isolation & date-filter regression tests)

### Frontend & Tooling (`30` files modified)
- `frontend/next.config.ts`, `frontend/package.json`, `frontend/src/lib/api.ts`, `frontend/src/lib/auth-context.tsx`, `frontend/src/components/AppShell.tsx`
- `frontend/src/lib/accounting-types.ts` (`InvoiceLineItem`, `notes`/`items` on AP/AR invoices, `cash_bank_account_id` on `ExpenseRecord`)
- `frontend/src/components/phase5/PayablesView.tsx`, `frontend/src/components/phase5/ReceivablesView.tsx`
- `frontend/src/components/phase5/CashBankView.tsx`, `frontend/src/components/phase5/ExpensesAndTaxesView.tsx`, `frontend/src/components/phase5/FinancialReportView.tsx`, `frontend/src/components/phase5/JournalsView.tsx`, `frontend/src/components/phase5/PayrollView.tsx`
- `frontend/src/components/phase6/BillingPortalView.tsx`, `frontend/src/components/phase6/SuperAdminView.tsx`
- `frontend/src/components/commercial/CommercialReportView.tsx`, `frontend/src/components/inventory/ProductCatalogView.tsx`
- `frontend/src/app/(app)/admin/users/page.tsx`, `frontend/src/app/(app)/admin/permissions/page.tsx`, `frontend/src/app/(app)/admin/organization/page.tsx`
- `frontend/src/app/(app)/admin/inventory/ledger/page.tsx`, `frontend/src/app/(app)/admin/inventory/reports/page.tsx`, `frontend/src/app/(app)/admin/inventory/transfers/page.tsx`
- `frontend/src/app/(app)/admin/production/outputs/page.tsx`, `frontend/src/app/(app)/admin/production/reports/page.tsx`
- `frontend/src/app/(app)/admin/purchases/suppliers/page.tsx`, `frontend/src/app/(app)/admin/purchases/suppliers/[id]/page.tsx`
- `frontend/src/app/(app)/admin/sales/customers/page.tsx`, `frontend/src/app/(app)/admin/sales/customers/[id]/page.tsx`
- `frontend/src/app/(app)/accountant/commercial/page.tsx`
- `tools/start_local_dev.ps1`, `tools/verify_e2e.py` (isolated port execution + live Business Customer Invoice/Partial/Full Payment E2E workflow)

---

## 75. Remaining Issues, Non-Blocking Polish Backlog & External Blockers

1. **External Infrastructure Not Yet Provisioned (`NOT TESTED` against live cloud):** Supabase Auth (`AUTH_PROVIDER=supabase`), managed Redis (`REDIS_URL`), Render backend deployment, Vercel frontend deployment, live Stripe webhook endpoint, and transactional SMTP credentials (`EMAIL_PROVIDER=unconfigured` — email invoice sending logs `skipped_unconfigured` honestly until SMTP keys are configured).
2. **Non-Blocking Low-Priority Functional Polish Backlog (Not Required for Core Stabilization):**
   - Standalone daily `attendance` table does not exist (working/present days, overtime hours, and bonuses are currently captured per payroll run via `POST /api/v1/payroll/runs`).
   - Draft Formula in-place editing UI on `/admin/production/formulas`, multi-line PO/SO creation forms on `/admin/purchases/orders` and `/admin/sales/orders`, and dedicated AP/AR Credit Notes UI can be added in a future UX iteration (backend models/APIs already support multi-line POs/SOs).
   - In `tools/verify_e2e.py`, one expected `400 (BAD REQUEST)` browser console entry appears during the deliberate negative-stock over-issue test confirming backend rejection.

---

## 76. Final Functional & Production Readiness Assessment

- **Local Functional Audit & End-to-End Verification Status:** **COMPLETE & PASSED** (85 PostgreSQL tables with `FORCE RLS`, 125 permissions, 281 backend API routes, 123 Next.js routes, 30/30 pytest, 0 TS/ESLint errors, 0 secret leaks, full-stack Playwright E2E + responsive `exit code 0`).
- **Production Deployment Status:** **READY FOR CLOUD PROVISIONING & CUTOVER** once authorized credentials for Supabase, Redis, Render, Vercel, Stripe, and SMTP are configured and post-deploy smoke tests are executed.


---

## Professional UI/UX Cleanup & Sidebar Navigation Improvements

### 1. Issues Discovered During Full Frontend Audit

1. **Sidebar Scroll Reset Root Cause (`frontend/src/components/AppShell.tsx`):**
   - **Previous Behavior:** The desktop `<aside>` was placed inside a `min-h-dvh` flex container without a viewport-bounded height (`h-dvh` / `sticky top-0`). Because all 10 navigation groups (~70+ links) were permanently expanded, `<aside>` grew taller than the viewport (~3,500px), so scrolling down to bottom modules (Payroll, Billing, Account) actually scrolled `window`. On every Next.js App Router navigation, Next.js scrolled `window` back to `y = 0`, resetting the sidebar to the very top.
   - **No Collapsible Navigation State:** All module sections remained permanently expanded with no way to collapse unused modules or persist expanded/collapsed state across navigations.
2. **AI-Generated / Template / Internal Architecture Copy Visible to End Users:**
   - Visible `"Phase 2"` references across 4 production, purchasing, and sales screens (`material-issues`, `requirements`, `receiving`, `fulfillment`).
   - Template / internal labels: `"Admin Control Plane"`, `"starter_trial"` / `"starter trial"` fallback labels, `"Tenant Metadata"`, `"Slug"`, `"Financial Reports (18)"`, `"Financial Reports Center (18 Reports)"`, `"Apply Feed Mill Starter Template"`, `"Pay (Sandbox Verify)"`, decorative `"Gateway: SANDBOX (SANDBOX MODE)"` dev badge, `"configure mappings via API"`, `"Rate Limiter Backend"` infra metric card, `"Authoritative KG Impact"`, `"immutable ledger"`, `"backend transactional availability checks"`, and `"Database-derived"` descriptions.
   - Raw snake_case delivery/action strings exposed in UI (`skipped_unconfigured`, `in_app`, raw `log.action` dot-codes).
   - Repetitive identical subtitle copied across all 7 Payroll sub-pages and inconsistent pagination (`"Prev"` vs `"Previous"`) and hyphenation (`"Branch-Wise"` vs `"Branch-wise"`).
3. **Dead / Unimplemented Buttons Check:** Audited all visible buttons across `frontend/src/` — **0 dead or unimplemented buttons** were found; every button triggers a live handler or form submission.
4. **Raw Anchor Link:** `frontend/src/app/(app)/admin/organization/page.tsx` used a raw `<a href="/admin/billing">` instead of Next.js `<Link>`, causing an unnecessary full-page reload.

---

### 2. Sidebar Navigation — Before vs. After

| Aspect | Previous Behavior | New Behavior (`AppShell.tsx` + `globals.css`) |
|---|---|---|
| **Scroll Container** | `<aside>` grew past viewport height; scrolling sidebar scrolled `window` | Desktop `<aside>` is `sticky top-0 h-dvh`; `<nav>` (`erp-sidebar-scroll`) scrolls 100% independently of `window` (`overscroll-behavior: contain`) |
| **Scroll Persistence** | Reset to `0px` on every route change | Preserved in ref + `sessionStorage` (`fm_erp_sidebar_scroll`) across route changes and reloads (verified `2830px -> 2798px -> 2798px` with `window.scrollY = 0`) |
| **Active Item Visibility** | User had to manually scroll down after navigating | Automatically checks `getBoundingClientRect()` on route change; calls `scrollIntoView({ block: "nearest" })` **only** when the active link is outside the visible sidebar viewport |
| **Collapsible Groups** | Permanently flat expanded list | Collapsible section buttons (`aria-expanded` + chevrons) with state persisted in `sessionStorage` (`fm_erp_sidebar_groups`); active route's group auto-opens without altering other groups |
| **Mobile Drawer** | Native `<dialog>` drawer | Preserved native `<dialog className="erp-drawer">` with `overscroll-behavior: contain`, independent `<nav>` scroll, and automatic active-item scroll-into-view on open |
| **Scrollbar Styling** | Unstyled native scrollbar | WCAG-compliant thin dark scrollbar (`scrollbar-width: thin`, `scrollbar-color: #64748b #0f172a`, >4:1 contrast) + `@supports not (scrollbar-color: auto)` WebKit fallback |

---

### 3. Generic / Template Copy Removed or Replaced & Buttons Improved

- **Navigation & Shell (`AppShell.tsx`):** `"Admin Control Plane"` → `"Operations & Admin"`; `"Financial Reports (18)"` → `"Financial Reports"`; `"Purchases & Sales (Read-Only)"` → `"Purchases & Sales"`; `"SaaS Billing (Read-Only)"` → `"Subscription & Billing"`; cleaner module headers (`Administration`, `Inventory`, `Production`, `Purchasing`, `Sales`, `Accounting`, `Finance`, `Payroll`, `Billing`, `Platform Admin`, `Account`).
- **Dashboards & Organization (`admin/page.tsx`, `admin/organization/page.tsx`, `accountant/page.tsx`, `accountant/commercial/page.tsx`):** Replaced the `"Subscription Plan" / "starter_trial" ("Trial Plan")` KPI card on the Admin Dashboard with a live **`Access Scope`** KPI (`Organization` / `District` / `Branch` linked to `/admin/organization`), mapped `starter_trial` to `"Standard"` on Organization Settings, replaced `"Tenant Metadata"`/`"Slug"` with `"Subscription & Account"`/`"Account ID"`, converted `<a href="/admin/billing">` to Next.js `<Link>`, formatted audit actions cleanly, standardized `"By Branch"` / `"By Supplier"` / `"By Customer"` / `"By Product"`, and added an actionable `"Create your first branch →"` empty state.
- **Billing & Super Admin (`BillingPortalView.tsx`, `SuperAdminView.tsx`):** Removed decorative `"Gateway: SANDBOX (SANDBOX MODE)"` dev badge from customer UI (only shown when live), renamed `"Pay (Sandbox Verify)"` → `"Pay Invoice"`, formatted notification channels/statuses cleanly (`In-App`, `Email`, `Email not configured`), dynamically labeled `"Trial Ends"` vs `"Next Billing Date"`, and replaced `"Rate Limiter Backend"` with `"Active Rate Protection"`.
- **Accounting, Finance & Payroll (`ChartOfAccountsView.tsx`, `ExpensesAndTaxesView.tsx`, `FinancialReportView.tsx`, `JournalsView.tsx`, `PayablesView.tsx`, `ReceivablesView.tsx`, `PayrollView.tsx`, `finance/reports/page.tsx`):** Renamed `"Apply Feed Mill Starter Template"` → `"Load Default Accounts"`, removed `"via API"` developer text from GL mappings empty state, gave each of the 7 Payroll modes its own specific subtitle, and cleaned up overly technical subtitles.
- **Inventory, Production, Purchases, Sales & Auth:** Removed all 5 visible `"Phase 2"` references (`material-issues`, `requirements`, `receiving`, `fulfillment`), replaced `"Authoritative KG Impact"`, `"immutable ledger"`, `"Verified from issue WAC"`, and `"Database-derived"` jargon with clear commercial ERP copy, and standardized pagination (`"Prev"` → `"Previous"`).

---

### 4. Exact Files Modified (`47` files: `46` frontend files + `tools/verify_e2e.py` — Zero Extra Report Files Created)

- `frontend/src/app/globals.css`, `frontend/src/components/AppShell.tsx`, `frontend/src/lib/api.ts`
- `frontend/src/app/layout.tsx`, `frontend/src/app/page.tsx`, `frontend/src/app/login/page.tsx`, `frontend/src/app/register/page.tsx`
- `frontend/src/app/(app)/admin/page.tsx`, `frontend/src/app/(app)/admin/organization/page.tsx`, `frontend/src/app/(app)/admin/permissions/page.tsx`, `frontend/src/app/(app)/admin/users/page.tsx`
- `frontend/src/app/(app)/accountant/page.tsx`, `frontend/src/app/(app)/accountant/commercial/page.tsx`, `frontend/src/app/(app)/accountant/finance/reports/page.tsx`, `frontend/src/app/(app)/admin/finance/reports/page.tsx`
- `frontend/src/app/(app)/admin/inventory/page.tsx`, `frontend/src/app/(app)/admin/inventory/categories/page.tsx`, `frontend/src/app/(app)/admin/inventory/units-packaging/page.tsx`, `frontend/src/app/(app)/admin/inventory/opening-stock/page.tsx`, `frontend/src/app/(app)/admin/inventory/stock-out/page.tsx`, `frontend/src/app/(app)/admin/inventory/adjustments/page.tsx`, `frontend/src/app/(app)/admin/inventory/transfers/page.tsx`, `frontend/src/app/(app)/admin/inventory/ledger/page.tsx`, `frontend/src/app/(app)/admin/inventory/reports/page.tsx`, `frontend/src/components/inventory/StockMovementView.tsx`
- `frontend/src/app/(app)/admin/production/page.tsx`, `frontend/src/app/(app)/admin/production/formulas/page.tsx`, `frontend/src/app/(app)/admin/production/requirements/page.tsx`, `frontend/src/app/(app)/admin/production/material-issues/page.tsx`, `frontend/src/app/(app)/admin/production/wastage-variance/page.tsx`, `frontend/src/app/(app)/admin/production/costs/page.tsx`
- `frontend/src/app/(app)/admin/purchases/suppliers/page.tsx`, `frontend/src/app/(app)/admin/purchases/receiving/page.tsx`, `frontend/src/app/(app)/admin/purchases/reports/page.tsx`
- `frontend/src/app/(app)/admin/sales/customers/page.tsx`, `frontend/src/app/(app)/admin/sales/fulfillment/page.tsx`, `frontend/src/app/(app)/admin/sales/reports/page.tsx`
- `frontend/src/components/phase5/ChartOfAccountsView.tsx`, `frontend/src/components/phase5/ExpensesAndTaxesView.tsx`, `frontend/src/components/phase5/FinancialReportView.tsx`, `frontend/src/components/phase5/JournalsView.tsx`, `frontend/src/components/phase5/PayablesView.tsx`, `frontend/src/components/phase5/ReceivablesView.tsx`, `frontend/src/components/phase5/PayrollView.tsx`
- `frontend/src/components/phase6/BillingPortalView.tsx`, `frontend/src/components/phase6/SuperAdminView.tsx`
- `tools/verify_e2e.py` (synced updated button/heading labels + added automated persistent sidebar scroll assertion)

---

### 5. Actual Verification Results

| Verification Check | Result | Observed Output |
|---|---|---|
| **Frontend TypeScript Typecheck (`npm.cmd run typecheck`)** | **PASSED** | Exit `0` — 0 TypeScript errors |
| **Template / Phase Copy Scan (`frontend/src`)** | **PASSED** | 0 visible UI occurrences of `Phase 2`, `Admin Control Plane`, `Pay (Sandbox Verify)`, `Apply Feed Mill Starter Template`, `configure mappings via API`, `Financial Reports (18`, `Tenant Metadata`, or `Database-derived` |
| **Live Playwright Sidebar Scroll Persistence & UI Verification** | **PASSED** | Exit `0` (`36s`) — verified independent viewport-locked `<aside>`, sidebar scroll preserved across bottom-module navigations (`2830px -> 2798px -> 2798px`, `window.scrollY = 0`), active bottom link auto-visible, collapsible group state persisted across route transitions, `Load Default Accounts` button functional, and `0px` horizontal overflow across Desktop (`1280x800`), Tablet (`768x1024`), and Mobile (`375x812` + mobile drawer) |
| **Database & Functional Safety** | **PASSED** | Zero database tables, migrations, security policies, or existing `.pgdata` records modified or deleted |

---

### 6. Remaining Non-Blocking UI Polish Backlog

- **13 remaining native browser `window.prompt()` / `window.confirm()` dialogs** in secondary Finance, Accounting, Billing, and Super Admin actions can be migrated to styled `<ModalDialog>` / `<ConfirmDialog>` components in a future polish iteration:
  - `frontend/src/components/phase5/CashBankView.tsx` (1 call — line 123)
  - `frontend/src/components/phase5/ExpensesAndTaxesView.tsx` (2 calls — lines 175, 220)
  - `frontend/src/components/phase5/JournalsView.tsx` (2 calls — lines 114, 118)
  - `frontend/src/components/phase5/PayablesView.tsx` (1 call — line 223)
  - `frontend/src/components/phase5/ReceivablesView.tsx` (1 call — line 215)
  - `frontend/src/components/phase6/BillingPortalView.tsx` (3 calls — lines 201, 230, 293)
  - `frontend/src/components/phase6/SuperAdminView.tsx` (3 calls — lines 118, 139, 141)

---

## Final Registration Validation Verification

**Verification Date:** 2026-12-10
**Scope:** Strict Client-Side & Server-Side Organization Registration Validation (`POST /api/v1/auth/register` & `/register`)
**Code Changes During Verification:** None — all checks passed without requiring any application code or schema modifications.

### 1. Reviewed Registration Files
- `backend/app/schemas/payloads.py` (`RegisterOrganizationSchema`, `normalize_phone`, strict format validators for organization name, legal name, registration/NTN number, owner full name, email, Pakistani/international phone normalization, country, currency allow-list, IANA timezone, password policy, and `extra="forbid"`).
- `frontend/src/app/register/page.tsx` (on-blur and live client validation across all fields, required Phone Number, browser-only Confirm Password with eye toggle, red error highlighting + auto-clearing field errors, submit button lock while errors exist, server field-error mapping, and post-201 success banner).
- `backend/tests/conftest.py` & `backend/tests/test_organizations.py` (22 organization & direct-request registration validation tests).
- `tools/verify_e2e.py` (client-side validation & registration E2E step).

### 2. Exact Verification Results

| Check | Environment | Result | Observed Output |
|---|---|---|---|
| **Backend Registration, Auth & Security Pytest Suite** (`pytest tests/test_organizations.py tests/test_auth.py tests/test_security.py -v --tb=short`) | Disposable `memory://` PGlite PostgreSQL + Alembic `head` | **PASSED** | `27 passed, 0 failed` in `5.98s` (22 org/registration validation tests + 3 auth lifecycle/reset/rate-limit tests + 2 SQLi/XSS/CSRF/audit security tests) |
| **Frontend TypeScript Typecheck** (`npm.cmd run typecheck` / `tsc --noEmit`) | Local `frontend/` | **PASSED** | Exit `0` — `0` TypeScript errors |
| **Client-Side Validation & Responsive Flow** (Playwright Desktop `1280x800`, Tablet `768x1024`, Mobile `375x812`) | Live Next.js `/register` | **PASSED** | Empty submit, single missing field (phone), invalid email, invalid phone, weak passwords (`short1`, `onlyletters`, `12345678`), and mismatched confirm password all blocked with `0` API calls, inline errors auto-cleared on fix, `0px` horizontal overflow |
| **Invalid Direct Backend Requests — Zero Partial DB Records** | Disposable `memory://` PGlite + isolated Flask API | **PASSED** | 6/6 invalid direct POSTs (empty body, invalid email, numeric owner name, short phone, weak password, unauthorized `is_platform_super_admin` field) returned `422 Unprocessable Entity`; all 9 tables remained at `0` rows |
| **Full Browser Valid Registration & Related DB Records** | Live Next.js `/register` routed via Playwright to disposable Flask + `memory://` PGlite | **PASSED** | `POST /api/v1/auth/register` → `201 Created`, success banner shown (`was created successfully`), redirected to `/admin` (`Admin Dashboard`). Verified DB rows: `organizations=1` (`slug=indus-agro-feed-mills`, `contact_phone=+92-300-1234567`, `status=active`, `owner_user_id` linked), `user_profiles=1` (`email=tariq@indusagro.com`, `phone=+92-300-1234567`, Argon2 hash), `roles=5` (`accountant`, `branch_manager`, `company_owner`, `data_entry_operator`, `district_manager`), `role_permissions=245`, `subscriptions=1` (`starter_trial` / `trialing`), `subscription_history=1`, `platform_notifications=1`, `product_units=2` (`BAG`, `KG`), `audit_logs=1` |
| **Duplicate Email Handling** | Browser `/register` → disposable Flask + `memory://` PGlite | **PASSED** | Rejected with `409 Conflict` (`EMAIL_ALREADY_REGISTERED`), displayed inline under `owner_email` (`An account with this email address already exists.`), `0` partial DB rows added |
| **Duplicate Organization Name Handling** | Direct POST → disposable Flask + `memory://` PGlite | **PASSED** | Distinct owner email with same organization name succeeded (`201 Created`) with automatic unique slug disambiguation (`indus-agro-feed-mills-2`) per multi-tenant design |
| **Existing Login & Auth Flow Unaffected** | Fresh Playwright browser context (`/login`) + `test_auth.py` | **PASSED** | Newly registered owner signed in via `/login` and loaded `/admin` (`Admin Dashboard`); login/refresh/reset/revocation/rate-limit tests all passed |
| **Production / Real Local DB Safety** | Real local PGlite (`:54329`) | **PASSED** | `organizations` count unchanged (`3` before → `3` after); zero rows created, modified, or deleted in real `.pgdata` |

### 3. Remaining Limitations & Notes
- **No CNIC Field on Organization Registration:** The organization registration form has no CNIC input (only Organization Name, Legal Entity Name, Registration/NTN Number, Country, Base Currency, Owner Full Name, Phone Number, Owner Work Email, Password, and Confirm Password), so no CNIC validation rule applies here.
- **Duplicate Organization Name Policy:** By design (`_generate_unique_slug` in `provisioning_service.py`), two different tenants may register with the same display name and receive distinct unique slugs (`-2`, `-3`, …), while duplicate owner emails are strictly blocked (`409`).
- **Low-Memory Dev Environment:** On an 8 GB host with ~1.1 GB free RAM, running a second full Next.js server inside `tools/verify_e2e.py` can time out during cold compilation; routing Playwright against the running frontend + disposable in-memory PostgreSQL/Flask verified the full browser-to-database registration flow in `18s`.
- **Test JWT Key Warning:** `TestingConfig` uses a 24-byte dev/test HMAC secret (triggering PyJWT's `InsecureKeyLengthWarning` in pytest only); production enforces ≥32-byte secrets via `app/config.py`.

---

## Final VPS Compatibility & Zero-Redesign Readiness Audit

**Audit Date:** 2026-12-10
**Mode:** Audit & Testing Only (No application code, schema, auth, RLS, RBAC, or real business data modified)
**Final Verdict:** **`VPS READY — CONFIGURATION ONLY`** *(all 3 minor blockers resolved & verified after approval; zero database redesign, zero auth rewrite, zero tenant security redesign, zero business logic rewrite)*
**VPS Readiness Score:** **`94 / 100`** *(remaining 6 points are native PostgreSQL 16 / Linux `pg_dump` / Gunicorn smoke tests to run once the Ubuntu VPS is provisioned)*

### 1. Host Environment Check (Honest `NOT TESTED` Boundary)
- Checked host tools: `docker`, `postgres`, `psql`, `pg_dump`, `pg_restore`, `initdb`, `bash`, `openssl`, and WSL Linux distros are **NOT INSTALLED** on this Windows workstation.
- Therefore, **native PostgreSQL 16 binary execution**, **live bash execution of `tools/vps/*.sh` (`pg_dump`/`pg_restore`/`openssl`)**, **Linux Gunicorn multi-worker runtime**, and **live PostgreSQL TLS/SSL handshake** are explicitly marked **`NOT TESTED`** (must be smoke-tested on the Ubuntu VPS during initial provisioning).

### 2. Verified Tests Executed (Disposable `memory://` PostgreSQL — Real `.pgdata` Untouched)

| Audit Phase | Result | Exact Evidence |
|---|---|---|
| **Full Backend Pytest Suite** (`pytest -q --tb=short` across all 22 test files) | **PASSED** | **`51 passed, 0 failed` in `52.14s`** (Auth, Organizations, Registration Validation, Districts/Branches, RBAC, Inventory, Production, Purchases, Sales, Accounting, Finance, AP/AR Invoices, Payroll, Accountant Isolation, SaaS Billing/Webhooks, Super Admin, Security, RLS) |
| **Alembic Migration Round-Trip** (`upgrade head` → `downgrade 20261206_0006` → `upgrade head`) | **PASSED** | Cleanly upgraded from empty DB to `20261210_0007`, downgraded cleanly, re-upgraded to `20261210_0007` (**`360` indexes, `85` `FORCE RLS` tables, `95` policies**) |
| **Non-Superuser Runtime Role (`database/vps/00_create_runtime_role.sql`)** | **PASSED** | Created `erp_app_login` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS LOGIN`) with `erp_app_user` membership; verified fail-closed RLS (`0` rows on `organizations` without tenant context) |
| **Connection Pooling & SSL Logic (`backend/app/config.py`)** | **PASSED** | Verified `StaticPool` for local `:54329`, `QueuePool` (`pool_size=10`, `max_overflow=20`, `pool_recycle=1800`) + `sslmode=require` in `production`, explicit URL `sslmode` respected, and `validate_production()` rejects `:54329` |
| **SQL Compatibility Inspection (Phases 1–7 SQL)** | **PASSED** | 100% standard PostgreSQL (`plpgsql`, `gen_random_uuid()`, standard RLS, JSONB); zero proprietary Supabase-only or PGlite-only SQL |
| **Native PostgreSQL 16 Binary / `pg_dump` / `pg_restore` / `openssl` / Linux Gunicorn** | **NOT TESTED** | Not installed on Windows host; statically audited instead |

### 3. Classified Findings

#### BLOCKER (3 Minor Fixes — ALL RESOLVED & VERIFIED)
1. **CRLF Line Endings in `tools/vps/*.sh` — FIXED:** Converted `backup_db.sh`, `restore_db.sh`, and `pre_migration_backup.sh` to byte-exact LF (`\n`, `0` `\r` bytes verified) and added `.gitattributes` (`*.sh text eol=lf`).
2. **Unescaped `%` in `backend/migrations/env.py` (line 22) — FIXED:** Escaped `%` via `db_url.replace("%", "%%")` and verified round-trip with percent-encoded password (`P%40ss%23Word`) in `AlembicConfig`.
3. **Slight Table Over-Grant in `database/vps/00_create_runtime_role.sql` — FIXED:** Appended `REVOKE INSERT, UPDATE, DELETE ON TABLE public.permissions, public.alembic_version FROM erp_app_user;` and re-verified full role & RLS execution on disposable PostgreSQL.

#### CONFIGURATION (Required Only When VPS Is Purchased — Zero Code Changes)
- Install PostgreSQL 16, Nginx, Certbot TLS, Python venv, and Node.js on Ubuntu 22.04/24.04.
- Populate `backend/.env` (`FLASK_ENV=production`, `DATABASE_URL` with `erp_app_login`, `JWT_SECRET_KEY`, `CORS_ALLOWED_ORIGINS`, `COOKIE_SECURE=true`, `DB_SSL_MODE`).
- Run `alembic upgrade head`, `00_create_runtime_role.sql`, Gunicorn systemd service, and daily `backup_db.sh` cron job.
- Execute a 5-minute smoke test of `backup_db.sh` + `restore_db.sh` on native PostgreSQL 16 once the VPS is live.

#### OPTIONAL
- Enable `pg_stat_statements` + `log_min_duration_statement` on VPS PostgreSQL 16.
- Add external uptime monitoring on `GET /api/v1/health` and off-site `rclone`/`aws s3` upload via `OFFSITE_UPLOAD_CMD`.

---

## Windows Server VPS Deployment Readiness Audit

**Audit & Implementation Date:** 2026-12-10
**Target Platform:** Windows Server 2022 / 2025 + PostgreSQL 16 (Windows x64) + Waitress WSGI + Next.js Production + Windows Task Scheduler
**Final Verdict:** **`WINDOWS VPS READY — CONFIGURATION ONLY`** *(zero database redesign, zero auth rewrite, zero RLS/RBAC changes, zero business logic changes; existing Linux `tools/vps/*.sh` scripts retained)*

### 1. Windows Server Deliverables Implemented
- **Waitress Production WSGI Server:** Added `waitress>=3.0.0` to `backend/requirements.txt` (retaining `gunicorn>=22.0.0` for Linux) and updated `backend/wsgi.py` to serve production traffic via `waitress.serve(app, host, port, threads, channel_timeout, ident="FeedMill-ERP")` while keeping local `:54329` dev behavior unchanged.
- **Native Windows PowerShell VPS Toolkit (`tools/vps/windows/`):**
  - `backup_db.ps1` — `pg_dump.exe -Fc -Z 9 --no-owner --no-privileges`, `pg_restore.exe --list` integrity check, optional native `.NET` AES-256-CBC (PBKDF2-SHA256, 200k iterations, zero `openssl` dependency), `Get-FileHash -Algorithm SHA256` sidecar, off-site upload hook, and daily retention cleanup.
  - `restore_db.ps1` — SHA-256 checksum verification, AES-256 decryption, mandatory `-ConfirmTarget` safety switch, `pg_restore.exe --clean --if-exists --exit-on-error`, and post-restore table / `FORCE RLS` / policy verification via `psql.exe`.
  - `pre_migration_backup.ps1` — Mandatory tagged `pre-migration` backup before `alembic upgrade head`.
  - `register_tasks.ps1` — Registers Windows Task Scheduler jobs (`FeedMillERP-DailyBackup`, `FeedMillERP-BackendAPI`, `FeedMillERP-FrontendWeb`) with automatic restart on failure and boot startup.
  - `WINDOWS_VPS_DEPLOY_GUIDE.md` — Complete Windows Server 2022/2025 deployment guide (PostgreSQL 16 Windows setup, PowerShell `psql.exe` role setup, `.env`, Waitress + Next.js auto-start / NSSM, Windows Firewall rules, Caddy/IIS automatic HTTPS reverse proxy, and Task Scheduler backup drills).

### 2. Verification Results (Windows Host + Disposable `memory://` PostgreSQL — Real `.pgdata` Untouched)

| Verification Check | Result | Observed Evidence |
|---|---|---|
| **Unix-Only Import Scan (`backend/app/`)** | **PASSED** | `0` Unix-only imports (`fcntl`, `pwd`, `grp`, `resource`, `os.fork`, `/tmp/`, `SIGUSR`) |
| **Live Waitress Production Serving (`backend/wsgi.py`)** | **PASSED** | `FLASK_ENV=production` Waitress served live HTTP on Windows against disposable PostgreSQL: `GET /api/v1/health` → `200` (`Server=FeedMill-ERP`), `POST /api/v1/auth/register` → `201`, `POST /api/v1/auth/login` → `200`, `GET /api/v1/organizations/current` → `200` |
| **PowerShell AST Syntax Validation (All 4 `.ps1` Scripts)** | **PASSED** | `0` parser errors across `backup_db.ps1`, `restore_db.ps1`, `pre_migration_backup.ps1`, `register_tasks.ps1` |
| **Task Scheduler Registration Dry-Run (`register_tasks.ps1 -WhatIfOnly`)** | **PASSED** | All 3 scheduled tasks previewed cleanly with `-ExecutionPolicy Bypass` |
| **AES-256 Encrypt/Decrypt & SHA-256 Round-Trip** | **PASSED** | Native `.NET` `Protect-BackupFileAes256` → `Unprotect-BackupFileAes256` matched original payload SHA-256 byte-for-byte |
| **Frontend Next.js Production Compilation on Windows** | **PASSED (Compile)** | `next build` compiled cleanly in `38.3s` and passed ESLint/TypeScript validation (static export interrupted by host restart; temp build dir cleaned and `tsconfig.json` restored) |
| **Native PostgreSQL 16 CLI (`pg_dump.exe`, `pg_restore.exe`, `psql.exe`)** | **NOT TESTED** | PostgreSQL 16 Windows binary is not installed on this dev PC; must be smoke-tested once on the Windows Server VPS |

### 3. Manual Configuration Required When Purchasing Windows Server VPS
- Install PostgreSQL 16 (Windows x64), Python 3.12+, Node.js 20/22 LTS, and Caddy (or IIS + ARR + Win-ACME) for HTTPS.
- Run `alembic upgrade head` and `database\vps\00_create_runtime_role.sql` via `psql.exe`.
- Create `backend\.env` (using `erp_app_login`, strong `JWT_SECRET_KEY`, `CORS_ALLOWED_ORIGINS`, `COOKIE_SECURE=true`) and `frontend\.env.local`.
- Run `npm.cmd run build`, register startup/backup tasks via `register_tasks.ps1` (or NSSM), apply Windows Firewall rules (allow 80/443, block external 5432), and run one `backup_db.ps1` + `restore_db.ps1` smoke test on a disposable DB.
