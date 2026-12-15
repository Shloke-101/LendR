"""Small fixed-window counters for abuse limits (login, registration).

Counters live in Redis so they are shared by every API process; if Redis is down,
an in-process fallback keeps the limits working on a single process.
"""

import time
from collections import defaultdict

import app.database as database

_memory: dict[str, list[float]] = defaultdict(list)
use_redis = True  # tests switch this off to get isolated, in-process counters


async def hit(key: str, limit: int, window_seconds: int) -> bool:
    """Record one event for ``key``. Returns True if the limit is now exceeded."""
    bucket = int(time.time() // window_seconds)
    try:
        if not use_redis:
            raise RuntimeError("redis disabled")
        redis = database.get_redis()
        rkey = f"lendr:lim:{key}:{bucket}"
        count = await redis.incr(rkey)
        if count == 1:
            await redis.expire(rkey, window_seconds + 5)
        return count > limit
    except Exception:
        now = time.monotonic()
        events = [t for t in _memory[key] if now - t < window_seconds]
        events.append(now)
        _memory[key] = events
        return len(events) > limit


async def clear(key: str, window_seconds: int) -> None:
    """Reset a counter (e.g. failed logins after a successful one)."""
    bucket = int(time.time() // window_seconds)
    if use_redis:
        try:
            await database.get_redis().delete(f"lendr:lim:{key}:{bucket}")
        except Exception:
            pass
    _memory.pop(key, None)
