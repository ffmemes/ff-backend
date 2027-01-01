import logging

from telegram import Chat, ChatMember, ChatMemberRestricted, Update
from telegram.ext import ContextTypes

from src.tgbot.handlers.chat.service import update_telegram_chat_bot_left, upsert_telegram_chat
from src.tgbot.logs import html_escape, log
from src.tgbot.user_info import mark_user_blocked, mark_user_unblocked
from src.tgbot.utils import MEMBER_STATUSES

logger = logging.getLogger(__name__)


def _is_member(member: ChatMember) -> bool:
    if isinstance(member, ChatMemberRestricted):
        return member.is_member
    return member.status in MEMBER_STATUSES


async def handle_user_blocked_bot(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    change = update.my_chat_member
    if not change:
        return
    user = change.from_user
    blocked = await mark_user_blocked(user_id=user.id, source="my_chat_member", when=change.date)
    if blocked is None:
        return
    message = (
        f"⛔️ <b>BLOCKED</b> by {html_escape(user.name)} / #{user.id}\n"
        f"<b>registered</b>: {blocked['created_at']}\n"
        f"<b>tg lang</b>: {html_escape(user.language_code or '—')}\n"
        f"<b>nickname</b>: {html_escape(blocked.get('nickname') or '—')}"
    )
    await log(message, context.bot)


async def handle_chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """The bot was blocked, unblocked, added or removed: my_chat_member."""
    change = update.my_chat_member
    if not change:
        return
    old, new, chat = change.old_chat_member, change.new_chat_member, change.chat
    is_member = _is_member(new)
    if old.status == new.status or _is_member(old) == is_member:
        return

    if chat.type == Chat.PRIVATE:
        if is_member:
            await mark_user_unblocked(user_id=change.from_user.id, source="my_chat_member")
        else:
            await handle_user_blocked_bot(update, context)
    elif chat.type in (Chat.GROUP, Chat.SUPERGROUP):
        try:
            if is_member:
                await upsert_telegram_chat(chat, bot_joined=True)
            else:
                await update_telegram_chat_bot_left(chat.id)
        except Exception:
            logger.warning("Bot membership of chat %s is not saved", chat.id, exc_info=True)
