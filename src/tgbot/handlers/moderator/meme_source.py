import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from html import escape as html_escape

from telegram import Message, Update
from telegram.ext import (
    ContextTypes,
)

from src import localizer
from src.flows.parsers.tg import parse_telegram_source
from src.flows.parsers.vk import parse_vk_source
from src.redis import UserInfo
from src.storage.constants import MemeSourceStatus, MemeSourceType
from src.storage.etl import normalize_telegram_channel_url
from src.storage.moderation import (
    MemeSourceNotFoundError,
    advance_meme_source,
)
from src.tgbot.handlers.moderator.permissions import get_moderator_user_info
from src.tgbot.logs import log
from src.tgbot.repo.meme_sources import get_meme_source_stats_by_id, get_or_create_meme_source
from src.tgbot.senders.keyboards import (
    meme_source_change_status_keyboard,
    meme_source_language_selection_keyboard,
)
from src.tgbot.senders.utils import send_or_edit

MEME_SOURCE_LINK_REGEXP = (
    r"(?i)(?:https?://)?(?:t\.me|telegram\.me|vk\.com|(?:www\.)?instagram\.com)/[^\s<>()]+"
)

_MEME_SOURCE_LINK_RE = re.compile(MEME_SOURCE_LINK_REGEXP)
_PLATFORMS = (
    ("t.me/", MemeSourceType.TELEGRAM),
    ("telegram.me/", MemeSourceType.TELEGRAM),
    ("vk.com/", MemeSourceType.VK),
    ("instagram.com/", MemeSourceType.INSTAGRAM),
)
_SOURCE_TYPE_LABELS: dict[str, str] = {
    MemeSourceType.TELEGRAM: "Telegram",
    MemeSourceType.INSTAGRAM: "Instagram",
    MemeSourceType.VK: "VK",
}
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
    match = _MEME_SOURCE_LINK_RE.search((text or "").strip())
    if match is None:
        return None

    url = match.group(0).rstrip(".,)")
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
    _, meme_source_id, _, raw_status = data.split(":", maxsplit=3)
    if raw_status.startswith("MemeSourceStatus."):
        status_name = raw_status.split(".", maxsplit=1)[1]
        return int(meme_source_id), MemeSourceStatus[status_name].value

    return int(meme_source_id), raw_status


def _get_moderator_lang(update: Update, moderator: UserInfo | None) -> str:
    if moderator and moderator.get("interface_lang"):
        return str(moderator["interface_lang"])
    user = update.effective_user
    return (user and getattr(user, "language_code", None)) or "ru"


async def handle_meme_source_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = update.effective_message, update.effective_user
    if message is None or user is None:
        return
    moderator = await get_moderator_user_info(user.id)
    lang = _get_moderator_lang(update, moderator)
    if moderator is None:
        await message.reply_text(_t("moderator.meme_source.only_moderators_manage", lang))
        return

    link = parse_meme_source_link(message.text)
    if link is None:
        await message.reply_text(_t("moderator.meme_source.unsupported_source", lang))
        return

    meme_source = await get_or_create_meme_source(
        url=link.url,
        type=link.type,
        status=MemeSourceStatus.IN_MODERATION,
        added_by=user.id,
    )

    await meme_source_admin_pipeline(meme_source, update, lang)


