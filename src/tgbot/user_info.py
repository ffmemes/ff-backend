import logging
from datetime import UTC, datetime

from redis.exceptions import RedisError
from sqlalchemy import case
from sqlalchemy.exc import SQLAlchemyError

from src import redis
from src.database import user
from src.redis import UserInfo
from src.tgbot.constants import UserType
from src.tgbot.exceptions import UserNotFound
from src.tgbot.repo import users

logger = logging.getLogger(__name__)


async def update_user_info_cache(user_id: int) -> UserInfo:
    user_info = await users.get_user_info(user_id)
    if user_info is None:
        raise UserNotFound(user_id)
    await redis.set_user_info_by_key(redis.get_user_info_key(user_id), user_info)
    return user_info


async def get_user_info(user_id: int) -> UserInfo:
    cached = await redis.get_user_info_by_key(redis.get_user_info_key(user_id))
    user_info = cached or await update_user_info_cache(user_id)
    user_info["id"] = user_id
    return user_info


async def update_user_info_counters(user_id: int) -> UserInfo:
    user_info = await get_user_info(user_id)
    user_info["nmemes_sent"] += 1
    user_info["memes_watched_today"] += 1
    await redis.set_user_info_by_key(redis.get_user_info_key(user_id), user_info)
    return user_info


def _blocked_bot_at_timestamp(when: datetime | None) -> datetime:
    """`blocked_bot_at` has no time zone, and asyncpg refuses an aware value for it."""
    return (when or datetime.now(UTC)).astimezone(UTC).replace(tzinfo=None)


async def mark_user_blocked(
    user_id: int, source: str, when: datetime | None = None
) -> dict[str, object] | None:
    """`source` is a label for the log, `when` the time Telegram gave. The role stays."""
    updated = await users.update_user(user_id, blocked_bot_at=_blocked_bot_at_timestamp(when))
    return await _refresh_cache(user_id, updated, f"blocked (source={source})")


async def mark_user_unblocked(user_id: int, source: str) -> None:
    was_blocked_type = (user.c.type == UserType.BLOCKED_BOT.value, UserType.USER.value)
    new_type = case(was_blocked_type, else_=user.c.type)
    updated = await users.update_user(user_id, blocked_bot_at=None, type=new_type)
    await _refresh_cache(user_id, updated, f"unblocked (source={source})")


async def _refresh_cache(
    user_id: int, updated: dict[str, object] | None, event: str
) -> dict[str, object] | None:
    if updated is None:
        return None
    try:
        await update_user_info_cache(user_id)
    except (RedisError, SQLAlchemyError) as exc:
        logger.warning("Cache refresh failed for user #%s, %s: %s", user_id, event, exc)
    logger.info("User #%s (%s) %s", user_id, updated["type"], event)
    return updated
