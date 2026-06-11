"""Analytics correctness (counts/error_rate/p50/p95) + logs pagination.

We insert usage_events directly with known latencies/statuses so the expected
percentiles and error rate can be hand-computed.
"""

from __future__ import annotations

import datetime as dt

from app.analytics import percentile
from app.models import ApiKey, UsageEvent


def test_percentile_helper():
    # 10 values 10..100. Nearest-rank: p50 -> rank ceil(0.5*10)=5 -> 50;
    # p95 -> rank ceil(0.95*10)=10 -> 100.
    values = sorted([10, 20, 30, 40, 50, 60, 70, 80, 90, 100])
    assert percentile(values, 50) == 50.0
    assert percentile(values, 95) == 100.0
    assert percentile([], 50) == 0.0
    assert percentile([42], 95) == 42.0


def _seed_events(db_session_factory, api_id, key_id, specs):
    """specs: list of (status, latency_ms)."""
    with db_session_factory() as db:
        base = dt.datetime(2026, 1, 1, 12, 0, 0)
        for i, (status, latency) in enumerate(specs):
            db.add(
                UsageEvent(
                    api_key_id=key_id,
                    api_id=api_id,
                    endpoint="/x",
                    method="GET",
                    status=status,
                    latency_ms=latency,
                    rate_limited=(status == 429),
                    ts=base + dt.timedelta(seconds=i),
                )
            )
        db.commit()


def test_analytics_counts_and_percentiles(client, auth_headers, api, api_key, db_session_factory):
    key_id = api_key["id"]
    # 10 events: 8 success (2xx), 1 client error (4xx), 1 server error (5xx).
    specs = [
        (200, 10),
        (200, 20),
        (200, 30),
        (200, 40),
        (200, 50),
        (200, 60),
        (200, 70),
        (200, 80),
        (404, 90),
        (500, 100),
    ]
    _seed_events(db_session_factory, api["id"], key_id, specs)

    r = client.get(f"/api/apis/{api['id']}/analytics", headers=auth_headers)
    assert r.status_code == 200, r.text
    data = r.json()

    assert data["total_requests"] == 10
    assert data["error_count"] == 2  # 404 + 500
    assert abs(data["error_rate"] - 0.2) < 1e-9
    # latencies sorted are 10..100 -> p50=50, p95=100 (nearest-rank).
    assert data["p50_latency_ms"] == 50.0
    assert data["p95_latency_ms"] == 100.0
    assert data["by_status"] == {"2xx": 8, "4xx": 1, "5xx": 1}


def test_analytics_group_by_key(client, auth_headers, api, db_session_factory):
    # Two keys with distinct event profiles.
    k1 = client.post(
        f"/api/apis/{api['id']}/keys", headers=auth_headers, json={"name": "k1"}
    ).json()
    k2 = client.post(
        f"/api/apis/{api['id']}/keys", headers=auth_headers, json={"name": "k2"}
    ).json()

    _seed_events(db_session_factory, api["id"], k1["id"], [(200, 10), (500, 20)])
    _seed_events(db_session_factory, api["id"], k2["id"], [(200, 30), (200, 40), (200, 50)])

    r = client.get(
        f"/api/apis/{api['id']}/analytics",
        headers=auth_headers,
        params={"group_by": "key"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["total_requests"] == 5
    by_key = {entry["key_id"]: entry for entry in data["by_key"]}
    assert by_key[k1["id"]]["requests"] == 2
    assert abs(by_key[k1["id"]]["error_rate"] - 0.5) < 1e-9
    assert by_key[k2["id"]]["requests"] == 3
    assert by_key[k2["id"]]["error_rate"] == 0.0


def test_analytics_empty_api(client, auth_headers, api):
    r = client.get(f"/api/apis/{api['id']}/analytics", headers=auth_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["total_requests"] == 0
    assert data["error_rate"] == 0.0
    assert data["p50_latency_ms"] == 0.0
    assert data["p95_latency_ms"] == 0.0


def test_logs_pagination(client, auth_headers, api, api_key, db_session_factory):
    specs = [(200, i) for i in range(1, 26)]  # 25 events
    _seed_events(db_session_factory, api["id"], api_key["id"], specs)

    r = client.get(
        f"/api/apis/{api['id']}/logs",
        headers=auth_headers,
        params={"limit": 10, "offset": 0},
    )
    assert r.status_code == 200
    page = r.json()
    assert page["total"] == 25
    assert page["limit"] == 10
    assert page["offset"] == 0
    assert len(page["items"]) == 10
    # Each item exposes key_prefix + metadata.
    assert page["items"][0]["key_prefix"]
    assert "latency_ms" in page["items"][0]

    r2 = client.get(
        f"/api/apis/{api['id']}/logs",
        headers=auth_headers,
        params={"limit": 10, "offset": 20},
    )
    assert len(r2.json()["items"]) == 5


def test_logs_filter_by_status(client, auth_headers, api, api_key, db_session_factory):
    _seed_events(
        db_session_factory,
        api["id"],
        api_key["id"],
        [(200, 5), (200, 6), (500, 7)],
    )
    r = client.get(
        f"/api/apis/{api['id']}/logs",
        headers=auth_headers,
        params={"status": 500},
    )
    page = r.json()
    assert page["total"] == 1
    assert page["items"][0]["status"] == 500
