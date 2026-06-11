"""Key management: list (metadata only), create (plaintext once), revoke."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import get_owned_api, get_owned_key
from ..models import Api, ApiKey, utcnow
from ..schemas import KeyCreate, KeyCreatedOut, KeyOut, KeyRevokeOut
from ..security import generate_api_key, masked_display

router = APIRouter(prefix="/api", tags=["keys"])


def _scopes_list(key: ApiKey) -> list[str]:
    try:
        return list(json.loads(key.scopes))
    except (ValueError, TypeError):
        return []


def _to_out(key: ApiKey) -> KeyOut:
    settings = get_settings()
    return KeyOut(
        id=key.id,
        name=key.name,
        prefix=key.prefix,
        masked=masked_display(settings.KEY_PREFIX_LIVE, key.prefix, key.last4),
        scopes=_scopes_list(key),
        active=key.active,
        rate_limit=key.rate_limit,
        window_seconds=key.window_seconds,
        created_at=key.created_at,
        last_used_at=key.last_used_at,
        revoked_at=key.revoked_at,
    )


@router.get("/apis/{api_id}/keys", response_model=list[KeyOut])
def list_keys(
    api: Api = Depends(get_owned_api), db: Session = Depends(get_db)
) -> list[KeyOut]:
    keys = (
        db.execute(select(ApiKey).where(ApiKey.api_id == api.id).order_by(ApiKey.id))
        .scalars()
        .all()
    )
    return [_to_out(k) for k in keys]


@router.post(
    "/apis/{api_id}/keys",
    response_model=KeyCreatedOut,
    status_code=status.HTTP_201_CREATED,
)
def create_key(
    payload: KeyCreate,
    api: Api = Depends(get_owned_api),
    db: Session = Depends(get_db),
) -> KeyCreatedOut:
    settings = get_settings()
    generated = generate_api_key(settings.KEY_PREFIX_LIVE)
    scopes = payload.scopes or ["read"]
    key = ApiKey(
        api_id=api.id,
        name=payload.name,
        prefix=generated.prefix,
        key_hash=generated.key_hash,  # ONLY the hash is stored.
        last4=generated.last4,
        scopes=json.dumps(scopes),
        active=True,
        rate_limit=payload.rate_limit,
        window_seconds=payload.window_seconds,
    )
    db.add(key)
    db.commit()
    db.refresh(key)
    # plaintext_key is returned EXACTLY ONCE here and never stored.
    return KeyCreatedOut(
        id=key.id,
        name=key.name,
        prefix=key.prefix,
        plaintext_key=generated.plaintext,
        scopes=scopes,
        active=True,
        created_at=key.created_at,
    )


@router.post("/keys/{key_id}/revoke", response_model=KeyRevokeOut)
def revoke_key(
    key: ApiKey = Depends(get_owned_key), db: Session = Depends(get_db)
) -> KeyRevokeOut:
    if not key.active or key.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="key already revoked"
        )
    key.active = False
    key.revoked_at = utcnow()
    db.commit()
    db.refresh(key)
    return KeyRevokeOut(id=key.id, active=False, revoked_at=key.revoked_at)
