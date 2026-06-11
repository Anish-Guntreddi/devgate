"""Key creation: plaintext shown once, ONLY hash stored, list never leaks secret."""

from __future__ import annotations

import hashlib

from sqlalchemy import select

from app.models import ApiKey


def test_create_key_returns_plaintext_once(client, auth_headers, api):
    r = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "k1", "scopes": ["read"]},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["plaintext_key"].startswith("dg_live_")
    assert body["scopes"] == ["read"]
    assert body["active"] is True
    assert body["prefix"] and body["prefix"] in body["plaintext_key"]


def test_plaintext_never_persisted_only_hash(client, auth_headers, api, db_session_factory):
    r = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "k1", "scopes": ["read", "write"]},
    )
    assert r.status_code == 201
    plaintext = r.json()["plaintext_key"]
    key_id = r.json()["id"]

    expected_hash = hashlib.sha256(plaintext.encode()).hexdigest()

    with db_session_factory() as db:
        key = db.get(ApiKey, key_id)
        assert key is not None
        # The stored hash matches sha256(plaintext)...
        assert key.key_hash == expected_hash
        # ...and the plaintext appears in NO column of the row.
        for column_value in (
            key.name,
            key.prefix,
            key.key_hash,
            key.last4,
            key.scopes,
        ):
            assert plaintext not in str(column_value)

        # And a brute scan of every api_keys row confirms plaintext absent at rest.
        all_keys = db.execute(select(ApiKey)).scalars().all()
        for k in all_keys:
            assert plaintext not in (k.key_hash or "")
            assert plaintext not in (k.prefix or "")
            assert plaintext not in (k.last4 or "")


def test_list_keys_never_exposes_secret(client, auth_headers, api):
    create = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "k1"},
    )
    plaintext = create.json()["plaintext_key"]

    r = client.get(f"/api/apis/{api['id']}/keys", headers=auth_headers)
    assert r.status_code == 200
    items = r.json()
    assert len(items) == 1
    item = items[0]
    # Metadata only — no plaintext, no hash.
    assert "plaintext_key" not in item
    assert "key_hash" not in item
    assert plaintext not in str(item)
    assert item["masked"].startswith("dg_live_")
    assert item["active"] is True
    assert item["last_used_at"] is None
    assert item["revoked_at"] is None


def test_default_scope_is_read(client, auth_headers, api):
    r = client.post(f"/api/apis/{api['id']}/keys", headers=auth_headers, json={"name": "k"})
    assert r.status_code == 201
    assert r.json()["scopes"] == ["read"]


def test_revoke_then_already_revoked_409(client, auth_headers, api):
    create = client.post(
        f"/api/apis/{api['id']}/keys", headers=auth_headers, json={"name": "k"}
    )
    key_id = create.json()["id"]

    r = client.post(f"/api/keys/{key_id}/revoke", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["active"] is False
    assert body["revoked_at"] is not None

    r2 = client.post(f"/api/keys/{key_id}/revoke", headers=auth_headers)
    assert r2.status_code == 409
