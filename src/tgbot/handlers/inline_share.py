"""The share button sends the meme itself through inline mode: docs/adr/0020.

chosen_inline_result (BotFather /setinlinefeedback) is the only direct signal of a send.
"""

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResult,
    InlineQueryResultCachedGif,
    InlineQueryResultCachedPhoto,
    InlineQueryResultCachedVideo,
    Update,
)
from telegram.ext import ContextTypes

from src.localizer import t
from src.storage.constants import MemeType
from src.tgbot.exceptions import UserNotFound
from src.tgbot.repo.deep_links import log_user_deep_link
from src.tgbot.repo.memes import get_shareable_meme_by_id
from src.tgbot.sharing import (
    MEME_INLINE_SHARE_PICK_PREFIX,
    MEME_INLINE_SHARE_SENT_PREFIX,
    get_inline_share_link,
    parse_inline_share_query,
)
from src.tgbot.user_info import get_user_info

INLINE_SHARE_CACHE_SECONDS = 300
INLINE_SHARE_VIDEO_TITLE = "Fast Food Memes"


def build_inline_share_result(meme: dict, meme_id: int, sharer_id: int, lang: str | None):
    """`meme_id` is the requested one, not a duplicate's original: clicks join this delivery."""
    button = InlineKeyboardButton(
        t("meme.more_memes_button", lang), url=get_inline_share_link(sharer_id, meme_id)
    )
    keyboard = InlineKeyboardMarkup.from_button(button)
    result_id, file_id = str(meme_id), meme["telegram_file_id"]
    meme_type = MemeType(meme["type"])
    if meme_type == MemeType.VIDEO:
        return InlineQueryResultCachedVideo(
            result_id, file_id, INLINE_SHARE_VIDEO_TITLE, reply_markup=keyboard
        )
    cached = (
        InlineQueryResultCachedPhoto if meme_type == MemeType.IMAGE else InlineQueryResultCachedGif
    )
    return cached(result_id, file_id, reply_markup=keyboard)


async def _inline_share_results(meme_id: int | None, sharer_id: int) -> list[InlineQueryResult]:
    if meme_id is None:
        return []
    try:
        user_info = await get_user_info(sharer_id)
    except UserNotFound:
        return []
    meme = await get_shareable_meme_by_id(meme_id)
    if not meme:
        return []
    return [build_inline_share_result(meme, meme_id, sharer_id, user_info["interface_lang"])]


async def handle_inline_share_query(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    inline_query = update.inline_query
    meme_id = parse_inline_share_query(inline_query.query)
    sharer_id = inline_query.from_user.id
    results = await _inline_share_results(meme_id, sharer_id)

    cache_time = INLINE_SHARE_CACHE_SECONDS if results else 0
    await inline_query.answer(results, cache_time=cache_time, is_personal=True)

    if results:
        await log_user_deep_link(
            sharer_id,
            f"{MEME_INLINE_SHARE_PICK_PREFIX}_{sharer_id}_{meme_id}_{inline_query.chat_type}",
        )


async def handle_inline_share_chosen(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    chosen = update.chosen_inline_result
    if not chosen.result_id.isdigit():
        return
    sharer_id = chosen.from_user.id
    await log_user_deep_link(
        sharer_id, f"{MEME_INLINE_SHARE_SENT_PREFIX}_{sharer_id}_{chosen.result_id}"
    )
