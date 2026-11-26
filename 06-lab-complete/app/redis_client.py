"""
Kết nối Redis dùng chung cho rate limiter và cost guard.
"""
from typing import Optional
import redis

from app.config import settings

_client: Optional[redis.Redis] = None
_client_url: str = ""


def get_redis() -> Optional[redis.Redis]:
    """Trả về Redis client (khởi tạo lazy, không ping lúc import)."""
    global _client, _client_url
    url = settings.redis_url.strip()
    if not url:
        return None
    if _client is None or _client_url != url:
        _client = redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=1.0,
            socket_timeout=1.0,
        )
        _client_url = url
    return _client


def redis_healthy() -> bool:
    """Dùng cho GET /ready: ping Redis, lỗi hoặc thiếu URL → False."""
    client = get_redis()
    if client is None:
        return False
    try:
        return bool(client.ping())
    except Exception:
        return False


def close_redis() -> None:
    """Đóng connection pool khi graceful shutdown."""
    global _client, _client_url
    if _client is not None:
        try:
            _client.close()
        except Exception:
            pass
        _client = None
        _client_url = ""

