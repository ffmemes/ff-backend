import asyncio
import logging

from telegram import Bot
from telegram.error import Forbidden

from src.tgbot.handlers.treasury.constants import (
    PAYOUTS,
    TRX_TYPE_DESCRIPTIONS,
    TrxType,
)
from src.tgbot.handlers.treasury.service import (
    check_if_treasury_trx_exists,
    create_treasury_trx,
    get_user_balance,
)
from src.tgbot.logs import log


async def pay_if_not_paid(user_id: int, trx_type: TrxType, external_id: str) -> int | None:
    """The new balance, or None if this was paid before."""
    if await check_if_treasury_trx_exists(user_id, trx_type, external_id):
        return None
    await create_treasury_trx(user_id, trx_type, PAYOUTS[trx_type], external_id)
    return await get_user_balance(user_id)


async def pay_if_not_paid_with_alert(
    bot: Bot, user_id: int, trx_type: TrxType, external_id: str
) -> None:
    if not await pay_if_not_paid(user_id, trx_type, external_id):
        return
    reward, description = PAYOUTS[trx_type], TRX_TYPE_DESCRIPTIONS[trx_type]
    text = f"\n    💳 /b: +<b>{reward} 🍔</b> for <b>{description}</b>!\n                "
    try:
        msg = await bot.send_message(chat_id=user_id, text=text, parse_mode="HTML")
    except Forbidden:
        logging.info("Payment alert skipped: user %s blocked the bot", user_id)
        return
    user_name = f"@{msg.chat.username}" if msg.chat.username else msg.chat.effective_name
    asyncio.create_task(
        log(f"💳 {user_name}/{user_id}: +{PAYOUTS[trx_type]} 🍔 for {description}", bot)
    )
