"""The share button sends the meme itself through inline mode.

The share button (src/tgbot/sharing.py) opens the chat picker with query
`m{meme_id}`. We answer with that one meme by cached file_id and a
"more memes" URL button carrying `s_{sharer}_{meme}`. When the sharer picks
the result, Telegram sends chosen_inline_result (needs BotFather
/setinlinefeedback): the only direct signal that a meme was sent to someone.
"""

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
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
    # meme_id is the requested id, not a resolved duplicate: clicks join the sharer's delivery.
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    t("meme.more_memes_button", lang),
                    url=get_inline_share_link(sharer_id, meme_id),
                )
            ]
        ]
    )
    result_id = str(meme_id)
    file_id = meme["telegram_file_id"]
    meme_type = MemeType(meme["type"])
    if meme_type == MemeType.IMAGE:
        return InlineQueryResultCachedPhoto(result_id, file_id, reply_markup=keyboard)
    if meme_type == MemeType.VIDEO:
        return InlineQueryResultCachedVideo(
            result_id, file_id, INLINE_SHARE_VIDEO_TITLE, reply_markup=keyboard
        )
    return InlineQueryResultCachedGif(result_id, file_id, reply_markup=keyboard)


async def handle_inline_share_query(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    inline_query = update.inline_query
    meme_id = parse_inline_share_query(inline_query.query)
    results = []
    if meme_id is not None:
        try:
            user_info = await get_user_info(inline_query.from_user.id)
        except UserNotFound:
            user_info = None
        meme = await get_shareable_meme_by_id(meme_id) if user_info else None
        if meme:
            results.append(
                build_inline_share_result(
                    meme, meme_id, inline_query.from_user.id, user_info["interface_lang"]
                )
            )

    cache_time = INLINE_SHARE_CACHE_SECONDS if results else 0  # don't pin a transient miss
    await inline_query.answer(results, cache_time=cache_time, is_personal=True)

    if results:
        # Funnel step before "sent": which kind of chat memes go to (private/group/channel).
        sharer_id = inline_query.from_user.id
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
