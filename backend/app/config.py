"""Application configuration via pydantic-settings.

All secrets and connection strings are read from the environment so nothing
sensitive is hard-coded. See ``.env.example`` for the full list of variables.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database. Defaults to a local SQLite file; production uses Postgres via env.
    DATABASE_URL: str = "sqlite:///./dev.db"

    # Redis. Empty string => use an in-process fakeredis (tests / local dev with
    # no server). Production sets e.g. redis://localhost:6379/0.
    REDIS_URL: str = ""

    # JWT signing. MUST be overridden in production via env.
    JWT_SECRET: str = "dev-insecure-change-me"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_SECONDS: int = 3600

    # API-key formatting.
    KEY_PREFIX_LIVE: str = "dg_live"

    # CORS — the Vite dev/preview origin allowed to call the management API.
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:4173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
