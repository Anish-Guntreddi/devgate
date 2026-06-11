"""Usage-event recording for the gateway hot path."""

from __future__ import annotations

from sqlalchemy.orm import Session

from .models import ApiKey, UsageEvent, utcnow


def record_usage_event(
    db: Session,
    key: ApiKey,
    endpoint: str,
    method: str,
    status: int,
    latency_ms: int,
    rate_limited: bool,
) -> UsageEvent:
    """Insert one usage_event row and bump the key's last_used_at.

    One row is written per gateway request, including 401/429 outcomes, so the
    analytics and logs reflect every attempt.
    """
    event = UsageEvent(
        api_key_id=key.id,
        api_id=key.api_id,
        endpoint=endpoint,
        method=method,
        status=status,
        latency_ms=max(0, int(latency_ms)),
        rate_limited=rate_limited,
    )
    db.add(event)
    key.last_used_at = utcnow()
    db.commit()
    db.refresh(event)
    return event
