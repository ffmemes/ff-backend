import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Literal, TypedDict

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from telegram.error import BadRequest, Forbidden, RetryAfter, TelegramError

from src.database import fetch_all, fetch_all_as
from src.recommendations import broadcast_pick
from src.redis import redis_client
from src.tgbot.bot import bot
from src.tgbot.repo.experiments import assign_experiment
from src.tgbot.senders import meme as meme_sender
from src.tgbot.user_info import mark_user_blocked

logger = logging.getLogger(__name__)


HEAVY_USER_MIN_TAPS = 100
ONE_USER_ERRORS = (TelegramError, SQLAlchemyError, RedisError, OSError, LookupError, ValueError)

Outcome = Literal["sent", "blocked", "failed", "no_meme", "rate_limited"]


class BroadcastUser(TypedDict):
    user_id: int
    language_code: str


async def get_user_ids_active_minutes_ago(
    from_minutes_ago: int, to_minutes_ago: int, min_taps: int = 0
) -> list[int]:
    """`last_active_at` also moves on /start and buttons, so a reaction near that time is needed."""
    select_query = """
        SELECT
            id
        FROM "user"
        WHERE 1=1
            AND blocked_bot_at IS NULL
            AND type NOT IN ('waitlist', 'blocked_bot')
            AND last_active_at BETWEEN
                NOW() - :to_minutes_ago * INTERVAL '1 minute'
                AND
                NOW() - :from_minutes_ago * INTERVAL '1 minute'
            AND EXISTS (
                SELECT 1 FROM user_meme_reaction R
                WHERE R.user_id = "user".id
                  AND R.reacted_at >= NOW() - :reacted_minutes_ago * INTERVAL '1 minute'
            )
            AND COALESCE(
                (SELECT nlikes + ndislikes FROM user_stats WHERE user_id = "user".id), 0
            ) >= :min_taps
    """
    params = {
        "from_minutes_ago": from_minutes_ago,
        "to_minutes_ago": to_minutes_ago,
        "reacted_minutes_ago": to_minutes_ago + 60,
        "min_taps": min_taps,
    }
    return [row["id"] for row in await fetch_all(text(select_query), params)]


async def get_push_capped_user_ids(user_ids: list[int]) -> set[int]:
    """Three pushes in 24 hours or one in the last two.

    Reacting to a push moves `last_active_at`, so the 15-minute step would fire again and again.
    """
    rows = await fetch_all(
        text(
            """
            SELECT user_id
            FROM user_meme_reaction
            WHERE user_id = ANY(:user_ids)
              AND recommended_by LIKE 'broadcast%'
              AND sent_at > NOW() - INTERVAL '24 hours'
            GROUP BY user_id
            HAVING COUNT(*) >= 3
                OR MAX(sent_at) > NOW() - INTERVAL '2 hours'
            """
        ),
        {"user_ids": user_ids},
    )
    return {r["user_id"] for r in rows}


async def get_monthly_reminder_user_ids() -> list[int]:
    rows = await fetch_all(
        text(
            """
            SELECT u.id
            FROM "user" u
            JOIN user_stats us ON us.user_id = u.id
            WHERE u.blocked_bot_at IS NULL
              AND u.type NOT IN ('waitlist', 'blocked_bot')
              AND us.last_reaction_at BETWEEN NOW() - INTERVAL '365 days'
                                          AND NOW() - INTERVAL '29 days'
              AND us.nlikes + us.ndislikes >= :min_taps
            ORDER BY us.last_reaction_at DESC
            """
        ),
        {"min_taps": HEAVY_USER_MIN_TAPS},
    )
    return [r["id"] for r in rows]


def holdout_variant(experiment_id: str, user_id: int, holdout_pct: int) -> str:
    key = f"{experiment_id}:{user_id}"
    bucket = int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:8], "big") % 100
    return "holdout" if bucket < holdout_pct else "treatment"


async def drop_holdout(experiment_id: str, user_ids: list[int], holdout_pct: int) -> list[int]:
    """Log each user's first exposure in experiment_assignment; return treated ids."""
    treated = []
    for user_id in user_ids:
        variant = holdout_variant(experiment_id, user_id, holdout_pct)
        await assign_experiment(
            user_id,
            experiment_id,
            variant,
            {
                "assignment_strategy": "sha256(experiment_id:user_id)%100 < holdout_pct",
                "holdout_pct": holdout_pct,
            },
        )
        if variant == "treatment":
            treated.append(user_id)
    return treated


async def get_users_to_broadcast_from_tgchannelru(meme_id: int | None) -> list[int]:
    """Russian readers outside the channel who have not seen the meme, if the post is one."""
    select_query = """
        SELECT DISTINCT UL.user_id
        FROM user_language UL
        LEFT JOIN user_meme_reaction UMR
            ON UMR.user_id = UL.user_id
            AND UMR.meme_id = :meme_id
        LEFT JOIN user_tg_chat_membership UTCM
            ON UTCM.user_tg_id = UL.user_id
        JOIN "user" U
            ON U.id = UL.user_id
        WHERE 1=1
            AND UL.language_code = 'ru'
            AND UMR.user_id IS NULL
            AND UTCM.user_tg_id IS NULL
            AND U.blocked_bot_at IS NULL
            AND U.type NOT IN ('waitlist', 'blocked_bot')
    """
    rows = await fetch_all(text(select_query), {"meme_id": meme_id})
    return [row["user_id"] for row in rows]


