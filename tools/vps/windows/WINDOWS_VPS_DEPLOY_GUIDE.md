# Feed Mill ERP SaaS — Windows Server 2022/2025 VPS Deployment Guide

When you purchase a Windows Server 2022 or 2025 VPS, **no database redesign, authentication rewrite, RLS/RBAC changes, or business logic changes are needed**. Follow this checklist to configure and launch.

---

## 1. Install Prerequisites on Windows Server
1. **PostgreSQL 16 (Windows x64 installer from postgresql.org):**
   - Install to default `C:\Program Files\PostgreSQL\16` (includes `psql.exe`, `pg_dump.exe`, `pg_restore.exe`).
   - Add `C:\Program Files\PostgreSQL\16\bin` to System `PATH`.
   - Create database:
     ```powershell
     & "C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -c "CREATE DATABASE feedmill_erp;"
     ```
2. **Python 3.12+ (64-bit)** and **Node.js 20/22 LTS (64-bit)**.
3. **Reverse Proxy with Automatic HTTPS:** Install **Caddy for Windows** (recommended — automatic Let's Encrypt TLS) or **IIS + URL Rewrite + ARR + Win-ACME**.

---

## 2. Clone / Deploy Code & Run Alembic Migrations
```powershell
cd C:\Apps\FeedMillERP\backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

$env:DATABASE_URL = "postgresql+psycopg2://postgres:<PG_ADMIN_PASSWORD>@127.0.0.1:5432/feedmill_erp"
.\.venv\Scripts\python.exe -m alembic -c migrations\alembic.ini upgrade head
```

---

## 3. Create Non-Superuser Runtime DB Role (One Time)
Run in PowerShell (note PowerShell quoting around `app_password`):
```powershell
& "C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -d feedmill_erp `
  -v "app_password='<STRONG_RANDOM_APP_PASSWORD>'" `
  -f "C:\Apps\FeedMillERP\database\vps\00_create_runtime_role.sql"
```
This creates `erp_app_login` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS LOGIN`), grants membership in `erp_app_user`, and locks `permissions` & `alembic_version` to read-only.

---

## 4. Configure `backend\.env` & `frontend\.env.local`
`C:\Apps\FeedMillERP\backend\.env`:
```env
FLASK_ENV=production
HOST=127.0.0.1
PORT=5000
WAITRESS_THREADS=8
WAITRESS_CHANNEL_TIMEOUT=120

DATABASE_URL=postgresql+psycopg2://erp_app_login:<STRONG_RANDOM_APP_PASSWORD>@127.0.0.1:5432/feedmill_erp
DB_ENFORCE_RLS_ROLE=erp_app_user
DB_POOL_SIZE=10
DB_MAX_OVERFLOW=20
DB_POOL_RECYCLE=1800
DB_POOL_TIMEOUT=30
# Use 'require' for remote/managed Postgres; 'prefer' for same-host localhost Postgres without TLS
DB_SSL_MODE=prefer

AUTH_PROVIDER=local_jwt
JWT_SECRET_KEY=<64-CHAR-RANDOM-SECRET>
CORS_ALLOWED_ORIGINS=https://erp.yourdomain.com
COOKIE_SECURE=true
COOKIE_SAMESITE=Lax
```

`C:\Apps\FeedMillERP\frontend\.env.local`:
```env
NEXT_PUBLIC_API_BASE_URL=https://erp.yourdomain.com
```

Build the Next.js production bundle:
```powershell
cd C:\Apps\FeedMillERP\frontend
npm.cmd ci
npm.cmd run build
```

---

## 5. Run as Auto-Starting Services After Reboot
Option A — **Windows Task Scheduler (Built-In, Zero Extra Downloads):**
```powershell
# Run as Administrator
.\tools\vps\windows\register_tasks.ps1 -AppRoot "C:\Apps\FeedMillERP"
```
Option B — **NSSM (Non-Sucking Service Manager) Native Windows Services:**
```powershell
nssm install FeedMillERP-API "C:\Apps\FeedMillERP\backend\.venv\Scripts\python.exe" "wsgi.py"
nssm set FeedMillERP-API AppDirectory "C:\Apps\FeedMillERP\backend"
nssm install FeedMillERP-Web "C:\Program Files\nodejs\npm.cmd" "run start"
nssm set FeedMillERP-Web AppDirectory "C:\Apps\FeedMillERP\frontend"
nssm start FeedMillERP-API
nssm start FeedMillERP-Web
```

---

## 6. Windows Firewall & HTTPS Reverse Proxy (Caddy Example)
Lock down Windows Firewall so only HTTP/HTTPS (and RDP) are reachable externally — keep PostgreSQL (`5432`), Waitress (`5000`), and Next.js (`3000`) loopback-only (`127.0.0.1`):
```powershell
New-NetFirewallRule -DisplayName "FeedMill ERP HTTP"  -Direction Inbound -Protocol TCP -LocalPort 80  -Action Allow
New-NetFirewallRule -DisplayName "FeedMill ERP HTTPS" -Direction Inbound -Protocol TCP -LocalPort 443 -Action Allow
New-NetFirewallRule -DisplayName "Block External PostgreSQL 5432" -Direction Inbound -Protocol TCP -LocalPort 5432 -Action Block
```

Minimal `C:\Caddy\Caddyfile` (automatic Let's Encrypt HTTPS):
```caddy
erp.yourdomain.com {
    handle /api/* {
        reverse_proxy 127.0.0.1:5000
    }
    handle {
        reverse_proxy 127.0.0.1:3000
    }
}
```

---

## 7. Automated Daily Encrypted Backups & Restore Drills
Set machine-level backup secrets (Administrator PowerShell):
```powershell
[Environment]::SetEnvironmentVariable("PG_BACKUP_DATABASE_URL", "postgresql://postgres:<PG_ADMIN_PASSWORD>@127.0.0.1:5432/feedmill_erp", "Machine")
[Environment]::SetEnvironmentVariable("BACKUP_ENCRYPTION_PASSPHRASE", "<STRONG_BACKUP_PASSPHRASE>", "Machine")
```
- **Daily Backup:** Runs automatically at 02:00 via `FeedMillERP-DailyBackup` (`backup_db.ps1`) → writes `.dump.enc` + `.sha256` to `C:\Backups\FeedMillERP` with 14-day retention.
- **Pre-Migration Backup:** Always run `.\tools\vps\windows\pre_migration_backup.ps1` before schema upgrades.
- **Restore Drill (Disposable DB Only):**
  ```powershell
  $env:PG_RESTORE_DATABASE_URL = "postgresql://postgres:<PG_ADMIN_PASSWORD>@127.0.0.1:5432/feedmill_restore_test"
  .\tools\vps\windows\restore_db.ps1 -BackupFile "C:\Backups\FeedMillERP\feedmill_daily_YYYYMMDDTHHMMSSZ.dump.enc" -ConfirmTarget
  ```
