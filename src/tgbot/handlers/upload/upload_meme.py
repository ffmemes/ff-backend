import asyncio
from collections import defaultdict
from datetime import UTC, datetime
from functools import partial

from telegram import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
    User,
)
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from src import localizer
from src.recommendations.meme_queue import check_queue
from src.tgbot.constants import UserType
from src.tgbot.exceptions import UserNotFound
from src.tgbot.handlers.start import handle_start
from src.tgbot.handlers.upload.moderation import uploaded_meme_auto_review
from src.tgbot.handlers.upload.service import (
    SUPPORTED_LANGUAGES,
    count_24h_uploaded_not_approved_memes,
    create_meme_from_meme_raw_upload,
    create_meme_raw_upload,
    get_invites_of_upload_banned,
    set_upload_language,
)
from src.tgbot.logs import log
from src.tgbot.repo.meme_sources import get_meme_source_by_id, get_meme_source_stats_by_id
from src.tgbot.repo.memes import get_meme_by_id, get_meme_stats
from src.tgbot.senders.next_message import next_message
from src.tgbot.sharing import find_linked_meme_id
from src.tgbot.user_info import get_user_info
from src.tgbot.utils import (
    check_if_user_chat_member,
    get_related_channel,
    ignore_not_modified,
    press_of,
    safe_answer_callback_query,
    sender_of,
)

RULES_ACCEPTED_CALLBACK_DATA_REGEXP = r"upload:(\d+):rules:accepted"
LANGUAGE_SELECTED_CALLBACK_DATA_REGEXP = r"upload:(\d+):lang:(\w+)"
LANGUAGE_SELECTED_OTHER_CALLBACK_DATA_REGEXP = r"upload:(\d+):lang:other"

UPLOAD_BAN_INVITES_TO_UNLOCK = 20
UPLOAD_MIN_MEMES_SEEN = 10
UPLOAD_DAILY_LIMIT = 5


def get_upload_banned_message(invited_users: int) -> str:
    return f"""ты часто нарушал правила загрузки мемов,
поэтому мы запретили тебе загружать новые мемы

чтобы разблокировать доступ, отправляй мемы друзьям и пригласи 20 новых человек в бота.

Осталось пригласить: {UPLOAD_BAN_INVITES_TO_UNLOCK - invited_users}."""


def was_forwarded_from_bot(message: Message, bot_id: int) -> bool:
    sender = getattr(message.forward_origin, "sender_user", None)
    return sender is not None and sender.id == bot_id


