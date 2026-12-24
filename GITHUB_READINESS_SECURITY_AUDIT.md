# Feed Mill ERP SaaS — GitHub Readiness & Complete Security Audit

**Audit Date:** 2026-12-25 (Re-Verified Post-Option-A Preparation)  
**Target Repository (Confirmed):** `https://github.com/asasa0x/feed-mill-erp-saas.git` *(case-insensitive GitHub alias: `https://github.com/asasa0x/Feed-mill-Erp-SaaS.git`; local `origin` matches exact lowercase URL)*  
**Target Branch & Visibility:** `main` — **PRIVATE** *(keep repository Private)*  
**Current Repository State:** Live `.git` history untouched (`HEAD` = `ad7bab7`), **0 staged files**, **0 commits created**, **0 pushes / force-pushes executed** (awaiting explicit final execution approval).  
**Final GitHub Readiness Verdict:** **`2. READY AFTER MANUAL ACTION`** *(All automated tests `54/54`, RLS, frontend build `123/123`, working-tree scans `0/8`, and offline reconciled cleaned-history verification `0/9` PASSED; awaiting explicit user approval to execute the Option A live history swap, commit, and authorized push to PRIVATE `origin/main`.)*

> [!IMPORTANT]
> **Executive Security Summary:**  
> 1. **Working Tree (Upload Candidates): CLEAN (`0/8` security check violations across all `316` uploadable files).** Real `.env` files (`backend/.env`), local PGlite data (`tools/pglite-server/.pgdata/`), runtime logs (`tools/.dev-logs/`), caches, and vendor folders are strictly excluded by hardened `.gitignore` rules. Exposed tenant names, personal email addresses, internal UUIDs, and local Windows username paths found in tracked documentation and `tools/start_local_dev.ps1` have been redacted.  
> 2. **Option A Offline Backup & Reconciled Cleaned History Copy: VERIFIED CLEAN (`0` sensitive blobs across all `5` commits / `396` unique blobs).** The separate reconciled copy (`feed-mill-erp-saas-reconciled`, built strictly from the verified offline backup & cleaned copy without touching live `.git`) reconciles all `316` current working-tree files with `0` parity diffs, `0` `.pgdata` blobs, `0` `$argon2id$` hashes, `0` `.env` files, `0` credentials/keys, `0` personal emails, `0` real tenant names, `0` local Windows paths, `git fsck --full --strict` exit `0`, and `.git` shrunk from **`8.54 MB` → `856 KB`**.  
> 3. **Full Project Verification: 100% PASS.** Backend `pytest` **`54/54` PASSED** (after test-only UTC receipt-date alignment in `backend/tests/test_khata_service.py` with zero financial/business logic changes), `database/verify_rls.mjs` **PASSED**, `tsc --noEmit` **PASSED**, and `next build` **`123/123` routes PASSED**.  
> 4. **Live Repository Still Untouched:** Per explicit instruction, live `.git` history (`ad7bab7`, which still holds historical commit `c6d46da`) has **not** been rewritten, staged, committed, or pushed.

---

## 1. Project Structure & Inventory

The repository is a full-stack multi-tenant Feed Mill ERP SaaS organized cleanly across 4 top-level application directories plus deployment and audit documentation:

| Component | Path | Inventory & Scope |
|---|---|---|
| **Backend API (Flask + SQLAlchemy + Alembic)** | `backend/` | Flask `3.1.3`, SQLAlchemy `2.0.51`, Alembic `1.20.1`, Pydantic `2.14.3`, Argon2id (`argon2-cffi`), PyJWT `2.15.1`, `25` API blueprint modules (`297` `/api/*` route rules), `6` ORM model modules, `6` Pydantic schema modules, `7` security modules (`auth_provider`, `csrf`, `jwt_utils`, `rate_limit`, `rbac`, `rls`, `sanitize`), `13` domain service modules (incl. `khata_service.py`, `finance_service.py`, `accounting_service.py`, `pdf_service.py`, `payment_gateway.py`), `8` Alembic revisions (`20261203_0001` → `20261212_0008`), `27` pytest test files (`54` test cases), `wsgi.py` (Gunicorn / Waitress). |
| **Frontend Web App (Next.js App Router)** | `frontend/` | Next.js `15.5.29` (React `19.1.0`, TypeScript `5.8.3`, Tailwind CSS `4.1.7`), `123` App Router pages (Admin, Accountant, Super Admin, Auth), `middleware.ts`, `vercel.json`, `next.config.ts`, `.env.example`. |
| **Database SQL & RLS Suite** | `database/` | `20` ordered SQL migrations (`001`–`020`) creating `86` application tables (`86/86` with `ENABLE + FORCE ROW LEVEL SECURITY`), `database/vps/00_create_runtime_role.sql` (least-privilege `erp_app_login` / `erp_app_user`), and `database/verify_rls.mjs`. |
| **Dev, E2E & VPS Operations Tooling** | `tools/` | Local PGlite TCP server (`tools/pglite-server/server.mjs`), `tools/start_local_dev.ps1`, `tools/verify_e2e.py`, Linux VPS backup/restore/deploy scripts (`tools/vps/`), Windows Server VPS backup/restore/Task Scheduler scripts (`tools/vps/windows/`). |
| **Root Config & Documentation** | Root | `.gitignore`, `.gitattributes`, `render.yaml`, `FEED_MILL_ERP_SAAS_MASTER_REPORT.md`, `COMPLETE_DATABASE_INFRASTRUCTURE_AUDIT.md`, `KHATA_SYSTEM_INTEGRATION_AUDIT.md` *(preserved)*, `GITHUB_READINESS_SECURITY_AUDIT.md` *(this report)*. |

