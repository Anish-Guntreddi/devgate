"""Cross-user isolation: user B cannot touch user A's APIs / keys / data.

A non-owner always receives 404 (never 403) so resource existence isn't leaked.
"""

from __future__ import annotations

import pytest


@pytest.fixture()
def user_b_headers(register_user):
    token = register_user("userb@example.com")
    return {"Authorization": f"Bearer {token}"}


def test_b_cannot_get_a_api(client, auth_headers, api, user_b_headers):
    # B sees A's api as nonexistent.
    r = client.get(f"/api/apis/{api['id']}", headers=user_b_headers)
    assert r.status_code == 404
    # A can see it.
    assert client.get(f"/api/apis/{api['id']}", headers=auth_headers).status_code == 200


def test_b_cannot_patch_a_api(client, api, user_b_headers):
    r = client.patch(
        f"/api/apis/{api['id']}", headers=user_b_headers, json={"name": "hijacked"}
    )
    assert r.status_code == 404


def test_b_cannot_delete_a_api(client, api, user_b_headers):
    r = client.delete(f"/api/apis/{api['id']}", headers=user_b_headers)
    assert r.status_code == 404


def test_b_cannot_list_or_create_keys_on_a_api(client, api, user_b_headers):
    assert client.get(
        f"/api/apis/{api['id']}/keys", headers=user_b_headers
    ).status_code == 404
    assert client.post(
        f"/api/apis/{api['id']}/keys", headers=user_b_headers, json={"name": "x"}
    ).status_code == 404


def test_b_cannot_revoke_a_key(client, auth_headers, api, api_key, user_b_headers):
    r = client.post(f"/api/keys/{api_key['id']}/revoke", headers=user_b_headers)
    assert r.status_code == 404
    # And A's key is still active (B's call had no effect).
    keys = client.get(f"/api/apis/{api['id']}/keys", headers=auth_headers).json()
    assert keys[0]["active"] is True


def test_b_cannot_see_a_analytics_or_logs(client, api, user_b_headers):
    assert client.get(
        f"/api/apis/{api['id']}/analytics", headers=user_b_headers
    ).status_code == 404
    assert client.get(
        f"/api/apis/{api['id']}/logs", headers=user_b_headers
    ).status_code == 404


def test_b_list_apis_does_not_include_a(client, api, user_b_headers):
    r = client.get("/api/apis", headers=user_b_headers)
    assert r.status_code == 200
    assert r.json() == []  # B owns nothing.


def test_management_routes_require_auth(client, api):
    # No token at all -> 401 across the management surface.
    assert client.get("/api/apis").status_code == 401
    assert client.get(f"/api/apis/{api['id']}").status_code == 401
    assert client.get(f"/api/apis/{api['id']}/keys").status_code == 401
    assert client.get(f"/api/apis/{api['id']}/analytics").status_code == 401
    assert client.get(f"/api/apis/{api['id']}/logs").status_code == 401
