"""Atomic per-key rate limiting via a Redis Lua script.

Algorithm: FIXED WINDOW counter.
  Key:   rl:{key_id}:{window_start_epoch}
  Value: integer request counter, expiring after ``window`` seconds.

The INCR + conditional EXPIRE + over-limit check run inside a single Lua
script via ``register_script`` so the whole operation is ATOMIC on the Redis
server. This eliminates the check-then-incr race that would otherwise let
concurrent requests bypass the limit (the KEY RISK: "rate-limit correctness and
no bypass").

Token-bucket variant (documented alternative): replace the fixed-window key
with a bucket holding ``tokens`` + ``last_refill`` and refill ``limit/window``
tokens per elapsed second, allowing one token per request. Fixed window is
chosen here for simplicity and exactly-bounded burst per window.

The script returns: {allowed (1/0), remaining, reset_epoch}.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

# KEYS[1] = counter key
# ARGV[1] = limit, ARGV[2] = window seconds, ARGV[3] = window_start epoch
_LUA = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
end
local limit = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local window_start = tonumber(ARGV[3])
local reset = window_start + window
if current > limit then
  return {0, 0, reset}
end
return {1, limit - current, reset}
"""


@dataclass
class RateLimitResult:
    allowed: bool
    remaining: int
    reset_epoch: int
    limit: int

    @property
    def retry_after(self) -> int:
        return max(1, self.reset_epoch - int(time.time()))


class RateLimiter:
    def __init__(self, redis_client):
        self._redis = redis_client
        self._script = redis_client.register_script(_LUA)

    def check(self, key_id: int, limit: int, window: int) -> RateLimitResult:
        """Consume one request slot for ``key_id``; return the decision.

        ``limit <= 0`` is treated as "unlimited" (always allowed) to avoid
        accidentally locking out a key configured with a zero/negative limit.
        """
        now = int(time.time())
        if limit <= 0:
            return RateLimitResult(
                allowed=True, remaining=-1, reset_epoch=now + max(1, window), limit=limit
            )
        window_start = now - (now % window)
        rkey = f"rl:{key_id}:{window_start}"
        allowed, remaining, reset = self._script(
            keys=[rkey], args=[limit, window, window_start]
        )
        return RateLimitResult(
            allowed=bool(int(allowed)),
            remaining=int(remaining),
            reset_epoch=int(reset),
            limit=limit,
        )
