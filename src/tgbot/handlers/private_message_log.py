"""Private inbound messages go to message_tg too, or slash commands are invisible in analytics."""

import logging

from telegram import Update
from telegram.ext import ContextTypes

from src.tgbot.handlers.chat.service import save_telegram_message

logger = logging.getLogger(__name__)


async def log_private_inbound_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    msg = update.message
    if msg is None:
        return
    try:
        await save_telegram_message(msg)
    except Exception:
        logger.warning(
            "Failed to log private message %s from user %s",
            getattr(msg, "message_id", None),
            getattr(update.effective_user, "id", None),
            exc_info=True,
        )
