import logging

from telegram import Chat, ChatMember, Update
from telegram.ext import ContextTypes

from src.tgbot.handlers.chat.service import (
    update_telegram_chat_bot_left,
    upsert_telegram_chat,
)
from src.tgbot.logs import html_escape, log
from src.tgbot.user_info import mark_user_blocked, mark_user_unblocked

logger = logging.getLogger(__name__)

MEMBER_STATUSES = (ChatMember.MEMBER, ChatMember.OWNER, ChatMember.ADMINISTRATOR)


def _is_member(status: object, restricted_is_member: object) -> bool:
    return status in MEMBER_STATUSES or (
        status == ChatMember.RESTRICTED and restricted_is_member is True
    )


async def handle_user_blocked_bot(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    change = update.my_chat_member
    if not change:
        return
    user_tg = change.from_user
    user_id = user_tg.id

    updated = await mark_user_blocked(user_id=user_id, source="my_chat_member", when=change.date)
    if updated is None:
        return

    message = (
        f"⛔️ <b>BLOCKED</b> by {html_escape(user_tg.name)} / #{user_id}\n"
        f"<b>registered</b>: {updated['created_at']}\n"
        f"<b>tg lang</b>: {html_escape(user_tg.language_code or '—')}\n"
        f"<b>nickname</b>: {html_escape(updated.get('nickname') or '—')}"
    )
    await log(message, context.bot)


async def handle_chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """The bot was blocked, unblocked, added or removed: my_chat_member."""
    change, chat, user = update.my_chat_member, update.effective_chat, update.effective_user
    if not change or not chat or not user:
        return
    difference = change.difference()
    if "status" not in difference:
        return
    old_status, new_status = difference["status"]
    old_flag, new_flag = difference.get("is_member", (None, None))
    is_member = _is_member(new_status, new_flag)
    if _is_member(old_status, old_flag) == is_member:
        return

    cause_name = user.full_name
    action = "added the bot to" if is_member else "removed the bot from"

    if chat.type == Chat.PRIVATE:
        if is_member:
            logger.info("%s unblocked the bot", cause_name)
            await mark_user_unblocked(user_id=change.from_user.id, source="my_chat_member")
        else:
            logger.info("%s blocked the bot", cause_name)
            await handle_user_blocked_bot(update, context)
    elif chat.type in [Chat.GROUP, Chat.SUPERGROUP]:
        logger.info("%s %s the group %s", cause_name, action, chat.title)
        try:
            if is_member:
                await upsert_telegram_chat(chat, bot_joined=True)
            else:
                await update_telegram_chat_bot_left(chat.id)
        except Exception as e:
            logger.warning("Failed to persist bot membership for chat %s: %s", chat.id, e)
    else:
        logger.info("%s %s the channel %s", cause_name, action, chat.title)
