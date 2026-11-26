"""
Cost guard (tiêu chí 8): Cộng dồn chi phí token vào Redis, vượt ngân sách → HTTP 402.
"""
import logging
from datetime import datetime, timezone
from threading import Lock

from fastapi import HTTPException

from app.config import settings
from app.redis_client import get_redis

logger = logging.getLogger("app.cost_guard")

PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006

_RECORD_COST_LUA = """
local key = KEYS[1]
local delta = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
local total = redis.call('INCRBYFLOAT', key, delta)
redis.call('EXPIRE', key, ttl)
return total
"""

_local_spend: dict[str, float] = {}
_local_lock = Lock()


def _daily_cost_key() -> str:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"cost:daily:{day}"


def estimate_tokens(text: str) -> int:
    words = len(text.split())
    return max(1, words * 2, len(text) // 4)


def get_spent_usd() -> float:
    redis_key = _daily_cost_key()
    client = get_redis()
    if client is not None:
        try:
            raw = client.get(redis_key)
            return float(raw) if raw is not None else 0.0
        except Exception as exc:
            logger.warning(
                "redis_cost_read_fallback",
                extra={"event": "redis_cost_read_fallback", "error": type(exc).__name__},
            )
    with _local_lock:
        return _local_spend.get(redis_key, 0.0)


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget → raise HTTPException(status_code=402)."""
    budget = settings.daily_budget_usd
    spent = get_spent_usd()
    if budget <= 0 or spent >= budget:
        logger.warning(
            "budget_exceeded",
            extra={"event": "budget_exceeded", "spent_usd": round(spent, 8), "budget_usd": budget},
        )
        raise HTTPException(
            status_code=402,
            detail={
                "error": "Daily budget exceeded",
                "spent_usd": round(spent, 8),
                "budget_usd": budget,
            },
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Cộng chi phí atomic vào Redis và trả về chi phí request."""
    cost = (
        (input_tokens / 1000.0) * PRICE_INPUT_PER_1K
        + (output_tokens / 1000.0) * PRICE_OUTPUT_PER_1K
    )
    redis_key = _daily_cost_key()
    client = get_redis()

    if client is not None:
        try:
            client.eval(_RECORD_COST_LUA, 1, redis_key, f"{cost:.12f}", str(172800))
            return cost
        except Exception as exc:
            logger.warning(
                "redis_cost_write_fallback",
                extra={"event": "redis_cost_write_fallback", "error": type(exc).__name__},
            )

    with _local_lock:
        _local_spend[redis_key] = _local_spend.get(redis_key, 0.0) + cost
    return cost

