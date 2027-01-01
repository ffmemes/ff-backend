import asyncio
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager

from telegram import Bot, CallbackQuery, ChatMember, Message, Update, User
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

MEMBER_STATUSES = (ChatMember.MEMBER, ChatMember.OWNER, ChatMember.ADMINISTRATOR)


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


@contextmanager
def ignore_not_modified() -> Iterator[None]:
    """Telegram answers an edit that changes nothing with an error."""
    try:
        yield
    except BadRequest as error:
        if "message is not modified" not in str(error).lower():
            raise


def sender_of(update: Update) -> tuple[Message, User]:
    """For handlers whose filters let through only new private messages: those have an author."""
    message, user = update.message, update.effective_user
    assert message is not None
    assert user is not None
    return message, user


def press_of(update: Update) -> tuple[CallbackQuery, str, User]:
    """For handlers with a callback pattern: it only matches buttons that have data."""
    query, user = update.callback_query, update.effective_user
    assert query is not None
    assert query.data is not None
    assert user is not None
    return query, query.data, user


async def check_if_user_chat_member(bot: Bot, user_id: int, chat_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id, user_id)
    except BadRequest as error:
        if error.message == "Chat not found":
            raise LookupError(f"Add bot to admins of chat_id: {chat_id}") from error
        return False
    if member.status not in MEMBER_STATUSES:
        return False
    asyncio.create_task(add_user_tg_chat_membership(user_id, chat_id))
    return True


def get_related_channel(language_code: str | None) -> tuple[int, str]:
    """Chat id and link of our channel in this language."""
    if language_code in ALMOST_CIS_LANGUAGES:
        return TELEGRAM_CHANNEL_RU_CHAT_ID, TELEGRAM_CHANNEL_RU_LINK
    return TELEGRAM_CHANNEL_EN_CHAT_ID, TELEGRAM_CHANNEL_EN_LINK
