"""One log of everything a user does in the bot: button presses, commands, messages, blocks.

Buttons that only open a link or the share window send no update, so they are not here:
share events are in user_deep_link_log.
"""

import logging

from sqlalchemy import insert
from telegram import Update
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from src.database import execute, user_action

logger = logging.getLogger(__name__)


def describe_action(update: Update) -> tuple[str, str | None] | None:
    """(kind, data) of a user's action, or None for updates we do not log."""
    if update.callback_query:
        return "button", update.callback_query.data
    if update.chosen_inline_result:
        return "inline_sent", update.chosen_inline_result.result_id
    if update.my_chat_member and update.my_chat_member.chat.type == ChatType.PRIVATE:
        return "bot_status", update.my_chat_member.new_chat_member.status
    if update.message and update.message.chat.type == ChatType.PRIVATE:
        text = update.message.text
        if text and text.startswith("/"):
            return "command", text[:64]
        return "message", "text" if text else "media"  # the content is in message_tg
    return None


async def log_user_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Best effort: registered with block=False, so the real handlers never wait for it."""
    try:
        action = describe_action(update)
        if action is None or update.effective_user is None:
            return
        await execute(
            insert(user_action).values(
                user_id=update.effective_user.id,
                chat_id=update.effective_chat.id if update.effective_chat else None,
                kind=action[0],
                data=action[1],
            )
        )
    except Exception:
        logger.warning("Failed to log user action", exc_info=True)
