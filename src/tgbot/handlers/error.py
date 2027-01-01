import html
import logging
import traceback

from telegram import Update
from telegram.error import Forbidden, NetworkError, TimedOut
from telegram.ext import ContextTypes

from src.tgbot.constants import TELEGRAM_CHANNEL_EN_LINK, TELEGRAM_CHANNEL_RU_LINK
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
        languages = [language_code, *await get_user_languages(user_id)]
    except Exception:
        logger.exception("No languages for the crash message of user %s", user_id)
        return BASE_MESSAGE
    line = f"🎯 While we are fixing things, memes live here: {TELEGRAM_CHANNEL_EN_LINK}"
    if any(language and language.startswith("ru") for language in languages):
        line = f"🎯 Пока мы всё чиним, мемы можно ловить тут: {TELEGRAM_CHANNEL_RU_LINK}"
    return f"{BASE_MESSAGE}\n\n{line}"


async def send_stacktrace_to_tg_chat(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    error = context.error
    if not isinstance(update, Update) or update.effective_user is None:
        logger.error("Exception without effective_user: %s", error)
        return
    user_id = update.effective_user.id
    if isinstance(error, Forbidden):
        await log(f"User #{user_id} blocked the bot", context.bot)
        await mark_user_blocked(user_id, source="forbidden_global_error")
        return
    if isinstance(error, NetworkError):
        logger.warning("Transient Telegram transport error for user %s: %s", user_id, error)
        return
    logger.error("Exception while handling an update:", exc_info=error)

    try:
        text = await _crash_message(user_id, update.effective_user.language_code)
        await context.bot.send_message(text=text, chat_id=user_id)
    except Forbidden:
        await mark_user_blocked(user_id, source="forbidden_crash_notification")
    except NetworkError as send_error:
        logger.warning("Crash message failed on Telegram transport: %s", send_error)
    except Exception:
        logger.exception("Failed to send crash message fallback")

    stacktrace = html.escape("".join(traceback.format_exception(error)))[-3000:]
    message = f"An exception was raised while handling an update\n<pre>{stacktrace}</pre>"
    try:
        await log(f"⚠️⚠️⚠️ for #{user_id}:\n{message}", context.bot)
    except TimedOut:
        logger.warning("TimedOut sending stacktrace to admin chat")
