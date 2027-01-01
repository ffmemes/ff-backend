from pydantic import PostgresDsn, RedisDsn
from pydantic_settings import BaseSettings

from src.constants import Environment


class Config(BaseSettings):
    DATABASE_URL: PostgresDsn

    REDIS_URL: RedisDsn

    ENVIRONMENT: Environment = Environment.PRODUCTION

    SENTRY_DSN: str | None = None
    SOURCE_COMMIT: str = "unknown"

    CORS_ORIGINS: list[str]
    CORS_ORIGINS_REGEX: str | None = None
    CORS_HEADERS: list[str]

    TELEGRAM_BOT_TOKEN: str | None = None
    TELEGRAM_BOT_USERNAME: str | None = None
    INLINE_SHARE_ENABLED: bool = True
    TELEGRAM_BOT_WEBHOOK_SECRET: str | None = None
    MEME_STORAGE_TELEGRAM_CHAT_ID: str | None = None
    UPLOADED_MEMES_REVIEW_CHAT_ID: str | None = None
    ADMIN_LOGS_CHAT_ID: str | None = None
    ADMIN_API_TOKEN: str | None = None

    VK_TOKEN: str | None = None

    REDIS_MAX_CONNECTIONS: int = 128

    OPENROUTER_API_KEY: str | None = None
    OPENROUTER_API_KEY_SECONDARY: str | None = None

    BROADCAST_CADENCE_HOLDOUT_ENABLED: bool = True
    DORMANT_PUSH_EXPLORATION_ENABLED: bool = True
    BROADCAST_PUSH_CAP_ENABLED: bool = True
    MONTHLY_REMINDER_ENABLED: bool = False
    # Owner's Telegram user id for the daily channel digest; unset → ADMIN_LOGS_CHAT_ID.
    CHANNEL_DIGEST_CHAT_ID: str | None = None

    TELEGRAM_API_ID: int | None = None
    TELEGRAM_API_HASH: str | None = None
    TELEGRAM_SESSION_STRING: str | None = None


settings = Config()
