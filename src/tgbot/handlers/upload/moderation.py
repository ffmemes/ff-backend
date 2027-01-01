import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.constants import ParseMode
from telegram.error import Forbidden, NetworkError
from telegram.ext import ContextTypes

from src import localizer
from src.config import settings
from src.flows.storage.describe_memes import QueuedMeme, describe_single_meme
from src.observability.sentry import (
    capture_handled_exception,
    capture_handled_issue,
    user_upload_observability_context,
)
from src.recommendations.service import create_user_meme_reaction
from src.stats.meme import calculate_meme_reactions_and_engagement
from src.storage.constants import MemeStatus, MemeType
from src.storage.deduplication import find_duplicate_by_ocr_text, resolve_duplicate
from src.storage.meme_status import set_meme_status
from src.storage.upload import download_meme_content_from_tg, upload_meme_content_to_tg
from src.storage.watermark import add_watermark_to_meme_content
from src.tgbot.handlers.treasury.constants import TrxType
from src.tgbot.handlers.treasury.payments import pay_if_not_paid_with_alert
from src.tgbot.handlers.upload.service import (
    SUPPORTED_LANGUAGES,
    Meme,
    Upload,
    get_meme_id_by_upload_id,
    get_meme_raw_upload_by_id,
)
from src.tgbot.repo.memes import get_meme_by_id
from src.tgbot.repo.users import get_tg_user_by_id
from src.tgbot.user_info import get_user_info
from src.tgbot.utils import ignore_not_modified, press_of

logger = logging.getLogger(__name__)

UPLOADED_MEME_REVIEW_CALLBACK_DATA_REGEXP = r"upload:(\d+):review:([a-z_]+)"


@dataclass(frozen=True, slots=True)
class Decision:
    button: str
    verdict: str
    uploader_text: str
    status: MemeStatus = MemeStatus.REJECTED


_REJECTED = "❌ Rejected by {}: "
DECISIONS = {
    "approve": Decision("✅ Всё ок", "✅ Approved by {}", "upload.approved", MemeStatus.OK),
    "reject_not_funny": Decision(
        "❌ Не смешно", _REJECTED + "Не смешно", "upload.rejected_not_funny"
    ),
    "reject_wrong_language": Decision(
        "🌐 Не тот язык", _REJECTED + "Не тот язык", "upload.rejected_wrong_language"
    ),
    "reject_duplicate": Decision("🔁 Баян", _REJECTED + "Баян", "upload.rejected_duplicate"),
}


@dataclass(frozen=True, slots=True)
class Ready:
    meme: Meme


@dataclass(frozen=True, slots=True)
class Duplicate:
    original_id: int
    uploader_text: str = "upload.rejected_duplicate"


@dataclass(frozen=True, slots=True)
class Failed:
    kind: str
    uploader_text: str
    error: NetworkError | None = None


type AutoReview = Ready | Duplicate | Failed


async def _notify_uploader(bot: Bot, upload: Upload, text: str) -> None:
    try:
        await bot.send_message(
            upload["user_id"],
            text,
            parse_mode=ParseMode.HTML,
            reply_to_message_id=upload["message_id"],
            allow_sending_without_reply=True,
        )
    except Forbidden:
        logger.warning("Can't notify uploader #%s: blocked bot", upload["user_id"])


async def _get_uploader_lang(user_id: int) -> str | None:
    return (await get_user_info(user_id))["interface_lang"]


async def _auto_like(user_id: int, meme_id: int) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    await create_user_meme_reaction(
        user_id, meme_id, "uploaded_meme", reaction_id=1, reacted_at=now
    )


async def uploaded_meme_auto_review(meme: Meme, upload: Upload, bot: Bot) -> None:
    user_id = upload["user_id"]
    context = user_upload_observability_context(dict(meme), dict(upload))
    tags = {"ff.module": "user_upload", "meme.type": meme["type"]}
    try:
        result = await _auto_review(meme, context)
        match result:
            case Ready(meme=ready):
                await send_uploaded_meme_to_manual_review(ready, upload, bot)
                return
            case Duplicate(original_id=original_id):
                await _auto_like(user_id, original_id)
            case Failed(kind=kind, error=error):
                capture_handled_issue(
                    f"user_upload.{kind}",
                    user_id=user_id,
                    tags={**tags, "ff.failure_kind": kind},
                    contexts=context,
                    error=error,
                )
        text = localizer.t(result.uploader_text, await _get_uploader_lang(user_id))
        await _notify_uploader(bot, upload, text)
    except Exception as error:
        capture_handled_exception(
            "user_upload.auto_review_unhandled", error, user_id=user_id, tags=tags, contexts=context
        )
        raise


