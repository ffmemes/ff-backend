"""User-facing /help and /last (re-show previous meme)."""

from __future__ import annotations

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

logger = logging.getLogger(__name__)


async def _interface_lang(user_id: int) -> str | None:
    try:
        return (await get_user_info(user_id)).get("interface_lang")
    except UserNotFound:
        return None  # the command came before /start: answer in the default language
    except Exception:
        logger.exception("failed to load user_info for %s", user_id)
        return None


async def handle_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user is None or update.message is None:
        return

    text = localizer.t("help.text", await _interface_lang(update.effective_user.id))
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def handle_last(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Re-send the user's most recently delivered meme (skip undo is out of scope)."""
    if update.effective_user is None or update.message is None:
        return

    user_id = update.effective_user.id
    lang = await _interface_lang(user_id)
    row = await get_last_reacted_meme_for_user(user_id)
    if row is None:
        await update.message.reply_text(localizer.t("last.none", lang))
        return

    try:
        meme = MemeData(
            id=row["id"],
            type=row["type"],
            telegram_file_id=row["telegram_file_id"],
            caption=row.get("caption"),
            language_code=row.get("language_code"),
            recommended_by="last",
            nlikes=int(row.get("nlikes") or 0),
        )
    except Exception:
        logger.exception("last: invalid meme row for user %s: %s", user_id, row.get("id"))
        await update.message.reply_text(localizer.t("last.unavailable", lang))
        return

    try:
        await send_meme_to_user(
            context.bot,
            user_id,
            meme,
            recommended_by="last",
        )
    except Exception:
        logger.exception("last: failed to re-send meme %s to user %s", meme.id, user_id)
        await update.message.reply_text(localizer.t("last.unavailable", lang))
