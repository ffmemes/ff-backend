import asyncio
import logging
from time import perf_counter

from telegram import Bot, InlineKeyboardMarkup, Message, Update
from telegram.error import BadRequest, Forbidden

from src import localizer
from src.recommendations import meme_queue
from src.recommendations.service import create_user_meme_reaction
from src.storage.constants import MemeStatus
from src.storage.meme_status import set_meme_status
from src.storage.schemas import MemeData
from src.tgbot.constants import Reaction
from src.tgbot.logs import log
from src.tgbot.senders.delivery import prepare_meme_delivery
from src.tgbot.senders.meme import edit_last_message_with_meme, send_new_message_with_meme
from src.tgbot.senders.popups import get_popup_to_send, send_popup
from src.tgbot.user_info import get_user_info

logger = logging.getLogger(__name__)

MAX_REFILLS = 10
MAX_BROKEN_MEMES = 5
SLOW_TELEGRAM_CALL = 0.8
QUEUE_REFILL_BACKOFF = 0.3


async def get_next_meme_for_user(user_id: int) -> MemeData | None:
    for _ in range(MAX_REFILLS):
        meme = await meme_queue.get_next_meme_for_user(user_id)
        if meme:
            return meme
        if not await meme_queue.check_queue(user_id):
            await asyncio.sleep(QUEUE_REFILL_BACKOFF)
    logger.warning("No unseen meme for user %s after %s refills", user_id, MAX_REFILLS)
    return None


async def next_message(
    bot: Bot,
    user_id: int,
    prev_update: Update,
    prev_reaction_id: int | None = None,
    *,
    skip_popups: bool = False,
) -> Message | None:
    """A skipped meme is replaced in place, so Telegram must still let us edit it (about 6 h)."""
    user_info = await get_user_info(user_id)
    popup = None if skip_popups else await get_popup_to_send(user_id, user_info)
    if popup:
        await send_popup(user_id, popup)
        return None

    callback = prev_update.callback_query
    previous = callback.message if callback and prev_reaction_id == Reaction.DISLIKE else None
    if not isinstance(previous, Message) or previous.effective_attachment is None:
        previous = None

    for _ in range(MAX_BROKEN_MEMES):
        meme = await get_next_meme_for_user(user_id)
        if meme is None:
            break
        prepared = prepare_meme_delivery(user_id=user_id, meme=meme, user_info=user_info)
        meme.caption = prepared.caption
        started_at = perf_counter()
        try:
            if previous is None:
                msg = await send_new_message_with_meme(bot, user_id, meme, prepared.reply_markup)
            else:
                msg = await _replace_previous_message(bot, previous, meme, prepared.reply_markup)
        except BadRequest as error:
            if "button" in str(error).lower():
                raise
            await _disable_broken_meme(meme, error)
            continue
        waited = perf_counter() - started_at
        if waited > SLOW_TELEGRAM_CALL:
            logger.info("Telegram took %.2f s to show meme %s", waited, meme.id)
        await create_user_meme_reaction(user_id, meme.id, meme.recommended_by)
        asyncio.create_task(meme_queue.check_queue(user_id))
        return msg
    else:
        logger.error("User %s got %s broken memes in a row", user_id, MAX_BROKEN_MEMES)

    asyncio.create_task(meme_queue.check_queue(user_id))
    text = localizer.t("service.out_of_memes", user_info["interface_lang"])
    return await bot.send_message(chat_id=user_id, text=text)


async def _replace_previous_message(
    bot: Bot,
    previous_message: Message,
    meme: MemeData,
    reply_markup: InlineKeyboardMarkup | None,
) -> Message | None:
    try:
        return await edit_last_message_with_meme(previous_message, meme, reply_markup)
    except BadRequest as error:
        answer = str(error).lower()
        if "message to edit not found" not in answer and "message_id_invalid" not in answer:
            raise
        edit_error = error

    try:
        await previous_message.delete()
        old_message = "deleted"
    except (BadRequest, Forbidden) as error:
        old_message = f"left in the chat ({error})"
    logger.info(
        "Telegram refused to edit a message sent at %s: %s. Old message %s, sending a new one.",
        previous_message.date,
        edit_error,
        old_message,
    )

    return await send_new_message_with_meme(bot, previous_message.chat_id, meme, reply_markup)


async def _disable_broken_meme(meme: MemeData, error: BadRequest) -> None:
    await set_meme_status(meme.id, MemeStatus.BROKEN_CONTENT_LINK)
    await log(f"meme {meme.id} is disabled now because of: {error.__class__.__name__}: {error}")
