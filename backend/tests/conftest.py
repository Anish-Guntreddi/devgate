"""Pytest fixtures: isolated SQLite engine + fakeredis + TestClient.

Each test gets:
  * a fresh file-backed SQLite DB (temp dir) with all tables created,
  * a fresh fakeredis instance (clean rate-limit namespace),
  * a TestClient with get_db and get_redis overridden,
  * a registered user + JWT, and a registered API + a generated key whose
    PLAINTEXT is exposed to the test (the only place it ever exists).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Make the backend package importable: tests/ -> backend/.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) in sys.path:
    sys.path.remove(str(BACKEND_ROOT))
sys.path.insert(0, str(BACKEND_ROOT))

from app.db import Base, get_db  # noqa: E402
from app.deps import get_redis  # noqa: E402
from app import models  # noqa: E402,F401  (register models on Base)
from app.main import app as fastapi_app  # noqa: E402

# Test-only credential (not a real/production secret).
TEST_PASSWORD = "supersecret123"


@pytest.fixture()
def engine(tmp_path):
    db_path = tmp_path / "test.db"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db_session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@pytest.fixture()
def fake_redis():
    return fakeredis.FakeStrictRedis(decode_responses=True)


@pytest.fixture()
def app(engine, db_session_factory, fake_redis, monkeypatch):
    """The FastAPI app wired to the per-test engine and fakeredis.

    We patch app.db.SessionLocal/engine so code paths that open their own
    session (e.g. the gateway) use the test DB, and override the DI providers
    for everything else.
    """
    import app.db as app_db

    monkeypatch.setattr(app_db, "engine", engine, raising=True)
    monkeypatch.setattr(app_db, "SessionLocal", db_session_factory, raising=True)

    def _get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.state.redis = fake_redis
    fastapi_app.dependency_overrides[get_db] = _get_db
    fastapi_app.dependency_overrides[get_redis] = lambda: fake_redis

    yield fastapi_app

    fastapi_app.dependency_overrides.clear()


@pytest.fixture()
def client(app):
    with TestClient(app) as c:
        yield c


# --------------------------------------------------------------------------- #
# Convenience auth/data fixtures
# --------------------------------------------------------------------------- #
def _register_and_login(client, email: str, password: str | None = None) -> str:
    password = password or TEST_PASSWORD
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def token(client) -> str:
    return _register_and_login(client, "owner@example.com")


@pytest.fixture()
def auth_headers(token) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def api(client, auth_headers) -> dict:
    r = client.post(
        "/api/apis",
        headers=auth_headers,
        json={"name": "Payments API", "default_rate_limit": 5, "default_window_seconds": 60},
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def api_key(client, auth_headers, api) -> dict:
    """Create a key with read+write scope; returns the creation payload
    (including the one-time plaintext_key)."""
    r = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "default", "scopes": ["read", "write"]},
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def register_user(client):
    """Factory: register+login an arbitrary user, returning a token."""

    def _make(email: str, password: str | None = None) -> str:
        return _register_and_login(client, email, password or TEST_PASSWORD)

    return _make
