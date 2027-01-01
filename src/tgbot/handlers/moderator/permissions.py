import logging

from src.redis import UserInfo
from src.tgbot.constants import UserType
from src.tgbot.exceptions import UserNotFound
from src.tgbot.user_info import get_user_info, update_user_info_cache


def _is_moderator_type(raw_type: object) -> bool:
    try:
        return UserType(str(raw_type)).is_moderator
    except ValueError:
        logging.warning("Unknown user type '%s' encountered during moderator check", raw_type)
        return False


async def get_moderator_user_info(user_id: int) -> UserInfo | None:
    """The cache lives an hour, so a refusal is re-checked against the DB once."""
    try:
        user_info = await get_user_info(user_id)
        if not _is_moderator_type(user_info["type"]):
            user_info = await update_user_info_cache(user_id)
    except UserNotFound:
        return None
    return user_info if _is_moderator_type(user_info["type"]) else None
