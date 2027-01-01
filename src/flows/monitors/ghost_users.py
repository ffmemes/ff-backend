"""Alerts when a new user never got a meme. See docs/adr/0017."""

import logging
from typing import TypedDict

from prefect import flow
from pydantic import TypeAdapter
from sqlalchemy import text

from src.database import fetch_one
from src.flows.hooks import notify_telegram_on_failure
from src.tgbot.handlers.start import BLOCKED_ACQUISITION_CHANNELS
from src.tgbot.logs import log

logger = logging.getLogger(__name__)


GHOST_EXEMPT_DEEP_LINK_PATTERNS = ["tapps%"]

_GHOST_COUNT_QUERY = """
    WITH candidates AS (
        SELECT
            u.id,
            u.created_at,
            ut.deep_link,
            EXTRACT(EPOCH FROM (NOW() - u.created_at)) AS age_sec
        FROM "user" u
        LEFT JOIN user_tg ut ON ut.id = u.id
        WHERE u.created_at BETWEEN NOW() - INTERVAL '25 minutes'
                              AND NOW() - INTERVAL '60 seconds'
          AND u.type NOT IN ('blocked_bot', 'banned', 'waitlist')
          AND u.blocked_bot_at IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM user_meme_reaction r WHERE r.user_id = u.id
          )
          AND NOT COALESCE(
              deep_link = ANY(:exempt_links) OR deep_link LIKE ANY(:exempt_patterns), FALSE
          )
    )
    SELECT
        COUNT(*) FILTER (WHERE age_sec BETWEEN 60 AND 300) AS warn_count,
        COUNT(*) FILTER (WHERE age_sec > 300) AS error_count,
        ARRAY_AGG(id ORDER BY age_sec DESC)
            FILTER (WHERE age_sec > 300) AS error_user_ids
    FROM candidates
"""


class GhostCounts(TypedDict):
    warn_count: int
    error_count: int
    error_user_ids: list[int] | None


_COUNTS = TypeAdapter(GhostCounts)


def _format_alert(warn_count: int, error_count: int, sample_ids: list[int]) -> str:
    sample_str = ", ".join(f"#{uid}" for uid in sample_ids[:5])
    parts = ["👻 Ghost-user monitor"]
    if error_count:
        parts.append(f"🔴 ERROR: {error_count} new users without a meme >5min")
        if sample_str:
            parts.append(f"   sample: {sample_str}")
    if warn_count:
        parts.append(f"🟡 WARN: {warn_count} new users without a meme 1–5min")
    return "\n".join(parts)


@flow(
    name="Monitor ghost users",
    retries=1,
    retry_delay_seconds=15,
    timeout_seconds=60,
    on_failure=[notify_telegram_on_failure],
)
async def monitor_ghost_users() -> None:
    params = {
        "exempt_links": list(BLOCKED_ACQUISITION_CHANNELS),
        "exempt_patterns": GHOST_EXEMPT_DEEP_LINK_PATTERNS,
    }
    counts = _COUNTS.validate_python(await fetch_one(text(_GHOST_COUNT_QUERY), params))
    warn_count, error_count = counts["warn_count"], counts["error_count"]
    error_ids = counts["error_user_ids"] or []

    if error_count:
        logger.error("Ghost users (>5min): %d (sample %s)", error_count, error_ids[:5])
    if warn_count:
        logger.warning("Ghost users (1–5min): %d", warn_count)

    if error_count or warn_count:
        await log(_format_alert(warn_count, error_count, error_ids))
