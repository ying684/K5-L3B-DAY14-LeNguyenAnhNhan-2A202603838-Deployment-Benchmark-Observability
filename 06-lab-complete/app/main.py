"""
Production AI Agent — Part 6 Final Project.
"""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
import sys
import time
from typing import Optional

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app.auth import verify_api_key
from app.config import settings
from app.cost_guard import check_budget, estimate_tokens, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import close_redis, redis_healthy
from utils.mock_llm import ask as llm_ask

_RESERVED_LOG_KEYS = {
    "args", "asctime", "created", "exc_info", "exc_text", "filename",
    "funcName", "levelname", "levelno", "lineno", "module", "msecs",
    "message", "msg", "name", "pathname", "process", "processName",
    "relativeCreated", "stack_info", "thread", "threadName", "taskName",
}


class JsonFormatter(logging.Formatter):
    """Mỗi dòng log của app là đúng 1 JSON object hợp lệ."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "lvl": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
        }
        msg = record.getMessage()
        if msg and msg != payload["event"]:
            payload["message"] = msg
        for k, v in record.__dict__.items():
            if k not in _RESERVED_LOG_KEYS and k != "event":
                payload[k] = v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def _configure_logging() -> logging.Logger:
    app_logger = logging.getLogger("app")
    app_logger.setLevel(getattr(logging, settings.log_level, logging.INFO))
    app_logger.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    app_logger.addHandler(handler)
    app_logger.propagate = False
    return app_logger


logger = _configure_logging()
START_TIME = time.time()
IS_SHUTTING_DOWN = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    global IS_SHUTTING_DOWN
    IS_SHUTTING_DOWN = False
    logger.info(
        "app_startup",
        extra={
            "event": "app_startup",
            "environment": settings.environment,
            "port": settings.port,
            "redis_configured": bool(settings.redis_url),
        },
    )
    yield
    IS_SHUTTING_DOWN = True
    logger.info("app_shutdown_start", extra={"event": "app_shutdown_start"})
    close_redis()
    logger.info("app_shutdown_complete", extra={"event": "app_shutdown_complete"})


app = FastAPI(title="Production AI Agent", lifespan=lifespan)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        logger.info(
            "http_request",
            extra={
                "event": "request",
                "method": request.method,
                "path": request.url.path,
                "status": status_code,
                "ms": elapsed_ms,
            },
        )


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: Optional[str] = Field(default=None, max_length=128)

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("question must not be blank")
        return cleaned


@app.get("/health")
def health():
    return {
        "status": "ok",
        "environment": settings.environment,
        "uptime_seconds": round(time.time() - START_TIME, 2),
    }


@app.get("/ready")
def ready():
    if IS_SHUTTING_DOWN:
        return JSONResponse(
            status_code=503,
            content={"status": "shutting_down", "ready": False},
        )
    if not redis_healthy():
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "ready": False, "redis": "disconnected"},
        )
    return {"status": "ready", "ready": True, "redis": "connected"}


@app.post("/ask")
def ask(body: AskRequest, key_id: str = Depends(verify_api_key)):
    check_rate_limit(key_id)
    check_budget()

    answer = llm_ask(body.question)

    in_tokens = estimate_tokens(body.question)
    out_tokens = estimate_tokens(answer)
    cost_usd = record_cost(in_tokens, out_tokens)

    logger.info(
        "ask_completed",
        extra={
            "event": "ask_completed",
            "question_len": len(body.question),
            "answer_len": len(answer),
            "input_tokens": in_tokens,
            "output_tokens": out_tokens,
            "cost_usd": round(cost_usd, 8),
        },
    )
    return {"question": body.question, "answer": answer}

