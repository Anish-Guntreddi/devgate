"""FastAPI dependencies: JWT auth, ownership-enforced loaders, redis access."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Api, ApiKey, User
from .security import decode_access_token

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Decode the JWT and load the user, or raise 401."""
    if creds is None or not creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user_id = decode_access_token(creds.credentials)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_owned_api(
    api_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Api:
    """Load an API the caller owns, else 404.

    A non-owner gets 404 (not 403) so we never leak the existence of another
    user's resources — this is the cross-user isolation guarantee.
    """
    api = db.execute(
        select(Api).where(Api.id == api_id, Api.user_id == current_user.id)
    ).scalar_one_or_none()
    if api is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return api


def get_owned_key(
    key_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiKey:
    """Load a key whose parent API the caller owns, else 404."""
    key = db.execute(
        select(ApiKey)
        .join(Api, ApiKey.api_id == Api.id)
        .where(ApiKey.id == key_id, Api.user_id == current_user.id)
    ).scalar_one_or_none()
    if key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return key


def get_redis(request: Request):
    """Return the redis client stored on app state (overridable in tests)."""
    return request.app.state.redis
