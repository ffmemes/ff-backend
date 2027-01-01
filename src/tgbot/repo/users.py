from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from src.database import execute, fetch_one, fetch_one_as, user, user_tg, user_tg_chat_membership
from src.redis import UserInfo
from src.tgbot.constants import UserType


async def save_tg_user(
    id: int,
    **kwargs,
) -> None:
    filtered_kwargs = {k: v for k, v in kwargs.items() if v is not None}

    insert_statement = (
        insert(user_tg)
        .values({"id": id, **filtered_kwargs})
        .on_conflict_do_update(
            index_elements=(user_tg.c.id,),
            set_={"updated_at": datetime.utcnow(), **filtered_kwargs},
        )
    )

    await execute(insert_statement)


async def create_or_update_user(
    id: int,
) -> tuple[dict, bool]:
    """
    Creates or updates a row in user table.
    Returns tuple of (user dict, bool) where bool
    indicates if user was created (True) or updated (False).
    """
    sql = f"""
        INSERT INTO "user" (id, type, last_active_at)
        VALUES (:id, '{UserType.USER.value}', NOW())
        ON CONFLICT(id)
        DO UPDATE SET
            blocked_bot_at = NULL,
            last_active_at = NOW(),
            type = CASE
                WHEN "user".type = '{UserType.BLOCKED_BOT.value}'
                    THEN '{UserType.USER.value}'
                ELSE "user".type
            END
        RETURNING new.*, old.id IS NULL AS created
    """

    result = await fetch_one(text(sql), {"id": id})
    created = result.pop("created")
    return result, created


async def get_user_by_id(
    id: int,
) -> dict[str, Any] | None:
    select_statement = select(user).where(user.c.id == id)
    return await fetch_one(select_statement)


async def get_tg_user_by_id(
    id: int,
) -> dict[str, Any] | None:
    select_statement = select(user_tg).where(user_tg.c.id == id)
    return await fetch_one(select_statement)


async def add_user_tg_chat_membership(
    user_tg_id: int,
    chat_id: int,
) -> None:
    insert_query = (
        insert(user_tg_chat_membership)
        .values({"user_tg_id": user_tg_id, "chat_id": chat_id})
        .on_conflict_do_update(
            index_elements=(
                user_tg_chat_membership.c.user_tg_id,
                user_tg_chat_membership.c.chat_id,
            ),
            set_={"last_seen_at": datetime.utcnow()},
        )
    )

    await execute(insert_query)


async def get_user_info(user_id: int) -> UserInfo | None:
    query = """
        WITH MEMES_WATCHED_TODAY AS (
            SELECT user_id, COUNT(*) memes_watched_today
            FROM user_meme_reaction
            WHERE 1=1
                AND reacted_at >= DATE(NOW())
                AND user_id = :user_id
            GROUP BY 1
        ),
        USER_INTERFACE_LANG AS (
            SELECT DISTINCT ON (user_id)
                user_id,
                language_code AS interface_lang,
                CASE
                    WHEN language_code = 'en' THEN 0
                    WHEN language_code = 'ru' THEN 1
                    ELSE 2
                END score
            FROM user_language UL
            WHERE user_id = :user_id
            ORDER BY 1, 3 DESC
        )

        SELECT
            type,
            COALESCE(nmemes_sent, 0) nmemes_sent,
            COALESCE(nsessions, 0) nsessions,
            FLOOR(EXTRACT(EPOCH FROM (NOW() - U.created_at)) / 86400)::INT account_age_days,
            U.created_at < NOW() - INTERVAL '30 days' cold_start_account_too_old,
            COALESCE(memes_watched_today, 0) memes_watched_today,
            UIL.interface_lang
        FROM "user" AS U
        LEFT JOIN user_stats US
            ON US.user_id = U.id
        LEFT JOIN USER_INTERFACE_LANG UIL
            ON UIL.user_id = U.id
        LEFT JOIN MEMES_WATCHED_TODAY
            ON MEMES_WATCHED_TODAY.user_id = U.id
        WHERE U.id = :user_id
    """

    return await fetch_one_as(text(query), {"user_id": user_id}, row=UserInfo)


async def update_user(user_id: int, **kwargs) -> dict[str, Any] | None:
    update_query = user.update().where(user.c.id == user_id).values(**kwargs).returning(user)
    return await fetch_one(update_query)
