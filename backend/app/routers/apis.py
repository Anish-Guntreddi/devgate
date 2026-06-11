"""CRUD for registered APIs/services. All routes enforce ownership."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user, get_owned_api
from ..models import Api, ApiKey, User
from ..schemas import ApiCreate, ApiOut, ApiUpdate
from ..slugs import slugify

router = APIRouter(prefix="/api/apis", tags=["apis"])


def _key_count(db: Session, api_id: int) -> int:
    return int(
        db.execute(
            select(func.count(ApiKey.id)).where(ApiKey.api_id == api_id)
        ).scalar_one()
    )


def _to_out(db: Session, api: Api) -> ApiOut:
    out = ApiOut.model_validate(api)
    out.key_count = _key_count(db, api.id)
    return out


def _unique_slug(db: Session, name: str) -> str:
    """Generate a globally-unique slug derived from name."""
    base = slugify(name)
    candidate = base
    n = 2
    while db.execute(
        select(Api.id).where(Api.slug == candidate)
    ).scalar_one_or_none() is not None:
        candidate = f"{base}-{n}"
        n += 1
    return candidate


@router.get("", response_model=list[ApiOut])
def list_apis(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[ApiOut]:
    apis = (
        db.execute(
            select(Api).where(Api.user_id == current_user.id).order_by(Api.id)
        )
        .scalars()
        .all()
    )
    return [_to_out(db, a) for a in apis]


@router.post("", response_model=ApiOut, status_code=status.HTTP_201_CREATED)
def create_api(
    payload: ApiCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiOut:
    slug = _unique_slug(db, payload.name)
    api = Api(
        user_id=current_user.id,
        name=payload.name,
        slug=slug,
        description=payload.description,
        upstream_url=payload.upstream_url,
        default_rate_limit=payload.default_rate_limit,
        default_window_seconds=payload.default_window_seconds,
    )
    db.add(api)
    db.commit()
    db.refresh(api)
    return _to_out(db, api)


@router.get("/{api_id}", response_model=ApiOut)
def get_api(
    api: Api = Depends(get_owned_api), db: Session = Depends(get_db)
) -> ApiOut:
    return _to_out(db, api)


@router.patch("/{api_id}", response_model=ApiOut)
def update_api(
    payload: ApiUpdate,
    api: Api = Depends(get_owned_api),
    db: Session = Depends(get_db),
) -> ApiOut:
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(api, field, value)
    db.commit()
    db.refresh(api)
    return _to_out(db, api)


@router.delete("/{api_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_api(
    api: Api = Depends(get_owned_api), db: Session = Depends(get_db)
) -> Response:
    # Deactivate keys before delete so any in-flight gateway calls fail closed,
    # then the cascade removes the rows.
    for key in api.keys:
        key.active = False
    db.flush()
    db.delete(api)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
