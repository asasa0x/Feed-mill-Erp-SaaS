from flask import Blueprint, current_app, jsonify
from sqlalchemy import text

from app.extensions import db
from app.security.rate_limit import rate_limiter

health_bp = Blueprint("health", __name__, url_prefix="/api/v1")


@health_bp.get("/health")
def health_check():
    db_ok = True
    try:
        db.session.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    status_code = 200 if db_ok else 503
    return (
        jsonify(
            {
                "status": "ok" if db_ok else "degraded",
                "service": "feedmill-erp-api",
                "phase": 6,
                "database": "connected" if db_ok else "unreachable",
                "auth_provider": current_app.config.get("AUTH_PROVIDER", "local_jwt"),
                "rate_limiter_backend": rate_limiter.backend_mode,
                "payment_provider": current_app.config.get("PAYMENT_PROVIDER", "sandbox"),
            }
        ),
        status_code,
    )
