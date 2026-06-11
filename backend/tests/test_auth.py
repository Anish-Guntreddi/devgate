"""Auth: register/login/me, duplicate email 409, bad creds 401, validation."""

from __future__ import annotations


def test_register_returns_user(client):
    r = client.post(
        "/api/auth/register",
        json={"email": "a@example.com", "password": "longenough1"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["email"] == "a@example.com"
    assert isinstance(body["id"], int)
    assert "created_at" in body
    # The password / hash must never be returned.
    assert "password" not in body
    assert "password_hash" not in body


def test_register_duplicate_email_conflict(client):
    payload = {"email": "dup@example.com", "password": "longenough1"}
    assert client.post("/api/auth/register", json=payload).status_code == 201
    r = client.post("/api/auth/register", json=payload)
    assert r.status_code == 409
    assert r.json()["detail"] == "email already registered"


def test_register_short_password_422(client):
    r = client.post(
        "/api/auth/register", json={"email": "x@example.com", "password": "short"}
    )
    assert r.status_code == 422


def test_login_and_me(client):
    client.post(
        "/api/auth/register",
        json={"email": "me@example.com", "password": "longenough1"},
    )
    r = client.post(
        "/api/auth/login",
        json={"email": "me@example.com", "password": "longenough1"},
    )
    assert r.status_code == 200, r.text
    tok = r.json()
    assert tok["token_type"] == "bearer"
    assert tok["expires_in"] > 0
    token = tok["access_token"]

    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["email"] == "me@example.com"


def test_login_bad_credentials_401(client):
    client.post(
        "/api/auth/register",
        json={"email": "bad@example.com", "password": "longenough1"},
    )
    r = client.post(
        "/api/auth/login",
        json={"email": "bad@example.com", "password": "wrongpassword"},
    )
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid credentials"


def test_me_requires_auth(client):
    assert client.get("/api/auth/me").status_code == 401
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["db"] is True
    assert body["redis"] is True