async def _auto_review(meme: Meme, context: dict[str, object]) -> AutoReview:
    try:
        content = await download_meme_content_from_tg(meme["telegram_file_id"])
    except NetworkError as error:
        await set_meme_status(meme["id"], MemeStatus.BROKEN_CONTENT_LINK)
        if "too big" in str(error).lower():
            return Failed("telegram_file_too_big", "upload.file_too_big", error)
        return Failed("telegram_download_failed", "upload.tg_upload_failed", error)

    watermarked = add_watermark_to_meme_content(content, MemeType(meme["type"]))
    if watermarked is None:
        return Failed("watermark_failed", "upload.watermark_failed")

    stored = await upload_meme_content_to_tg(
        meme["id"], MemeType(meme["type"]), watermarked, observability_context=context
    )
    if stored is None:
        return Failed("storage_failed", "upload.tg_upload_failed")
    if isinstance(original := stored["duplicate_of"], int):
        return Duplicate(original)

    ready: Meme = {**meme, "telegram_file_id": str(stored["telegram_file_id"])}
    await set_meme_status(meme["id"], MemeStatus.WAITING_REVIEW)
    original_id = await _find_original_by_text(ready) if meme["type"] == MemeType.IMAGE else None
    return Ready(ready) if original_id is None else Duplicate(original_id)


async def _find_original_by_text(meme: Meme) -> int | None:
    """The uploader waits, so describe the meme now instead of leaving it to the slow cron."""
    queued = QueuedMeme(meme["id"], meme["telegram_file_id"], None, MemeStatus.WAITING_REVIEW.value)
    try:
        await describe_single_meme(queued, logger)
    except Exception:
        logger.warning("Inline describe failed for meme %s", meme["id"], exc_info=True)
        return None
    described = await get_meme_by_id(meme["id"]) or {}
    text = str((described.get("ocr_result") or {}).get("text") or "")
    found = await find_duplicate_by_ocr_text(meme["id"], text)
    merge = None if found is None else await resolve_duplicate(meme["id"], found)
    return None if merge is None else merge.original_id


def review_keyboard(upload_id: int) -> InlineKeyboardMarkup:
    approve, *reject = [
        InlineKeyboardButton(decision.button, callback_data=f"upload:{upload_id}:review:{action}")
        for action, decision in DECISIONS.items()
    ]
    return InlineKeyboardMarkup([[approve], reject])


async def send_uploaded_meme_to_manual_review(meme: Meme, upload: Upload, bot: Bot) -> None:
    uploader = await get_tg_user_by_id(upload["user_id"])
    if uploader is None:
        raise LookupError(f"No tg user #{upload['user_id']}")
    names = (uploader["first_name"], uploader["last_name"])
    name = f"@{uploader['username']}" if uploader["username"] else " ".join(filter(None, names))
    language = meme["language_code"]
    text = f"""
👨‍✈️ REVIEW MEME #{meme["id"]}
<b>Uploaded by</b>: {name} {uploader["language_code"]}
<b>Meme language</b>: {SUPPORTED_LANGUAGES.get(str(language), language)}
    """
    origin = upload["forward_origin"]
    author = origin and (origin.get("chat") or origin.get("sender_user"))
    if author and author.get("username"):
        text += f"\n<b>Forwarded from</b>: @{author['username']}"

    send = bot.send_photo if meme["type"] == MemeType.IMAGE else bot.send_video
    await send(
        str(settings.UPLOADED_MEMES_REVIEW_CHAT_ID),
        meme["telegram_file_id"],
        caption=text,
        parse_mode=ParseMode.HTML,
        reply_markup=review_keyboard(upload["id"]),
    )


async def handle_uploaded_meme_review_button(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query, data, reviewer = press_of(update)
    message = query.message
    if not isinstance(message, Message) or str(message.chat_id) != str(
        settings.UPLOADED_MEMES_REVIEW_CHAT_ID
    ):
        await query.answer("This review button belongs to the upload review chat")
        return

    raw_upload_id, action = data.split(":")[1::2]
    upload = await get_meme_raw_upload_by_id(int(raw_upload_id))
    decision = DECISIONS.get(action)
    if decision is None or upload["user_id"] == reviewer.id:
        own = "You can't review your own memes"
        await query.answer(own if decision else "Unknown upload review action")
        with ignore_not_modified():
            await message.edit_reply_markup(reply_markup=review_keyboard(upload["id"]))
        return

    await query.answer()
    uploader_id, meme_id = upload["user_id"], await get_meme_id_by_upload_id(upload["id"])
    await set_meme_status(meme_id, decision.status)
    await pay_if_not_paid_with_alert(
        context.bot, reviewer.id, TrxType.MEME_UPLOAD_REVIEWER, external_id=str(meme_id)
    )
    verdict = decision.verdict.format(reviewer.name)
    with ignore_not_modified():
        await message.edit_caption(caption=f"{message.caption or ''}\n{verdict}", reply_markup=None)

    if decision.status is MemeStatus.OK:
        await _auto_like(uploader_id, meme_id)
        await _auto_like(reviewer.id, meme_id)
        await pay_if_not_paid_with_alert(
            context.bot, uploader_id, TrxType.MEME_UPLOADER, external_id=str(meme_id)
        )
        stats = calculate_meme_reactions_and_engagement(meme_ids=[meme_id])
        await asyncio.wait([asyncio.create_task(stats)])
    text = localizer.t(decision.uploader_text, await _get_uploader_lang(uploader_id))
    await _notify_uploader(context.bot, upload, text)