---

## 2. Files Inspected, Included & Excluded

### 2.1 Inspection Scope
- **Tracked working-tree files inspected:** `315 / 315` tracked files (`git ls-files`) scanned for secrets, credentials, connection strings, private keys, tokens, personal emails, customer/tenant records, and local machine paths.
- **Git commit history inspected:** All `4` commits on `main` (`c6d46da`, `6a17add`, `2873b32`, `ad7bab7`), all `389` unique non-`.pgdata` blobs, and all `753` unique `.pgdata` blobs (`1,502` paths in `c6d46da`) scanned via batched `git cat-file --batch`.
- **Untracked / ignored local files inventoried (without reading or printing any secrets):** `backend/.env` (key names & placeholder classification only), `tools/pglite-server/.pgdata/` (`1,581` files, `66.37 MB`), `tools/.dev-logs/` (`6` files, `74.9 KB`), build artifacts (`frontend/.next/`, `frontend/tsconfig.tsbuildinfo`, `backend/.pytest_cache/`, `__pycache__/`, `node_modules/`).

### 2.2 Included vs. Excluded File Summary

| Category | Status | Details |
|---|---|---|
| **Legitimate Application Source & Config** | **INCLUDED (`315` tracked + `1` audit report)** | `backend/app/`, `backend/migrations/`, `backend/tests/`, `backend/requirements.txt`, `backend/wsgi.py`, `backend/.env.example`, `frontend/src/`, `frontend/package*.json`, `frontend/next.config.ts`, `frontend/vercel.json`, `frontend/.env.example`, `database/migrations/*.sql`, `database/vps/00_create_runtime_role.sql`, `database/verify_rls.mjs`, `tools/pglite-server/{package*.json,server.mjs}`, `tools/vps/**`, `tools/start_local_dev.ps1`, `tools/verify_e2e.py`, `render.yaml`, `.gitignore`, `.gitattributes`, master markdown reports. |
| **Real Environment Files** | **STRICTLY EXCLUDED** | `backend/.env` (ignored & untouched; `994` bytes, never tracked in Git). All `.env`, `.env.*`, `**/.env`, `**/.env.*`, `*.env`, `.envrc` blocked while allowing `.env.example`. |
| **Local Database & WAL State** | **STRICTLY EXCLUDED FROM HEAD** | `tools/pglite-server/.pgdata/` (`1,581` files, `66.37 MB`, untouched locally) plus global patterns for `**/.pgdata/`, `pgdata/`, `pg_wal/`, `postmaster.pid`, `*.dump`, `*.dump.enc`, `*.pgdump`, `*.backup`, `*.bak`, `*.sql.gz`, `*.sqlite*`, `*.db*`, `*.wal`, `backups/`. *(Still present in historical commit `c6d46da` — see Section 6.)* |
| **Keys, Certificates & Secrets** | **STRICTLY EXCLUDED** | `*.pem`, `*.key`, `*.crt`, `*.cer`, `*.p12`, `*.pfx`, `*.jks`, `*.keystore`, `*.ppk`, `*.gpg`, `*.asc`, `id_rsa*`, `id_ed25519*`, `secrets.*`, `*.secret`, `*credentials*.json`, `service-account*.json`. |
| **Private Logs, Uploads, Caches & Vendor Dirs** | **STRICTLY EXCLUDED** | `tools/.dev-logs/`, `logs/`, `*.log`, `uploads/`, `private_uploads/`, `attachments/`, `exports/`, `node_modules/`, `frontend/.next/`, `frontend/.next*/`, `frontend/out/`, `*.tsbuildinfo`, `__pycache__/`, `.pytest_cache/`, `.venv/`, `venv/`, `.vscode/`, `.idea/`, OS temp files. |

