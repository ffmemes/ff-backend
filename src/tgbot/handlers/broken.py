"""Buttons from old bot versions: continue the feed instead of a dead end."""

import logging

from telegram import Chat, Update
from telegram.ext import ContextTypes

from src.tgbot.handlers.start import handle_start
from src.tgbot.utils import safe_answer_callback_query


async def handle_broken_callback_query(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logging.info("stale callback %r: sending the next meme", update.callback_query.data)
    await safe_answer_callback_query(update.callback_query)
    # In groups /start could post onboarding into the chat; there we only stop the spinner.
    if update.effective_chat and update.effective_chat.type == Chat.PRIVATE:
        await handle_start(update, context)
