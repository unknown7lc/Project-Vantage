"""Runtime settings, read from environment variables (names listed in docs/STATUS.md section 8)."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./vantage-dev.db"
    allowed_origins: str = "http://localhost:5173"
    admin_password_hash: str | None = None
    bot_env: str = "dev"

    # Tick endpoint (WP-12): shared secret between the Cloudflare Worker and the bot.
    tick_hmac_secret: str | None = None

    # Risk Engine (WP-30): shared secret for HMAC-signing RiskApproval objects.
    approval_hmac_secret: str | None = None

    # Upstox market data (WP-20): the read-only Analytics Token (1-year validity).
    upstox_analytics_token: str | None = None
    # Day the token stops working (YYYY-MM-DD); drives the Telegram expiry warnings. Kept as a
    # string so a typo cannot stop the bot at startup (app.token_expiry parses it leniently).
    upstox_token_expiry: str | None = None

    # Free-tier limits reported by /system/status (usage metering arrives with WP-61).
    render_hours_limit: float = 750
    neon_cu_hours_limit: float = 100
    llm_calls_limit: int = 60

    # Telegram bot settings (WP-13).
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    telegram_webhook_secret: str | None = None
    telegram_allowed_user_ids: str = ""

    # LLM Gateway settings (WP-40).
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"
    groq_api_key: str | None = None
    openrouter_api_key: str | None = None
    cf_ai_token: str | None = None
    cf_account_id: str | None = None
    llm_default_provider: str = "gemini"
    llm_cache_enabled: bool = True

    @property
    def allowed_telegram_users(self) -> set[int]:
        ids: set[int] = set()
        if self.telegram_chat_id:
            try:
                ids.add(int(self.telegram_chat_id.strip()))
            except ValueError:
                pass
        for item in self.telegram_allowed_user_ids.split(","):
            val = item.strip()
            if val:
                try:
                    ids.add(int(val))
                except ValueError:
                    pass
        return ids

    @field_validator("database_url")
    @classmethod
    def _use_psycopg3(cls, v: str) -> str:
        # Neon hands out postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg 3 driver.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

