import os
import sys

from app import create_app

app = create_app()


def serve_production() -> None:
    """Serve Flask in production on Windows Server using Waitress."""
    from waitress import serve

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    threads = int(os.getenv("WAITRESS_THREADS", "8"))
    channel_timeout = int(os.getenv("WAITRESS_CHANNEL_TIMEOUT", "120"))
    serve(
        app,
        host=host,
        port=port,
        threads=threads,
        channel_timeout=channel_timeout,
        ident="FeedMill-ERP",
    )


if __name__ == "__main__":
    flask_env = os.getenv("FLASK_ENV", "development").lower()
    is_pglite = ":54329/" in app.config.get("SQLALCHEMY_DATABASE_URI", "")

    if flask_env == "production" or os.getenv("USE_WAITRESS", "").lower() == "true":
        serve_production()
    else:
        port = int(os.getenv("PORT", "5000"))
        app.run(
            host="0.0.0.0" if sys.platform != "win32" else "127.0.0.1",
            port=port,
            debug=flask_env == "development" and not is_pglite,
            threaded=not is_pglite,
            use_reloader=False,
        )