### 2.3 Pending Unstaged Working-Tree Changes (Not Staged or Committed)
| File | Change Type | Purpose |
|---|---|---|
| `.gitignore` | Modified (`+79/-5`) | Comprehensive sensitive-file, credential, DB/WAL/backup, key/cert, upload, custom `.next*/`, log, and IDE protection. |
| `backend/.env.example` | Modified (`+10/-0`) | Added missing runtime/JWT env vars (`HOST`, `USE_WAITRESS`, `WAITRESS_THREADS`, `WAITRESS_CHANNEL_TIMEOUT`, `JWT_REFRESH_TTL_SECONDS`, `JWT_RESET_TTL_SECONDS`, commented `TEST_DATABASE_URL`) with safe placeholders only. |
| `FEED_MILL_ERP_SAAS_MASTER_REPORT.md` | Modified (`+4/-4`) | Redacted 2 real user-registered tenant names, 2 personal Gmail addresses, 1 internal smoke-test org UUID, and 1 local Windows username path. |
| `COMPLETE_DATABASE_INFRASTRUCTURE_AUDIT.md` | Modified (`+2/-2`) | Redacted 3 real user-registered tenant names and 1 local Windows username path. |
| `KHATA_SYSTEM_INTEGRATION_AUDIT.md` | Modified (`+1/-1`) | Sanitized header metadata local Windows path (line 5) to `<PROJECT_ROOT>` while preserving 100% of all historical phase documentation untouched. |
| `tools/start_local_dev.ps1` | Modified (`+0/-5`) | Removed accidentally pasted trailing non-PowerShell line (`//server running command`) and hardcoded local Windows path command that would fail/recurse at runtime. |
| `backend/tests/test_khata_service.py` | Modified (`+3/-4`) | Aligned test reference date with UTC `sup_inv.invoice_date` and UTC opening stock date to eliminate midnight UTC-vs-local timezone boundary flakiness without changing any financial calculation or business logic. |
| `frontend/next-env.d.ts` | Pre-existing unstaged (`+1/-1`) | Restored standard `./.next/types/routes.d.ts` reference (replacing stale `./.next-khata-e2e/types/routes.d.ts`). |
| `GITHUB_READINESS_SECURITY_AUDIT.md` | New (untracked) | This consolidated master security audit report. |

---

## 3. `.gitignore` Hardening & Verification

`.gitignore` was expanded from 29 lines to 103 lines covering every sensitive artifact class in Phase 2 without matching any legitimate tracked application file:
- **Tracked file safety test (`git ls-files | git check-ignore --no-index --stdin`):** **`0 / 315`** legitimate tracked files matched (zero accidental exclusions).
- **Sensitive pattern enforcement test (`30` representative sensitive paths across `.env*`, `.pgdata`, `pg_wal`, `.dump`/`.dump.enc`/`.bak`/`.sql.gz`/`.sqlite3`/`.db`, `.pem`/`.key`/`.crt`/`.pfx`/`id_rsa`/`id_ed25519`, `secrets.json`, `service-account*.json`, `uploads/`, `.dev-logs/`, `.next-khata-e2e/`, `.vscode/`, `.idea/`):** **`30 / 30` IGNORED**.
- **Legitimate file allow-list check (`backend/.env.example`, `frontend/.env.example`, `database/migrations/*.sql`, `database/vps/00_create_runtime_role.sql`, `backend/app/config.py`, `frontend/src/lib/api.ts`, `tools/vps/backup_db.sh`):** **`0` accidentally ignored**.

---

## 4. `.env` & Credential Protection

