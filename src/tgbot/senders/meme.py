import asyncio
import logging
from collections.abc import Awaitable, Callable
from functools import partial

from telegram import (
    Bot,
    InlineKeyboardMarkup,
    InputMediaAnimation,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden

from src.recommendations.service import create_user_meme_reaction
from src.storage.constants import MemeType
from src.storage.schemas import MemeData
from src.tgbot.bot import bot
from src.tgbot.senders.delivery import prepare_meme_delivery
from src.tgbot.telegram_retry import telegram_call_with_retry
from src.tgbot.user_info import get_user_info, mark_user_blocked

logger = logging.getLogger(__name__)

type InputMedia = InputMediaPhoto | InputMediaVideo | InputMediaAnimation
INPUT_MEDIA: dict[MemeType, type[InputMedia]] = {
    MemeType.IMAGE: InputMediaPhoto,
    MemeType.VIDEO: InputMediaVideo,
    MemeType.ANIMATION: InputMediaAnimation,
}


async def send_meme_to_user(
    bot: Bot,
    user_id: int,
    meme: MemeData,
    reaction_context: str | None = None,
    recommended_by: str | None = None,
    on_accepted: Callable[[Message], Awaitable[None]] | None = None,
    on_sending: Callable[[], Awaitable[None]] | None = None,
) -> Message | None:
    """`recommended_by` replaces the label of the engine.

    A meme that Telegram took is recorded even if this call is cancelled (ADR-0025).
    """
    user_info = await get_user_info(user_id)
    meme.recommended_by = recommended_by or meme.recommended_by
    prepared = prepare_meme_delivery(
        user_id=user_id, meme=meme, user_info=user_info, reaction_context=reaction_context
    )
    meme.caption = prepared.caption
    if on_sending is not None:
        await on_sending()
    sent = await send_new_message_with_meme(bot, user_id, meme, prepared.reply_markup)
    if sent is None:
        return None

    async def record() -> None:
        try:
            if on_accepted is not None:
                await on_accepted(sent)
        finally:
            await create_user_meme_reaction(user_id, meme.id, meme.recommended_by or "direct")

    recording = asyncio.create_task(record())
    try:
        await asyncio.shield(recording)
    except asyncio.CancelledError:
        if on_accepted is not None:
            await asyncio.shield(recording)
        raise
    return sent


def get_input_media(meme: MemeData) -> InputMedia:
    return INPUT_MEDIA[meme.type](
        media=meme.telegram_file_id, caption=meme.caption, parse_mode=ParseMode.HTML
    )


async def send_album_with_memes(user_id: int, memes: list[MemeData]) -> tuple[Message, ...]:
    media = [
        item for item in map(get_input_media, memes) if not isinstance(item, InputMediaAnimation)
    ]
    if len(media) < len(memes):
        raise NotImplementedError("Can't send animation in album")
    return await bot.send_media_group(chat_id=user_id, media=media)


async def send_new_message_with_meme(
    bot: Bot, user_id: int, meme: MemeData, reply_markup: InlineKeyboardMarkup | None = None
) -> Message | None:
    """None when the user has blocked the bot."""
    if meme.type == MemeType.IMAGE:
        send = partial(bot.send_photo, photo=meme.telegram_file_id)
    elif meme.type == MemeType.VIDEO:
        send = partial(bot.send_video, video=meme.telegram_file_id)
    else:
        send = partial(bot.send_animation, animation=meme.telegram_file_id)
    send = partial(send, chat_id=user_id, caption=meme.caption, reply_markup=reply_markup)
    try:
        return await send(parse_mode=ParseMode.HTML)
    except BadRequest as error:
        if "can't parse entities" not in str(error).lower():
            raise
        logger.warning("Meme %s goes to user %s without HTML: %s", meme.id, user_id, error)
    except Forbidden:
        await mark_user_blocked(user_id, source="forbidden_send_meme")
        return None
    return await send(parse_mode=None)


async def edit_last_message_with_meme(
    message: Message, meme: MemeData, reply_markup: InlineKeyboardMarkup | None = None
) -> Message:
    try:
        return await telegram_call_with_retry(
            lambda: message.edit_media(
                media=get_input_media(meme),
                reply_markup=reply_markup,
            ),
            action="edit_media",
        )
    except BadRequest as error:
        if "message is not modified" in str(error).lower():
            return message
        raise
