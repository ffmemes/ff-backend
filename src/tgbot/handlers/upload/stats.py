from telegram import InputMediaPhoto, InputMediaVideo, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from src import localizer
from src.storage.constants import MemeType
from src.tgbot.handlers.upload.service import get_fans_of_user_id, get_uploaded_memes_of_user_id
from src.tgbot.user_info import get_user_info
from src.tgbot.utils import sender_of


def _like_percent(likes: int, dislikes: int) -> int:
    return round(likes * 100.0 / (likes + dislikes)) if likes + dislikes else 0


async def handle_uploaded_memes_stats(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = sender_of(update)
    lang = (await get_user_info(user.id))["interface_lang"]
    memes = await get_uploaded_memes_of_user_id(user.id)
    if not memes:
        text = localizer.t("upload.no_uploads_yet", lang)
        await message.reply_text(text, parse_mode=ParseMode.HTML)
        return

    likes = sum(meme["nlikes"] for meme in memes)
    lines = [
        localizer.t("upload.stats_header", lang).format(
            n_memes=len(memes),
            total_fans=await get_fans_of_user_id(user.id),
            total_views=sum(meme["nmemes_sent"] for meme in memes),
            total_likes=likes,
            total_like_prc=_like_percent(likes, sum(meme["ndislikes"] for meme in memes)),
        )
    ]
    media: list[InputMediaPhoto | InputMediaVideo] = []
    for meme in memes[:5]:
        like_prc = _like_percent(meme["nlikes"], meme["ndislikes"])
        lines.append(f"▪ {meme['nmemes_sent']} - {meme['nlikes']} - {like_prc}%")
        as_media = InputMediaPhoto if meme["type"] == MemeType.IMAGE else InputMediaVideo
        media.append(as_media(meme["telegram_file_id"]))
    lines += ["", localizer.t("upload.stats_footer", lang)]
    await message.reply_media_group(media, caption="\n".join(lines), parse_mode=ParseMode.HTML)
