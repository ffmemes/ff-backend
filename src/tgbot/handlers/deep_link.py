from datetime import datetime

from telegram import Bot

from src.tgbot.constants import UserType
from src.tgbot.handlers.treasury.constants import PAYOUTS, TrxType
from src.tgbot.handlers.treasury.payments import pay_if_not_paid, pay_if_not_paid_with_alert
from src.tgbot.logs import log
from src.tgbot.repo.users import get_tg_user_by_id, get_user_by_id, update_user
from src.tgbot.senders.invite import send_successfull_invitation_alert
from src.tgbot.sharing import MemeShareDeepLink


async def handle_invited_user(user_id: int, name: str, share: MemeShareDeepLink) -> None:
    inviter_id = share.sharer_user_id
    inviter = await get_user_by_id(inviter_id)
    if not inviter or inviter_id == user_id:
        return
    await update_user(user_id, inviter_id=inviter_id)

    if inviter["blocked_bot_at"] is not None or inviter["type"] == UserType.BLOCKED_BOT:
        await log(
            f"❌ {name} was invited by #{inviter_id}\n"
            f"but his bot access is blocked (type={inviter['type']})"
        )
        return

    tg_user = await get_tg_user_by_id(user_id)
    is_premium = tg_user and tg_user.get("is_premium")
    trx_type = TrxType.USER_INVITER_PREMIUM if is_premium else TrxType.USER_INVITER
    balance = await pay_if_not_paid(inviter_id, trx_type, external_id=str(user_id))
    if balance is not None:
        reward = PAYOUTS[trx_type]
        await send_successfull_invitation_alert(
            inviter_id, name, balance=balance, reward_amount=reward
        )
        await log(f"🤝 #{inviter_id} invited {name}: +{reward} 🍔")


async def handle_shared_meme_reward(bot: Bot, user_id: int, share: MemeShareDeepLink) -> None:
    if user_id == share.sharer_user_id:
        return
    today = datetime.today().date().strftime("%Y-%m-%d")
    await pay_if_not_paid_with_alert(
        bot, share.sharer_user_id, trx_type=TrxType.MEME_SHARED, external_id=today
    )
