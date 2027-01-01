from datetime import UTC, datetime

from telegram.constants import ParseMode

from src import localizer
from src.tgbot.bot import bot
from src.tgbot.handlers.treasury.constants import PAYOUTS, TrxType
from src.tgbot.handlers.treasury.payments import pay_if_not_paid
from src.tgbot.logs import log
from src.tgbot.user_info import get_user_info

DAILY_REWARD_MEMES = 10


async def reward_user_for_daily_activity(user_id: int):
    user_info = await get_user_info(user_id)
    if user_info["memes_watched_today"] != DAILY_REWARD_MEMES:
        return
    today = datetime.now(UTC).astimezone().strftime("%Y-%m-%d")
    balance = await pay_if_not_paid(user_id, TrxType.DAILY_REWARD, today)
    if balance:
        lang = user_info["interface_lang"]
        msg = localizer.t("rewards.daily_reward", lang).format(amount=PAYOUTS[TrxType.DAILY_REWARD])
        await bot.send_message(user_id, msg, parse_mode=ParseMode.HTML)
        await log(f"+daily to #{user_id}: {lang}, {balance} 🍔, {user_info['nmemes_sent']} 📮")
