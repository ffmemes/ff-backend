import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Literal, TypedDict

from sqlalchemy import text
from telegram.error import BadRequest, Forbidden, RetryAfter

from src.database import fetch_all, fetch_all_as
from src.recommendations import broadcast_pick
from src.redis import redis_client
from src.tgbot.bot import bot
from src.tgbot.repo.experiments import assign_experiment
from src.tgbot.senders import meme as meme_sender
from src.tgbot.user_info import mark_user_blocked

logger = logging.getLogger(__name__)

HEAVY_USER_MIN_TAPS = 100

Outcome = Literal["sent", "blocked", "failed", "no_meme", "rate_limited"]


class BroadcastUser(TypedDict):
    user_id: int
    language_code: str


async def _user_ids(query: str, **params: object) -> list[int]:
    return [row["user_id"] for row in await fetch_all(text(query), params)]


async def get_user_ids_active_minutes_ago(
    from_minutes_ago: int, to_minutes_ago: int, min_taps: int = 0
) -> list[int]:
    """`last_active_at` also moves on /start and buttons, so a reaction near that time is needed."""
    query = """
        SELECT u.id AS user_id
        FROM "user" u
        WHERE u.blocked_bot_at IS NULL
          AND u.type NOT IN ('waitlist', 'blocked_bot')
          AND u.last_active_at BETWEEN NOW() - :to_minutes_ago * INTERVAL '1 minute'
                                   AND NOW() - :from_minutes_ago * INTERVAL '1 minute'
          AND EXISTS (
              SELECT 1 FROM user_meme_reaction r
              WHERE r.user_id = u.id
                AND r.reacted_at >= NOW() - :reacted_minutes_ago * INTERVAL '1 minute'
          )
          AND COALESCE(
              (SELECT nlikes + ndislikes FROM user_stats WHERE user_id = u.id), 0
          ) >= :min_taps
    """
    return await _user_ids(
        query,
        from_minutes_ago=from_minutes_ago,
        to_minutes_ago=to_minutes_ago,
        reacted_minutes_ago=to_minutes_ago + 60,
        min_taps=min_taps,
    )


async def get_push_capped_user_ids(user_ids: list[int]) -> list[int]:
    """Three pushes in 24 hours or one in the last two.

    Reacting to a push moves `last_active_at`, so the 15-minute step would fire again and again.
    """
    query = """
        SELECT user_id
        FROM user_meme_reaction
        WHERE user_id = ANY(:user_ids)
          AND recommended_by LIKE 'broadcast%'
          AND sent_at > NOW() - INTERVAL '24 hours'
        GROUP BY user_id
        HAVING COUNT(*) >= 3 OR MAX(sent_at) > NOW() - INTERVAL '2 hours'
        ORDER BY user_id
    """
    return await _user_ids(query, user_ids=user_ids)


async def get_monthly_reminder_user_ids() -> list[int]:
    query = """
        SELECT u.id AS user_id
        FROM "user" u
        JOIN user_stats us ON us.user_id = u.id
        WHERE u.blocked_bot_at IS NULL
          AND u.type NOT IN ('waitlist', 'blocked_bot')
          AND us.last_reaction_at BETWEEN NOW() - INTERVAL '365 days' AND NOW() - INTERVAL '29 days'
          AND us.nlikes + us.ndislikes >= :min_taps
        ORDER BY us.last_reaction_at DESC
    """
    return await _user_ids(query, min_taps=HEAVY_USER_MIN_TAPS)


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
    query = """
        SELECT DISTINCT ul.user_id
        FROM user_language ul
        JOIN "user" u ON u.id = ul.user_id
        LEFT JOIN user_meme_reaction r ON r.user_id = ul.user_id AND r.meme_id = :meme_id
        LEFT JOIN user_tg_chat_membership m ON m.user_tg_id = ul.user_id
        WHERE ul.language_code = 'ru'
          AND r.user_id IS NULL
          AND m.user_tg_id IS NULL
          AND u.blocked_bot_at IS NULL
          AND u.type NOT IN ('waitlist', 'blocked_bot')
    """
    return await _user_ids(query, meme_id=meme_id)


