import asyncio
import logging

from telegram import Message, Update
from telegram.ext import ContextTypes

from src.broadcasts.service import get_users_with_language
from src.tgbot.constants import UserType
from src.tgbot.user_info import get_user_info
from src.tgbot.utils import sender_of

logger = logging.getLogger(__name__)


async def _admin_text(update: Update, command: str) -> tuple[Message, str] | None:
    message, user = sender_of(update)
    if (await get_user_info(user.id))["type"] != UserType.ADMIN:
        return None
    text = (message.text or "").replace(command, "").strip()
    return (message, text) if text else None


async def handle_broadcast_text_ru(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Preview only: shows the admin the text, sends it to nobody."""
    request = await _admin_text(update, "/broadcastru")
    if request:
        message, text = request
        preview = f"Going to broadcast this text to ru users:\n\n{text}"
        await message.reply_text(preview, parse_mode="HTML")


async def handle_broadcast_text_ru_trigger(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    request = await _admin_text(update, "/broadcastru1")
    if request is None:
        return
    message, text = request
    user_ids = await get_users_with_language("ru")
    preview = f"Going to broadcast this text to {len(user_ids)} ru users:\n\n{text}"
    await message.reply_text(preview, parse_mode="HTML")
    for user_id in user_ids:
        try:
            await context.bot.send_message(chat_id=user_id, text=text, parse_mode="HTML")
        except Exception:
            logger.warning("Failed to send message to %s", user_id, exc_info=True)
        await asyncio.sleep(1)
