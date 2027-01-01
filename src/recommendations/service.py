import asyncio
import logging
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, ScalarSelect, Table, select, text
from sqlalchemy.dialects.postgresql import insert

from src.database import (
    execute,
    fetch_all,
    fetch_all_as,
    meme,
    recommendation_batch,
    user,
    user_meme_reaction,
    user_meme_reaction_merged,
)
from src.redis import QueuedMeme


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
    """Returns True when the stored reaction changed, so a double tap does not advance the feed.

    A tap under a meme that dedup merged away counts for the original if that is unanswered.
    """
    now = datetime.utcnow()

    async def react(
        table: Table, target: int | ScalarSelect[int], when: ColumnElement[bool]
    ) -> bool:
        updated = await execute(
            table.update()
            .where(table.c.user_id == user_id, table.c.meme_id == target, when)
            .values(reaction_id=reaction_id, reacted_at=now)
        )
        return updated.rowcount > 0

    live, merged = user_meme_reaction, user_meme_reaction_merged
    if await react(live, meme_id, live.c.reaction_id.is_distinct_from(reaction_id)):
        return True
    if not await react(merged, meme_id, merged.c.reaction_id.is_distinct_from(reaction_id)):
        return False
    original_id = select(meme.c.duplicate_of).where(meme.c.id == meme_id).scalar_subquery()
    await react(live, original_id, live.c.reaction_id.is_(None))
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
) -> list[QueuedMeme]:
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
    params = {"user_id": user_id, "meme_ids": meme_ids}
    return await fetch_all_as(text(query), params, row=QueuedMeme)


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
    candidates: Sequence[Mapping[str, object]],
) -> None:
    """Record what was queued or pushed. Analytics only: it must not break or stall the feed."""
    try:
        items = [[c["id"], c.get("recommended_by"), c.get("nlikes")] for c in candidates]
        async with asyncio.timeout(1):
            await execute(
                insert(recommendation_batch).values(
                    user_id=user_id, stage=stage, queue_len=queue_len, items=items
                )
            )
    except Exception:
        logging.warning("recommendation batch log failed for user %d", user_id, exc_info=True)
