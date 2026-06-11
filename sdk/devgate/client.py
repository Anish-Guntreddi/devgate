"""DevGateClient — a clean, typed Python client for the DevGate gateway.

Quickstart
----------
    from devgate import DevGateClient

    client = DevGateClient("dg_live_xxx_yyy", base_url="https://gateway.example.com")
    result = client.call("my-api", "users/42")          # GET by default
    client.call("my-api", "users", method="POST", json={"name": "Ada"})

Design
------
  * The API key is sent in the ``Authorization: Bearer`` header — NEVER in the
    URL or query string, so it cannot leak via logs or referrers.
  * ``call`` retries with exponential backoff on 429 (honoring the
    ``Retry-After`` header) and on 5xx, up to ``max_retries`` attempts.
  * Failures raise typed errors: ``AuthError`` (401/403),
    ``RateLimitError`` (429, with ``.retry_after``), ``ServerError`` (5xx),
    ``NotFoundError`` (404). All inherit from ``DevGateError``.
  * Accepts an injected ``transport`` (e.g. httpx.ASGITransport) so it can be
    exercised against an in-process app in tests with no network.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

from .errors import (
    AuthError,
    DevGateError,
    NotFoundError,
    RateLimitError,
    ServerError,
)


@dataclass
class GatewayResponse:
    """Typed result of a successful gateway call."""

    status_code: int
    data: Any
    rate_limit_limit: Optional[int] = None
    rate_limit_remaining: Optional[int] = None
    rate_limit_reset: Optional[int] = None
    headers: dict[str, str] = field(default_factory=dict)


class DevGateClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "http://localhost:8000",
        *,
        max_retries: int = 3,
        timeout: float = 10.0,
        backoff_base: float = 0.2,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        if not api_key:
            raise ValueError("api_key is required")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.max_retries = max(0, max_retries)
        self.timeout = timeout
        self.backoff_base = backoff_base
        self._transport = transport

    # ------------------------------------------------------------------ #
    def _client(self) -> httpx.Client:
        kwargs: dict[str, Any] = {"timeout": self.timeout, "base_url": self.base_url}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.Client(**kwargs)

    def _headers(self) -> dict[str, str]:
        # Key travels in the Authorization header only.
        return {"Authorization": f"Bearer {self.api_key}"}

    @staticmethod
    def _int_header(resp: httpx.Response, name: str) -> Optional[int]:
        raw = resp.headers.get(name)
        if raw is None:
            return None
        try:
            return int(raw)
        except ValueError:
            return None

    def _sleep_for_retry(self, resp: Optional[httpx.Response], attempt: int) -> None:
        retry_after = None
        if resp is not None:
            ra = resp.headers.get("Retry-After")
            if ra is not None:
                try:
                    retry_after = float(ra)
                except ValueError:
                    retry_after = None
        delay = (
            retry_after
            if retry_after is not None
            else self.backoff_base * (2 ** attempt)
        )
        time.sleep(min(delay, 30.0))

    # ------------------------------------------------------------------ #
    def call(
        self,
        api_slug: str,
        path: str = "",
        *,
        method: str = "GET",
        json: Any = None,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
    ) -> GatewayResponse:
        """Call the gateway: ``/gw/{api_slug}/{path}``.

        Retries 429 (honoring Retry-After) and 5xx with exponential backoff.
        Raises a typed ``DevGateError`` subclass on terminal failure.
        """
        url_path = f"/gw/{api_slug}/{path.lstrip('/')}"
        req_headers = self._headers()
        if headers:
            req_headers.update(headers)

        last_exc: Optional[Exception] = None
        with self._client() as client:
            for attempt in range(self.max_retries + 1):
                try:
                    resp = client.request(
                        method.upper(),
                        url_path,
                        json=json,
                        params=params,
                        headers=req_headers,
                    )
                except httpx.HTTPError as exc:  # network/transport failure
                    last_exc = exc
                    if attempt < self.max_retries:
                        self._sleep_for_retry(None, attempt)
                        continue
                    raise ServerError(f"transport error: {exc}") from exc

                if resp.status_code == 429:
                    if attempt < self.max_retries:
                        self._sleep_for_retry(resp, attempt)
                        continue
                    raise RateLimitError(
                        "rate limit exceeded",
                        retry_after=self._int_header(resp, "Retry-After"),
                    )

                if resp.status_code >= 500:
                    if attempt < self.max_retries:
                        self._sleep_for_retry(resp, attempt)
                        continue
                    raise ServerError(
                        f"server error {resp.status_code}",
                        status_code=resp.status_code,
                    )

                if resp.status_code in (401, 403):
                    raise AuthError(
                        self._detail(resp, "authentication failed"),
                        status_code=resp.status_code,
                    )

                if resp.status_code == 404:
                    raise NotFoundError(
                        self._detail(resp, "not found"), status_code=404
                    )

                if resp.status_code >= 400:
                    raise DevGateError(
                        self._detail(resp, "request failed"),
                        status_code=resp.status_code,
                    )

                return GatewayResponse(
                    status_code=resp.status_code,
                    data=self._body(resp),
                    rate_limit_limit=self._int_header(resp, "X-RateLimit-Limit"),
                    rate_limit_remaining=self._int_header(
                        resp, "X-RateLimit-Remaining"
                    ),
                    rate_limit_reset=self._int_header(resp, "X-RateLimit-Reset"),
                    headers=dict(resp.headers),
                )

        # Unreachable in practice; guards against a logic slip.
        raise ServerError(  # pragma: no cover
            f"exhausted retries: {last_exc}" if last_exc else "exhausted retries"
        )

    # ------------------------------------------------------------------ #
    @staticmethod
    def _body(resp: httpx.Response) -> Any:
        try:
            return resp.json()
        except ValueError:
            return resp.text

    @staticmethod
    def _detail(resp: httpx.Response, default: str) -> str:
        try:
            payload = resp.json()
            if isinstance(payload, dict) and "detail" in payload:
                return str(payload["detail"])
        except ValueError:
            pass
        return default
