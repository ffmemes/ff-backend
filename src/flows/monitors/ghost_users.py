"""Alerts when a new user never got a meme. See docs/adr/0017."""

import logging
from typing import TypedDict

from prefect import flow
from sqlalchemy import text

from src.database import fetch_all_as
from src.flows.hooks import notify_telegram_on_failure
from src.tgbot.handlers.start import BLOCKED_ACQUISITION_CHANNELS
from src.tgbot.logs import log

logger = logging.getLogger(__name__)

GHOST_EXEMPT_DEEP_LINK_PATTERNS = ["tapps%"]

_GHOST_COUNT_QUERY = """
    WITH candidates AS (
        SELECT
            u.id,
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


@flow(
    name="Monitor ghost users",
    retries=1,
    retry_delay_seconds=15,
    timeout_seconds=60,
    on_failure=[notify_telegram_on_failure],
)
async def monitor_ghost_users() -> None:
    params: dict[str, object] = {
        "exempt_links": list(BLOCKED_ACQUISITION_CHANNELS),
        "exempt_patterns": GHOST_EXEMPT_DEEP_LINK_PATTERNS,
    }
    [counts] = await fetch_all_as(text(_GHOST_COUNT_QUERY), params, row=GhostCounts)
    lines = ["👻 Ghost-user monitor"]
    if counts["error_count"]:
        sample = ", ".join(f"#{user_id}" for user_id in (counts["error_user_ids"] or [])[:5])
        lines.append(f"🔴 ERROR: {counts['error_count']} new users without a meme >5min")
        lines.append(f"   sample: {sample}")
    if counts["warn_count"]:
        lines.append(f"🟡 WARN: {counts['warn_count']} new users without a meme 1–5min")
    if len(lines) > 1:
        logger.warning("%s", lines)
        await log("\n".join(lines))
