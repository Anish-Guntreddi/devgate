"""Rate limiting: N pass, N+1 -> 429 + Retry-After, resets after the window."""

from __future__ import annotations

import time

from app.ratelimit import RateLimiter


def _headers(api_key: dict) -> dict:
    return {"Authorization": f"Bearer {api_key['plaintext_key']}"}


def test_under_limit_passes_then_429(client, auth_headers, api):
    # API default_rate_limit is 5 (see conftest 'api' fixture); window 60s.
    create = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "k", "scopes": ["read"]},
    )
    key = create.json()
    limit = api["default_rate_limit"]
    assert limit == 5

    for i in range(limit):
        r = client.get(f"/gw/{api['slug']}/ping", headers=_headers(key))
        assert r.status_code == 200, f"request {i} should pass: {r.text}"
        # Remaining counts down.
        assert int(r.headers["X-RateLimit-Remaining"]) == limit - (i + 1)

    # The (limit+1)-th request is rejected.
    r = client.get(f"/gw/{api['slug']}/ping", headers=_headers(key))
    assert r.status_code == 429
    assert r.json()["detail"] == "rate limit exceeded"
    assert "Retry-After" in r.headers
    assert int(r.headers["Retry-After"]) >= 1
    assert r.headers["X-RateLimit-Remaining"] == "0"


def test_per_key_override_limit(client, auth_headers, api):
    # A key with its own rate_limit=2 ignores the API default of 5.
    create = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "tight", "scopes": ["read"], "rate_limit": 2, "window_seconds": 60},
    )
    key = create.json()
    assert client.get(f"/gw/{api['slug']}/a", headers=_headers(key)).status_code == 200
    assert client.get(f"/gw/{api['slug']}/b", headers=_headers(key)).status_code == 200
    assert client.get(f"/gw/{api['slug']}/c", headers=_headers(key)).status_code == 429


def test_window_reset_allows_again(fake_redis):
    """Directly exercise the limiter: after the window elapses the counter
    resets and requests pass again. We use a 1s window and sleep just past it.
    """
    limiter = RateLimiter(fake_redis)
    key_id = 4242
    limit, window = 3, 1

    for _ in range(limit):
        assert limiter.check(key_id, limit, window).allowed is True
    # Over the limit now.
    assert limiter.check(key_id, limit, window).allowed is False

    # Wait for the fixed window to roll over.
    time.sleep(1.1)
    res = limiter.check(key_id, limit, window)
    assert res.allowed is True
    assert res.remaining == limit - 1


def test_separate_keys_have_independent_limits(client, auth_headers, api):
    k1 = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "k1", "rate_limit": 1, "window_seconds": 60},
    ).json()
    k2 = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "k2", "rate_limit": 1, "window_seconds": 60},
    ).json()

    assert client.get(f"/gw/{api['slug']}/x", headers=_headers(k1)).status_code == 200
    assert client.get(f"/gw/{api['slug']}/x", headers=_headers(k1)).status_code == 429
    # k2 is unaffected by k1's exhaustion.
    assert client.get(f"/gw/{api['slug']}/x", headers=_headers(k2)).status_code == 200


def test_rate_limited_request_is_recorded(client, auth_headers, api):
    key = client.post(
        f"/api/apis/{api['id']}/keys",
        headers=auth_headers,
        json={"name": "k", "rate_limit": 1, "window_seconds": 60},
    ).json()
    client.get(f"/gw/{api['slug']}/x", headers=_headers(key))
    client.get(f"/gw/{api['slug']}/x", headers=_headers(key))  # 429

    logs = client.get(f"/api/apis/{api['id']}/logs", headers=auth_headers).json()
    statuses = [item["status"] for item in logs["items"]]
    assert 429 in statuses
    rate_limited_flags = [
        item["rate_limited"] for item in logs["items"] if item["status"] == 429
    ]
    assert all(rate_limited_flags)
