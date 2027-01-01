import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from html import escape as html_escape

from telegram import Message, Update
from telegram.ext import ContextTypes

from src import localizer
from src.flows.parsers.tg import parse_telegram_source
from src.flows.parsers.vk import parse_vk_source
from src.storage.constants import MemeSourceStatus, MemeSourceType
from src.storage.etl import normalize_telegram_channel_url
from src.storage.moderation import MemeSourceNotFoundError, advance_meme_source
from src.tgbot.handlers.moderator.permissions import get_moderator_user_info
from src.tgbot.logs import log
from src.tgbot.repo.meme_sources import get_meme_source_stats_by_id, get_or_create_meme_source
from src.tgbot.senders.keyboards import (
    meme_source_change_status_keyboard,
    meme_source_language_selection_keyboard,
)
from src.tgbot.senders.utils import send_or_edit
from src.tgbot.utils import press_of

MEME_SOURCE_LINK_REGEXP = (
    r"(?i)(?:https?://)?(?:t\.me|telegram\.me|vk\.com|(?:www\.)?instagram\.com)/[^\s<>()]+"
)
_PLATFORMS = (
    ("t.me/", MemeSourceType.TELEGRAM),
    ("telegram.me/", MemeSourceType.TELEGRAM),
    ("vk.com/", MemeSourceType.VK),
    ("instagram.com/", MemeSourceType.INSTAGRAM),
)
_SOURCE_TYPE_LABELS = {"telegram": "Telegram", "instagram": "Instagram", "vk": "VK"}
_PARSERS: dict[str, Callable[[int, str], Awaitable[object]]] = {
    MemeSourceType.VK: parse_vk_source,
    MemeSourceType.TELEGRAM: parse_telegram_source,
}


def _t(key: str, lang: str | None, **kwargs: object) -> str:
    text = localizer.t(key, lang)
    return text.format(**kwargs) if kwargs else text


@dataclass(frozen=True, slots=True)
class MemeSourceLink:
    url: str
    type: MemeSourceType


def parse_meme_source_link(text: str | None) -> MemeSourceLink | None:
    match = re.search(MEME_SOURCE_LINK_REGEXP, text or "")
    if match is None:
        return None
    url = match[0].rstrip(".,)")
    if url.lower().startswith(tuple(domain for domain, _ in _PLATFORMS)):
        url = f"https://{url}"
    for domain, source_type in _PLATFORMS:
        if domain not in url.lower():
            continue
        if source_type != MemeSourceType.TELEGRAM:
            return MemeSourceLink(url=url.split("?", 1)[0], type=source_type)
        canonical = normalize_telegram_channel_url(url)
        return MemeSourceLink(url=canonical, type=source_type) if canonical else None
    return None


def parse_meme_source_status_callback_data(data: str) -> tuple[int, str]:
    """Buttons of old messages carry the name of the status instead of its value."""
    _prefix, source_id, _action, status = data.split(":", maxsplit=3)
    if status.startswith("MemeSourceStatus."):
        status = MemeSourceStatus[status.removeprefix("MemeSourceStatus.")].value
    return int(source_id), status


def _client_lang(update: Update) -> str:
    return getattr(update.effective_user, "language_code", None) or "ru"


async def _moderator_lang(update: Update, refusal_key: str) -> str | None:
    """Language of the moderator; None after refusing anybody else."""
    user = update.effective_user
    moderator = user and await get_moderator_user_info(user.id)
    if moderator:
        return str(moderator.get("interface_lang") or _client_lang(update))
    refusal = _t(f"moderator.meme_source.{refusal_key}", _client_lang(update))
    if update.callback_query:
        await update.callback_query.answer(refusal)
    elif update.effective_message:
        await update.effective_message.reply_text(refusal)
    return None


async def handle_meme_source_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = update.effective_message, update.effective_user
    lang = await _moderator_lang(update, "only_moderators_manage")
    if message is None or user is None or lang is None:
        return
    link = parse_meme_source_link(message.text)
    if link is None:
        await message.reply_text(_t("moderator.meme_source.unsupported_source", lang))
        return
    meme_source = await get_or_create_meme_source(
        url=link.url, type=link.type, status=MemeSourceStatus.IN_MODERATION, added_by=user.id
    )
    await meme_source_admin_pipeline(meme_source, update, lang)