async def get_users_with_language(language_code: str) -> list[int]:
    select_query = """
        SELECT UL.user_id
        FROM user_language UL
        JOIN "user" U
            ON U.id = UL.user_id
        WHERE UL.language_code = :language_code
            AND U.blocked_bot_at IS NULL
            AND U.type NOT IN ('waitlist', 'blocked_bot')
    """
    rows = await fetch_all(text(select_query), {"language_code": language_code})
    return [row["user_id"] for row in rows]


async def get_all_non_blocked_users() -> list[BroadcastUser]:
    """With the content language of the bot; the one of the Telegram app only if none is set."""
    return await fetch_all_as(
        text(
            """
        SELECT u.id AS user_id,
               COALESCE(
                   (SELECT ul.language_code FROM user_language ul
                    WHERE ul.user_id = u.id LIMIT 1),
                   ut.language_code,
                   'en'
               ) AS language_code
        FROM "user" u
        LEFT JOIN user_tg ut ON ut.id = u.id
        WHERE u.blocked_bot_at IS NULL
          AND u.type NOT IN ('waitlist', 'blocked_bot')
        ORDER BY u.last_active_at DESC
    """
        ),
        {},
        row=BroadcastUser,
    )


async def _deliver(broadcast_id: str, user_id: int, send: Awaitable[Outcome]) -> Outcome:
    try:
        return await send
    except RetryAfter as error:
        pause = error.retry_after
    except ONE_USER_ERRORS as error:
        if isinstance(error, Forbidden):
            return "blocked"
        if isinstance(error, BadRequest) and "not found" in str(error).lower():
            return "blocked"
        logger.warning("Broadcast %s error for %d: %s", broadcast_id, user_id, error)
        return "failed"
    seconds = pause.total_seconds() if isinstance(pause, timedelta) else pause
    logger.warning("Broadcast %s is rate limited for %s s", broadcast_id, seconds)
    await asyncio.sleep(seconds + 1)
    return "rate_limited"


async def _mark_blocked(broadcast_id: str, user_id: int) -> None:
    try:
        await mark_user_blocked(user_id, source="forbidden_broadcast")
    except ONE_USER_ERRORS as error:
        logger.warning("Broadcast %s: %d not marked blocked: %s", broadcast_id, user_id, error)


async def _send_text(user_id: int, message: str) -> Outcome:
    await bot.send_message(chat_id=user_id, text=message)
    return "sent"


async def _send_picked_meme(user_id: int) -> Outcome:
    meme, label = await broadcast_pick.pick_reengagement_meme(user_id)
    if meme is None:
        return "no_meme"
    await meme_sender.send_meme_to_user(bot, user_id, meme, recommended_by=label)
    return "sent"


async def send_broadcast(
    broadcast_id: str,
    users: list[BroadcastUser],
    messages: dict[str, str],
    language_fn: Callable[[str], str],
    delay: float = 0.15,
    dry_run: bool = False,
) -> dict[str, int]:
    """Text broadcast, run by hand: docs/broadcasts.md.

    A second run with the same `broadcast_id` sends only to those who did not get it.
    """
    redis_key = f"broadcast:{broadcast_id}:sent"
    already_sent = await redis_client.scard(redis_key)
    print(f"Broadcast '{broadcast_id}': {len(users)} users, {already_sent} already sent")
    result = {"sent": 0, "blocked": 0, "failed": 0, "skipped": 0}
    if dry_run:
        print("--- DRY RUN ---")
        for msg_key, msg_text in messages.items():
            count = sum(1 for u in users if language_fn(u["language_code"]) == msg_key)
            print(f"\n{msg_key} ({count} users):\n{msg_text}")
        return {**result, "skipped": int(already_sent)}

    for row in users:
        user_id = row["user_id"]
        if await redis_client.sismember(redis_key, str(user_id)):
            result["skipped"] += 1
            continue
        message = messages.get(language_fn(row["language_code"]), messages.get("en", ""))
        outcome = await _deliver(broadcast_id, user_id, _send_text(user_id, message))
        if outcome == "rate_limited":
            second = await _deliver(broadcast_id, user_id, _send_text(user_id, message))
            outcome = "sent" if second == "sent" else "failed"
        result[outcome] += 1
        if outcome != "failed":
            await redis_client.sadd(redis_key, str(user_id))
        if outcome == "blocked":
            await _mark_blocked(broadcast_id, user_id)
        await asyncio.sleep(delay)

    print(f"\nDone! {result}")
    return result


async def send_meme_broadcast(
    broadcast_id: str,
    user_ids: list[int],
    delay: float = 0.3,
    dry_run: bool = False,
) -> dict[str, int]:
    redis_key = f"broadcast:{broadcast_id}:sent"
    counts = {"sent": 0, "blocked": 0, "failed": 0, "skipped": 0, "no_meme": 0}
    if dry_run:
        already_sent = await redis_client.scard(redis_key)
        return {**counts, "skipped": int(already_sent), "audience": len(user_ids)}

    for user_id in user_ids:
        if await redis_client.sismember(redis_key, str(user_id)):
            counts["skipped"] += 1
            continue
        outcome = await _deliver(broadcast_id, user_id, _send_picked_meme(user_id))
        counts["failed" if outcome == "rate_limited" else outcome] += 1
        if outcome == "no_meme":
            continue
        if outcome in {"sent", "blocked"}:
            await redis_client.sadd(redis_key, str(user_id))
        if outcome == "blocked":
            await _mark_blocked(broadcast_id, user_id)
        await asyncio.sleep(delay)
    return counts