async def handle_meme_source_language_selection(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query, user = update.callback_query, update.effective_user
    if query is None or query.data is None or user is None:
        return
    moderator = await get_moderator_user_info(user.id)
    lang = _get_moderator_lang(update, moderator)
    if moderator is None:
        await query.answer(_t("moderator.meme_source.only_moderators_language", lang))
        return

    args = query.data.split(":")
    meme_source_id, lang_code = int(args[1]), args[3]

    try:
        result = await advance_meme_source(
            meme_source_id,
            moderator_id=str(user.id),
            language_code=lang_code,
            trigger_parse=False,
        )
    except MemeSourceNotFoundError:
        await query.answer(_t("moderator.meme_source.not_found", lang))
        return

    await log(
        f"ℹ️ MemeSource ${meme_source_id}: set_lang={lang_code} (by {user.id})",
        context.bot,
    )

    await query.answer(_t("moderator.meme_source.language_updated", lang, language=lang_code))
    await meme_source_admin_pipeline(result["source"], update, lang)


async def handle_meme_source_change_status(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query, user, chat = update.callback_query, update.effective_user, update.effective_chat
    if query is None or query.data is None or user is None or chat is None:
        return
    moderator = await get_moderator_user_info(user.id)
    lang = _get_moderator_lang(update, moderator)
    if moderator is None:
        await query.answer(_t("moderator.meme_source.only_moderators_status", lang))
        return

    try:
        meme_source_id, status = parse_meme_source_status_callback_data(query.data)
    except (IndexError, KeyError, ValueError):
        await query.answer(_t("moderator.meme_source.invalid_status_action", lang))
        return

    try:
        result = await advance_meme_source(
            meme_source_id,
            moderator_id=str(user.id),
            status=status,
            trigger_parse=False,
        )
    except MemeSourceNotFoundError:
        await query.answer(
            _t("moderator.meme_source.not_found_by_id", lang, source_id=meme_source_id)
        )
        return
    except ValueError as e:
        await query.answer(str(e)[:180])
        return

    async def report_memes(key: str, count: int) -> None:
        if count:
            await chat.send_message(_t(key, lang, count=count, source_id=meme_source_id))

    await report_memes("moderator.meme_source.unsnoozed_memes", result["unsnoozed_count"])
    await log(
        f"ℹ️ MemeSource ${meme_source_id}: set_status={status} (by {user.id})",
        context.bot,
    )
    await query.answer(
        _t("moderator.meme_source.status_updated", lang, status=_status_label(status, lang))
    )
    meme_source = result["source"]
    await meme_source_admin_pipeline(meme_source, update, lang)

    parse = _PARSERS.get(str(meme_source["type"]))
    if status == MemeSourceStatus.PARSING_ENABLED and parse:
        await parse(meme_source_id, meme_source["url"])

    await report_memes("moderator.meme_source.snoozed_memes", result["snoozed_count"])


def _html(value: object) -> str:
    return "—" if value is None else html_escape(str(value), quote=False)


def _status_label(status: str, lang: str | None) -> str:
    try:
        return localizer.t(f"moderator.meme_source.status.{status}", lang)
    except KeyError:
        return _html(status)


def _format_int(value: int | None) -> str:
    return "—" if value is None else f"{int(value):,}".replace(",", " ")


def _format_latest_age(days: int | None, lang: str | None) -> str:
    if days is None:
        return "—"
    if days <= 0:
        return localizer.t("moderator.meme_source.today", lang)
    return _t("moderator.meme_source.days_short", lang, days=int(days))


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


def _get_meme_source_stats_info(stats: dict[str, int | None], lang: str | None) -> str:
    return _t(
        "moderator.meme_source.stats",
        lang,
        likes=_format_int(stats["nlikes"]),
        dislikes=_format_int(stats["ndislikes"]),
        sent_events=_format_int(stats["nmemes_sent_events"]),
        parsed=_format_int(stats["nmemes_parsed"]),
        sent=_format_int(stats["nmemes_sent"]),
        latest_age=_format_latest_age(stats["latest_meme_age"], lang),
    )


async def meme_source_admin_pipeline(
    meme_source: dict[str, object],
    update: Update,
    lang: str | None = None,
) -> Message:
    if lang is None:
        lang = _get_moderator_lang(update, None)

    source_id = int(str(meme_source["id"]))
    text = _get_meme_source_info(meme_source, lang)
    stats = await get_meme_source_stats_by_id(source_id)
    if stats:
        text += "\n\n" + _get_meme_source_stats_info(stats, lang)

    if meme_source["language_code"] is None:
        return await send_or_edit(
            update,
            text=f"{text}\n\n{localizer.t('moderator.meme_source.select_language', lang)}",
            reply_markup=meme_source_language_selection_keyboard(meme_source_id=source_id),
        )

    return await send_or_edit(
        update,
        text=text,
        reply_markup=meme_source_change_status_keyboard(
            source_id,
            str(meme_source["status"]),
            lang,
        ),
    )
