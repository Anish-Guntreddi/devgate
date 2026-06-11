"""DevGate Python SDK."""

from .client import DevGateClient, GatewayResponse
from .errors import (
    AuthError,
    DevGateError,
    NotFoundError,
    RateLimitError,
    ServerError,
)

__version__ = "0.1.0"

__all__ = [
    "DevGateClient",
    "GatewayResponse",
    "DevGateError",
    "AuthError",
    "RateLimitError",
    "ServerError",
    "NotFoundError",
]
