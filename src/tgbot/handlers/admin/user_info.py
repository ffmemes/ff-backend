from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from src.stats.user import calculate_inviter_stats, calculate_user_stats
from src.tgbot.constants import UserType
from src.tgbot.exceptions import UserNotFound
from src.tgbot.handlers.admin.service import delete_user, get_user_by_tg_username
from src.tgbot.handlers.start import handle_start
from src.tgbot.handlers.stats.stats import get_user_stats_report
from src.tgbot.handlers.treasury.service import get_user_balance
from src.tgbot.user_info import get_user_info, update_user_info_cache
from src.tgbot.utils import sender_of

DELETE_USER_DATA_CONFIRMATION_CALLBACK = "user_delete_confirm"


async def handle_show_user_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """For anybody but an admin, "@..." is ordinary text and continues the feed."""
    if update.message is None:
        return
    message, admin = sender_of(update)
    try:
        is_admin = (await get_user_info(admin.id))["type"] == UserType.ADMIN
    except UserNotFound:
        is_admin = False
    if not is_admin:
        await handle_start(update, context)
        return

    await context.bot.send_chat_action(chat_id=admin.id, action="typing")
    username = (message.text or "")[1:].strip().lower()
    user = await get_user_by_tg_username(username)
    if user is None:
        await message.reply_text(f"🚫 User @{username} not found.")
        return

    await calculate_user_stats()
    await calculate_inviter_stats()
    balance = await get_user_balance(user["id"])
    user_info = await update_user_info_cache(user["id"])
    report = await get_user_stats_report(user["id"])
    await message.reply_text(
        f"""
ℹ️ <b>@{username}</b>
type: {user_info["type"]}
balance: {balance} 🍔
{report}
        """,
        parse_mode=ParseMode.HTML,
    )


async def delete_user_data_confirmation_page(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    message, user = sender_of(update)
    button = InlineKeyboardButton(
        "Delete everything", callback_data=DELETE_USER_DATA_CONFIRMATION_CALLBACK
    )
    await message.reply_text(
        f"Going to erase all data about {user.name}. \n\nAre you sure?",
        reply_markup=InlineKeyboardMarkup.from_button(button),
    )


async def delete_user_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.effective_user is not None
    await delete_user(update.effective_user.id)
    await update.effective_user.send_message("Ciao 👋\n\n --> press /start to try again 👾")
