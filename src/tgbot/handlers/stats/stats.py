from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from src.stats.user import get_user_stats
from src.tgbot.utils import sender_of


async def handle_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = sender_of(update)
    report = await get_user_stats_report(user.id)
    await message.reply_text(
        f"""
<code>🤓 Your stats 🧐</code>
{report}

/leaderboard /kitchen /uploads /chat
        """,
        parse_mode=ParseMode.HTML,
    )


async def get_user_stats_report(user_id: int) -> str:
    user_stats = await get_user_stats(user_id) or {}
    return "".join(f"<b>{k}</b>: {v}\n" for k, v in user_stats.items())
