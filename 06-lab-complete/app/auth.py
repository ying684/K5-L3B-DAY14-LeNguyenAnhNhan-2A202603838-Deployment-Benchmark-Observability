"""
API Key authentication (tiêu chí 6).
Thiếu hoặc sai header X-API-Key → HTTP 401.
"""
import hashlib
import hmac
from typing import Optional

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def key_fingerprint(raw_key: str) -> str:
    """Hash API key để không bao giờ lưu raw secret vào Redis hoặc log."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:24]


def verify_api_key(api_key: Optional[str] = Security(api_key_header)) -> str:
    """FastAPI dependency cho /ask. Trả về fingerprint thay vì raw key."""
    expected = settings.agent_api_key
    if not expected or not api_key or not hmac.compare_digest(api_key, expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key. Provide a valid X-API-Key header.",
        )
    return key_fingerprint(api_key)

