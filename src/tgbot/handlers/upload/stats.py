from telegram import (
    InputMediaPhoto,
    InputMediaVideo,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from src import localizer
from src.storage.constants import MemeType
from src.tgbot.handlers.upload.service import (
    get_fans_of_user_id,
    get_uploaded_memes_of_user_id,
)
from src.tgbot.user_info import get_user_info


def _like_percent(likes: int, dislikes: int) -> int:
    return round(likes * 100.0 / (likes + dislikes)) if likes + dislikes else 0


async def handle_uploaded_memes_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = update.message, update.effective_user
    if message is None or user is None:
        return
    lang = (await get_user_info(user.id))["interface_lang"]

    memes = await get_uploaded_memes_of_user_id(user.id)
    if not memes:
        await message.reply_text(
            localizer.t("upload.no_uploads_yet", lang),
            parse_mode=ParseMode.HTML,
        )
        return

    total_likes = sum(meme["nlikes"] for meme in memes)
    stats_text = localizer.t("upload.stats_header", lang).format(
        n_memes=len(memes),
        total_fans=await get_fans_of_user_id(user.id),
        total_views=sum(meme["nmemes_sent"] for meme in memes),
        total_likes=total_likes,
        total_like_prc=_like_percent(total_likes, sum(meme["ndislikes"] for meme in memes)),
    )

    latest = memes[:5]
    for meme in latest:
        like_prc = _like_percent(meme["nlikes"], meme["ndislikes"])
        stats_text += f"\n▪ {meme['nmemes_sent']} - {meme['nlikes']} - {like_prc}%"
    stats_text += "\n\n" + localizer.t("upload.stats_footer", lang)

    await message.reply_media_group(
        media=[
            InputMediaPhoto(media=meme["telegram_file_id"])
            if meme["type"] == MemeType.IMAGE
            else InputMediaVideo(media=meme["telegram_file_id"])
            for meme in latest
        ],
        caption=stats_text,
        parse_mode=ParseMode.HTML,
    )