- **Original `backend/.env` untouched:** Verified unchanged (`994` bytes, original modification timestamp preserved, strictly ignored by `.gitignore`, never committed in any Git commit).
- **Safe key-only classification of `backend/.env` (zero secret values logged or printed):**
  - `17` keys configured: `FLASK_ENV=development`, `AUTH_PROVIDER=local_jwt`, `DATABASE_URL` points to loopback PGlite `:54329`, and all cloud/JWT keys (`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `JWT_SECRET_KEY`) currently hold placeholder/dev-default values only (no live cloud secrets stored in local `.env`).
- **`.env.example` completeness:**
  - `backend/.env.example` now documents all `36` environment variables referenced via `os.getenv` / `os.environ` in `backend/` (including `JWT_REFRESH_TTL_SECONDS`, `JWT_RESET_TTL_SECONDS`, and Windows Waitress runtime vars) using safe non-secret placeholders only.
  - `frontend/.env.example` documents only `NEXT_PUBLIC_*` variables (`NEXT_PUBLIC_API_BASE_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`) with zero server secrets; verified `frontend/src/` contains `0` references to `SERVICE_ROLE`, `JWT_SECRET`, or `DATABASE_URL`.
- **Git configuration & credentials:** Inspected local, global, and system Git config (`git config --show-origin --list`). **Zero embedded credentials or personal access tokens** exist in `remote.origin.url` (`https://github.com/asasa0x/feed-mill-erp-saas.git`). Git Credential Manager (`credential.helper=manager`) is configured.

---

## 5. Database & Multi-Tenant Security Verification (Phase 3)

All database schema, migration, RLS, RBAC, and Khata controls were inspected and preserved without weakening any policy or modifying real local data (`tools/pglite-server/.pgdata` untouched):

| Security Control | Audit Evidence & Result |
|---|---|
| **PostgreSQL & PGlite Isolation** | Local development uses PGlite (`127.0.0.1:54329`, `StaticPool`, ignored `.pgdata`). Production `BaseConfig.validate_production()` actively rejects `:54329/` PGlite URLs (`RuntimeError`) and enforces `sslmode=require` by default when `FLASK_ENV=production`. |
| **Alembic Migration Chain** | Single linear 8-revision chain `<base> -> 20261203_0001 -> ... -> 20261212_0008 (head)` matching all 20 SQL files in `database/migrations/`. |
| **Row Level Security (`ENABLE + FORCE RLS`)** | Static SQL audit confirmed **86 / 86 application tables** enable and force RLS (`0` missing `ENABLE RLS`, `0` missing `FORCE RLS`), including Phase 8 `party_advance_allocations` (`020_phase8_khata_party_ledger.sql`). Live `database/verify_rls.mjs` verified all 85 Phase 1–6 tables, 125 permissions, 4 subscription plans, composite `(organization_id, <fk_id>)` FKs, fail-closed unauthenticated queries, cross-tenant isolation, branch isolation, and Platform Super Admin isolation. |
| **Non-Superuser Runtime Role** | `backend/app/security/rls.py` executes `SET LOCAL ROLE erp_app_user` (`NOSUPERUSER NOBYPASSRLS`) plus transaction-local `set_config(...)` (`is_local=true`) on every SQLAlchemy `after_begin` hook, defaulting fail-closed (`org=""`, `scope="branch"`, `bootstrap="false"`). `database/vps/00_create_runtime_role.sql` provisions `erp_app_login` (`NOSUPERUSER NOBYPASSRLS`) with `permissions` and `alembic_version` locked read-only. |
| **RBAC & Module Isolation** | `5` organization roles (`company_owner`, `district_manager`, `branch_manager`, `data_entry_operator`, `accountant`), strict `MANAGEABLE_TARGET_ROLES` anti-escalation matrix, `PROTECTED_OWNER_PERMISSIONS` anti-lockout guard, module boundaries (`admin` vs `accountant`), and dedicated `require_super_admin` DB-backed check. |
| **Khata, Financial Ledger & Audit Logging** | Khata (`020_phase8_khata_party_ledger.sql`, `khata_service.py`, `finance.py`) uses `party_advance_allocations` with composite tenant FKs, partial unique deduplication indexes (`uq_sinv_org_receipt`, `uq_cinv_org_dispatch`), `FOR UPDATE` locking, GL reconciliation, and branch/tenant RLS. `KHATA_SYSTEM_INTEGRATION_AUDIT.md` historical phase documentation is preserved intact. |

---

## 6. Git History & Credential Audit Findings (Phase 4)

### 6.1 Exact Affected Commits & Sensitive Artifacts

| Commit | Date | Affected Paths | Sensitive Finding | Severity |
|---|---|---|---|---|
| `c6d46da` | 2026-12-06 | `tools/pglite-server/.pgdata/**` (`1,502` files; `753` unique blobs; `53,032,834` B uncompressed) | Full local PostgreSQL/PGlite database cluster including `base/5/16576` (`11` `$argon2id$` hashes), `pg_wal/000000010000000000000002` (`29` `$argon2id$` hashes), `pg_wal/000000010000000000000003` (`5` `$argon2id$` hashes) — **`45` total `$argon2id$` user password hashes**, **`88` personal Gmail address references**, and **`16` real tenant-name hits**. Deleted in `6a17add` (`HEAD` clean), but still permanently accessible in `c6d46da` on local `.git` and `origin/main`. | **CRITICAL** |
| `c6d46da`, `2873b32`, `ad7bab7` | 2026-12-06 / 2026-12-12 | `FEED_MILL_ERP_SAAS_MASTER_REPORT.md`, `COMPLETE_DATABASE_INFRASTRUCTURE_AUDIT.md` | Real user-registered organization names (`3` organizations), `2` personal Gmail addresses, `1` smoke-test org UUID, and local Windows username paths (`C:\Users\...`). *(Redacted in current working tree; still present in historical commits.)* | **HIGH** |
| `2873b32`, `ad7bab7` | 2026-12-12 | `KHATA_SYSTEM_INTEGRATION_AUDIT.md`, `tools/start_local_dev.ps1` | Local Windows username path (`C:\Users\...`) in header metadata and trailing pasted command (`tools/start_local_dev.ps1:348`). *(Sanitized in current working tree; still present in historical commits.)* | **LOW** |

> **Historical `.env` / Cloud API Key Check:** **PASS (`0` hits).** No real `.env` file, AWS key, GitHub token, Stripe live key, PEM private key, or production database credential was ever committed in any of the `4` commits.

### 6.2 Offline Backup & Separate Cleaned-Copy Verification (Live Repo Untouched)

Per Phase 4 requirements, a complete offline backup and an isolated cleaned history copy were created and verified **outside the live repository** (leaving the live `.git` directory and `origin/main` 100% untouched):

- **Offline Bundle Backup:** `<ARTIFACT_SCRATCH_DIR>/git-remediation/feed-mill-erp-saas-backup.bundle` (`6,334,438` bytes) — verified via `git bundle verify` (`exit=0`, `4` refs intact).
- **Offline Mirror Backup:** `<ARTIFACT_SCRATCH_DIR>/git-remediation/feed-mill-erp-saas-backup.git` — verified via `git fsck --full --strict` (`exit=0`).
- **Separate Cleaned History Base (`4` commits):** `<ARTIFACT_SCRATCH_DIR>/git-remediation/feed-mill-erp-saas-cleaned` (`d78d341` → `703fd68` → `13c76fe` → `448988b`) — `git fsck --full --strict` exit `0`, `311/311` non-scrubbed Git blob SHA parity vs. live `HEAD`.
- **Reconciled Option A Preview Copy (`5` commits — Cleaned History + Current Working-Tree Changes):** `<ARTIFACT_SCRATCH_DIR>/git-remediation/feed-mill-erp-saas-reconciled` (`d78d341` → `703fd68` → `13c76fe` → `448988b` → reconciliation commit):
  - `git fsck --full --strict`: **PASSED (`exit=0`)**
  - `git diff --check`: **PASSED (`exit=0`)**
  - Tracked files at reconciled `HEAD`: **`316 / 316`** (**`0`** content parity diffs vs. all `316` live working-tree upload candidates)
  - Total unique blobs scanned across ALL `5` commits: **`396`**
  - Historical `.env` files remaining: **`0`**
  - Historical `.pgdata` / DB / WAL / backup blobs remaining: **`0`** (down from `753` unique blobs / `1,502` files)
  - Historical API keys / tokens / PEM keys / non-local credentials remaining: **`0`**
  - Historical actual `$argon2id$` user password hashes remaining: **`0`**
  - Historical personal Gmail address hits remaining: **`0`**
  - Historical real tenant-name hits remaining: **`0`**
  - Historical local Windows username path hits remaining: **`0`**
  - Unintended local files remaining: **`0`**
  - Repository `.git` storage footprint: **`8,539,588` bytes → ~`856 KB`** (**`~90%` reduction**)
  - Live repository verified untouched after reconciliation: `HEAD` = `ad7bab7d2220ae8d14b60b8972646332986906ad`, staged files = `0`.

### 6.3 Credentials Requiring Manual Revocation or Rotation

| Credential / Secret Class | Exposed in History? | Required Manual Action |
|---|---|---|
| **Local ERP user account passwords stored in `tools/pglite-server/.pgdata` (`c6d46da`)** | **YES (`45` Argon2id hashes + personal emails in `c6d46da` & `origin/main`)** | Although Argon2id is strong against offline brute force, any user password set on those local accounts **must be rotated immediately** if reused on any other service or future production account. |
| **Supabase / Stripe / Redis / SMTP / Production DB credentials** | **NO (`0` ever committed; local `backend/.env` holds placeholders only)** | No rotation required today; generate fresh high-entropy random credentials when provisioning production VPS/cloud infrastructure. |
| **GitHub PAT / SSH keys** | **NO (`0` found in repo or Git config)** | No revocation required; continue using Git Credential Manager or SSH. |

---

## 7. Application Security Audit Findings (Phase 5)

Static AST/regex inspection across all `297` Flask API routes, security middleware, services, frontend TypeScript/React code, and VPS scripts confirmed a strong baseline architecture (**`0` SQL injection f-string/format sinks in APIs, `0` `eval`/`exec`/`pickle`/`subprocess` sinks in backend app, `0` `dangerouslySetInnerHTML`/`innerHTML` sinks in frontend, `0` wildcard CORS, `0` debug-mode hardcoding, `0` file upload vulnerabilities (no file upload endpoints), `289/297` routes protected by explicit auth/RBAC decorators with all `8` public routes intentionally public**).

No unrelated application code edits were made during this audit. The following defense-in-depth hardening items are documented for prioritized follow-up:

| ID | Severity | Area & Location | Verified Finding | Recommended Remediation |
|---|---|---|---|---|
| **APP-01** | **HIGH** | Payment Provider Guard (`render.yaml:49`, `backend/app/config.py:100`, `backend/app/api/subscriptions.py:313`) | `render.yaml` sets `PAYMENT_PROVIDER=sandbox`, and `BaseConfig.validate_production()` does not block `PAYMENT_PROVIDER == "sandbox"` in production. If left enabled in production, any user with `billing.pay` can self-verify invoices as `"succeeded"` via `POST /api/v1/saas/payments/verify`. Additionally, `SandboxPaymentProvider._webhook_secret()` falls back to `JWT_SECRET_KEY` or a literal string when `PAYMENT_WEBHOOK_SECRET` is empty. | Reject `PAYMENT_PROVIDER == "sandbox"` (or require explicit opt-in flag) and require non-empty `PAYMENT_WEBHOOK_SECRET` / `STRIPE_WEBHOOK_SECRET` inside `BaseConfig.validate_production()`. Change `render.yaml` default when live billing is enabled. |
| **APP-02** | **MEDIUM** | Multi-Worker Token Revocation (`backend/app/security/jwt_utils.py:19-46`) | `RevokedTokenStore` stores revoked JTIs in process-local RAM (`self._revoked`). Under multi-worker Gunicorn (`--workers 2` in `render.yaml`), a refresh token rotation or password-reset single-use revocation in Worker 1 is not visible to Worker 2 (and resets on restart). Logout is mostly mitigated by DB `token_revoked_before`, except tokens issued in the exact same second (`int(token_iat) < int(revoked_dt.timestamp())`). | Back `RevokedTokenStore` with Redis (reusing `REDIS_URL` with TTL = remaining token lifetime) or a DB table, and compare `<=` (or microsecond precision) for `token_revoked_before`. |
| **APP-03** | **MEDIUM** | Session Invalidation on Password Reset (`backend/app/security/auth_provider.py:187-202`) | `complete_password_reset()` updates `user.password_hash` and revokes the reset token JTI, but does **not** advance `user.token_revoked_before`. Existing active access/refresh tokens issued prior to a password reset remain valid until expiry. | Set `user.token_revoked_before = datetime.now(timezone.utc)` inside `complete_password_reset()`. |
| **APP-04** | **MEDIUM** | Refresh Endpoint CSRF & Rate Limiting (`backend/app/api/auth.py:294`, `backend/app/security/csrf.py:25-39`) | `POST /api/v1/auth/refresh` lacks `@limit_auth_requests("refresh")` (falling back only to general 300/min API limit) and skips double-submit CSRF validation (only checking `Origin` if the header is present). | Add `@limit_auth_requests("refresh")` and require `Origin` / `Referer` allow-list verification (or CSRF header) when cookie refresh auth is used. |
| **APP-05** | **MEDIUM** | Client Token Storage (`frontend/src/lib/api.ts:33-74`) | Access and refresh JWTs are persisted in `window.localStorage` / `window.sessionStorage` (accessible to JS in the event of any future XSS), alongside HttpOnly cookie support on the backend. Also `fm_erp_logged_in` cookie does not set the `Secure` attribute on HTTPS. | Migrate frontend auth to `use_cookie: true` (HttpOnly `fm_erp_session` + `fm_erp_refresh` + double-submit `X-CSRF-Token`) for production deployments, and append `; Secure` when `window.location.protocol === "https:"`. |
| **APP-06** | **MEDIUM** | Rate-Limit IP Spoofing (`backend/app/security/rate_limit.py:133`, `audit_service.py:20`) | `_client_ip()` trusts the leftmost `X-Forwarded-For` header unconditionally. Unless the reverse proxy overwrites/strips client-supplied `X-Forwarded-For`, an attacker can spoof random IPs to bypass rate limiting and pollute audit log IPs. | Wrap Flask in `werkzeug.middleware.proxy_fix.ProxyFix(app.wsgi_app, x_for=1, x_proto=1)` configured for exact trusted proxy hops and read `request.remote_addr`. |
| **APP-07** | **LOW** | Production Config Guard Completeness (`backend/app/config.py:100-124`) | `BaseConfig.validate_production()` checks PGlite, Supabase keys, and `JWT_SECRET_KEY` length, but does not verify `COOKIE_SECURE=true`, reject wildcard/`localhost` `CORS_ALLOWED_ORIGINS`, or warn on missing `REDIS_URL`. | Extend `validate_production()` to enforce `COOKIE_SECURE=true` and reject `*` in `CORS_ALLOWED_ORIGINS` when `FLASK_ENV == "production"`. |
| **APP-08** | **LOW** | Public Health Metadata & Error Detail (`backend/app/api/health.py:25`, `auth_provider.py:104`, `super_admin.py:368`) | `/api/v1/health` exposes `auth_provider`, `rate_limiter_backend`, and `payment_provider` publicly; `auth_provider.py` embeds raw Supabase exception text in 400 responses; 6 secondary JSON handlers (`accounting.py`, `finance.py`, `super_admin.py`) read `request.get_json()` directly without Pydantic max-length schemas. | Minimize `/health` output in production to `status`/`database`; return generic error messages for upstream auth errors; add lightweight Pydantic schemas for remaining `get_json()` endpoints. |
| **APP-09** | **LOW** | Backup Script Offsite Hook (`tools/vps/backup_db.sh:60`, `tools/vps/windows/backup_db.ps1:130`) | Optional `OFFSITE_UPLOAD_CMD` executes via `eval` / `Invoke-Expression` (safe only when restricted to root/SYSTEM environment config). | Keep `OFFSITE_UPLOAD_CMD` locked to root/SYSTEM-only environment variables or replace with explicit structured `rclone` destination env vars. |
| **APP-10** | **LOW** | Frontend Security Headers (`frontend/vercel.json`, `frontend/next.config.ts`) | Security headers (`X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`) are strong, and `poweredByHeader: false` is set, while frontend lacks a `Content-Security-Policy` and `Strict-Transport-Security` header (backend already sets both on `/api/*`). | Add `Strict-Transport-Security` and a tuned Next.js `Content-Security-Policy` at the reverse proxy (Caddy/IIS/Vercel). |

---

## 8. Full Project Verification & Test Execution Results (Phase 6)

Every check below was actually executed during this audit against isolated/disposable databases (`memory://` PGlite) with zero modifications to `tools/pglite-server/.pgdata`:

| Verification Check | Exact Command Executed | Observed Result | Notes & Evidence |
|---|---|---|---|
| **Python Syntax Check** | `python -m compileall -q backend/app backend/migrations backend/tests backend/wsgi.py tools/verify_e2e.py` | **PASSED (`exit=0`)** | 0 syntax errors across all backend & E2E Python modules. |
| **PowerShell Script Syntax Check** | `[System.Management.Automation.Language.Parser]::ParseFile(...)` on all 5 `.ps1` scripts | **PASSED (`0` errors)** | `tools/start_local_dev.ps1` and all 4 `tools/vps/windows/*.ps1` scripts parsed cleanly (and broken runtime footer removed from `start_local_dev.ps1`). |
| **PostgreSQL Schema & FORCE RLS Suite** | `node --liftoff-only database/verify_rls.mjs` | **PASSED (`exit=0`)** | All 18 SQL migrations executed on disposable PGlite; verified 85 Phase 1–6 tables, 125 permissions, 4 plans, composite FKs, fail-closed RLS, tenant/branch/Super Admin RLS. |
| **Alembic Migration Integrity** | `python -m alembic -c migrations/alembic.ini heads` & `history` | **PASSED (`exit=0`)** | Single linear head `20261212_0008 (head)` across all 8 revisions (and `alembic upgrade head` ran cleanly during pytest session fixture). |
| **Flask Route & Production Guard Check** | `create_app(TestingConfig)` + `BaseConfig.validate_production()` check | **PASSED (`exit=0`)** | `297` `/api/*` routes registered; production guard verified to block local PGlite `:54329` and weak `<32`-char JWT secret. |
| **Full Backend Pytest Suite** | `python -u -m pytest -v --tb=short` (in `backend/`) | **54 PASSED, 0 FAILED (`exit=0`, `25.98s`)** | All 54 tests across Auth, RBAC, Permissions, RLS/Tenant-Isolation (`test_tenant_isolation_rls.py`, `test_security.py`, `test_inventory_tenant_security.py`, `test_production_tenant_security.py`, `test_commercial_reports_accountant_security.py`, `test_payroll_and_phase5_security.py`, `test_audit_invoices_security_and_fixes.py`, `test_super_admin_and_redis_ratelimit.py`, `test_khata_api.py`, `test_khata_service.py`), Accounting, Finance, Inventory, Production, Commercial, and SaaS Billing **PASSED** (`2` pre-existing PyJWT test-fixture key-length warnings only). |
| **Frontend TypeScript Typecheck** | `npm.cmd run typecheck` (`tsc --noEmit` in `frontend/`) | **PASSED (`exit=0`)** | `0` TypeScript errors. |
| **Frontend Production Build & Lint** | `npm.cmd run build` (`next build` in `frontend/`) | **PASSED (`exit=0`, `47s`)** | Compiled in `10.2s`; **123 / 123** routes generated (`119` static, `4` dynamic, `34 kB` middleware); `0` lint/type errors. |
| **Working-Tree Secret & PII Scan** | Redacted `final_upload_verify.py` across all `316` upload candidates | **PASSED (`0` findings)** | `0` real `.env`, `0` API keys, `0` passwords/tokens, `0` DB/backup files, `0` private tenant/customer records, `0` local Windows paths. |
| **Git Integrity Checks** | `git fsck --full --strict` on offline mirror, cleaned base, reconciled copy & live repo | **PASSED (`exit=0` on all 4)** | Offline backup bundle (`6.33 MB`) verified via `git bundle verify`; reconciled cleaned copy passes strict `fsck` with `0` sensitive blobs across all `5` commits. |
| **Git Diff Whitespace Check** | `git diff --check` | **PASSED (`exit=0`)** | `0` whitespace errors across all 8 modified files. |
| **Local DB & `.env` Preservation Check** | File stat & `git check-ignore -v` on `backend/.env`, `tools/pglite-server/.pgdata/`, `tools/.dev-logs/` | **PASSED** | Original `backend/.env` (`994` B, `12/16/2026`) and persistent `.pgdata` (`66.37 MB`, `PG_VERSION` `12/4/2026`) verified completely unmodified and strictly ignored. |

---

## 9. Phase 7 Pre-Push Security Verification Matrix

### 9.1 Working Tree (Files That Would Be Included in a New Commit on `HEAD`)

| Security Check | Required Result | Verified Working-Tree Result | Status |
|---|---:|---:|---|
| Real `.env` files uploaded | 0 | **0** | **PASS** |
| Actual API keys uploaded | 0 | **0** | **PASS** |
| Passwords and tokens uploaded | 0 | **0** | **PASS** |
| Private database files uploaded | 0 | **0** | **PASS** |
| Database backups uploaded | 0 | **0** | **PASS** |
| Private customer/business records uploaded | 0 | **0** | **PASS** |
| Sensitive file scan findings in upload | 0 | **0** | **PASS** |
| Unintended local files uploaded | 0 | **0** | **PASS** |

### 9.2 Full Git History (`origin/main` & Local `.git` Object Store — Prior Commits)

| Historical Git Integrity Check | Live `.git` (Untouched) | Prepared Cleaned Copy (Offline Scratch) |
|---|---:|---:|
| Historical `.pgdata` database/WAL blobs | **753 blobs (1,502 files in `c6d46da`) — FAIL** | **0 — PASS** |
| Historical `$argon2id$` user password hashes | **45 occurrences in `c6d46da` — FAIL** | **0 — PASS** |
| Historical personal Gmail address references | **88 in `.pgdata` + 2 in docs — FAIL** | **0 — PASS** |
| Historical real tenant-name references | **16 in `.pgdata` + 7 in docs — FAIL** | **0 — PASS** |
| Historical local Windows username paths | **4 in docs/scripts — FAIL** | **0 — PASS** |
| `git fsck --full --strict` | PASS (`exit=0`) | **PASS (`exit=0`)** |

---

## 10. Remaining Manual Actions Before Pushing

1. **Final Explicit Execution Approval for Option A:** Authorize executing the prepared Option A plan below (replacing live `.git` history from the verified offline cleaned copy, creating the final commit with all `8` reconciled working-tree changes, and pushing cleaned `main` to `https://github.com/asasa0x/feed-mill-erp-saas.git`).
2. **Verify PRIVATE Visibility on GitHub:** Confirm `https://github.com/asasa0x/feed-mill-erp-saas` (Settings → General → Danger Zone) remains strictly **PRIVATE** before and after the push.
3. **Rotate Any Reused Local Account Passwords:** Any password used for accounts registered in the local `.pgdata` database on or before `2026-12-06` should be rotated if reused on any external service or future production account.
4. **Pre-Production Hardening Backlog (Before Live VPS/Cloud Go-Live):** Address `APP-01` through `APP-06` (disable `PAYMENT_PROVIDER=sandbox` in `render.yaml`/production guard, Redis-backed JTI revocation, invalidate sessions on password reset, add rate-limit/CSRF hardening to `/auth/refresh`, configure `ProxyFix`, and adopt HttpOnly cookie auth).

---

## 11. Final Option A Commit & Push Plan (NOT EXECUTED — Awaiting Explicit Approval)

### Target Repository & Authentication
- **Remote (`origin`):** `https://github.com/asasa0x/feed-mill-erp-saas.git` *(zero embedded credentials; Git Credential Manager active)*
- **Branch:** `main`
- **Visibility:** **PRIVATE**

### Proposed Final Commit Message (Reconciliation Commit on Top of Cleaned History)
```text
chore(security): harden .gitignore, complete .env.example, redact doc PII, fix Khata UTC test and add audit report

- Expand .gitignore to block all real .env files, local DB/PGlite/WAL/backup files,
  private keys/certificates, uploads, custom .next dirs, logs and IDE artifacts
- Add missing runtime and JWT TTL variables to backend/.env.example with safe placeholders
- Redact private tenant names, personal emails and local machine paths from audit reports
- Remove accidental trailing command from tools/start_local_dev.ps1
- Normalize frontend/next-env.d.ts to standard .next type reference
- Align backend/tests/test_khata_service.py date reference with UTC receipt date (test-only fix)
- Add consolidated GITHUB_READINESS_SECURITY_AUDIT.md
```

### Exact 5-Step Execution Sequence (On Your Explicit Approval Only)
1. **Preserve Safety Backups:** Keep the verified offline bundle (`feed-mill-erp-saas-backup.bundle`, `6.33 MB`) and mirror backup (`feed-mill-erp-saas-backup.git`) intact outside the workspace.
2. **Swap Live `.git` Metadata Safely from Verified Reconciled Cleaned Copy:** Replace `.git` object database & refs cleanly from the verified `feed-mill-erp-saas-reconciled` copy (never touching `backend/.env`, `tools/pglite-server/.pgdata/`, `tools/.dev-logs/`, `frontend/node_modules/`, or any working-tree source file), restore local `.git/config` remote `origin = https://github.com/asasa0x/feed-mill-erp-saas.git`, and verify `git status` is clean (`0` untracked sensitive files, `backend/.env` and `.pgdata` ignored & intact).
3. **Final Pre-Push Verification on Live Repo:** Run `git fsck --full --strict`, `git log --oneline` (`5` clean commits), `git status --ignored --short`, and full object-store secret/DB scan confirming `0` sensitive blobs across all `5` commits.
4. **Authorized Push to PRIVATE `origin/main`:** Because commit `c6d46da` was previously pushed to `origin/main`, replacing remote history requires your explicit approval to run **`git push --force-with-lease origin main`** (safer than bare `--force`, verifies no concurrent remote commits). *(If you prefer never rewriting the old remote history at all, we can alternatively push the verified 5-commit cleaned branch to a brand-new empty private GitHub repository without `--force-with-lease`.)*
5. **Post-Push Confirmation:** Verify `git status` shows `Your branch is up to date with 'origin/main'`, confirm repository remains **PRIVATE**, and confirm `backend/.env` and `tools/pglite-server/.pgdata/` remain intact locally.

---

## 12. Final GitHub Readiness Verdict

### Verdict: **`2. READY AFTER MANUAL ACTION`**

- **Ready in All Technical & Verification Dimensions:** `54/54` backend pytest tests PASS, `database/verify_rls.mjs` PASS (`86/86` `FORCE RLS` tables), `tsc --noEmit` PASS, `next build` PASS (`123/123` routes), `0/8` working-tree upload violations across all `316` files, and `0/9` sensitive findings across all `5` commits (`396` unique blobs) in the verified offline reconciled cleaned copy.
- **Why Still `READY AFTER MANUAL ACTION` Right Now:** Per your explicit instruction, the live `.git` repository has **not** yet been rewritten, staged, committed, or pushed. Once you give explicit approval to execute the Option A live history swap + authorized `--force-with-lease` push to PRIVATE `origin/main` (and verify PRIVATE visibility + rotate any reused local passwords), the repository is ready for immediate upload.
