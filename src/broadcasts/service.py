import asyncio
import hashlib
import logging

from sqlalchemy import text
from telegram.error import BadRequest, Forbidden, RetryAfter

from src.database import fetch_all
from src.redis import redis_client
from src.tgbot.bot import bot
from src.tgbot.service import assign_experiment, mark_user_blocked

logger = logging.getLogger(__name__)


# Lifetime taps (likes + skips). Below this line a push to someone who left costs
# more blocks than it brings active days: docs/analyst/research/2026-12-23-touchpoints.
HEAVY_USER_MIN_TAPS = 100


# ── User queries ────────────────────────────────────────


async def get_user_ids_active_minutes_ago(
    from_minutes_ago: int,
    to_minutes_ago: int,
    min_taps: int = 0,
) -> list[int]:
    assert from_minutes_ago < to_minutes_ago
    insert_query = f"""
        SELECT
            id
        FROM "user"
        WHERE 1=1
            AND blocked_bot_at IS NULL
            AND type NOT IN ('waitlist', 'blocked_bot')
            AND last_active_at BETWEEN
                NOW() - INTERVAL '{to_minutes_ago} MINUTES'
                AND
                NOW() - INTERVAL '{from_minutes_ago} MINUTES'
            -- last_active_at moves without reactions (/start, buttons), so
            -- anchor the cadence on a real reaction near the step window.
            AND EXISTS (
                SELECT 1 FROM user_meme_reaction R
                WHERE R.user_id = "user".id
                  AND R.reacted_at >= NOW() - INTERVAL '{to_minutes_ago + 60} MINUTES'
            )
            AND COALESCE(
                (SELECT nlikes + ndislikes FROM user_stats WHERE user_id = "user".id), 0
            ) >= :min_taps
    """
    res = await fetch_all(text(insert_query), {"min_taps": min_taps})
    return [r["id"] for r in res]


async def get_push_capped_user_ids(
    user_ids: list[int], max_per_day: int = 3, min_gap_hours: int = 2
) -> set[int]:
    """Users who got max_per_day broadcast pushes in 24h or one within min_gap_hours.

    Reacting to a push moves last_active_at, so without a cap the 15m step
    re-fires after every reacted push (heavy users got up to 20 a day).
    """
    if not user_ids:
        return set()
    rows = await fetch_all(
        text(
            """
            SELECT user_id
            FROM user_meme_reaction
            WHERE user_id = ANY(:user_ids)
              AND recommended_by LIKE 'broadcast%'
              AND sent_at > NOW() - INTERVAL '24 hours'
            GROUP BY user_id
            HAVING COUNT(*) >= :max_per_day
                OR MAX(sent_at) > NOW() - :min_gap_hours * INTERVAL '1 hour'
            """
        ),
        {"user_ids": user_ids, "max_per_day": max_per_day, "min_gap_hours": min_gap_hours},
    )
    return {r["user_id"] for r in rows}


async def get_monthly_reminder_user_ids() -> list[int]:
    """Non-blocked users with 100+ lifetime taps whose last one was 29-365 days ago.

    Never-reacted users have no user_stats.last_reaction_at, so they are out.
    """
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


