"""Pydantic v2 request/response models for every endpoint in the contract."""

from __future__ import annotations

import datetime as dt
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    created_at: dt.datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


# --------------------------------------------------------------------------- #
# APIs
# --------------------------------------------------------------------------- #
class ApiCreate(BaseModel):
    name: str = Field(min_length=1)
    description: Optional[str] = None
    upstream_url: Optional[str] = None
    default_rate_limit: int = Field(default=60, ge=0)
    default_window_seconds: int = Field(default=60, ge=1)


class ApiUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1)
    description: Optional[str] = None
    upstream_url: Optional[str] = None
    default_rate_limit: Optional[int] = Field(default=None, ge=0)
    default_window_seconds: Optional[int] = Field(default=None, ge=1)


class ApiOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    slug: str
    description: Optional[str] = None
    upstream_url: Optional[str] = None
    default_rate_limit: int
    default_window_seconds: int
    key_count: int = 0
    created_at: dt.datetime


# --------------------------------------------------------------------------- #
# Keys
# --------------------------------------------------------------------------- #
class KeyCreate(BaseModel):
    name: str = Field(min_length=1)
    scopes: list[str] = Field(default_factory=lambda: ["read"])
    rate_limit: Optional[int] = Field(default=None, ge=0)
    window_seconds: Optional[int] = Field(default=None, ge=1)


class KeyOut(BaseModel):
    """Metadata only — NEVER includes the secret."""
    id: int
    name: str
    prefix: str
    masked: str
    scopes: list[str]
    active: bool
    rate_limit: Optional[int] = None
    window_seconds: Optional[int] = None
    created_at: dt.datetime
    last_used_at: Optional[dt.datetime] = None
    revoked_at: Optional[dt.datetime] = None


class KeyCreatedOut(BaseModel):
    """Returned EXACTLY ONCE at creation — includes the plaintext secret."""
    id: int
    name: str
    prefix: str
    plaintext_key: str
    scopes: list[str]
    active: bool = True
    created_at: dt.datetime


class KeyRevokeOut(BaseModel):
    id: int
    active: bool
    revoked_at: dt.datetime


# --------------------------------------------------------------------------- #
# Analytics & logs
# --------------------------------------------------------------------------- #
class ByStatus(BaseModel):
    two_xx: int = Field(0, serialization_alias="2xx")
    four_xx: int = Field(0, serialization_alias="4xx")
    five_xx: int = Field(0, serialization_alias="5xx")

    model_config = ConfigDict(populate_by_name=True)


class ByKeyEntry(BaseModel):
    key_id: int
    prefix: str
    requests: int
    error_rate: float
    p95_latency_ms: float


class AnalyticsOut(BaseModel):
    total_requests: int
    error_count: int
    error_rate: float
    p50_latency_ms: float
    p95_latency_ms: float
    by_status: dict[str, int]
    by_key: Optional[list[ByKeyEntry]] = None


class LogItem(BaseModel):
    id: int
    key_id: int
    key_prefix: str
    endpoint: str
    method: str
    status: int
    latency_ms: int
    rate_limited: bool
    ts: dt.datetime


class LogPage(BaseModel):
    items: list[LogItem]
    total: int
    limit: int
    offset: int


# --------------------------------------------------------------------------- #
# Health
# --------------------------------------------------------------------------- #
class HealthOut(BaseModel):
    status: str
    db: bool
    redis: bool
