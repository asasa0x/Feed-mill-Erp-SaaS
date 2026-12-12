# Feed Mill ERP SaaS — VPS Plug-and-Play Deployment Guide

When you purchase a Linux VPS (Ubuntu 22.04 / 24.04 recommended), no database schema or security code changes are needed. Follow these steps to connect and run.

## 1. Install PostgreSQL 16 & Create Database
```bash
sudo apt update && sudo apt install -y postgresql-16 postgresql-client-16 openssl
sudo -u postgres psql -c "CREATE DATABASE feedmill_erp;"
```

## 2. Run Migrations (Creates All 86 Tables, 85 FORCE RLS Tables, 95 Policies, 125 Permissions & Indexes)
```bash
cd /opt/feedmill-erp/backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL="postgresql+psycopg2://postgres:<PG_ADMIN_PASSWORD>@127.0.0.1:5432/feedmill_erp"
alembic -c migrations/alembic.ini upgrade head
```

## 3. Create Least-Privilege Non-Superuser Runtime Role (One Time)
```bash
sudo -u postgres psql -d feedmill_erp \
  -v app_password="'<STRONG_RANDOM_APP_PASSWORD>'" \
  -f /opt/feedmill-erp/database/vps/00_create_runtime_role.sql
```

## 4. Configure `backend/.env` (Connect & Run)
```env
FLASK_ENV=production
PORT=5000
DATABASE_URL=postgresql+psycopg2://erp_app_login:<STRONG_RANDOM_APP_PASSWORD>@127.0.0.1:5432/feedmill_erp
DB_ENFORCE_RLS_ROLE=erp_app_user
DB_POOL_SIZE=10
DB_MAX_OVERFLOW=20
DB_POOL_RECYCLE=1800
DB_POOL_TIMEOUT=30
# Use 'require' for remote/managed Postgres; 'prefer' for same-host localhost Postgres
DB_SSL_MODE=require

AUTH_PROVIDER=local_jwt
JWT_SECRET_KEY=<64-CHAR-RANDOM-SECRET>
CORS_ALLOWED_ORIGINS=https://your-domain.com
COOKIE_SECURE=true
COOKIE_SAMESITE=Lax
```

Start the API with Gunicorn:
```bash
gunicorn --bind 127.0.0.1:5000 --workers 2 --threads 4 --timeout 120 wsgi:app
```

## 5. Enable Daily Automated Encrypted Backups (Cron)
```bash
chmod +x /opt/feedmill-erp/tools/vps/*.sh
sudo crontab -e
```
Add:
```cron
0 2 * * * PG_BACKUP_DATABASE_URL="postgresql://postgres:<PG_ADMIN_PASSWORD>@127.0.0.1:5432/feedmill_erp" BACKUP_ENCRYPTION_PASSPHRASE="<STRONG_BACKUP_PASSPHRASE>" /opt/feedmill-erp/tools/vps/backup_db.sh >> /var/log/feedmill-backup.log 2>&1
```

## 6. Future Releases
Always run the safe pre-migration backup wrapper before upgrading schema:
```bash
PG_BACKUP_DATABASE_URL="postgresql://postgres:<PG_ADMIN_PASSWORD>@127.0.0.1:5432/feedmill_erp" \
DATABASE_URL="postgresql+psycopg2://postgres:<PG_ADMIN_PASSWORD>@127.0.0.1:5432/feedmill_erp" \
/opt/feedmill-erp/tools/vps/pre_migration_backup.sh
```
