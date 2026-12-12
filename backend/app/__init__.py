from __future__ import annotations

import gzip

from flask import Flask, jsonify, request
from flask_cors import CORS
from sqlalchemy.exc import InterfaceError, OperationalError
from werkzeug.exceptions import HTTPException

from app.api import ALL_BLUEPRINTS
from app.config import BaseConfig
from app.extensions import db, migrate
from app.security.csrf import validate_csrf_if_cookie_auth
from app.security.rate_limit import check_general_api_rate_limit
from app.security.rls import register_rls_session_hooks


def create_app(config_object=BaseConfig) -> Flask:
    if hasattr(config_object, "validate_production"):
        config_object.validate_production()

    app = Flask(__name__)
    app.config.from_object(config_object)

    db.init_app(app)
    migrate.init_app(app, db)

    # Register PostgreSQL RLS hook once per SQLAlchemy session class
    if not getattr(app, "_rls_hooks_registered", False):
        register_rls_session_hooks(db.session)
        app._rls_hooks_registered = True

    allowed_origins = app.config.get("CORS_ALLOWED_ORIGINS", [])
    CORS(
        app,
        resources={r"/api/*": {"origins": allowed_origins}},
        supports_credentials=True,
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
        expose_headers=["X-CSRF-Token", "Retry-After"],
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    )

    @app.before_request
    def _reset_request_security_context():
        from flask import g

        g.auth = None
        g.rls_context = None
        g.rls_bootstrap = False
        rl = check_general_api_rate_limit()
        if rl is not None:
            return rl
        return validate_csrf_if_cookie_auth()

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
        )
        response.headers.setdefault("Cache-Control", "no-store")
        if app.config.get("FLASK_ENV") == "production":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
            )
        # Lightweight gzip compression for larger JSON/CSV API payloads
        if (
            not response.direct_passthrough
            and response.status_code >= 200
            and response.status_code < 300
            and "Content-Encoding" not in response.headers
            and "gzip" in request.headers.get("Accept-Encoding", "").lower()
            and (response.mimetype or "").startswith(("application/json", "text/"))
        ):
            raw = response.get_data()
            if len(raw) >= 1024:
                compressed = gzip.compress(raw, compresslevel=4)
                response.set_data(compressed)
                response.headers["Content-Encoding"] = "gzip"
                response.headers["Content-Length"] = str(len(compressed))
                response.vary.add("Accept-Encoding")
        return response

    for bp in ALL_BLUEPRINTS:
        app.register_blueprint(bp)

    @app.errorhandler(HTTPException)
    def _handle_http_exception(exc: HTTPException):
        return (
            jsonify(
                {
                    "error": {
                        "code": exc.name.upper().replace(" ", "_"),
                        "message": exc.description,
                    }
                }
            ),
            exc.code or 500,
        )

    @app.errorhandler(OperationalError)
    @app.errorhandler(InterfaceError)
    def _handle_db_unavailable(exc: Exception):
        db.session.rollback()
        app.logger.error("Database connectivity error: %s", exc)
        return (
            jsonify(
                {
                    "error": {
                        "code": "DATABASE_UNAVAILABLE",
                        "message": "Database service is currently unavailable. Please ensure PostgreSQL is running.",
                    }
                }
            ),
            503,
        )

    @app.errorhandler(Exception)
    def _handle_unexpected(exc: Exception):
        db.session.rollback()
        app.logger.exception("Unhandled server error: %s", exc)
        return (
            jsonify(
                {
                    "error": {
                        "code": "INTERNAL_SERVER_ERROR",
                        "message": "An unexpected server error occurred.",
                    }
                }
            ),
            500,
        )

    return app
