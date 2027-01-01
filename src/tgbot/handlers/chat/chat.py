import logging
import random

from telegram import Update
from telegram.ext import ContextTypes

from src.stats.user import get_user_stats
from src.tgbot.constants import TELEGRAM_CHAT_RU_CHAT_ID
from src.tgbot.handlers.chat.mod_chat_stat import handle_mod_chat_meme_forward
from src.tgbot.handlers.chat.reaction import give_random_reaction
from src.tgbot.handlers.chat.service import (
    save_telegram_message,
)
from src.tgbot.handlers.chat.utils import _reply_and_delete

logger = logging.getLogger(__name__)

ANTISPAM_MIN_REACTIONS = 5
ANTISPAM_CHAT_IDS = {TELEGRAM_CHAT_RU_CHAT_ID}


async def handle_group_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg:
        return

    try:
        await save_telegram_message(msg)
    except Exception as e:
        logger.error("Failed to save message: %s", e, exc_info=True)

    try:
        if await handle_mod_chat_meme_forward(msg):
            return
    except Exception as e:
        logger.error("mod-chat stat reply error: %s", e, exc_info=True)

    if not msg.from_user or msg.from_user.is_bot or msg.from_user.id == 777000:
        return

    if msg.chat_id in ANTISPAM_CHAT_IDS:
        user_id = msg.from_user.id
        stats = await get_user_stats(user_id)
        total_reactions = (stats.get("nlikes", 0) + stats.get("ndislikes", 0)) if stats else 0
        if total_reactions < ANTISPAM_MIN_REACTIONS:
            await _reply_and_delete(
                msg,
                "Чтобы писать в чат, сначала воспользуйся ботом 👇\nhttps://t.me/ffmemesbot",
                sleep_sec=15,
            )
            return

    if random.random() < 0.05:
        await give_random_reaction(update, context)
