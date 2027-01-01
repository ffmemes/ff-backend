import logging

from telegram import Bot, Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from src.tgbot.constants import UserType
from src.tgbot.handlers.admin.service import get_user_by_tg_username
from src.tgbot.handlers.moderator.invite import create_one_use_invite_link, make_moderator
from src.tgbot.repo.users import get_user_by_id

logger = logging.getLogger(__name__)


async def handle_promote_moderator(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = update.effective_message, update.effective_user
    if message is None or user is None:
        return
    await message.reply_text(await _promote(context.bot, user.id, message.text or ""))


async def _promote(bot: Bot, requester_id: int, command: str) -> str:
    requester = await get_user_by_id(requester_id)
    if not requester or requester["type"] != UserType.ADMIN:
        return "🚫 Only admins can promote moderators."

    _command, *identifier = command.split(maxsplit=1)
    if not identifier:
        return "Usage: /promotemod <telegram_id|@username>"
    name = identifier[0].strip()
    if name == "@":
        return "🚫 Please provide a valid username after @."
    try:
        by_name = name.startswith("@")
        target = await (get_user_by_tg_username(name[1:]) if by_name else get_user_by_id(int(name)))
    except ValueError:
        return "🚫 Identifier must be a Telegram ID or @username."
    if target is None:
        return "🚫 Could not find the specified user."
    return await _invite(bot, int(str(target["id"])))


async def _invite(bot: Bot, target_id: int) -> str:
    link = await create_one_use_invite_link(bot, target_id)
    if link is None:
        return "❌ Failed to generate invite link. Try again later."
    await make_moderator(target_id)
    try:
        await bot.send_message(
            chat_id=target_id,
            text=f"🎉 You have been promoted to moderator! Here is your invite link: {link}",
            disable_web_page_preview=True,
        )
    except TelegramError:
        logger.exception("Failed to send moderator invite to user_id=%s", target_id)
        return "⚠️ Promotion updated, but sending the invite link failed."
    return "✅ User promoted to moderator and invite link sent."
