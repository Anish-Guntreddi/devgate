"""Analytics + request-log endpoints. Ownership enforced via get_owned_api."""

from __future__ import annotations

import datetime as dt
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..analytics import compute_analytics
from ..db import get_db
from ..deps import get_owned_api
from ..models import Api, ApiKey, UsageEvent
from ..schemas import AnalyticsOut, LogItem, LogPage

router = APIRouter(prefix="/api/apis", tags=["analytics"])


@router.get("/{api_id}/analytics", response_model=AnalyticsOut)
def analytics(
    api: Api = Depends(get_owned_api),
    db: Session = Depends(get_db),
    since: Optional[dt.datetime] = Query(default=None),
    until: Optional[dt.datetime] = Query(default=None),
    group_by: str = Query(default="none", pattern="^(none|key|status)$"),
) -> AnalyticsOut:
    data = compute_analytics(db, api.id, since=since, until=until, group_by=group_by)
    return AnalyticsOut(**data)


@router.get("/{api_id}/logs", response_model=LogPage)
def logs(
    api: Api = Depends(get_owned_api),
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    key_id: Optional[int] = Query(default=None),
    status: Optional[int] = Query(default=None),
) -> LogPage:
    filters = [UsageEvent.api_id == api.id]
    if key_id is not None:
        filters.append(UsageEvent.api_key_id == key_id)
    if status is not None:
        filters.append(UsageEvent.status == status)

    total = int(
        db.execute(select(func.count(UsageEvent.id)).where(*filters)).scalar_one()
    )

    rows = (
        db.execute(
            select(UsageEvent, ApiKey.prefix)
            .join(ApiKey, UsageEvent.api_key_id == ApiKey.id)
            .where(*filters)
            .order_by(UsageEvent.ts.desc(), UsageEvent.id.desc())
            .limit(limit)
            .offset(offset)
        )
        .all()
    )

    items = [
        LogItem(
            id=ev.id,
            key_id=ev.api_key_id,
            key_prefix=prefix,
            endpoint=ev.endpoint,
            method=ev.method,
            status=ev.status,
            latency_ms=ev.latency_ms,
            rate_limited=ev.rate_limited,
            ts=ev.ts,
        )
        for ev, prefix in rows
    ]
    return LogPage(items=items, total=total, limit=limit, offset=offset)