def format_age(published_at: datetime, now: datetime) -> str:
    delta = abs(now - published_at)
    hours, remainder = divmod(delta.seconds, 3600)
    units = ((delta.days, "d"), (hours, "h"), (remainder // 60, "m"))
    return " ".join([f"{value}{unit}" for value, unit in units if value][:2]) or "< 1m"


async def _forwarded_meme_report(meme_id: int) -> str:
    meme = await get_meme_by_id(meme_id)
    if meme is None:
        return f"Не нашёл информацию по мему #{meme_id}."
    source = await get_meme_source_by_id(meme["meme_source_id"]) or {}
    stats = defaultdict(int, await get_meme_stats(meme_id) or {})
    of_source = defaultdict(int, await get_meme_source_stats_by_id(source["id"]) or {})
    sent, parsed = of_source["nmemes_sent"], of_source["nmemes_parsed"]
    valid = int(sent / parsed * 100) if parsed else 0
    age = format_age(meme["published_at"], datetime.now(UTC).replace(tzinfo=None))
    return f"""#{meme_id}
{stats["nlikes"]} 👍 {stats["ndislikes"]} 👎  {stats["nmemes_sent"]} 👁️
added {age} ago

source: {source["url"]}
{of_source["nlikes"]} 👍 {of_source["ndislikes"]} 👎
{of_source["nmemes_sent_events"]} 👁️ / {sent} memes ({valid}% valid)"""


async def _reply_with_rules(message: Message, lang: str | None, upload_id: int) -> None:
    button = InlineKeyboardButton(
        localizer.t("upload.rules_accept_button", lang),
        callback_data=f"upload:{upload_id}:rules:accepted",
    )
    if message.photo:
        send = partial(message.reply_photo, message.photo[-1].file_id)
    elif message.video:
        send = partial(message.reply_video, message.video)
    else:
        assert message.animation is not None
        send = partial(message.reply_animation, message.animation)
    await send(
        caption=localizer.t("upload.rules", lang),
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup.from_button(button),
    )


async def handle_message_with_meme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """An edited picture has no `update.message`: the first version is already handled."""
    if update.message is None:
        return
    message, tg_user = sender_of(update)

    if was_forwarded_from_bot(message, context.bot.id) and (
        meme_id := find_linked_meme_id(message)
    ):
        await message.reply_text(
            await _forwarded_meme_report(meme_id),
            disable_web_page_preview=True,
            reply_to_message_id=message.message_id,
            allow_sending_without_reply=True,
        )
        return

    try:
        user = await get_user_info(tg_user.id)
    except UserNotFound:
        await handle_start(update, context)
        return
    lang = user["interface_lang"]

    invites = await get_invites_of_upload_banned(tg_user.id)
    if invites is not None and invites < UPLOAD_BAN_INVITES_TO_UNLOCK:
        await message.reply_text(get_upload_banned_message(invites))
        return
    if not UserType(user["type"]).is_moderator:
        if user["nmemes_sent"] < UPLOAD_MIN_MEMES_SEEN:
            await message.reply_text(localizer.t("upload.watch_memes_to_unblock_upload", lang))
            await handle_start(update, context)
            return
        if await count_24h_uploaded_not_approved_memes(tg_user.id) >= UPLOAD_DAILY_LIMIT:
            await message.reply_text(localizer.t("upload.rate_limit_exceeded", lang))
            return

    upload = await create_meme_raw_upload(message)
    channel_id, link = get_related_channel(lang)
    if await check_if_user_chat_member(context.bot, tg_user.id, channel_id):
        await _reply_with_rules(message, lang, upload["id"])
    else:
        text = localizer.t("upload.follow_channel_required", lang).format(link=link)
        await message.reply_text(text)


async def _answer_press(update: Update) -> tuple[CallbackQuery, list[str], User, str | None]:
    query, data, user = press_of(update)
    await safe_answer_callback_query(query)
    return query, data.split(":"), user, (await get_user_info(user.id))["interface_lang"]


async def handle_rules_accepted_callback(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    query, (_prefix, upload_id, *_rest), _user, lang = await _answer_press(update)
    buttons = [
        InlineKeyboardButton(label, callback_data=f"upload:{upload_id}:lang:{code}")
        for code, label in SUPPORTED_LANGUAGES.items()
    ]
    other = InlineKeyboardButton("Other language", callback_data=f"upload:{upload_id}:lang:other")
    keyboard = InlineKeyboardMarkup([buttons[:2], buttons[2:4], buttons[4:], [other]])
    if isinstance(query.message, Message):
        with ignore_not_modified():
            await query.message.edit_caption(
                localizer.t("upload.select_language", lang),
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML,
            )


async def handle_meme_upload_lang_other(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    _query, _parts, user, lang = await _answer_press(update)
    await user.send_message(localizer.t("upload.we_can_add_language_you_need", lang))


async def handle_meme_upload_lang_selected(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query, (_prefix, upload_id, _lang, meme_lang), user, lang = await _answer_press(update)
    if not isinstance(query.message, Message):
        return
    meme_upload = await set_upload_language(int(upload_id), meme_lang)
    meme = await create_meme_from_meme_raw_upload(meme_upload)
    await log(f"📥 Meme {meme['id']} uploaded by #{user.id}", context.bot)
    with ignore_not_modified():
        text = localizer.t("upload.submitted", lang)
        await query.message.edit_caption(text, parse_mode=ParseMode.HTML)

    asyncio.create_task(uploaded_meme_auto_review(meme, meme_upload, context.bot))
    await check_queue(user.id)
    await asyncio.sleep(5)
    await next_message(context.bot, user.id, update)
