"""Typed error hierarchy for the DevGate SDK."""

from __future__ import annotations

from typing import Optional


class DevGateError(Exception):
    """Base class for all DevGate SDK errors."""

    def __init__(self, message: str, *, status_code: Optional[int] = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class AuthError(DevGateError):
    """401/403 — the API key is missing, invalid, revoked, or lacks scope."""


class RateLimitError(DevGateError):
    """429 — the per-key rate limit was exceeded."""

    def __init__(
        self,
        message: str = "rate limit exceeded",
        *,
        status_code: int = 429,
        retry_after: Optional[int] = None,
    ):
        super().__init__(message, status_code=status_code)
        self.retry_after = retry_after


class ServerError(DevGateError):
    """5xx — the gateway/upstream returned a server error."""


class NotFoundError(DevGateError):
    """404 — unknown api_slug / route."""
