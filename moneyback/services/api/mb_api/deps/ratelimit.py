"""Redis fixed-window limiter (§14.5)."""

from __future__ import annotations

import time
from functools import lru_cache

import redis
from mb_core.config import get_settings

from mb_api.errors import Problem


@lru_cache(maxsize=1)
def _redis() -> redis.Redis[bytes]:
    return redis.Redis.from_url(get_settings().redis_url)


def hit(bucket: str, limit: int, window_s: int) -> None:
    now = int(time.time())
    key = f"rl:{bucket}:{now // window_s}"
    try:
        r = _redis()
        pipe = r.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_s + 5)
        count = int(pipe.execute()[0])
    except redis.RedisError:
        return  # fail open on limiter outage; abuse alerts still fire from metrics
    if count > limit:
        retry = window_s - (now % window_s)
        raise Problem(429, "Too many requests", f"Try again in {retry} seconds.", retry_after=retry)


def redis_client() -> redis.Redis[bytes]:
    return _redis()
