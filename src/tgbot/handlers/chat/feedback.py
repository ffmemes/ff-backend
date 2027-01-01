import random
from contextlib import suppress

from telegram import Update
from telegram.error import Forbidden
from telegram.ext import ContextTypes

from src.tgbot.constants import TELEGRAM_FEEDBACK_CHAT_ID
from src.tgbot.utils import sender_of

THANKS = "🕊🍾👾🔥🤝⚡💯👍🫡👌💅"


async def handle_feedback_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """An edit has no `update.message`: the first version is already delivered."""
    if update.message is None:
        return
    message, user = sender_of(update)
    text = (message.text or "").split(" ", 1)[-1]
    if text.startswith("/"):
        await message.reply_text(
            """
USAGE: /chat YOUR MESSAGE HERE
HINT: you can use shorter command: /c
NOTE: we will not see messages without this command
            """
        )
        return
    await context.bot.send_message(
        chat_id=TELEGRAM_FEEDBACK_CHAT_ID, text=f"{user.id}:{message.message_id}\n{text}"
    )
    await message.set_reaction(random.choice(THANKS))


async def handle_feedback_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if message is None or not message.text or message.reply_to_message is None:
        return
    header, _body = (message.reply_to_message.text or "").split("\n", 1)
    user_id, message_id = header.split(":")
    with suppress(Forbidden):
        await context.bot.send_message(
            chat_id=user_id,
            text=message.text,
            reply_to_message_id=int(message_id),
            allow_sending_without_reply=True,
        )
