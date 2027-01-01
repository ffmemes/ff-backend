import asyncio
import logging
import random
from contextlib import suppress

from telegram import Message, Update
from telegram.error import BadRequest, Forbidden
from telegram.ext import ContextTypes

from src.stats.user import get_user_stats
from src.tgbot.constants import TELEGRAM_CHAT_RU_CHAT_ID
from src.tgbot.handlers.chat.mod_chat_stat import handle_mod_chat_meme_forward
from src.tgbot.handlers.chat.service import save_telegram_message

logger = logging.getLogger(__name__)

ANTISPAM_MIN_REACTIONS = 5
TELEGRAM_SERVICE_USER_ID = 777000
REACTION_PROBABILITY = 0.005
MESSAGE_REACTIONS = (
    *"👍👎❤🔥🥰👏😁🤔🤯😱🤬😢🎉🤩🤮💩🙏👌🤡🥱🥴😍🌚🌭💯🤣⚡🍌",
    *"💔🤨😐🍓💋🖕😈😴😭🤓👀🙈😇😨🤝✍🤗🫡💅🤪🗿🆒🙉😘💊🙊😎😡",
    *("❤️‍🔥", "👨‍💻", "🤷‍♂️", "🤷‍♀️"),
)


async def handle_group_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    if not msg:
        return
    try:
        await save_telegram_message(msg)
    except Exception:
        logger.exception("Failed to save message")
    try:
        if await handle_mod_chat_meme_forward(msg):
            return
    except Exception:
        logger.exception("mod-chat stat reply error")

    author = msg.from_user
    if not author or author.is_bot or author.id == TELEGRAM_SERVICE_USER_ID:
        return
    if msg.chat_id == TELEGRAM_CHAT_RU_CHAT_ID:
        stats = await get_user_stats(author.id) or {}
        if stats.get("nlikes", 0) + stats.get("ndislikes", 0) < ANTISPAM_MIN_REACTIONS:
            text = "Чтобы писать в чат, сначала воспользуйся ботом 👇\nhttps://t.me/ffmemesbot"
            await _reply_and_delete(msg, text, sleep_sec=15)
            return
    if random.random() < REACTION_PROBABILITY:
        await give_random_reaction(msg)


async def _reply_and_delete(message: Message, text: str, sleep_sec: int) -> None:
    """Both the reply and the message it answers are gone after `sleep_sec`."""
    try:
        reply = await message.reply_text(text)
    except BadRequest as error:
        if "message to be replied not found" not in error.message.lower():
            raise
        reply = await message.reply_text(text, do_quote=False)
    await asyncio.sleep(sleep_sec)
    await reply.delete()
    with suppress(BadRequest):
        await message.delete()


async def give_random_reaction(message: Message) -> None:
    await asyncio.sleep(random.random() * 5)
    reaction = random.choice(MESSAGE_REACTIONS)
    try:
        await message.set_reaction(reaction=reaction, is_big=True)
    except (BadRequest, Forbidden) as error:
        logger.info("Skipping chat reaction %r: %s", reaction, error)
