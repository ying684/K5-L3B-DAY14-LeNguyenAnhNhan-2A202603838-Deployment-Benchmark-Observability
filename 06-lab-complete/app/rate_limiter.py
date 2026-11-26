"""
Rate limiting (tiêu chí 7): Sliding window 60s atomic trong Redis.
"""
import hashlib
import logging
import math
import time
import uuid
from collections import deque
from threading import Lock

from fastapi import HTTPException

from app.config import settings
from app.redis_client import get_redis

logger = logging.getLogger("app.rate_limiter")

WINDOW_SECONDS = 60

_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_after = window
    if #oldest >= 2 then
        retry_after = math.max(1, math.ceil(tonumber(oldest[2]) + window - now))
    end
    return {0, count, retry_after}
end

redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, math.ceil(window) + 5)
return {1, count + 1, 0}
"""

_local_windows: dict[str, deque[float]] = {}
_local_lock = Lock()


def _safe_redis_key(key_id: str) -> str:
    digest = hashlib.sha256(key_id.encode("utf-8")).hexdigest()[:24]
    return f"ratelimit:{digest}"


def check_rate_limit(key: str) -> None:
    limit = settings.rate_limit_per_minute
    now = time.time()
    redis_key = _safe_redis_key(key)
    client = get_redis()

    if client is not None:
        try:
            member = f"{now}:{uuid.uuid4().hex}"
            allowed, _, retry_after = client.eval(
                _SLIDING_WINDOW_LUA,
                1,
                redis_key,
                str(now),
                str(WINDOW_SECONDS),
                str(limit),
                member,
            )
            if int(allowed) == 0:
                retry_sec = max(1, int(retry_after))
                logger.warning(
                    "rate_limit_exceeded",
                    extra={"event": "rate_limit_exceeded", "limit": limit, "retry_after": retry_sec},
                )
                raise HTTPException(
                    status_code=429,
                    detail={
                        "error": "Rate limit exceeded",
                        "limit": limit,
                        "window_seconds": WINDOW_SECONDS,
                        "retry_after_seconds": retry_sec,
                    },
                    headers={"Retry-After": str(retry_sec)},
                )
            return
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning(
                "redis_rate_limit_fallback",
                extra={"event": "redis_rate_limit_fallback", "error": type(exc).__name__},
            )

    with _local_lock:
        dq = _local_windows.setdefault(redis_key, deque())
        cutoff = now - WINDOW_SECONDS
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= limit:
            retry_sec = max(1, math.ceil(dq[0] + WINDOW_SECONDS - now))
            raise HTTPException(
                status_code=429,
                detail={
                    "error": "Rate limit exceeded",
                    "limit": limit,
                    "window_seconds": WINDOW_SECONDS,
                    "retry_after_seconds": retry_sec,
                },
                headers={"Retry-After": str(retry_sec)},
            )
        dq.append(now)

