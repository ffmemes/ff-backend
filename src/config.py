from typing import Any

from pydantic import PostgresDsn, RedisDsn
from pydantic_settings import BaseSettings

from src.constants import Environment


class Config(BaseSettings):
    DATABASE_URL: PostgresDsn
    DATABASE_POOL_SIZE: int = 20
    DATABASE_POOL_TTL: int = 60 * 20  # 20 minutes
    # Off: the DB helpers in src/database.py retry stale connections; a ping per
    # checkout cost 3 extra round trips on every query. Direct engine.begin() has no retry.
    DATABASE_POOL_PRE_PING: bool = False
    DATABASE_POOL_TIMEOUT: int = 15  # seconds; wait up to 15s for a free connection before failing
    DATABASE_POOL_MAX_OVERFLOW: int = 20

    REDIS_URL: RedisDsn
    REDIS_HEALTH_CHECK_INTERVAL: int = 30

    SITE_DOMAIN: str = "myapp.com"

    ENVIRONMENT: Environment = Environment.PRODUCTION

    SENTRY_DSN: str | None = None

    CORS_ORIGINS: list[str]
    CORS_ORIGINS_REGEX: str | None = None
    CORS_HEADERS: list[str]

    APP_VERSION: str = "1"

    TELEGRAM_BOT_TOKEN: str | None = None
    TELEGRAM_BOT_USERNAME: str | None = None
    # The share button sends the meme itself. False brings the link back. Needs inline mode
    # on in BotFather: without it Telegram rejects the button.
    INLINE_SHARE_ENABLED: bool = True
    TELEGRAM_BOT_WEBHOOK_SECRET: str | None = None
    MEME_STORAGE_TELEGRAM_CHAT_ID: str | None = None
    UPLOADED_MEMES_REVIEW_CHAT_ID: str | None = None
    ADMIN_LOGS_CHAT_ID: str | None = None
    # Shared secret for internal /admin/* HTTP inspect endpoints (agents/operators).
    # When unset, those routes return 503. Prefer a long random token; never commit it.
    ADMIN_API_TOKEN: str | None = None

    VK_TOKEN: str | None = None

    REDIS_MAX_CONNECTIONS: int = 128

    OPENROUTER_API_KEY: str | None = None
    # Optional independent account for free-only OCR redundancy.
    OPENROUTER_API_KEY_SECONDARY: str | None = None

    # FFM-1161/FFM-1689: gate cold_start engines so they only serve genuinely-new
    # users (nsessions <= 1). Dormant returners with nmemes_sent < 30 but
    # multiple sessions fall through to the growing-user blender instead.
    COLD_START_NSESSIONS_GATE_ENABLED: bool = True
    # FFM-1882: narrow true-new cold-start positions 2-10 experiment.
    # Roll back by setting this to false in production env.
    COLD_START_CANDIDATE_GUARDRAILS_ENABLED: bool = True

    # Source affinity policies (skip/dislike ≈ "next", not "ban channel").
    # Soft demote majority-dislike sources in ranking (default ON).
    RECOMMENDATION_DEMOTE_DISLIKED_SOURCES: bool = True
    RECOMMENDATION_DEMOTE_DISLIKED_MIN_REACTIONS: int = 5
    RECOMMENDATION_DEMOTE_DISLIKED_MULTIPLIER: float = 0.15
    # Retention broadcasts: pick high-confidence meme (affinity + LR) instead of
    # blind Redis queue pop. Kill switch rolls back to queue path.
    BROADCAST_HIGH_QUALITY_PICK_ENABLED: bool = True
    # broadcast_cadence_holdout_v1: no-push holdout per cadence step (15m/24h
    # 15%, 1w and 2w 20%). See experiments/2026-10-30-broadcast-cadence-holdout.md.
    BROADCAST_CADENCE_HOLDOUT_ENABLED: bool = True
    DORMANT_PUSH_EXPLORATION_ENABLED: bool = True
    # push_cap_v1: max 3 broadcast pushes per 24h, min 2h apart (15% uncapped
    # holdout). See experiments/2026-12-10-push-cap.md.
    BROADCAST_PUSH_CAP_ENABLED: bool = True
    # Monthly meme for users with 100+ taps whose last one was 29-365 days ago.
    # See experiments/2026-12-23-monthly-meme-heavy-users.md.
    MONTHLY_REMINDER_ENABLED: bool = False
    MONTHLY_REMINDER_HOLDOUT_PCT: int = 50
    # Crosspost picks uniformly among the policy's top-N (propensity 1/N in the decision log).
    # 1 since 2026-12-11: randomizing inside the top-3 showed no value of the order
    # (experiments/2026-11-27-crosspost-ridge-loop.md); duels randomize arms instead (AB_ARMS).
    CROSSPOST_TOP_N: int = 1
    # ... except with this probability, uniformly among all logged candidates (exploration):
    # propensity = (1 - eps) / N * [rank <= N] + eps / K.
    CROSSPOST_EXPLORE_EPS: float = 0.0
    # While a model is active, this share of decisions ranks by the live score instead
    # (policy score_control_v1): the frozen control the nightly rollback compares against.
    CROSSPOST_CONTROL_SHARE: float = 0.0
    # Owner's Telegram user id for the daily channel digest; unset → ADMIN_LOGS_CHAT_ID.
    CHANNEL_DIGEST_CHAT_ID: str | None = None

    PREFECT_API_URL: str | None = None

    TELEGRAM_API_ID: int | None = None
    TELEGRAM_API_HASH: str | None = None
    TELEGRAM_SESSION_STRING: str | None = None

    # @model_validator(mode="after")
    # def validate_sentry_non_local(self) -> "Config":
    #     if self.ENVIRONMENT.is_deployed and not self.SENTRY_DSN:
    #         raise ValueError("Sentry is not set")

    #     return self


settings = Config()

app_configs: dict[str, Any] = {"title": "FFmemes API"}
if not settings.ENVIRONMENT.is_debug:
    app_configs["openapi_url"] = None  # hide docs
