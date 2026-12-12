-- Feed Mill ERP SaaS — VPS PostgreSQL 15/16+ Least-Privilege Role Bootstrap
-- Run ONCE as PostgreSQL superuser (postgres) on your new VPS database AFTER
-- creating the database and running `alembic upgrade head`.
--
-- Usage on Ubuntu VPS:
--   sudo -u postgres psql -d feedmill_erp \
--     -v app_password="'REPLACE_WITH_STRONG_RANDOM_PASSWORD'" \
--     -f database/vps/00_create_runtime_role.sql
--
-- Then configure backend/.env with:
--   DATABASE_URL=postgresql+psycopg2://erp_app_login:<STRONG_PASSWORD>@127.0.0.1:5432/feedmill_erp?sslmode=require
--   DB_ENFORCE_RLS_ROLE=erp_app_user
--
-- Security guarantee:
--   erp_app_login has NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOBYPASSRLS,
--   so even if an application bug skips SET LOCAL ROLE, PostgreSQL STILL
--   enforces all 85 FORCE ROW LEVEL SECURITY tables.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app_user') THEN
        CREATE ROLE erp_app_user NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END
$$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app_login') THEN
        CREATE ROLE erp_app_login LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END
$$;

ALTER ROLE erp_app_login WITH PASSWORD :app_password;
ALTER ROLE erp_app_login NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

-- Allow runtime login user to assume erp_app_user (required by SET LOCAL ROLE erp_app_user)
GRANT erp_app_user TO erp_app_login;

-- Grant minimal database/schema privileges needed for runtime queries
DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO erp_app_login', current_database());
END
$$;
GRANT USAGE ON SCHEMA public TO erp_app_login, erp_app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO erp_app_user;
REVOKE INSERT, UPDATE, DELETE ON TABLE public.permissions, public.alembic_version FROM erp_app_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO erp_app_user;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO erp_app_user;

-- Ensure future Alembic migrations automatically grant privileges to erp_app_user
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO erp_app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO erp_app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT EXECUTE ON FUNCTIONS TO erp_app_user;

-- Revoke public schema DDL creation from untrusted roles
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
