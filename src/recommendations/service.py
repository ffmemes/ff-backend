import asyncio
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from src.database import (
    execute,
    fetch_all,
    meme,
    recommendation_batch,
    user,
    user_meme_reaction,
    user_meme_reaction_merged,
)


async def create_user_meme_reaction(
    user_id: int,
    meme_id: int,
    recommended_by: str,
    reaction_id: int | None = None,
    reacted_at: datetime | None = None,
) -> None:
    insert_query = (
        insert(user_meme_reaction)
        .values(
            user_id=user_id,
            meme_id=meme_id,
            recommended_by=recommended_by,
            reaction_id=reaction_id,
            reacted_at=reacted_at,
        )
        .on_conflict_do_nothing(
            index_elements=(user_meme_reaction.c.user_id, user_meme_reaction.c.meme_id)
        )
    )
    await execute(insert_query)


async def update_user_meme_reaction(
    user_id: int,
    meme_id: int,
    reaction_id: int,
) -> bool:
    """Persist a reaction.

    Returns True when the stored reaction changed:
    - first reaction (NULL → value), or
    - re-reaction with a different value (e.g. accidental skip → like via /last).

    Same-value double taps return False so the feed does not advance twice.
    A tap under a meme that dedup merged away is recorded in
    user_meme_reaction_merged and on the original's live row if still unanswered.
    """
    now = datetime.utcnow()

    def set_reaction(table, target_meme_id):
        return (
            table.update()
            .where(table.c.user_id == user_id)
            .where(table.c.meme_id == target_meme_id)
            .values(reaction_id=reaction_id, reacted_at=now)
        )

    # NULL or a different reaction_id — allow corrections after /last re-show.
    live = await execute(
        set_reaction(user_meme_reaction, meme_id).where(
            user_meme_reaction.c.reaction_id.is_distinct_from(reaction_id)
        )
    )
    if live.rowcount > 0:
        return True

    merged = await execute(
        set_reaction(user_meme_reaction_merged, meme_id).where(
            user_meme_reaction_merged.c.reaction_id.is_distinct_from(reaction_id)
        )
    )
    if merged.rowcount == 0:
        logging.debug("User %s already has reaction %s on meme %s", user_id, reaction_id, meme_id)
        return False

    original_id = select(meme.c.duplicate_of).where(meme.c.id == meme_id).scalar_subquery()
    await execute(
        set_reaction(user_meme_reaction, original_id).where(
            user_meme_reaction.c.reaction_id.is_(None)
        )
    )
    return True


async def update_user_last_active_at(
    user_id: int,
) -> None:
    update_query = (
        user.update()
        .where(user.c.id == user_id)
        .values(
            last_active_at=datetime.utcnow(),
            blocked_bot_at=None,
        )
    )
    await execute(update_query)


async def filter_unseen_memes(
    user_id: int,
    meme_ids: list[int],
) -> list[dict[str, Any]]:
    if not meme_ids:
        return []
    query = """
        SELECT
            M.id, M.type, M.telegram_file_id, M.caption,
            'uploaded_meme' as recommended_by
        FROM meme M
        LEFT JOIN user_meme_reaction R
            ON R.meme_id = M.id
            AND R.user_id = :user_id
        INNER JOIN user_language L
            ON L.user_id = :user_id
            AND L.language_code = M.language_code
        WHERE 1=1
            AND M.status = 'ok'
            AND R.meme_id IS NULL
            AND M.id = ANY(:meme_ids)
    """
    res = await fetch_all(text(query), {"user_id": user_id, "meme_ids": meme_ids})
    return res


async def get_user_reactions(
    user_id: int,
) -> list[dict[str, Any]]:
    select_statement = select(user_meme_reaction).where(user_meme_reaction.c.user_id == user_id)
    return await fetch_all(select_statement)


async def get_user_reactions_for_meme_ids(
    user_id: int,
    meme_ids: list[int],
) -> list[dict[str, Any]]:
    select_statement = (
        select(user_meme_reaction)
        .where(user_meme_reaction.c.user_id == user_id)
        .where(user_meme_reaction.c.meme_id.in_(meme_ids))
    )
    return await fetch_all(select_statement)


async def log_recommendation_batch(
    user_id: int,
    stage: str,
    queue_len: int,
    candidates: list[dict[str, Any]],
) -> None:
    """Record what was queued or pushed. Analytics only: it must not break or stall the feed."""
    try:
        items = [[c["id"], c.get("recommended_by"), c.get("nlikes")] for c in candidates]
        async with asyncio.timeout(1):  # the caller holds the refill lock, a user may be waiting
            await execute(
                insert(recommendation_batch).values(
                    user_id=user_id, stage=stage, queue_len=queue_len, items=items
                )
            )
    except Exception:
        logging.warning("recommendation batch log failed for user %d", user_id, exc_info=True)
