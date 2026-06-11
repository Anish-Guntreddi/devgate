"""GATEWAY: /gw/{api_slug}/{path:path}

This is what the SDK calls. Flow on every request:
  1. Resolve the API by slug (404 if unknown).
  2. Extract the API key from the Authorization: Bearer or X-API-Key header
     ONLY. A key in the query string is IGNORED (and therefore rejected) so
     secrets never leak via URLs/logs.
  3. Parse the non-secret prefix, look up the single candidate key row
     (indexed), and verify the full sha256 with hmac.compare_digest
     (constant-time). The key must be active and not revoked — read FRESH from
     the DB every request so revocation is effective immediately.
  4. Check the requested scope is granted (403 otherwise).
  5. Enforce the per-key atomic rate limit (429 + Retry-After if exceeded).
  6. Record a usage_event (including 401/429) and bump last_used_at.
  7. Echo the request and set X-RateLimit-* headers on success.

Every gateway response carries X-RateLimit-Limit/Remaining/Reset headers when a
limit applies; 429 additionally carries Retry-After.

UPSTREAM PROXYING — SCOPE NOTE: The data model records an ``upstream_url`` per
API for future use, but this gateway deliberately does NOT make a server-side
HTTP request to that URL. Proxying an owner-supplied URL is a Server-Side
Request Forgery (CWE-918) surface: a key holder could aim the gateway at
internal/cloud-metadata endpoints. The gateway therefore always returns the
documented echo response. A production proxy would live behind a vetted
egress allowlist / proxy tier, not inline here.
"""

from __future__ import annotations

import datetime as dt
import json
import time

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from .. import db as _db
from ..models import Api, ApiKey
from ..ratelimit import RateLimiter
from ..recorder import record_usage_event
from ..security import parse_presented_key, verify_key_hash

router = APIRouter(prefix="/gw", tags=["gateway"])

# Methods that require the "write" scope; everything else needs "read".
_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _extract_key(request: Request) -> str | None:
    """Pull the plaintext key from headers ONLY (never the URL/query)."""
    auth = request.headers.get("authorization")
    if auth and auth.lower().startswith("bearer "):
        candidate = auth[7:].strip()
        if candidate:
            return candidate
    x_api_key = request.headers.get("x-api-key")
    if x_api_key and x_api_key.strip():
        return x_api_key.strip()
    return None


def _required_scope(method: str) -> str:
    return "write" if method.upper() in _WRITE_METHODS else "read"


def _ratelimit_headers(result) -> dict[str, str]:
    return {
        "X-RateLimit-Limit": str(result.limit),
        "X-RateLimit-Remaining": str(max(result.remaining, 0)),
        "X-RateLimit-Reset": str(result.reset_epoch),
    }


@router.api_route(
    "/{api_slug}/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
)
async def gateway(api_slug: str, path: str, request: Request) -> Response:
    started = time.perf_counter()
    settings = get_settings()
    method = request.method

    # Use a dedicated session: the gateway is outside the management-API DI
    # graph and must read the key's active flag fresh on every call. Resolve
    # SessionLocal via the module so tests that patch app.db.SessionLocal take
    # effect here.
    db: Session = _db.SessionLocal()
    try:
        api = db.execute(
            select(Api).where(Api.slug == api_slug)
        ).scalar_one_or_none()
        if api is None:
            return JSONResponse(status_code=404, content={"detail": "unknown api"})

        presented = _extract_key(request)
        if not presented:
            return JSONResponse(
                status_code=401, content={"detail": "invalid or revoked api key"}
            )

        prefix = parse_presented_key(presented, settings.KEY_PREFIX_LIVE)
        if prefix is None:
            return JSONResponse(
                status_code=401, content={"detail": "invalid or revoked api key"}
            )

        key = db.execute(
            select(ApiKey).where(ApiKey.prefix == prefix, ApiKey.api_id == api.id)
        ).scalar_one_or_none()

        # Verify even when key is None against a dummy hash to keep timing
        # roughly constant; compare_digest itself is constant-time.
        dummy_hash = "0" * 64
        hash_ok = verify_key_hash(presented, key.key_hash if key else dummy_hash)
        if key is None or not hash_ok:
            return JSONResponse(
                status_code=401, content={"detail": "invalid or revoked api key"}
            )

        # Fresh active/revoked check — revocation is immediate.
        if not key.active or key.revoked_at is not None:
            latency_ms = int((time.perf_counter() - started) * 1000)
            record_usage_event(
                db, key, "/" + path, method, 401, latency_ms, rate_limited=False
            )
            return JSONResponse(
                status_code=401, content={"detail": "invalid or revoked api key"}
            )

        # Scope check.
        try:
            scopes = set(json.loads(key.scopes))
        except (ValueError, TypeError):
            scopes = set()
        required = _required_scope(method)
        if required not in scopes:
            latency_ms = int((time.perf_counter() - started) * 1000)
            record_usage_event(
                db, key, "/" + path, method, 403, latency_ms, rate_limited=False
            )
            return JSONResponse(
                status_code=403, content={"detail": "insufficient scope"}
            )

        # Rate limit (per-key override falls back to API defaults).
        limit = key.rate_limit if key.rate_limit is not None else api.default_rate_limit
        window = (
            key.window_seconds
            if key.window_seconds is not None
            else api.default_window_seconds
        )
        limiter = RateLimiter(request.app.state.redis)
        rl = limiter.check(key.id, limit, window)

        if not rl.allowed:
            latency_ms = int((time.perf_counter() - started) * 1000)
            record_usage_event(
                db, key, "/" + path, method, 429, latency_ms, rate_limited=True
            )
            headers = _ratelimit_headers(rl)
            headers["Retry-After"] = str(rl.retry_after)
            return JSONResponse(
                status_code=429,
                content={"detail": "rate limit exceeded"},
                headers=headers,
            )

        # Success path: echo the routed request. (See module docstring on why
        # we do not proxy the owner-supplied upstream_url inline.)
        status_code = 200
        body = {
            "ok": True,
            "echo": {
                "method": method,
                "path": "/" + path,
                "received_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            },
        }

        latency_ms = int((time.perf_counter() - started) * 1000)
        record_usage_event(
            db, key, "/" + path, method, status_code, latency_ms, rate_limited=False
        )
        headers = _ratelimit_headers(rl)
        return JSONResponse(status_code=status_code, content=body, headers=headers)
    finally:
        db.close()
