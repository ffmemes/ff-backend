import html
import logging
import traceback

from telegram import Update
from telegram.error import Forbidden, NetworkError, TimedOut
from telegram.ext import ContextTypes

from src.tgbot.constants import (
    TELEGRAM_CHANNEL_EN_LINK,
    TELEGRAM_CHANNEL_RU_LINK,
)
from src.tgbot.logs import log
from src.tgbot.repo.languages import get_user_languages
from src.tgbot.user_info import mark_user_blocked

logger = logging.getLogger(__name__)

BASE_MESSAGE = """
😔 Something broke inside the bot. It is still early beta.
We already received all the details.
Wait for 2 minutes and press /start.

👩🏻‍💻👨‍💻🧑🏻‍💻
    """


async def _crash_message(user_id: int, language_code: str | None) -> str:
    try:
        languages = set(await get_user_languages(user_id))
        if language_code:
            languages.add(language_code)
        if any(language and language.startswith("ru") for language in languages):
            line = f"🎯 Пока мы всё чиним, мемы можно ловить тут: {TELEGRAM_CHANNEL_RU_LINK}"
        else:
            line = f"🎯 While we are fixing things, memes live here: {TELEGRAM_CHANNEL_EN_LINK}"
    except Exception:
        logger.exception("Failed to send crash message with channel link")
        return BASE_MESSAGE
    return f"{BASE_MESSAGE}\n\n{line}"


async def send_stacktrace_to_tg_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update or update.effective_user is None:
        logging.error(f"Exception without effective_user: {context.error}")
        return

    user_id = update.effective_user.id

    if isinstance(context.error, Forbidden):
        await log(f"User #{user_id} blocked the bot", context.bot)
        await mark_user_blocked(user_id, source="forbidden_global_error")
        return

    if isinstance(context.error, NetworkError):
        logging.warning(
            "Transient Telegram transport error while handling update for user %s: %s",
            user_id,
            context.error,
        )
        return

    logging.error("Exception while handling an update:", exc_info=context.error)

    tb_list = traceback.format_exception(None, context.error, context.error.__traceback__)
    tb_string = html.escape("".join(tb_list))[-3000:]
    message = f"An exception was raised while handling an update\n<pre>{tb_string}</pre>"

    try:
        text = await _crash_message(user_id, update.effective_user.language_code)
        await context.bot.send_message(text=text, chat_id=user_id)
    except Forbidden:
        await mark_user_blocked(user_id, source="forbidden_crash_notification")
    except NetworkError as error:
        logging.warning("Failed to send crash message due to Telegram transport error: %s", error)
    except Exception:
        logging.exception("Failed to send crash message fallback")

    try:
        await log(f"⚠️⚠️⚠️ for #{user_id}:\n{message}", context.bot)
    except TimedOut:
        logging.warning("TimedOut sending stacktrace to admin chat")