async def get_users_to_broadcast_meme_from_tgchannelru(
    meme_id: int,
):
    # select users
    # 1. with language ru
    # 2. who hadn't followed the channel
    # 3. who didn't watch the meme

    select_query = f"""
        SELECT DISTINCT UL.user_id
        FROM user_language UL
        LEFT JOIN user_meme_reaction UMR
            ON UMR.user_id = UL.user_id
            AND UMR.meme_id = {meme_id}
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

    return await fetch_all(text(select_query))


async def get_users_to_broadcast_post_from_tgchannelru():
    # select users
    # 1. with language ru
    # 2. who hadn't followed the channel

    select_query = """
        SELECT DISTINCT UL.user_id
        FROM user_language UL
        LEFT JOIN user_tg_chat_membership UTCM
            ON UTCM.user_tg_id = UL.user_id
        JOIN "user" U
            ON U.id = UL.user_id
        WHERE 1=1
            AND UL.language_code = 'ru'
            AND UTCM.user_tg_id IS NULL
            AND U.blocked_bot_at IS NULL
            AND U.type NOT IN ('waitlist', 'blocked_bot')
    """

    return await fetch_all(text(select_query))


async def get_users_with_language(
    language_code: str,
):
    select_query = """
        SELECT UL.user_id
        FROM user_language UL
        JOIN "user" U
            ON U.id = UL.user_id
        WHERE UL.language_code = :language_code
            AND U.blocked_bot_at IS NULL
            AND U.type NOT IN ('waitlist', 'blocked_bot')
    """
    return await fetch_all(text(select_query).bindparams(language_code=language_code))


async def get_users_inactive_since_days(days: int) -> list[int]:
    """Users who have not been active for at least ``days`` days.

    Excludes waitlist and anyone already marked blocked. Bound ``days`` so the
    interval cannot come from a string-concatenated query.
    """
    if days < 1:
        raise ValueError("days must be >= 1")
    rows = await fetch_all(
        text(
            """
            SELECT id AS user_id
            FROM "user"
            WHERE blocked_bot_at IS NULL
              AND type NOT IN ('waitlist', 'blocked_bot')
              AND last_active_at IS NOT NULL
              AND last_active_at < NOW() - (:days * INTERVAL '1 day')
            ORDER BY last_active_at DESC
            """
        ),
        {"days": days},
    )
    return [row["user_id"] for row in rows]


async def get_all_non_blocked_users() -> list[dict]:
    """Get all users with their bot content language (from user_language table).

    Uses user_language (bot preference) over user_tg.language_code (Telegram app).
    A user with Telegram in English but bot content in Russian gets language_code='ru'.
    """
    return await fetch_all(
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
        )
    )


# ── Broadcast engine ────────────────────────────────────


def _broadcast_redis_key(broadcast_id: str) -> str:
    return f"broadcast:{broadcast_id}:sent"


async def send_broadcast(
    broadcast_id: str,
    users: list[dict],
    messages: dict[str, str],
    language_fn,
    delay: float = 0.15,
    dry_run: bool = False,
) -> dict:
    """
    Send a text broadcast to a list of users with dedup via Redis.

    Args:
        broadcast_id: Unique ID for this broadcast (e.g. "wrapped-2026-04-01").
                      Re-running with the same ID skips already-sent users.
        users: List of dicts with at least "user_id" and "language_code" keys.
        messages: Dict mapping language group to message text, e.g.
                  {"ru": "...", "en": "..."}.
        language_fn: Function(language_code) -> message key from messages dict.
        delay: Seconds between sends. 0.15 = ~7/sec.
        dry_run: If True, print stats but don't send.

    Returns:
        {"sent": N, "blocked": N, "failed": N, "skipped": N}
    """
    redis_key = _broadcast_redis_key(broadcast_id)
    already_sent = await redis_client.scard(redis_key)

    print(f"Broadcast '{broadcast_id}': {len(users)} users, {already_sent} already sent")

    if dry_run:
        print("--- DRY RUN ---")
        for msg_key, msg_text in messages.items():
            count = sum(1 for u in users if language_fn(u["language_code"]) == msg_key)
            print(f"\n{msg_key} ({count} users):\n{msg_text}")
        return {"sent": 0, "blocked": 0, "failed": 0, "skipped": int(already_sent)}

    sent = 0
    blocked = 0
    failed = 0
    skipped = 0

    for row in users:
        user_id = row["user_id"]

        # Dedup: skip if already sent in this broadcast
        if await redis_client.sismember(redis_key, str(user_id)):
            skipped += 1
            continue

        msg_key = language_fn(row["language_code"])
        message = messages.get(msg_key, messages.get("en", ""))

        try:
            await bot.send_message(chat_id=user_id, text=message)
            sent += 1
            await redis_client.sadd(redis_key, str(user_id))

            if sent % 100 == 0:
                print(f"  sent:{sent} blocked:{blocked} failed:{failed} skipped:{skipped}")

        except (Forbidden, BadRequest) as e:
            err_msg = str(e).lower()
            if isinstance(e, Forbidden) or "not found" in err_msg:
                blocked += 1
                await redis_client.sadd(redis_key, str(user_id))
                try:
                    await mark_user_blocked(user_id, source="forbidden_broadcast")
                except Exception as mark_exc:  # noqa: BLE001
                    logger.warning(
                        "mark_user_blocked failed for %d in broadcast %s: %s",
                        user_id,
                        broadcast_id,
                        mark_exc,
                    )
            else:
                failed += 1
                if failed <= 10:
                    logger.warning("Broadcast %s error for %d: %s", broadcast_id, user_id, e)
        except RetryAfter as e:
            sleep_for = e.retry_after + 1
            print(f"  rate limited, sleeping {sleep_for}s...")
            await asyncio.sleep(sleep_for)
            try:
                await bot.send_message(chat_id=user_id, text=message)
                sent += 1
                await redis_client.sadd(redis_key, str(user_id))
            except Exception:
                failed += 1
        except Exception as e:
            failed += 1
            if failed <= 10:
                logger.warning("Broadcast %s error for %d: %s", broadcast_id, user_id, e)

        await asyncio.sleep(delay)

    result = {"sent": sent, "blocked": blocked, "failed": failed, "skipped": skipped}
    print(f"\nDone! {result}")
    return result


async def send_meme_broadcast(
    broadcast_id: str,
    user_ids: list[int],
    delay: float = 0.3,
    dry_run: bool = False,
) -> dict:
    """Send one per-user picked meme with Redis dedup. Safe to re-run."""
    from src.recommendations.broadcast_pick import pick_reengagement_meme
    from src.tgbot.senders.meme import send_meme_to_user

    redis_key = _broadcast_redis_key(broadcast_id)
    already_sent = await redis_client.scard(redis_key)
    print(f"Meme broadcast '{broadcast_id}': {len(user_ids)} users, {already_sent} already sent")

    if dry_run:
        print("--- DRY RUN ---")
        return {
            "sent": 0,
            "blocked": 0,
            "failed": 0,
            "skipped": int(already_sent),
            "no_meme": 0,
            "audience": len(user_ids),
        }

    sent = 0
    blocked = 0
    failed = 0
    skipped = 0
    no_meme = 0

    for user_id in user_ids:
        if await redis_client.sismember(redis_key, str(user_id)):
            skipped += 1
            continue

        try:
            meme, label = await pick_reengagement_meme(user_id)
            if meme is None:
                no_meme += 1
                continue
            await send_meme_to_user(bot, user_id, meme, recommended_by=label)
            sent += 1
            await redis_client.sadd(redis_key, str(user_id))
            if sent % 100 == 0:
                print(
                    f"  sent:{sent} blocked:{blocked} failed:{failed} "
                    f"skipped:{skipped} no_meme:{no_meme}"
                )
        except (Forbidden, BadRequest) as e:
            err_msg = str(e).lower()
            if isinstance(e, Forbidden) or "not found" in err_msg:
                blocked += 1
                await redis_client.sadd(redis_key, str(user_id))
                try:
                    await mark_user_blocked(user_id, source="forbidden_broadcast")
                except Exception as mark_exc:  # noqa: BLE001
                    logger.warning(
                        "mark_user_blocked failed for %d in broadcast %s: %s",
                        user_id,
                        broadcast_id,
                        mark_exc,
                    )
            else:
                failed += 1
                if failed <= 10:
                    logger.warning("Broadcast %s error for %d: %s", broadcast_id, user_id, e)
        except RetryAfter as e:
            sleep_for = e.retry_after + 1
            print(f"  rate limited, sleeping {sleep_for}s...")
            await asyncio.sleep(sleep_for)
            failed += 1
        except Exception as e:
            failed += 1
            if failed <= 10:
                logger.warning("Broadcast %s error for %d: %s", broadcast_id, user_id, e)

        await asyncio.sleep(delay)

    result = {
        "sent": sent,
        "blocked": blocked,
        "failed": failed,
        "skipped": skipped,
        "no_meme": no_meme,
    }
    print(f"\nDone! {result}")
    return result
