"""Gateway auth: valid 200, missing 401, revoked 401, key-in-query ignored, scope 403."""

from __future__ import annotations


def _key_headers(api_key: dict) -> dict:
    return {"Authorization": f"Bearer {api_key['plaintext_key']}"}


def test_valid_key_200(client, api, api_key):
    r = client.get(f"/gw/{api['slug']}/ping", headers=_key_headers(api_key))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["echo"]["method"] == "GET"
    assert body["echo"]["path"] == "/ping"
    # Rate-limit headers present on success.
    assert "X-RateLimit-Limit" in r.headers
    assert "X-RateLimit-Remaining" in r.headers
    assert "X-RateLimit-Reset" in r.headers


def test_x_api_key_header_also_works(client, api, api_key):
    r = client.get(
        f"/gw/{api['slug']}/ping",
        headers={"X-API-Key": api_key["plaintext_key"]},
    )
    assert r.status_code == 200


def test_missing_key_401(client, api):
    r = client.get(f"/gw/{api['slug']}/ping")
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid or revoked api key"


def test_bad_key_401(client, api):
    r = client.get(
        f"/gw/{api['slug']}/ping",
        headers={"Authorization": "Bearer dg_live_deadbeef_notarealsecret"},
    )
    assert r.status_code == 401


def test_revoked_key_401(client, auth_headers, api, api_key):
    # Revoke, then the very next gateway call must fail (immediate effect).
    rev = client.post(f"/api/keys/{api_key['id']}/revoke", headers=auth_headers)
    assert rev.status_code == 200

    r = client.get(f"/gw/{api['slug']}/ping", headers=_key_headers(api_key))
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid or revoked api key"


def test_key_in_query_string_is_ignored(client, api, api_key):
    # Key supplied ONLY in the query string (no header) must be rejected 401.
    r = client.get(
        f"/gw/{api['slug']}/ping",
        params={"api_key": api_key["plaintext_key"]},
    )
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid or revoked api key"


def test_unknown_slug_404(client, api_key):
    r = client.get("/gw/no-such-api/ping", headers=_key_headers(api_key))
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown api"


def test_insufficient_scope_403(client, auth_headers, api):
    # Read-only key cannot perform a write (POST requires "write").
    create = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "ro", "scopes": ["read"]},
    )
    ro_key = create.json()["plaintext_key"]

    r = client.post(
        f"/gw/{api['slug']}/resource",
        headers={"Authorization": f"Bearer {ro_key}"},
        json={"x": 1},
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "insufficient scope"

    # ...but a GET (read) succeeds with the same key.
    r2 = client.get(
        f"/gw/{api['slug']}/resource",
        headers={"Authorization": f"Bearer {ro_key}"},
    )
    assert r2.status_code == 200


def test_write_scope_allows_post(client, api, api_key):
    r = client.post(
        f"/gw/{api['slug']}/resource",
        headers=_key_headers(api_key),
        json={"x": 1},
    )
    assert r.status_code == 200
    assert r.json()["echo"]["method"] == "POST"
