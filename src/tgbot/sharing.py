import re
from dataclasses import dataclass
from urllib.parse import urlencode

from telegram import InlineKeyboardButton, Message, SwitchInlineQueryChosenChat
from telegram.constants import MessageEntityType

from src import localizer
from src.config import settings

MEME_REACTION_CONTEXT_ONBOARD = "onboard"
MEME_INLINE_SHARE_SENT_PREFIX = "sent"
MEME_INLINE_SHARE_PICK_PREFIX = "pick"

_SHARE_DEEP_LINK_RE = re.compile(r"^(?:m|s)_(?P<sharer_user_id>\d+)_(?P<meme_id>\d+)$")
_MEME_LINK_RE = re.compile(r"t\.me/ffmemesbot\?start=(?:m|s)_\d+_(\d+)", re.IGNORECASE)
_INLINE_SHARE_QUERY_RE = re.compile(r"^m(?P<meme_id>\d+)$")


@dataclass(frozen=True, slots=True)
class MemeShareDeepLink:
    sharer_user_id: int
    meme_id: int


def parse_meme_share_deep_link(deep_link: str | None) -> MemeShareDeepLink | None:
    match = _SHARE_DEEP_LINK_RE.match(deep_link or "")
    if match is None:
        return None
    return MemeShareDeepLink(int(match["sharer_user_id"]), int(match["meme_id"]))


def find_linked_meme_id(msg: Message) -> int | None:
    """Bot-sent memes carry the deep link in a TEXT_LINK entity, not in the caption text."""
    entities = msg.caption_entities or msg.entities or ()
    links = [e.url for e in entities if e.type == MessageEntityType.TEXT_LINK and e.url]
    match = _MEME_LINK_RE.search("\n".join([*links, msg.text or msg.caption or ""]))
    return int(match[1]) if match else None


def get_meme_share_link(user_id: int, meme_id: int) -> str:
    return f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start=m_{user_id}_{meme_id}"


def get_meme_share_button_text(interface_lang: str | None) -> str:
    return localizer.t("meme.share_button", interface_lang)


def get_meme_share_url(user_id: int, meme_id: int, interface_lang: str | None) -> str:
    text = localizer.t("meme.share_text", interface_lang)
    params = urlencode({"url": get_meme_share_link(user_id, meme_id), "text": text})
    return f"https://t.me/share/url?{params}"


def get_inline_share_link(user_id: int, meme_id: int) -> str:
    """Clicks from inline-sent memes carry "s_", URL shares keep "m_"."""
    return f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start=s_{user_id}_{meme_id}"


def get_inline_share_query(meme_id: int) -> str:
    return f"m{meme_id}"


def parse_inline_share_query(query: str | None) -> int | None:
    match = _INLINE_SHARE_QUERY_RE.match((query or "").strip())
    return int(match["meme_id"]) if match else None


def build_meme_share_button(
    *,
    meme_id: int,
    user_id: int,
    text: str,
    interface_lang: str | None,
    style: str | None = None,
) -> InlineKeyboardButton:
    if settings.INLINE_SHARE_ENABLED:
        chosen_chat = SwitchInlineQueryChosenChat(
            query=get_inline_share_query(meme_id),
            allow_user_chats=True,
            allow_group_chats=True,
            allow_channel_chats=True,
        )
        return InlineKeyboardButton(text, switch_inline_query_chosen_chat=chosen_chat, style=style)
    return InlineKeyboardButton(
        text, url=get_meme_share_url(user_id, meme_id, interface_lang), style=style
    )
