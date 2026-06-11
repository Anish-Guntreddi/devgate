"""Single injection point for the Redis client.

  * If ``REDIS_URL`` is set -> real ``redis.from_url`` (production).
  * Otherwise -> an in-process ``fakeredis.FakeStrictRedis`` so tests and local
    dev need no server. Lua scripting works on both with redis>=5,<6 +
    fakeredis[lua].

The app stores a single client on ``app.state.redis``; tests override the
``get_redis`` dependency to inject their own fakeredis instance so each test
gets a clean counter namespace.
"""

from __future__ import annotations

from .config import Settings


def make_redis(settings: Settings):
    if settings.REDIS_URL:
        import redis

        return redis.from_url(settings.REDIS_URL, decode_responses=True)

    import fakeredis

    return fakeredis.FakeStrictRedis(decode_responses=True)
