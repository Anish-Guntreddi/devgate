# DevGate backend — production image.
# Python is pinned to 3.12 (matches requires-python >=3.12,<3.13).
FROM python:3.12-slim

# Install uv (fast Python package manager) from its official static binary image.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

WORKDIR /app

# The backend depends on the local SDK via a relative path (../sdk), so we copy
# the whole DevGate app context. Build with:
#   docker build -f backend/Dockerfile -t devgate-backend .
# from the apps/DevGate directory (so both backend/ and sdk/ are in context).
COPY sdk /sdk
COPY backend /app

# Install runtime deps only (no dev/test), including the Postgres driver extra
# for the compose/prod path. uv provisions CPython 3.12 itself.
RUN uv sync --no-dev --extra postgres --frozen || uv sync --no-dev --extra postgres

# Run as a non-root user to limit blast radius if the process is compromised
# (CWE-250: avoid execution with unnecessary privileges).
RUN useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app /sdk
USER appuser

EXPOSE 8000

# DATABASE_URL / REDIS_URL / JWT_SECRET are injected via the environment.
CMD ["uv", "run", "--no-dev", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
