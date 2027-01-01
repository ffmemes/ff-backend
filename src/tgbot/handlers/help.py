import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from src import localizer
from src.storage.schemas import MemeData
from src.tgbot.exceptions import UserNotFound
from src.tgbot.repo.memes import get_last_reacted_meme_for_user
from src.tgbot.senders.meme import send_meme_to_user
from src.tgbot.user_info import get_user_info
from src.tgbot.utils import sender_of

logger = logging.getLogger(__name__)


async def _interface_lang(user_id: int) -> str | None:
    try:
        return (await get_user_info(user_id)).get("interface_lang")
    except UserNotFound:
        return None
    except Exception:
        logger.exception("failed to load user_info for %s", user_id)
        return None


async def handle_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = sender_of(update)
    text = localizer.t("help.text", await _interface_lang(user.id))
    await message.reply_text(text, parse_mode=ParseMode.HTML)


async def handle_last(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = sender_of(update)
    lang = await _interface_lang(user.id)
    row = await get_last_reacted_meme_for_user(user.id)
    if row is None:
        await message.reply_text(localizer.t("last.none", lang))
        return
    try:
        meme = MemeData(**{**row, "recommended_by": "last", "nlikes": row.get("nlikes") or 0})
        await send_meme_to_user(context.bot, user.id, meme, recommended_by="last")
    except Exception:
        logger.exception("last: failed to re-send meme %s to user %s", row.get("id"), user.id)
        await message.reply_text(localizer.t("last.unavailable", lang))
