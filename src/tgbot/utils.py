import asyncio
import logging
import re

import telegram
from telegram.constants import ChatMemberStatus
from telegram.error import BadRequest

from src.config import settings
from src.localizer import ALMOST_CIS_LANGUAGES
from src.tgbot.constants import (
    TELEGRAM_CHANNEL_EN_CHAT_ID,
    TELEGRAM_CHANNEL_EN_LINK,
    TELEGRAM_CHANNEL_RU_CHAT_ID,
    TELEGRAM_CHANNEL_RU_LINK,
    Reaction,
)
from src.tgbot.repo.users import add_user_tg_chat_membership

logger = logging.getLogger(__name__)


def is_skip_callback(data: str | None) -> bool:
    return bool(re.match(rf"r:\d+:{Reaction.DISLIKE.value}(:|$)", data or ""))


def has_callback_button(reply_markup: dict | None, data: str | None) -> bool:
    rows = (reply_markup or {}).get("inline_keyboard", [])
    return any(button.get("callback_data") == data for row in rows for button in row)


def _survives_edit(button: dict[str, object]) -> bool:
    """Without BotFather inline mode Telegram rejects inline buttons on edit."""
    if "callback_data" in button:
        return False
    return settings.INLINE_SHARE_ENABLED or not any(
        key.startswith("switch_inline_query") for key in button
    )


def remove_buttons_with_callback(reply_markup: dict) -> dict:
    rows = [
        [button for button in row if _survives_edit(button)]
        for row in reply_markup["inline_keyboard"]
    ]
    reply_markup["inline_keyboard"] = [row for row in rows if row]
    return reply_markup


async def safe_answer_callback_query(callback_query, *args, **kwargs) -> None:
    try:
        await callback_query.answer(*args, **kwargs)
    except BadRequest as error:
        message = str(error).lower()
        if "query is too old" not in message and "query id is invalid" not in message:
            raise
        logger.info("Skipping stale callback query answer: %s", error)


async def check_if_user_chat_member(bot: telegram.Bot, user_id: int, chat_id: int):
    try:
        res = await bot.get_chat_member(chat_id, user_id)
        if res.status in [
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.MEMBER,
            ChatMemberStatus.OWNER,
        ]:
            asyncio.create_task(add_user_tg_chat_membership(user_id, chat_id))
            return True
    except telegram.error.BadRequest as e:
        if e.message == "Chat not found":
            raise Exception(f"Add bot to admins of chat_id: {chat_id}")

    return False


async def check_if_user_follows_related_channel(
    bot: telegram.Bot, user_id: int, language_code: str | None
):
    is_cis = language_code in ALMOST_CIS_LANGUAGES
    channel_id = TELEGRAM_CHANNEL_RU_CHAT_ID if is_cis else TELEGRAM_CHANNEL_EN_CHAT_ID
    return await check_if_user_chat_member(bot, user_id, channel_id)


def get_related_channel_link(language_code: str | None) -> str:
    is_cis = language_code in ALMOST_CIS_LANGUAGES
    return TELEGRAM_CHANNEL_RU_LINK if is_cis else TELEGRAM_CHANNEL_EN_LINK
