"""Handle reactions on sent memes."""

import asyncio
import logging
from contextlib import suppress

from telegram import InlineKeyboardMarkup, Message, Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from src.flows.rewards.daily import reward_user_for_daily_activity
from src.recommendations.service import (
    update_user_last_active_at,
    update_user_meme_reaction,
)
from src.tgbot.handlers.moderator.invite import maybe_send_moderator_invite
from src.tgbot.senders.keyboards import meme_reaction_keyboard
from src.tgbot.senders.next_message import next_message
from src.tgbot.sharing import get_meme_share_button_text
from src.tgbot.user_info import update_user_info_counters
from src.tgbot.utils import (
    is_skip_callback,
    remove_buttons_with_callback,
    safe_answer_callback_query,
)


def _fire_and_forget(coro):
    """Schedule a coroutine as a fire-and-forget task, swallowing exceptions."""
    task = asyncio.create_task(coro)
    task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
    return task


async def handle_reaction(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    is_skip = is_skip_callback(update.callback_query.data)
    # Unanswered callbacks keep a spinner on the button until timeout.
    # A webhook (no updater) has already answered a skip in its reply, see router.py.
    if not is_skip or context.application.updater is not None:
        _fire_and_forget(safe_answer_callback_query(update.callback_query))
    user_id = update.effective_user.id
    callback_parts = update.callback_query.data[2:].split(":")
    meme_id, reaction_id = callback_parts[:2]
    logging.info(f"🛜 reaction: user_id={user_id}, meme_id={meme_id}, reaction_id={reaction_id}")

    # do that in sync since we'll use counters in next_message
    user_info = await update_user_info_counters(user_id)
    await maybe_send_moderator_invite(context.bot, user_id, user_info)
    await update_user_last_active_at(user_id)
    _fire_and_forget(reward_user_for_daily_activity(user_id))

    reaction_is_new = await update_user_meme_reaction(
        user_id=user_id,
        meme_id=int(meme_id),
        reaction_id=int(reaction_id),
    )

    if not reaction_is_new:
        return

    shown = await next_message(
        context.bot,
        user_id,
        prev_update=update,
        prev_reaction_id=int(reaction_id),
    )
    message = update.callback_query.message
    # The webhook reply removes the buttons of a liked meme only when Telegram has sent them.
    if message and (is_skip or not message.is_accessible):
        await _remove_buttons_unless_replaced(
            message, shown, int(meme_id), user_id, user_info.get("interface_lang")
        )


async def _remove_buttons_unless_replaced(
    message: Message, shown: Message | None, meme_id: int, user_id: int, lang: str | None
) -> None:
    """After a like, a popup or an empty queue the old meme stays in the chat."""
    if shown is not None and shown.message_id == message.message_id:
        return
    keyboard = message.reply_markup
    if not message.is_accessible:
        # A message several hours old comes only with its id: build its keyboard again.
        keyboard = meme_reaction_keyboard(
            meme_id,
            user_id,
            get_meme_share_button_text(lang),
            share_button=True,
            interface_lang=lang,
        )
    if keyboard is None:
        return
    left = remove_buttons_with_callback(keyboard.to_dict())
    with suppress(BadRequest):  # already deleted when a rejected edit became a new message
        await message.edit_reply_markup(InlineKeyboardMarkup.de_json(left))
