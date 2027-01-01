import logging
import uuid
from typing import TypedDict

from sqlalchemy import text

from src import redis
from src.database import fetch_all_as, fetch_one
from src.feed_turn.planner import COLD_START_MEMES, is_cold_start
from src.recommendations.blender import SOURCE_GAP
from src.recommendations.candidates import (
    LOW_SENT_LIVE_REJECTED_SQL,
    LOW_SENT_POOL_STATS_SQL,
    fetch_candidates,
)
from src.recommendations.pipeline import Batch, Fetch, build_batch
from src.recommendations.service import log_recommendation_batch
from src.storage.schemas import MemeData
from src.tgbot.user_info import get_user_info

REFILL_AT = 8
COLD_START_REFILL_AT = SOURCE_GAP
STALE_QUEUE_AGE = 30 * 60


class ColdStartState(TypedDict):
    cold_start_account_too_old: bool
    prior_sent_count: int
    nsessions_after_next_send: int


async def get_next_meme_for_user(user_id: int) -> MemeData | None:
    """A queue drained of memes that can no longer be shown is refilled once."""
    queue_key = redis.get_meme_queue_key(user_id)
    discarded = refilled = False
    while True:
        queued = await redis.pop_meme_from_queue_by_key(queue_key)
        if queued is None:
            if refilled or not discarded:
                return None
            await check_queue(user_id)
            refilled = True
        elif await _queued_meme_is_sendable(user_id, queued["id"], queued.get("recommended_by")):
            return MemeData.model_validate(queued)
        else:
            discarded = True


async def _queued_meme_is_sendable(
    user_id: int, meme_id: int, recommended_by: str | None = None
) -> bool:
    pool_filter = (
        f"AND M.id NOT IN ({LOW_SENT_LIVE_REJECTED_SQL}) AND {LOW_SENT_POOL_STATS_SQL}"
        if recommended_by == "low_sent_pool"
        else ""
    )
    row = await fetch_one(
        text(
            f"""
        SELECT M.id
        FROM meme M
        LEFT JOIN user_meme_reaction R ON R.meme_id = M.id AND R.user_id = :user_id
        LEFT JOIN meme_stats MS ON MS.meme_id = M.id
        WHERE M.id = :meme_id
            AND M.status = 'ok'
            AND R.meme_id IS NULL
            {pool_filter}
    """
        ),
        {"user_id": user_id, "meme_id": meme_id},
    )
    if row is None:
        return False
    if not (recommended_by or "").startswith("cold_start_"):
        return True
    state = await _get_realtime_cold_start_routing_state(user_id)
    return is_cold_start(
        state["prior_sent_count"],
        state["nsessions_after_next_send"],
        state["cold_start_account_too_old"],
    )


async def _get_realtime_cold_start_routing_state(user_id: int) -> ColdStartState:
    """Read from raw send history, with the next send counted: user_stats and the cache lag."""
    query = """
        SELECT
            U.created_at < NOW() - INTERVAL '30 days' AS cold_start_account_too_old,
            COUNT(R.pause) AS prior_sent_count,
            1 + COUNT(*) FILTER (WHERE R.pause > INTERVAL '30 minutes')
                AS nsessions_after_next_send
        FROM "user" U
        LEFT JOIN (
            SELECT LEAD(sent_at, 1, NOW()::timestamp) OVER (ORDER BY sent_at) - sent_at AS pause
            FROM user_meme_reaction
            WHERE user_id = :user_id
        ) R ON TRUE
        WHERE U.id = :user_id
        GROUP BY U.id
    """
    [state] = await fetch_all_as(text(query), {"user_id": user_id}, row=ColdStartState)
    return state


async def clear_meme_queue_for_user(user_id: int) -> None:
    await redis.clear_meme_queue_by_key(redis.get_meme_queue_key(user_id))


async def check_queue(user_id: int) -> bool:
    """Refill the queue if low, replace it if it is from an earlier session.

    False only when another task is already refilling it. A failure is logged, the next tap retries.
    """
    lock_key = f"meme_queue_lock:{user_id}"
    token = str(uuid.uuid4())
    if not await redis.redis_client.set(lock_key, token, nx=True, ex=30):
        return False

    try:
        length, age = await redis.get_meme_queue_length_and_age_by_key(
            redis.get_meme_queue_key(user_id)
        )
        is_stale = age > STALE_QUEUE_AGE
        if is_stale or length <= REFILL_AT:
            is_new = (await get_user_info(user_id))["nmemes_sent"] < COLD_START_MEMES
            if is_stale or not is_new or length <= COLD_START_REFILL_AT:
                limit = 5 if is_new else 15
                await generate_recommendations(user_id, limit=limit, replace_queue=is_stale)
    except Exception:
        logging.warning("check_queue failed for user %d", user_id, exc_info=True)
    finally:
        if await redis.redis_client.get(lock_key) == token:
            await redis.redis_client.delete(lock_key)
    return True


async def generate_recommendations(
    user_id: int, limit: int, *, replace_queue: bool = False, fetch: Fetch = fetch_candidates
) -> list[redis.QueuedMeme]:
    user_info = await get_user_info(user_id)
    nmemes_sent, nsessions = user_info["nmemes_sent"], user_info["nsessions"]
    account_too_old = user_info["cold_start_account_too_old"]
    if nmemes_sent < COLD_START_MEMES:
        state = await _get_realtime_cold_start_routing_state(user_id)
        nmemes_sent = max(nmemes_sent, state["prior_sent_count"])
        nsessions = max(nsessions, state["nsessions_after_next_send"])
        account_too_old = account_too_old or state["cold_start_account_too_old"]

    queue_key = redis.get_meme_queue_key(user_id)
    queue = await redis.get_all_memes_in_queue_by_key(queue_key)
    if replace_queue:
        queue = [meme for meme in queue if meme["recommended_by"] == "uploaded_meme"]

    batch = Batch(user_id, limit, nmemes_sent, nsessions, account_too_old, user_info["type"], queue)
    picked = await build_batch(batch, fetch)
    if picked:
        added = queue + picked if replace_queue else picked
        await redis.add_memes_to_queue_by_key(queue_key, added, replace=replace_queue)
        await log_recommendation_batch(user_id, batch.stage, len(queue), picked)
    return picked
