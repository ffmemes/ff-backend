from dataclasses import dataclass
from html import escape

from telegram import InlineKeyboardMarkup

from src.redis import UserInfo
from src.storage.schemas import MemeData
from src.tgbot.constants import UserType
from src.tgbot.senders.keyboards import meme_reaction_keyboard
from src.tgbot.senders.utils import get_random_emoji
from src.tgbot.sharing import get_meme_share_button_text, get_meme_share_link


@dataclass(frozen=True, slots=True)
class PreparedMemeDelivery:
    caption: str
    reply_markup: InlineKeyboardMarkup


def prepare_meme_delivery(
    *, user_id: int, meme: MemeData, user_info: UserInfo, reaction_context: str | None = None
) -> PreparedMemeDelivery:
    """The one place that decides what a meme looks like in a private chat."""
    lang = user_info["interface_lang"]
    reply_markup = meme_reaction_keyboard(
        meme.id, user_id, get_meme_share_button_text(lang), lang, reaction_context
    )
    caption = escape(meme.caption, quote=False) if meme.caption else ""
    link = get_meme_share_link(user_id, meme.id)
    caption += f'\n\n{get_random_emoji()} <i><a href="{link}">Fast Food Memes</a></i>'
    if UserType(user_info["type"]).is_moderator:
        caption += f" #{meme.id}"
    return PreparedMemeDelivery(caption, reply_markup)
