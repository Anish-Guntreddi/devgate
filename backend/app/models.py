"""ORM models for DevGate.

Security-critical invariants enforced here:
  * api_keys stores ONLY a sha256 hash of the plaintext secret (``key_hash``)
    plus a non-secret ``prefix`` (for fast lookup) and ``last4`` (masked
    display). The plaintext is never persisted.
  * ``prefix`` and ``key_hash`` are uniquely indexed for O(1) gateway lookup.
  * slug is GLOBALLY unique (documented decision) so /gw/{slug}/... routing is
    unambiguous; we additionally keep a per-owner uniqueness guarantee via the
    global constraint.
"""

from __future__ import annotations

import datetime as dt
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    apis: Mapped[list["Api"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )


class Api(Base):
    __tablename__ = "apis"
    __table_args__ = (
        # slug globally unique => gateway routing is unambiguous.
        UniqueConstraint("slug", name="uq_apis_slug"),
        Index("ix_apis_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    upstream_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    default_rate_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    default_window_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    owner: Mapped[User] = relationship(back_populates="apis")
    keys: Mapped[list["ApiKey"]] = relationship(
        back_populates="api", cascade="all, delete-orphan"
    )


class ApiKey(Base):
    __tablename__ = "api_keys"
    __table_args__ = (
        UniqueConstraint("prefix", name="uq_api_keys_prefix"),
        UniqueConstraint("key_hash", name="uq_api_keys_key_hash"),
        Index("ix_api_keys_api_id", "api_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    api_id: Mapped[int] = mapped_column(
        ForeignKey("apis.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    prefix: Mapped[str] = mapped_column(String(64), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    last4: Mapped[str] = mapped_column(String(8), nullable=False)
    scopes: Mapped[str] = mapped_column(Text, nullable=False, default='["read"]')
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    rate_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    window_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    last_used_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime, nullable=True)

    api: Mapped[Api] = relationship(back_populates="keys")
    events: Mapped[list["UsageEvent"]] = relationship(
        back_populates="key", cascade="all, delete-orphan"
    )


class UsageEvent(Base):
    __tablename__ = "usage_events"
    __table_args__ = (
        Index("ix_usage_events_api_id_ts", "api_id", "ts"),
        Index("ix_usage_events_api_key_id_ts", "api_key_id", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    api_key_id: Mapped[int] = mapped_column(
        ForeignKey("api_keys.id", ondelete="CASCADE"), nullable=False
    )
    api_id: Mapped[int] = mapped_column(
        ForeignKey("apis.id", ondelete="CASCADE"), nullable=False
    )
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[int] = mapped_column(Integer, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    rate_limited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ts: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False, default=utcnow, index=True)

    key: Mapped[ApiKey] = relationship(back_populates="events")
