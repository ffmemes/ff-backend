import asyncio
import logging
from dataclasses import dataclass

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
    User,
)
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from src import localizer
from src.recommendations.meme_queue import check_queue
from src.redis import UserInfo
from src.tgbot.constants import UserType
from src.tgbot.exceptions import UserNotFound
from src.tgbot.handlers.upload.constants import SUPPORTED_LANGUAGES
from src.tgbot.handlers.upload.forwarded_meme import (
    extract_meme_id_from_message,
    format_age,
    was_forwarded_from_bot,
)
from src.tgbot.handlers.upload.moderation import uploaded_meme_auto_review
from src.tgbot.handlers.upload.service import (
    count_24h_uploaded_not_approved_memes,
    create_meme_from_meme_raw_upload,
    create_meme_raw_upload,
    get_user_upload_ban_status,
    set_upload_language,
)
from src.tgbot.logs import log
from src.tgbot.repo.meme_sources import get_meme_source_by_id, get_meme_source_stats_by_id
from src.tgbot.repo.memes import get_meme_by_id, get_meme_stats
from src.tgbot.senders.next_message import next_message
from src.tgbot.user_info import get_user_info
from src.tgbot.utils import (
    check_if_user_follows_related_channel,
    get_related_channel_link,
    safe_answer_callback_query,
)

RULES_ACCEPTED_CALLBACK_DATA_REGEXP = r"upload:(\d+):rules:accepted"
LANGUAGE_SELECTED_CALLBACK_DATA_REGEXP = r"upload:(\d+):lang:(\w+)"
LANGUAGE_SELECTED_OTHER_CALLBACK_DATA_REGEXP = r"upload:(\d+):lang:other"

UPLOAD_BAN_INVITES_TO_UNLOCK = 20
UPLOAD_MIN_MEMES_SEEN = 10
UPLOAD_DAILY_LIMIT = 5

logger = logging.getLogger(__name__)


def get_upload_banned_message(invited_users: int) -> str:
    remaining_invites = max(0, UPLOAD_BAN_INVITES_TO_UNLOCK - invited_users)
    return f"""ты часто нарушал правила загрузки мемов,
поэтому мы запретили тебе загружать новые мемы

чтобы разблокировать доступ, отправляй мемы друзьям и пригласи 20 новых человек в бота.

Осталось пригласить: {remaining_invites}."""


async def _forwarded_meme_report(meme_id: int) -> str:
    meme = await get_meme_by_id(meme_id)
    if not meme:
        return f"Не нашёл информацию по мему #{meme_id}."

    source = await get_meme_source_by_id(meme["meme_source_id"])
    if not source:
        return f"Источник мема #{meme_id} не найден."

    stats = await get_meme_stats(meme_id) or {}
    source_stats = await get_meme_source_stats_by_id(source["id"]) or {}
    sent = source_stats.get("nmemes_sent", 0)
    parsed = source_stats.get("nmemes_parsed", 0)
    lines = [
        f"#{meme_id}",
        f"{stats.get('nlikes', 0)} 👍 {stats.get('ndislikes', 0)} 👎  "
        f"{stats.get('nmemes_sent', 0)} 👁️",
    ]
    if meme["published_at"]:
        lines.append(f"added {format_age(meme['published_at'])} ago")
    lines += [
        "",
        f"source: {source['url'] or '—'}",
        f"{source_stats.get('nlikes', 0)} 👍 {source_stats.get('ndislikes', 0)} 👎",
        f"{source_stats.get('nmemes_sent_events', 0)} 👁️ / {sent} memes "
        f"({int(sent / parsed * 100) if parsed else 0}% valid)",
    ]
    return "\n".join(lines)


def _language_keyboard(upload_id: int) -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(label, callback_data=f"upload:{upload_id}:lang:{lang}")
        for lang, label in SUPPORTED_LANGUAGES.items()
    ]
    other = InlineKeyboardButton("Other language", callback_data=f"upload:{upload_id}:lang:other")
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    return InlineKeyboardMarkup([*rows, [other]])


async def _reply_with_rules(message: Message, lang: str | None, upload_id: int) -> None:
    caption = localizer.t("upload.rules", lang)
    button = InlineKeyboardButton(
        localizer.t("upload.rules_accept_button", lang),
        callback_data=f"upload:{upload_id}:rules:accepted",
    )
    markup = InlineKeyboardMarkup([[button]])
    if message.photo:
        await message.reply_photo(
            photo=message.photo[-1].file_id,
            caption=caption,
            parse_mode=ParseMode.HTML,
            reply_markup=markup,
        )
    elif message.video:
        await message.reply_video(
            video=message.video,
            caption=caption,
            parse_mode=ParseMode.HTML,
            reply_markup=markup,
        )
    elif message.animation:
        await message.reply_animation(
            animation=message.animation,
            caption=caption,
            parse_mode=ParseMode.HTML,
            reply_markup=markup,
        )


