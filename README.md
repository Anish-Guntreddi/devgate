> **Live demo:** https://anish-guntreddi.github.io/devgate/ — runs entirely in your browser (in-memory demo backend, any login works).

# DevGate

An internal **developer platform / API gateway**: register backend services, mint
and revoke API keys, enforce per-key rate limits, and observe traffic (request
counts, error rate, p50/p95 latency, logs). Ships with a small, typed Python SDK
that authenticates with a key and calls the gateway.

```
apps/DevGate/
├── backend/    FastAPI + SQLAlchemy 2 + Pydantic v2 + Redis/fakeredis
├── frontend/   React 18 + TypeScript + Vite (dashboard)
├── sdk/        devgate — clean, typed Python client for the gateway
├── docker-compose.yml   Postgres + Redis + API (prod-style local run)
└── .env.example
```

---

## Architecture

Two **distinct auth planes** that never mix:

| Plane | Surface | Auth | Mechanism |
|-------|---------|------|-----------|
| **Management** | `/api/*` (except auth/health) | JWT Bearer | `passlib` bcrypt password → `pyjwt` HS256 token. Every resource query is filtered by `current_user.id`; a non-owner gets **404** (never 403) so resource existence is not leaked. |
| **Gateway** | `/gw/{api_slug}/{path}` | API key | Key in `Authorization: Bearer` or `X-API-Key` header **only** — never URL/query. Looked up by non-secret `prefix`, verified with `hmac.compare_digest` over `sha256`, must be `active` (read fresh every request). |

### Key security model (the critical risk)

- **Hashed at rest, shown once.** Key creation returns the plaintext
  `dg_live_<prefix>_<secret>` **exactly once**. Only the `sha256` hash, the
  non-secret `prefix` (for O(1) lookup), and `last4` (for masked display) are
  persisted. The test suite asserts the plaintext appears in **no** DB column.
- **Constant-time verification.** The gateway computes `sha256(presented)` and
  compares with `hmac.compare_digest` to defeat timing attacks. A dummy hash is
  compared even when no key row matches, so the failure path is timing-flat.
- **Immediate revocation.** Revoke flips `active=False` + sets `revoked_at`. The
  gateway reads the active flag **fresh from the DB on every request** (no key
  cache), so the very next call after revocation returns `401`.
- **bcrypt vs sha256 (documented trade-off).** Passwords are low-entropy human
  secrets → bcrypt (slow, salted). API keys are 256-bit random tokens verified on
  the hot path → sha256 (fast lookup is required; brute force is infeasible at
  that entropy).
- **No secret logging.** A logging redaction filter scrubs `Authorization`,
  `X-API-Key`, `dg_live_`, `password`, and `access_token` from log records.

### Rate limiting (atomic, no bypass)

Per-key **fixed-window** counter in Redis: `rl:{key_id}:{window_start}` with an
`EXPIRE` of the window. `INCR` + conditional `EXPIRE` + over-limit check run
inside a **single Lua script** (`register_script`) so the whole operation is
atomic on the Redis server — eliminating the check-then-increment race that would
otherwise let concurrent requests bypass the limit. Per-key `rate_limit` /
`window_seconds` overrides fall back to the API defaults. Responses carry
`X-RateLimit-Limit/Remaining/Reset`; a `429` adds `Retry-After`. (A token-bucket
variant is documented in `app/ratelimit.py`.)

Redis is abstracted behind a single factory (`app/redis_client.py`): real
`redis.from_url` when `REDIS_URL` is set, otherwise in-process
`fakeredis.FakeStrictRedis` — so **tests need no server**.

### Gateway echo vs proxy (deliberate)

The gateway returns a JSON echo (`{"ok": true, "echo": {...}}`) and does **not**
make a server-side request to the owner-supplied `upstream_url`. Proxying an
arbitrary owner URL inline is an SSRF surface (CWE-918, e.g. cloud-metadata
endpoints); a real proxy belongs behind a vetted egress allowlist. `upstream_url`
is stored for that future tier.

### Data model

`users` → `apis` (slug **globally unique** so gateway routing is unambiguous) →
`api_keys` (`key_hash`/`prefix`/`last4`, unique on `prefix` and `key_hash`) →
`usage_events` (one row per gateway request, including 401/429; indexed on
`(api_id, ts)` and `(api_key_id, ts)`). `p50`/`p95` are computed in Python
(nearest-rank) since SQLite lacks `percentile_cont`; Postgres `percentile_cont`
or a rollup is the documented scaling path.

---

## Run

### Backend (local, SQLite + fakeredis — zero external services)

```bash
cd apps/DevGate/backend
uv sync                       # provisions CPython 3.12, installs deps
uv run uvicorn app.main:app --reload   # http://localhost:8000
# OpenAPI docs at http://localhost:8000/docs
```

Config is read from the environment / `.env` (see `backend/.env.example`).
Defaults: `DATABASE_URL=sqlite:///./dev.db`, `REDIS_URL=` (→ fakeredis).

### Frontend

```bash
cd apps/DevGate/frontend
pnpm install
pnpm run dev                  # http://localhost:5173 (VITE_API_URL → backend)
```

### Full stack, prod-style (Postgres + Redis + API)

```bash
cd apps/DevGate
cp .env.example .env          # then edit JWT_SECRET
docker compose up --build     # API on :8000, Postgres :5432, Redis :6379
```

---

## Test

```bash
cd apps/DevGate/backend
uv sync
uv run pytest -q              # SQLite + fakeredis, no servers required
```

The suite covers every required case: key generation returns plaintext once and
stores only the hash (asserts plaintext absent from the DB); valid-key 200 /
revoked-key 401 / key-in-query ignored / wrong-scope 403; rate-limit 429 +
`Retry-After` and window reset; usage-event recording and analytics correctness
(counts / error rate / p50 / p95) against hand-computed values; cross-user
isolation (404s, never leaking existence); and the SDK exercised against the live
app (success, `RateLimitError` on 429, `AuthError` on revoked/scope, retry-past-window).

Frontend typecheck + build:

```bash
cd apps/DevGate/frontend
pnpm install && pnpm exec tsc --noEmit && pnpm run build
```

---

## SDK

```python
from devgate import DevGateClient, RateLimitError, AuthError

client = DevGateClient("dg_live_xxx_yyy", base_url="https://gateway.example.com")
resp = client.call("payments-api", "charges/42")            # GET
client.call("payments-api", "charges", method="POST", json={"amount": 100})
```

The key travels in the `Authorization` header only. `call()` retries `429`
(honoring `Retry-After`) and `5xx` with exponential backoff, and raises typed
errors: `AuthError` (401/403), `RateLimitError` (429, `.retry_after`),
`ServerError` (5xx), `NotFoundError` (404). See `sdk/README.md`.

---

## Deploy

- **Backend:** containerized via `backend/Dockerfile` (python:3.12-slim + uv,
  runs as a non-root user, `uvicorn app.main:app`). Provide `DATABASE_URL`
  (Postgres: `postgresql+psycopg://…`), `REDIS_URL`, and a strong `JWT_SECRET`.
  The image installs the `postgres` extra (`psycopg`). Build from the `DevGate`
  directory so the SDK (`../sdk`) is in the build context:
  `docker build -f backend/Dockerfile -t devgate-backend .`
- **Compose:** `docker-compose.yml` wires Postgres + Redis + API for a
  prod-style local run, with healthchecks gating API startup.
- **Frontend:** static SPA — `pnpm run build` produces `dist/`, deployable to
  Vercel/Netlify/any static host. Set `VITE_API_URL` to the backend origin at
  build time. See `frontend/DEPLOY.md`.