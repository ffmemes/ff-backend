from typing import Any

from sqlalchemy import delete, func, select

from src.database import (
    execute,
    fetch_one,
    user,
    user_action,
    user_deep_link_log,
    user_language,
    user_meme_reaction,
    user_meme_source_stats,
    user_popup_logs,
    user_stats,
    user_tg,
    user_tg_chat_membership,
)
from src.redis import (
    clear_meme_queue_by_key,
    get_meme_queue_key,
    get_user_info_key,
    redis_client,
)

_USER_ID_COLUMNS = (
    user.c.id,
    user_tg.c.id,
    user_meme_reaction.c.user_id,
    user_meme_source_stats.c.user_id,
    user_language.c.user_id,
    user_stats.c.user_id,
    user_tg_chat_membership.c.user_tg_id,
    user_deep_link_log.c.user_id,
    user_popup_logs.c.user_id,
    user_action.c.user_id,
)


async def delete_user(user_id: int) -> None:
    for column in _USER_ID_COLUMNS:
        await execute(delete(column.table).where(column == user_id))
    await redis_client.delete(get_user_info_key(user_id))
    await clear_meme_queue_by_key(get_meme_queue_key(user_id))


async def get_user_by_tg_username(
    username: str,
) -> dict[str, Any] | None:
    select_statement = (
        select(user)
        .select_from(user_tg.join(user, user_tg.c.id == user.c.id))
        .where(func.lower(user_tg.c.username) == username.lower())
    )
    return await fetch_one(select_statement)