@dataclass(frozen=True, slots=True)
class Refusal:
    text: str
    then_feed: bool


async def _upload_refusal(user_id: int, user: UserInfo) -> Refusal | None:
    ban = await get_user_upload_ban_status(user_id)
    banned = ban is not None and ban["type"] == UserType.UPLOAD_BANNED.value
    if ban is not None and banned and ban["invited_users"] < UPLOAD_BAN_INVITES_TO_UNLOCK:
        return Refusal(get_upload_banned_message(ban["invited_users"]), then_feed=False)
    if UserType(user["type"]).is_moderator:
        return None

    lang = user["interface_lang"]
    if user["nmemes_sent"] < UPLOAD_MIN_MEMES_SEEN:
        return Refusal(localizer.t("upload.watch_memes_to_unblock_upload", lang), then_feed=True)
    if await count_24h_uploaded_not_approved_memes(user_id) >= UPLOAD_DAILY_LIMIT:
        return Refusal(localizer.t("upload.rate_limit_exceeded", lang), then_feed=False)
    return None


async def handle_message_with_meme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message:
        return

    if was_forwarded_from_bot(message, context.bot.id):
        meme_id = extract_meme_id_from_message(message)
        if meme_id is not None:
            await message.reply_text(
                await _forwarded_meme_report(meme_id),
                disable_web_page_preview=True,
                reply_to_message_id=message.message_id,
                allow_sending_without_reply=True,
            )
            return

    if update.effective_chat and update.effective_chat.type != ChatType.PRIVATE:
        return
    if update.effective_user is None:
        return
    user_id = update.effective_user.id

    from src.tgbot.handlers.start import handle_start  # avoid import cycle

    try:
        user = await get_user_info(user_id)
    except UserNotFound:
        await handle_start(update, context)
        return

    refusal = await _upload_refusal(user_id, user)
    if refusal:
        await message.reply_text(refusal.text)
        if refusal.then_feed:
            await handle_start(update, context)
        return
    lang = user["interface_lang"]

    meme_upload = await create_meme_raw_upload(message)

    if not await check_if_user_follows_related_channel(context.bot, user_id, lang):
        link = get_related_channel_link(lang)
        await message.reply_text(
            localizer.t("upload.follow_channel_required", lang).format(link=link)
        )
        return

    await _reply_with_rules(message, lang, meme_upload["id"])


@dataclass(frozen=True, slots=True)
class UploadPress:
    data: str
    message: Message
    user: User
    lang: str | None


async def _answer_upload_press(update: Update) -> UploadPress | None:
    query, user = update.callback_query, update.effective_user
    if query is None or user is None:
        return None
    await safe_answer_callback_query(query)
    lang = (await get_user_info(user.id))["interface_lang"]
    if query.data is None or not isinstance(query.message, Message):
        return None
    return UploadPress(query.data, query.message, user, lang)


async def handle_rules_accepted_callback(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    press = await _answer_upload_press(update)
    if press is None:
        return
    await _edit_upload_callback_caption(
        press.message,
        localizer.t("upload.select_language", press.lang),
        _language_keyboard(int(press.data.split(":")[1])),
    )


async def handle_meme_upload_lang_other(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    query, user = update.callback_query, update.effective_user
    if query is None or user is None:
        return
    await safe_answer_callback_query(query)
    lang = (await get_user_info(user.id))["interface_lang"]
    await user.send_message(localizer.t("upload.we_can_add_language_you_need", lang))


async def handle_meme_upload_lang_selected(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    press = await _answer_upload_press(update)
    if press is None:
        return
    user = press.user
    _, upload_id, _, meme_lang = press.data.split(":")

    meme_upload = await set_upload_language(int(upload_id), meme_lang)
    meme = await create_meme_from_meme_raw_upload(meme_upload)

    await log(f"""📥 Meme {meme["id"]} uploaded by #{user.id}""", context.bot)

    await _edit_upload_callback_caption(
        press.message, localizer.t("upload.submitted", press.lang), None
    )

    asyncio.create_task(uploaded_meme_auto_review(meme, meme_upload, context.bot))
    await check_queue(user.id)
    await asyncio.sleep(5)
    await next_message(context.bot, user.id, update)


async def _edit_upload_callback_caption(
    message: Message, caption: str, reply_markup: InlineKeyboardMarkup | None
) -> None:
    try:
        await message.edit_caption(caption, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
    except BadRequest as error:
        if "message is not modified" not in str(error).lower():
            raise
        logger.info("Upload callback caption already matched the requested state")
