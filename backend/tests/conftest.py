from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import time

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.security.jwt_utils import revoked_tokens
from app.security.rate_limit import rate_limiter


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def postgres_server_url():
    """Starts a real PostgreSQL instance (PGlite TCP wire server) for the pytest session."""
    external_url = os.getenv("TEST_DATABASE_URL")
    if external_url:
        yield external_url
        return

    port = _find_free_port()
    server_script = REPO_ROOT / "tools" / "pglite-server" / "server.mjs"
    env = os.environ.copy()
    env["PG_HOST"] = "127.0.0.1"
    env["PG_PORT"] = str(port)
    env["PG_DATA_DIR"] = "memory://"

    proc = None
    last_err = ""
    for attempt in range(4):
        proc = subprocess.Popen(
            ["node", "--liftoff-only", str(server_script)],
            cwd=str(REPO_ROOT / "tools" / "pglite-server"),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        ready = False
        deadline = time.time() + 25.0
        while time.time() < deadline:
            line = proc.stdout.readline() if proc.stdout else ""
            if "PGLITE_READY" in line:
                ready = True
                break
            if proc.poll() is not None:
                last_err = proc.stderr.read() if proc.stderr else ""
                break

        if ready:
            break
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
        time.sleep(1.5)
    else:
        raise RuntimeError(f"PGlite server failed to start after retries: {last_err}")

    db_url = f"postgresql+psycopg2://postgres:postgres@127.0.0.1:{port}/postgres"

    # Run real Alembic migrations against the live PostgreSQL instance
    alembic_ini = BACKEND_DIR / "migrations" / "alembic.ini"
    alembic_cfg = AlembicConfig(str(alembic_ini))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    os.environ["DATABASE_URL"] = db_url
    alembic_command.upgrade(alembic_cfg, "head")

    try:
        yield db_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


from sqlalchemy.pool import StaticPool

@pytest.fixture(scope="session")
def app(postgres_server_url):
    class LivePgTestingConfig(TestingConfig):
        SQLALCHEMY_DATABASE_URI = postgres_server_url
        SQLALCHEMY_ENGINE_OPTIONS = {"poolclass": StaticPool}
        DB_ENFORCE_RLS_ROLE = "erp_app_user"

    flask_app = create_app(LivePgTestingConfig)
    yield flask_app
    with flask_app.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture()
def client(app):
    rate_limiter.reset()
    revoked_tokens.reset()
    return app.test_client()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_org(
    client,
    *,
    org_name: str,
    owner_email: str,
    owner_name: str = "Company Owner",
    password: str = "StrongPass123",
) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": org_name,
            "owner_full_name": owner_name,
            "owner_email": owner_email,
            "owner_phone": "0300-1234567",
            "password": password,
            "country": "Pakistan",
            "currency": "PKR",
        },
    )
    assert resp.status_code == 201, f"Registration failed: {resp.get_json()}"
    return resp.get_json()


def login_user(client, email: str, password: str, use_cookie: bool = False):
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "use_cookie": use_cookie},
    )
