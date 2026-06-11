"""API CRUD: create with auto-slug, list, get, patch, delete cascade-deactivates."""

from __future__ import annotations

from app.models import ApiKey


def test_create_api_autoslug(client, auth_headers):
    r = client.post(
        "/api/apis", headers=auth_headers, json={"name": "My Cool Service"}
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["slug"] == "my-cool-service"
    assert body["default_rate_limit"] == 60
    assert body["default_window_seconds"] == 60
    assert body["key_count"] == 0


def test_slug_uniqueness_disambiguated(client, auth_headers):
    a = client.post("/api/apis", headers=auth_headers, json={"name": "Dup"}).json()
    b = client.post("/api/apis", headers=auth_headers, json={"name": "Dup"}).json()
    assert a["slug"] == "dup"
    assert b["slug"] == "dup-2"


def test_list_and_get_api(client, auth_headers, api):
    r = client.get("/api/apis", headers=auth_headers)
    assert r.status_code == 200
    assert any(a["id"] == api["id"] for a in r.json())

    r = client.get(f"/api/apis/{api['id']}", headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["id"] == api["id"]


def test_get_missing_api_404(client, auth_headers):
    assert client.get("/api/apis/999999", headers=auth_headers).status_code == 404


def test_patch_api(client, auth_headers, api):
    r = client.patch(
        f"/api/apis/{api['id']}",
        headers=auth_headers,
        json={"description": "updated", "default_rate_limit": 100},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["description"] == "updated"
    assert body["default_rate_limit"] == 100


def test_key_count_reflects_keys(client, auth_headers, api):
    client.post(f"/api/apis/{api['id']}/keys", headers=auth_headers, json={"name": "k"})
    r = client.get(f"/api/apis/{api['id']}", headers=auth_headers)
    assert r.json()["key_count"] == 1


def test_delete_api_deactivates_keys(client, auth_headers, api, api_key, db_session_factory):
    key_id = api_key["id"]
    r = client.delete(f"/api/apis/{api['id']}", headers=auth_headers)
    assert r.status_code == 204

    # The API is gone.
    assert client.get(f"/api/apis/{api['id']}", headers=auth_headers).status_code == 404
    # Cascade removed the key row (it was deactivated first, then deleted).
    with db_session_factory() as db:
        assert db.get(ApiKey, key_id) is None