async def handle_meme_source_language_selection(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query, data, user = press_of(update)
    lang = await _moderator_lang(update, "only_moderators_language")
    if lang is None:
        return
    source_id, language = data.split(":")[1::2]
    try:
        result = await advance_meme_source(
            int(source_id), moderator_id=str(user.id), language_code=language, trigger_parse=False
        )
    except MemeSourceNotFoundError:
        await query.answer(_t("moderator.meme_source.not_found", lang))
        return
    await log(f"ℹ️ MemeSource ${source_id}: set_lang={language} (by {user.id})", context.bot)
    await query.answer(_t("moderator.meme_source.language_updated", lang, language=language))
    await meme_source_admin_pipeline(result["source"], update, lang)


async def handle_meme_source_change_status(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query, data, user = press_of(update)
    lang = await _moderator_lang(update, "only_moderators_status")
    if lang is None:
        return
    try:
        source_id, status = parse_meme_source_status_callback_data(data)
    except (KeyError, ValueError):
        await query.answer(_t("moderator.meme_source.invalid_status_action", lang))
        return
    try:
        result = await advance_meme_source(
            source_id, moderator_id=str(user.id), status=status, trigger_parse=False
        )
    except MemeSourceNotFoundError:
        await query.answer(_t("moderator.meme_source.not_found_by_id", lang, source_id=source_id))
        return
    except ValueError as error:
        await query.answer(str(error)[:180])
        return

    await _report_memes(update, "unsnoozed_memes", result["unsnoozed_count"], source_id, lang)
    await log(f"ℹ️ MemeSource ${source_id}: set_status={status} (by {user.id})", context.bot)
    label = _status_label(status, lang)
    await query.answer(_t("moderator.meme_source.status_updated", lang, status=label))
    meme_source = result["source"]
    await meme_source_admin_pipeline(meme_source, update, lang)
    parse = _PARSERS.get(str(meme_source["type"]))
    if status == MemeSourceStatus.PARSING_ENABLED and parse:
        await parse(source_id, meme_source["url"])
    await _report_memes(update, "snoozed_memes", result["snoozed_count"], source_id, lang)


async def _report_memes(update: Update, key: str, count: int, source_id: int, lang: str) -> None:
    if count and update.effective_chat:
        text = _t(f"moderator.meme_source.{key}", lang, count=count, source_id=source_id)
        await update.effective_chat.send_message(text)


def _html(value: object) -> str:
    return "—" if value is None else html_escape(str(value), quote=False)


def _status_label(status: str, lang: str | None) -> str:
    try:
        return localizer.t(f"moderator.meme_source.status.{status}", lang)
    except KeyError:
        return _html(status)


def _get_meme_source_info(meme_source: dict[str, object], lang: str | None) -> str:
    source_type = str(meme_source["type"])
    return _t(
        "moderator.meme_source.card",
        lang,
        id=_html(meme_source["id"]),
        type=_SOURCE_TYPE_LABELS.get(source_type) or _html(source_type),
        language=_html(meme_source["language_code"]),
        url=_html(meme_source["url"]),
        status=_status_label(str(meme_source["status"]), lang),
        added_by=_html(meme_source["added_by"]),
    )


def _get_meme_source_stats_info(stats: dict[str, int], lang: str | None) -> str:
    columns = {
        "likes": "nlikes",
        "dislikes": "ndislikes",
        "sent_events": "nmemes_sent_events",
        "parsed": "nmemes_parsed",
        "sent": "nmemes_sent",
    }
    counts = {name: f"{stats[column]:,}".replace(",", " ") for name, column in columns.items()}
    days = stats["latest_meme_age"]
    age = _t(f"moderator.meme_source.{'days_short' if days > 0 else 'today'}", lang, days=days)
    return _t("moderator.meme_source.stats", lang, latest_age=age, **counts)


async def meme_source_admin_pipeline(
    meme_source: dict[str, object], update: Update, lang: str | None = None
) -> Message:
    lang = lang or _client_lang(update)
    source_id = int(str(meme_source["id"]))
    text = _get_meme_source_info(meme_source, lang)
    stats = await get_meme_source_stats_by_id(source_id)
    if stats:
        text += "\n\n" + _get_meme_source_stats_info(stats, lang)
    if meme_source["language_code"] is None:
        text += "\n\n" + localizer.t("moderator.meme_source.select_language", lang)
        keyboard = meme_source_language_selection_keyboard(meme_source_id=source_id)
    else:
        status = str(meme_source["status"])
        keyboard = meme_source_change_status_keyboard(source_id, status, lang)
    return await send_or_edit(update, text=text, reply_markup=keyboard)
