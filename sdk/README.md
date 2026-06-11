# DevGate Python SDK

A clean, typed Python client for the DevGate gateway. Authenticate with an API
key and call your registered service through the gateway with built-in retries
and rate-limit handling.

## Install

```bash
pip install devgate-sdk           # from a published index
# or, from this monorepo:
pip install -e apps/DevGate/sdk
```

## Quickstart

```python
from devgate import DevGateClient

client = DevGateClient(
    api_key="dg_live_<prefix>_<secret>",
    base_url="https://gateway.example.com",   # your DevGate deployment
)

# GET /gw/my-api/users/42
resp = client.call("my-api", "users/42")
print(resp.status_code, resp.data)
print("remaining:", resp.rate_limit_remaining)

# POST with a JSON body (requires a key with the "write" scope)
client.call("my-api", "users", method="POST", json={"name": "Ada"})
```

## Behavior

- **Key in the header, never the URL.** The key is sent as
  `Authorization: Bearer <key>` so it can't leak via URLs, logs, or referrers.
- **Automatic retries.** `call()` retries on `429` (honoring the server's
  `Retry-After` header) and on `5xx`, using exponential backoff, up to
  `max_retries` attempts (default 3).
- **Rate-limit visibility.** Every successful `GatewayResponse` exposes
  `rate_limit_limit`, `rate_limit_remaining`, and `rate_limit_reset`
  (from the `X-RateLimit-*` headers).

## Typed errors

All raised errors inherit from `DevGateError`:

| Error            | When                                   |
|------------------|----------------------------------------|
| `AuthError`      | `401`/`403` — bad/revoked key or scope |
| `RateLimitError` | `429` after retries exhausted; has `.retry_after` |
| `ServerError`    | `5xx` after retries exhausted; transport failures |
| `NotFoundError`  | `404` — unknown `api_slug`/route       |

```python
from devgate import DevGateClient, RateLimitError, AuthError

client = DevGateClient(api_key="dg_live_...", base_url="...", max_retries=0)
try:
    client.call("my-api", "ping")
except RateLimitError as e:
    print("slow down; retry after", e.retry_after, "seconds")
except AuthError:
    print("key invalid or revoked")
```

## Client options

```python
DevGateClient(
    api_key,                 # required
    base_url="http://localhost:8000",
    max_retries=3,
    timeout=10.0,
    backoff_base=0.2,        # seconds; delay = backoff_base * 2**attempt
    transport=None,          # inject an httpx transport (e.g. ASGITransport) for tests
)
```

### Testing against an in-process app

```python
import httpx
from devgate import DevGateClient
from app.main import app  # your FastAPI instance

transport = httpx.ASGITransport(app=app)
client = DevGateClient("dg_live_...", base_url="http://testserver", transport=transport)
```
