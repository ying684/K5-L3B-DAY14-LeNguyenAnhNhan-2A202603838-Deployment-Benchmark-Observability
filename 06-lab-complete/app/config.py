"""
Config — 12-Factor: đọc toàn bộ cấu hình từ biến môi trường.
"""
import os
from dotenv import load_dotenv

load_dotenv(override=False)


class Settings:
    @property
    def port(self) -> int:
        return int(os.getenv("PORT", "8000"))

    @property
    def environment(self) -> str:
        return os.getenv("ENVIRONMENT", "development")

    @property
    def agent_api_key(self) -> str:
        return os.getenv("AGENT_API_KEY", "")

    @property
    def redis_url(self) -> str:
        return os.getenv("REDIS_URL", "")

    @property
    def rate_limit_per_minute(self) -> int:
        return int(os.getenv("RATE_LIMIT_PER_MINUTE", "10"))

    @property
    def daily_budget_usd(self) -> float:
        raw = os.getenv("DAILY_BUDGET_USD")
        if raw is None or raw.strip() == "":
            raw = os.getenv("MONTHLY_BUDGET_USD", "1.0")
        return float(raw)

    @property
    def log_level(self) -> str:
        return os.getenv("LOG_LEVEL", "INFO").upper()


settings = Settings()

