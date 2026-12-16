import logging
from datetime import datetime
from typing import Any

from sqlalchemy import exists, select, text
from sqlalchemy.dialects.postgresql import insert

from src.database import (
    execute,
    fetch_all,
    user,
    user_meme_reaction,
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
    A tap with no row at all also returns True: dedup merged the meme into an
    original after delivery and dropped the row, so the button would be dead.
    """
    update_query = (
        user_meme_reaction.update()
        .where(user_meme_reaction.c.user_id == user_id)
        .where(user_meme_reaction.c.meme_id == meme_id)
        # NULL or a different reaction_id — allow corrections after /last re-show.
        .where(user_meme_reaction.c.reaction_id.is_distinct_from(reaction_id))
        .values(reaction_id=reaction_id, reacted_at=datetime.utcnow())
    )
    res = await execute(update_query)
    reaction_changed = res.rowcount > 0
    if not reaction_changed:
        logging.debug(
            "User %s already has reaction %s on meme %s",
            user_id,
            reaction_id,
            meme_id,
        )
        return not await user_meme_reaction_exists(user_id, meme_id)
    return reaction_changed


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


async def user_meme_reaction_exists(
    user_id: int,
    meme_id: int,
) -> bool:
    exists_statement = (
        exists(user_meme_reaction)
        .where(user_meme_reaction.c.user_id == user_id)
        .where(user_meme_reaction.c.meme_id == meme_id)
        .select()
    )
    res = await execute(exists_statement)
    return res.scalar()