async def get_users_with_language(language_code: str) -> list[int]:
    query = """
        SELECT ul.user_id
        FROM user_language ul
        JOIN "user" u ON u.id = ul.user_id
        WHERE ul.language_code = :language_code
          AND u.blocked_bot_at IS NULL
          AND u.type NOT IN ('waitlist', 'blocked_bot')
    """
    return await _user_ids(query, language_code=language_code)


async def get_all_non_blocked_users() -> list[BroadcastUser]:
    """With the content language of the bot; the one of the Telegram app only if none is set."""
    query = """
        SELECT u.id AS user_id,
               COALESCE(
                   (SELECT ul.language_code FROM user_language ul WHERE ul.user_id = u.id LIMIT 1),
                   ut.language_code,
                   'en'
               ) AS language_code
        FROM "user" u
        LEFT JOIN user_tg ut ON ut.id = u.id
        WHERE u.blocked_bot_at IS NULL
          AND u.type NOT IN ('waitlist', 'blocked_bot')
        ORDER BY u.last_active_at DESC
    """
    return await fetch_all_as(text(query), {}, row=BroadcastUser)


async def _attempt(user_id: int, send: Callable[[int], Awaitable[Outcome]]) -> Outcome:
    try:
        return await send(user_id)
    except RetryAfter as error:
        pause = error.retry_after
    except Forbidden:
        return "blocked"
    except Exception as error:
        if isinstance(error, BadRequest) and "not found" in str(error).lower():
            return "blocked"
        logger.exception("Broadcast failed for user %d", user_id)
        return "failed"
    seconds = pause.total_seconds() if isinstance(pause, timedelta) else pause
    logger.warning("Broadcast is rate limited for %s s", seconds)
    await asyncio.sleep(seconds + 1)
    return "rate_limited"


async def _remember(redis_key: str, user_id: int, outcome: Outcome) -> None:
    """A failure here costs a repeated push at worst, so it never stops the broadcast."""
    try:
        added = redis_client.sadd(redis_key, str(user_id))
        if not isinstance(added, int):
            await added
        if outcome == "blocked":
            await mark_user_blocked(user_id, source="forbidden_broadcast")
    except Exception:
        logger.exception("%s: user %d not recorded", redis_key, user_id)


async def _broadcast(
    redis_key: str,
    user_ids: list[int],
    send: Callable[[int], Awaitable[Outcome]],
    delay: float,
    retries: int,
) -> dict[str, int]:
    counts = {"sent": 0, "blocked": 0, "failed": 0, "skipped": 0}
    for user_id in user_ids:
        seen = redis_client.sismember(redis_key, str(user_id))
        if seen if isinstance(seen, int) else await seen:
            counts["skipped"] += 1
            continue
        outcome = await _attempt(user_id, send)
        if outcome == "rate_limited":
            sent_later = retries and await _attempt(user_id, send) == "sent"
            outcome = "sent" if sent_later else "failed"
        counts[outcome] = counts.get(outcome, 0) + 1
        if outcome == "no_meme":
            continue
        if outcome != "failed":
            await _remember(redis_key, user_id, outcome)
        await asyncio.sleep(delay)
    return counts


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
    languages = {u["user_id"]: language_fn(u["language_code"]) for u in users}
    if dry_run:
        print("--- DRY RUN ---")
        for msg_key, msg_text in messages.items():
            count = list(languages.values()).count(msg_key)
            print(f"\n{msg_key} ({count} users):\n{msg_text}")
        return {"sent": 0, "blocked": 0, "failed": 0, "skipped": int(already_sent)}

    async def send(user_id: int) -> Outcome:
        message = messages.get(languages[user_id], messages.get("en", ""))
        await bot.send_message(chat_id=user_id, text=message)
        return "sent"

    result = await _broadcast(redis_key, list(languages), send, delay, retries=1)
    print(f"\nDone! {result}")
    return result


async def _send_picked_meme(user_id: int) -> Outcome:
    meme, label = await broadcast_pick.pick_reengagement_meme(user_id)
    if meme is None:
        return "no_meme"
    await meme_sender.send_meme_to_user(bot, user_id, meme, recommended_by=label)
    return "sent"


async def send_meme_broadcast(broadcast_id: str, user_ids: list[int]) -> dict[str, int]:
    key = f"broadcast:{broadcast_id}:sent"
    counts = await _broadcast(key, user_ids, _send_picked_meme, delay=0.3, retries=0)
    return {"no_meme": 0, **counts}
