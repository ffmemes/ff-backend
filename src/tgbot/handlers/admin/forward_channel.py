import asyncio
import logging
import random
from html import escape

from telegram import Message, Update
from telegram.constants import MessageEntityType
from telegram.error import BadRequest, Forbidden, RetryAfter
from telegram.ext import (
    ContextTypes,
)

from src.broadcasts.service import get_users_to_broadcast_from_tgchannelru
from src.storage.schemas import MemeData
from src.tgbot.constants import TELEGRAM_CHANNEL_RU_CHAT_ID, UserType
from src.tgbot.logs import log
from src.tgbot.repo.memes import get_meme_by_id
from src.tgbot.user_info import get_user_info, mark_user_blocked
from src.tgbot.utils import check_if_user_chat_member


async def forward_message_to_user(
    message: Message,
    user_id: int,
) -> bool:
    try:
        await message.forward(user_id)
        return True
    except (BadRequest, Forbidden):
        logging.info(
            f"❌ Failed to forward: {user_id} blocked the bot",
        )
        await mark_user_blocked(user_id, source="forbidden_forward_channel")
        return False
    except RetryAfter as e:
        logging.info(
            f"❌ Failed to forward: RetryAfter: {e.retry_after}",
        )
        await asyncio.sleep(e.retry_after + 1)
        return await forward_message_to_user(message, user_id)
    except Exception as e:
        logging.warning(
            f"❌ Failed to forward to user_id: {e}",
        )
        return False


async def handle_forwarded_from_tgchannelru(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Forward a channel post to ru users who neither follow the channel nor saw its meme."""
    message, admin = update.message, update.effective_user
    if message is None or admin is None:
        return
    if (await get_user_info(admin.id))["type"] != UserType.ADMIN:
        return

    urls = [ce.url for ce in message.caption_entities if ce.type == MessageEntityType.TEXT_LINK]
    meme_id, subject = None, "post"
    if len(urls) == 1:
        raw_id = str(urls[0]).replace("https://t.me/ffmemesbot?start=sc_", "").split("_")[0]
        if not raw_id.isdigit():
            await message.reply_text(
                f"Can't parse meme_id from caption: {escape(message.to_json())}"
            )
            return
        meme_data = await get_meme_by_id(int(raw_id))
        if not meme_data:
            await message.reply_text(f"Meme not found by id: {int(raw_id)}")
            return
        meme_id = MemeData(**meme_data).id
        subject = f"meme_id={meme_id}"

    users = await get_users_to_broadcast_from_tgchannelru(meme_id)
    await message.reply_text(f"Forwarding {subject} to {len(users)}")
    await log(f"Forwarding {subject} to {len(users)}", context.bot)

    users_received = 0
    random.shuffle(users)
    for user_id in users:
        if_user_in_channel = await check_if_user_chat_member(
            context.bot,
            user_id,
            TELEGRAM_CHANNEL_RU_CHAT_ID,
        )
        if if_user_in_channel:
            continue

        if await forward_message_to_user(message, user_id):
            users_received += 1
            if users_received % 100 == 0:
                await log(f"⏳ {users_received} users received forward")

        await asyncio.sleep(0.5)

    await log(f"✅ {users_received} users received forward", context.bot)
