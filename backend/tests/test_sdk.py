"""Exercise the DevGate SDK against the live app via httpx ASGITransport.

No network: the SDK talks to the in-process FastAPI app through an ASGI
transport. Validates the happy path plus typed errors (RateLimitError on 429,
AuthError on a revoked key, insufficient scope).
"""

from __future__ import annotations

import pytest

from devgate import (
    AuthError,
    DevGateClient,
    NotFoundError,
    RateLimitError,
)


@pytest.fixture()
def sdk_client_factory(client):
    """Build a DevGateClient wired to the in-process app (no network).

    The DevGateClient is intentionally a *synchronous* httpx client (clean DX),
    so it cannot drive httpx.ASGITransport (async-only). We instead reuse the
    Starlette TestClient's synchronous in-process transport, which routes
    straight into the live FastAPI app with zero network.
    """
    transport = client._transport  # starlette TestClient sync transport

    def _make(api_key: str, **kwargs) -> DevGateClient:
        return DevGateClient(
            api_key=api_key,
            base_url=str(client.base_url),
            transport=transport,
            **kwargs,
        )

    return _make


def test_sdk_call_success(sdk_client_factory, api, api_key):
    client = sdk_client_factory(api_key["plaintext_key"])
    resp = client.call(api["slug"], "users/1")
    assert resp.status_code == 200
    assert resp.data["ok"] is True
    assert resp.data["echo"]["method"] == "GET"
    assert resp.data["echo"]["path"] == "/users/1"
    # Rate-limit visibility surfaced from headers.
    assert resp.rate_limit_limit == api["default_rate_limit"]
    assert resp.rate_limit_remaining is not None


def test_sdk_post_with_write_scope(sdk_client_factory, api, api_key):
    client = sdk_client_factory(api_key["plaintext_key"])
    resp = client.call(api["slug"], "items", method="POST", json={"a": 1})
    assert resp.status_code == 200
    assert resp.data["echo"]["method"] == "POST"


def test_sdk_raises_auth_error_on_revoked_key(
    sdk_client_factory, client, auth_headers, api, api_key
):
    # Revoke via the management API, then the SDK call must raise AuthError.
    client.post(f"/api/keys/{api_key['id']}/revoke", headers=auth_headers)

    sdk = sdk_client_factory(api_key["plaintext_key"])
    with pytest.raises(AuthError) as exc:
        sdk.call(api["slug"], "ping")
    assert exc.value.status_code == 401


def test_sdk_raises_auth_error_on_bad_key(sdk_client_factory, api):
    sdk = sdk_client_factory("dg_live_deadbeef_bogus")
    with pytest.raises(AuthError):
        sdk.call(api["slug"], "ping")


def test_sdk_raises_rate_limit_error(sdk_client_factory, client, auth_headers, api):
    # Make a tight key (limit 1) and disable SDK retries so 429 surfaces.
    key = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "tight", "rate_limit": 1, "window_seconds": 60},
    ).json()

    sdk = sdk_client_factory(key["plaintext_key"], max_retries=0)
    first = sdk.call(api["slug"], "ping")
    assert first.status_code == 200

    with pytest.raises(RateLimitError) as exc:
        sdk.call(api["slug"], "ping")
    assert exc.value.status_code == 429
    assert exc.value.retry_after is not None and exc.value.retry_after >= 1


def test_sdk_insufficient_scope_raises_auth_error(
    sdk_client_factory, client, auth_headers, api
):
    ro = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "ro", "scopes": ["read"]},
    ).json()
    sdk = sdk_client_factory(ro["plaintext_key"])
    with pytest.raises(AuthError) as exc:
        sdk.call(api["slug"], "items", method="POST", json={"a": 1})
    assert exc.value.status_code == 403


def test_sdk_unknown_api_raises_not_found(sdk_client_factory, api_key):
    sdk = sdk_client_factory(api_key["plaintext_key"])
    with pytest.raises(NotFoundError):
        sdk.call("no-such-api", "ping")


def test_sdk_retries_then_succeeds_after_window(
    sdk_client_factory, client, auth_headers, api
):
    """With a 1s window and retries enabled, the SDK should transparently
    retry a 429 (honoring Retry-After) and eventually succeed."""
    key = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "retry", "rate_limit": 1, "window_seconds": 1},
    ).json()

    sdk = sdk_client_factory(key["plaintext_key"], max_retries=3, backoff_base=0.05)
    assert sdk.call(api["slug"], "ping").status_code == 200
    # Second call hits the limit but retries past the 1s window and succeeds.
    assert sdk.call(api["slug"], "ping").status_code == 200
