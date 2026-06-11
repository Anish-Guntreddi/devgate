"""Security primitives: password hashing, JWT, and API-key generation/verification.

Key-storage design (documented trade-off):
  * Passwords -> bcrypt (slow, salted) via passlib. Appropriate for low-entropy
    human secrets that must resist offline brute force.
  * API keys -> sha256 (fast). API keys are high-entropy random tokens
    (>=128 bits) so a fast hash is safe AND necessary: the gateway hot path
    must verify a key on every request. We look the key up by a non-secret
    ``prefix`` then compare the full sha256 with ``hmac.compare_digest`` to
    defeat timing attacks. The plaintext is returned exactly once and never
    persisted.

Key format: ``dg_live_<prefix>_<secret>``
  * prefix: 8 hex chars, NOT secret, shown in the dashboard, used for lookup.
  * secret: 32 random bytes hex-encoded (64 chars), the actual secret material.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
from dataclasses import dataclass

import jwt
from passlib.context import CryptContext

from .config import get_settings

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# --------------------------------------------------------------------------- #
# Passwords
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    return _pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _pwd_context.verify(password, password_hash)
    except ValueError:
        return False


# --------------------------------------------------------------------------- #
# JWT (management API)
# --------------------------------------------------------------------------- #
def create_access_token(user_id: int, expires_in: int | None = None) -> tuple[str, int]:
    """Return (token, expires_in_seconds)."""
    settings = get_settings()
    ttl = expires_in if expires_in is not None else settings.JWT_EXPIRE_SECONDS
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + dt.timedelta(seconds=ttl)).timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token, ttl


def decode_access_token(token: str) -> int | None:
    """Return the user id from a valid token, else None."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
        )
    except jwt.PyJWTError:
        return None
    sub = payload.get("sub")
    if sub is None:
        return None
    try:
        return int(sub)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# API keys
# --------------------------------------------------------------------------- #
@dataclass
class GeneratedKey:
    plaintext: str
    prefix: str
    last4: str
    key_hash: str


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def generate_api_key(live_prefix: str | None = None) -> GeneratedKey:
    """Generate a brand-new API key.

    Returns the plaintext (to show ONCE) plus the metadata to persist. The
    plaintext is the only place the secret ever exists; only ``key_hash`` is
    stored.
    """
    settings = get_settings()
    live = live_prefix or settings.KEY_PREFIX_LIVE
    prefix = secrets.token_hex(4)  # 8 hex chars
    secret = secrets.token_hex(32)  # 64 hex chars, 256 bits of entropy
    plaintext = f"{live}_{prefix}_{secret}"
    return GeneratedKey(
        plaintext=plaintext,
        prefix=prefix,
        last4=secret[-4:],
        key_hash=_sha256_hex(plaintext),
    )


def parse_presented_key(presented: str, live_prefix: str | None = None) -> str | None:
    """Extract the lookup ``prefix`` from a presented plaintext key.

    Expected shape: ``<live_prefix>_<prefix>_<secret>`` where ``live_prefix``
    itself may contain underscores (e.g. ``dg_live``). We anchor on the known
    live prefix to parse robustly.
    """
    settings = get_settings()
    live = live_prefix or settings.KEY_PREFIX_LIVE
    head = live + "_"
    if not presented.startswith(head):
        return None
    remainder = presented[len(head):]
    parts = remainder.split("_", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None
    return parts[0]


def verify_key_hash(presented: str, stored_hash: str) -> bool:
    """Constant-time comparison of sha256(presented) against the stored hash."""
    candidate = _sha256_hex(presented)
    return hmac.compare_digest(candidate, stored_hash)


def masked_display(live_prefix: str, prefix: str, last4: str) -> str:
    """Build the dashboard masked representation, e.g. ``dg_live_abcd1234…ef01``."""
    return f"{live_prefix}_{prefix}…{last4}"
