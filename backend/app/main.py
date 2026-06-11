"""FastAPI application factory for DevGate."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .config import get_settings
from .db import create_all, engine
from .redis_client import make_redis
from .routers import analytics, apis, auth, gateway, keys
from .schemas import HealthOut

# ---- Secret redaction: never log Authorization headers or key material. ---- #
_SENSITIVE = ("authorization", "x-api-key", "dg_live_", "password", "access_token")


class _RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage().lower()
        except Exception:  # pragma: no cover - defensive
            return True
        if any(token in msg for token in _SENSITIVE):
            record.msg = "[redacted: contained sensitive material]"
            record.args = ()
        return True


for _name in ("uvicorn.access", "uvicorn.error", "fastapi"):
    logging.getLogger(_name).addFilter(_RedactionFilter())


@asynccontextmanager
async def _lifespan(app: FastAPI):
    # Create tables on startup (dev/test convenience; prod uses migrations/env).
    create_all()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="DevGate", version="0.1.0", lifespan=_lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Single redis client for the app's lifetime (overridable in tests).
    app.state.redis = make_redis(settings)

    app.include_router(auth.router)
    app.include_router(apis.router)
    app.include_router(keys.router)
    app.include_router(analytics.router)
    app.include_router(gateway.router)

    @app.get("/api/health", response_model=HealthOut, tags=["health"])
    def health() -> HealthOut:
        db_ok = True
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # pragma: no cover - failure path
            db_ok = False

        redis_ok = True
        try:
            app.state.redis.ping()
        except Exception:  # pragma: no cover - failure path
            redis_ok = False

        status = "ok" if (db_ok and redis_ok) else "degraded"
        return HealthOut(status=status, db=db_ok, redis=redis_ok)

    return app


app = create_app()
