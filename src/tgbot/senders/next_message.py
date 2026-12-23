import asyncio
import logging
from time import perf_counter

from telegram import Bot, InlineKeyboardMarkup, Message, Update
from telegram.error import BadRequest, Forbidden, NetworkError, TimedOut

from src.recommendations import meme_queue
from src.recommendations.service import create_user_meme_reaction
from src.storage.constants import MemeStatus
from src.storage.schemas import MemeData
from src.storage.service import update_meme
from src.tgbot.constants import Reaction
from src.tgbot.logs import log
from src.tgbot.senders.alerts import send_queue_preparing_alert
from src.tgbot.senders.delivery import prepare_meme_delivery
from src.tgbot.senders.meme import (
    edit_last_message_with_meme,
    send_new_message_with_meme,
)
from src.tgbot.senders.popups import get_popup_to_send, send_popup
from src.tgbot.user_info import get_user_info

logger = logging.getLogger(__name__)

SLOW_TELEGRAM_CALL = 0.8  # seconds; tells a slow Telegram from a slow bot
QUEUE_REFILL_BACKOFF = 0.3  # seconds to wait when queue refill is in progress


async def get_next_meme_for_user(
    user_id: int,
    max_attempts: int = 10,
) -> MemeData | None:
    for _ in range(max_attempts):
        # meme_queue drops memes the user already got, so a returned meme is unseen.
        meme = await meme_queue.get_next_meme_for_user(user_id)
        if meme:
            return meme
        # Queue empty: try to refill. check_queue returns False if another
        # task is already refilling — in that case, wait briefly for it
        # to finish rather than burning through attempts.
        acquired = await meme_queue.check_queue(user_id)
        if not acquired:
            await asyncio.sleep(QUEUE_REFILL_BACKOFF)

    logger.warning(
        "Failed to find unseen meme for user %s after %s attempts",
        user_id,
        max_attempts,
    )
    return None


async def next_message(
    bot: Bot,
    user_id: int,
    prev_update: Update,
    prev_reaction_id: int | None = None,
    *,
    skip_popups: bool = False,
) -> Message:
    user_info = await get_user_info(user_id)
    # TODO: if watched > 30 memes / day show paywall / tasks / donate

    popup = None if skip_popups else await get_popup_to_send(user_id, user_info)
    if popup:
        return await send_popup(user_id, popup)

    previous_callback = prev_update.callback_query
    previous_message: Message | None = previous_callback.message if previous_callback else None
    should_replace_previous = (
        prev_reaction_id is not None
        and not Reaction(prev_reaction_id).is_positive
        and previous_message is not None
        # A press on a message several hours old comes without its content, only with its id.
        and (
            not previous_message.is_accessible or previous_message.effective_attachment is not None
        )
    )

    attempt = 0
    max_attempts = 5
    no_memes_left = False

    while attempt < max_attempts:
        meme = await get_next_meme_for_user(user_id)
        if not meme:
            no_memes_left = True
            break

        prepared = await prepare_meme_delivery(
            user_id=user_id,
            meme=meme,
            user_info=user_info,
        )
        meme.caption = prepared.caption

        started_at = perf_counter()
        try:
            if should_replace_previous and previous_message is not None:
                msg = await _replace_previous_message(
                    bot, previous_message, meme, prepared.reply_markup
                )
            else:
                msg = await send_new_message_with_meme(bot, user_id, meme, prepared.reply_markup)
        except BadRequest as error:
            if _is_button_error(error):
                raise  # e.g. inline mode off for an inline share button: not the meme's fault
            await _disable_broken_meme(meme, error)
            attempt += 1
            continue
        except (NetworkError, TimedOut):
            logger.warning(
                "Telegram API transport error delivering meme %s to user %s; "
                "not retrying ambiguous send",
                meme.id,
                user_id,
            )
            raise

        waited = perf_counter() - started_at
        if waited > SLOW_TELEGRAM_CALL:
            logger.info("Telegram took %.2f s to show meme %s", waited, meme.id)
        await create_user_meme_reaction(user_id, meme.id, meme.recommended_by)
        asyncio.create_task(meme_queue.check_queue(user_id))
        return msg

    asyncio.create_task(meme_queue.check_queue(user_id))

    if no_memes_left:
        return await send_queue_preparing_alert(bot, user_id)

    logger.error(
        "Failed to deliver meme to user %s after %s attempts",
        user_id,
        attempt,
    )
    return await send_queue_preparing_alert(bot, user_id)


async def _replace_previous_message(
    bot: Bot,
    previous_message: Message,
    meme: MemeData,
    reply_markup: InlineKeyboardMarkup | None,
) -> Message:
    try:
        return await edit_last_message_with_meme(previous_message, meme, reply_markup)
    except BadRequest as error:
        if previous_message.is_accessible and not _is_missing_message_error(error):
            raise
        edit_error = error

    try:
        await previous_message.delete()
        old_message = "deleted"
    except (BadRequest, Forbidden) as error:
        old_message = f"left in the chat ({error})"
    logger.info(
        "Telegram refused to edit a message (date %s): %s. Old message %s, sending a new one.",
        previous_message.date,
        edit_error,
        old_message,
    )

    return await send_new_message_with_meme(
        bot,
        previous_message.chat_id,
        meme,
        reply_markup,
    )


async def _disable_broken_meme(meme: MemeData, error: BadRequest) -> None:
    await update_meme(meme.id, status=MemeStatus.BROKEN_CONTENT_LINK)
    await log(f"meme {meme.id} is disabled now because of: {error.__class__.__name__}: {error}")


def _is_button_error(error: BadRequest) -> bool:
    return "button" in str(error).lower()


def _is_missing_message_error(error: BadRequest) -> bool:
    message = str(error).lower()
    return "message to edit not found" in message or "message_id_invalid" in message
