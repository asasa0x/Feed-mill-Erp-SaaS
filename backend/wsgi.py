from app import create_app

app = create_app()

if __name__ == "__main__":
    import os

    port = int(os.getenv("PORT", "5000"))
    is_pglite = ":54329/" in app.config.get("SQLALCHEMY_DATABASE_URI", "")
    app.run(
        host="0.0.0.0",
        port=port,
        debug=os.getenv("FLASK_ENV") == "development" and not is_pglite,
        threaded=not is_pglite,
        use_reloader=False,
    )
