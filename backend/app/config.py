import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy.pool import StaticPool

_BACKEND_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(_BACKEND_ENV_FILE)


def _parse_origins(raw: str) -> list[str]:
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


def _build_engine_options(db_url: str, flask_env: str) -> dict:
    """Return SQLAlchemy engine options tuned for local PGlite vs VPS/cloud PostgreSQL."""
    if ":54329/" in db_url:
        return {"poolclass": StaticPool}

    opts: dict = {
        "pool_pre_ping": True,
        "pool_size": int(os.getenv("DB_POOL_SIZE", "10")),
        "max_overflow": int(os.getenv("DB_MAX_OVERFLOW", "20")),
        "pool_recycle": int(os.getenv("DB_POOL_RECYCLE", "1800")),
        "pool_timeout": int(os.getenv("DB_POOL_TIMEOUT", "30")),
    }
    if "sslmode=" not in db_url.lower():
        default_ssl = "require" if flask_env == "production" else ""
        ssl_mode = os.getenv("DB_SSL_MODE", default_ssl).strip().lower()
        if ssl_mode:
            opts["connect_args"] = {"sslmode": ssl_mode}
    return opts


class BaseConfig:
    FLASK_ENV = os.getenv("FLASK_ENV", "development")
    TESTING = False

    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://postgres:postgres@127.0.0.1:54329/postgres",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = _build_engine_options(
        SQLALCHEMY_DATABASE_URI, FLASK_ENV
    )

    # PostgreSQL role switched via SET LOCAL ROLE so RLS cannot be bypassed
    DB_ENFORCE_RLS_ROLE = os.getenv("DB_ENFORCE_RLS_ROLE", "erp_app_user")

    AUTH_PROVIDER = os.getenv("AUTH_PROVIDER", "local_jwt").lower()
    SUPABASE_URL = os.getenv("SUPABASE_URL", "")
    SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "")

    JWT_SECRET_KEY = os.getenv(
        "JWT_SECRET_KEY", "dev-only-change-me-feedmill-erp-secret-key-32bytes"
    )
    JWT_ACCESS_TTL_SECONDS = int(os.getenv("JWT_ACCESS_TTL_SECONDS", "3600"))
    JWT_REFRESH_TTL_SECONDS = int(os.getenv("JWT_REFRESH_TTL_SECONDS", "2592000"))
    JWT_RESET_TTL_SECONDS = int(os.getenv("JWT_RESET_TTL_SECONDS", "900"))

    CORS_ALLOWED_ORIGINS = _parse_origins(
        os.getenv(
            "CORS_ALLOWED_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000",
        )
    )

    RATE_LIMIT_AUTH_MAX_REQUESTS = int(
        os.getenv("RATE_LIMIT_AUTH_MAX_REQUESTS", "15")
    )
    RATE_LIMIT_AUTH_WINDOW_SECONDS = int(
        os.getenv("RATE_LIMIT_AUTH_WINDOW_SECONDS", "60")
    )
    RATE_LIMIT_API_MAX_REQUESTS = int(
        os.getenv("RATE_LIMIT_API_MAX_REQUESTS", "300")
    )
    RATE_LIMIT_API_WINDOW_SECONDS = int(
        os.getenv("RATE_LIMIT_API_WINDOW_SECONDS", "60")
    )
    RATE_LIMIT_FAIL_OPEN = os.getenv("RATE_LIMIT_FAIL_OPEN", "true").lower() == "true"
    REDIS_URL = os.getenv("REDIS_URL", "")

    # Payment Gateway & Notification Providers (Sandbox by default; never hardcodes live keys)
    PAYMENT_PROVIDER = os.getenv("PAYMENT_PROVIDER", "sandbox").lower()
    PAYMENT_WEBHOOK_SECRET = os.getenv("PAYMENT_WEBHOOK_SECRET", "")
    STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
    STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "unconfigured").lower()
    SMTP_HOST = os.getenv("SMTP_HOST", "")

    COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
    COOKIE_SAMESITE = os.getenv("COOKIE_SAMESITE", "Lax")
    AUTH_COOKIE_NAME = "fm_erp_session"
    REFRESH_COOKIE_NAME = "fm_erp_refresh"
    CSRF_COOKIE_NAME = "fm_erp_csrf"

    @classmethod
    def validate_production(cls) -> None:
        if cls.FLASK_ENV == "production":
            if ":54329/" in cls.SQLALCHEMY_DATABASE_URI:
                raise RuntimeError(
                    "Local PGlite (:54329) is not allowed in production. Point DATABASE_URL to a PostgreSQL 15+ server."
                )
            if cls.AUTH_PROVIDER == "supabase":
                required = [
                    "SUPABASE_URL",
                    "SUPABASE_SERVICE_ROLE_KEY",
                    "SUPABASE_JWT_SECRET",
                    "DATABASE_URL",
                ]
                missing = [k for k in required if not getattr(cls, k, "")]
                if missing:
                    raise RuntimeError(
                        f"Missing required production environment variables: {', '.join(missing)}"
                    )
            if (
                not cls.JWT_SECRET_KEY
                or "dev-only" in cls.JWT_SECRET_KEY
                or len(cls.JWT_SECRET_KEY) < 32
            ):
                raise RuntimeError(
                    "JWT_SECRET_KEY must be set to a strong 32+ character secret in production."
                )


class TestingConfig(BaseConfig):
    FLASK_ENV = "testing"
    TESTING = True
    AUTH_PROVIDER = "local_jwt"
    JWT_SECRET_KEY = "test-suite-feedmill-erp-jwt-secret-key-64-characters-long-0001"
    RATE_LIMIT_AUTH_MAX_REQUESTS = 100
    RATE_LIMIT_AUTH_WINDOW_SECONDS = 60
    RATE_LIMIT_API_MAX_REQUESTS = 2000
    RATE_LIMIT_API_WINDOW_SECONDS = 60
    PAYMENT_PROVIDER = "sandbox"
    PAYMENT_WEBHOOK_SECRET = "test-webhook-signing-secret-32-bytes-minimum"
