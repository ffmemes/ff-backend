import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from telegram import (
    Bot,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden, NetworkError
from telegram.ext import ContextTypes

from src import localizer
from src.config import settings
from src.flows.storage.describe_memes import QueuedMeme, Saved, describe_single_meme
from src.observability.sentry import (
    capture_handled_exception,
    capture_handled_issue,
    sentry_log_extra,
    user_upload_observability_context,
)
from src.recommendations.service import create_user_meme_reaction
from src.stats.meme import calculate_meme_reactions_and_engagement
from src.storage.constants import MemeStatus, MemeType
from src.storage.deduplication.finder import find_duplicate_by_ocr_text
from src.storage.deduplication.resolver import resolve_duplicate
from src.storage.meme_status import set_meme_status
from src.storage.upload import download_meme_content_from_tg, upload_meme_content_to_tg
from src.storage.watermark import add_watermark_to_meme_content
from src.tgbot.handlers.treasury.constants import TrxType
from src.tgbot.handlers.treasury.payments import pay_if_not_paid_with_alert
from src.tgbot.handlers.upload.constants import SUPPORTED_LANGUAGES
from src.tgbot.handlers.upload.service import (
    MEME,
    Meme,
    Upload,
    get_meme_id_by_upload_id,
    get_meme_raw_upload_by_id,
)
from src.tgbot.repo.memes import get_meme_by_id
from src.tgbot.repo.users import get_tg_user_by_id
from src.tgbot.user_info import get_user_info

UPLOADED_MEME_REVIEW_CALLBACK_DATA_REGEXP = r"upload:(\d+):review:([a-z_]+)"
UPLOADED_MEME_REVIEW_APPROVE_ACTION = "approve"


@dataclass(frozen=True, slots=True)
class Rejection:
    button: str
    reason: str
    message_key: str


REJECTIONS = {
    "reject_not_funny": Rejection("❌ Не смешно", "Не смешно", "upload.rejected_not_funny"),
    "reject_wrong_language": Rejection(
        "🌐 Не тот язык", "Не тот язык", "upload.rejected_wrong_language"
    ),
    "reject_duplicate": Rejection("🔁 Баян", "Баян", "upload.rejected_duplicate"),
}

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class UploadAutoReviewDuplicate:
    meme_id: int
    duplicate_of: int
    reason: str


def _failure_tags(failure_kind: str, meme: Meme) -> dict[str, str]:
    return {"ff.module": "user_upload", "ff.failure_kind": failure_kind, "meme.type": meme["type"]}


async def _notify_uploader(
    bot: Bot,
    meme_upload: Upload,
    text: str,
    parse_mode: str | None = ParseMode.HTML,
) -> None:
    try:
        await bot.send_message(
            chat_id=meme_upload["user_id"],
            reply_to_message_id=meme_upload["message_id"],
            text=text,
            parse_mode=parse_mode,
        )
    except Forbidden:
        logging.warning(f"Can't notify uploader #{meme_upload['user_id']}: blocked bot")
    except BadRequest:
        try:
            await bot.send_message(
                chat_id=meme_upload["user_id"],
                text=text,
                parse_mode=parse_mode,
            )
        except Forbidden:
            logging.warning(f"Can't notify uploader #{meme_upload['user_id']}: blocked bot")


async def _get_uploader_lang(user_id: int) -> str | None:
    return (await get_user_info(user_id))["interface_lang"]


async def _auto_like(user_id: int, meme_id: int) -> None:
    await create_user_meme_reaction(
        user_id,
        meme_id,
        "uploaded_meme",
        reaction_id=1,
        reacted_at=datetime.now(UTC).replace(tzinfo=None),
    )


async def _reject_duplicate_upload(
    bot: Bot,
    meme_upload: Upload,
    duplicate: UploadAutoReviewDuplicate,
    uploader_lang: str | None,
) -> None:
    logging.info(
        "Uploaded meme %s is a %s duplicate of %s, auto-rejecting",
        duplicate.meme_id,
        duplicate.reason,
        duplicate.duplicate_of,
    )
    await _auto_like(meme_upload["user_id"], duplicate.duplicate_of)
    await _notify_uploader(
        bot,
        meme_upload,
        localizer.t("upload.rejected_duplicate", uploader_lang),
    )


async def _deduplicate_upload_via_ocr(
    meme: Meme,
) -> tuple[Meme, UploadAutoReviewDuplicate | None]:
    """The uploader waits, so describe the meme now instead of leaving it to the slow cron."""
    if meme["type"] != MemeType.IMAGE:
        return meme, None

    try:
        queued = QueuedMeme(
            meme["id"], meme["telegram_file_id"], meme.get("ocr_result"), meme.get("status")
        )
        outcome = await describe_single_meme(queued, logging.getLogger(__name__))
    except Exception as e:
        logging.warning(f"Inline describe failed for meme {meme['id']}: {e}")
        return meme, None

    if not isinstance(outcome, Saved):
        return meme, None

    found = await get_meme_by_id(meme["id"])
    if not found:
        return meme, None
    refreshed = MEME.validate_python(found)

    ocr_text = str((refreshed.get("ocr_result") or {}).get("text") or "")
    dup_id = await find_duplicate_by_ocr_text(refreshed["id"], ocr_text)
    if dup_id is None:
        return refreshed, None

    resolution = await resolve_duplicate(refreshed["id"], dup_id, reason="upload_ocr_text")
    return refreshed, UploadAutoReviewDuplicate(
        meme_id=refreshed["id"],
        duplicate_of=resolution.original_id,
        reason=resolution.reason,
    )


async def uploaded_meme_auto_review(meme: Meme, meme_upload: Upload, bot: Bot) -> None:
    observability_context = user_upload_observability_context(dict(meme), dict(meme_upload))
    try:
        await _uploaded_meme_auto_review(meme, meme_upload, bot, observability_context)
    except Exception as exc:
        logger.warning(
            "Unhandled user upload auto-review failure",
            exc_info=True,
            extra=sentry_log_extra(
                observability_context,
                phase="auto_review",
                error_type=type(exc).__name__,
            ),
        )
        capture_handled_exception(
            "user_upload.auto_review_unhandled",
            exc,
            level="error",
            user_id=meme_upload["user_id"],
            tags={
                **_failure_tags("auto_review_unhandled", meme),
                "error.type": type(exc).__name__,
            },
            contexts=observability_context,
        )
        raise


async def _uploaded_meme_auto_review(
    meme: Meme,
    meme_upload: Upload,
    bot: Bot,
    observability_context: dict[str, object],
) -> None:
    uploader_lang = await _get_uploader_lang(meme_upload["user_id"])

    async def tell(key: str) -> None:
        await _notify_uploader(bot, meme_upload, localizer.t(key, uploader_lang))

    logging.info(f"Downloading meme {meme['id']} content")
    try:
        image_bytes = await download_meme_content_from_tg(meme["telegram_file_id"])
    except NetworkError as exc:
        if "too big" in str(exc).lower():
            failure_kind, key = "telegram_file_too_big", "upload.file_too_big"
        else:
            failure_kind, key = "telegram_download_failed", "upload.tg_upload_failed"
        logger.warning(
            "User upload could not be downloaded from Telegram",
            exc_info=True,
            extra=sentry_log_extra(
                observability_context,
                phase="download_from_telegram",
                error_type=type(exc).__name__,
                failure_kind=failure_kind,
            ),
        )
        capture_handled_issue(
            "user_upload.telegram_download_failed",
            level="warning",
            user_id=meme_upload["user_id"],
            tags={**_failure_tags(failure_kind, meme), "error.type": type(exc).__name__},
            contexts=observability_context,
            error=exc,
        )
        await set_meme_status(meme["id"], MemeStatus.BROKEN_CONTENT_LINK)
        await tell(key)
        return

    logging.info(f"Adding watermark to meme {meme['id']} content")
    watermarked = add_watermark_to_meme_content(image_bytes, MemeType(meme["type"]))
    if watermarked is None:
        capture_handled_issue(
            "user_upload.watermark_failed",
            level="warning",
            user_id=meme_upload["user_id"],
            tags=_failure_tags("watermark_failed", meme),
            contexts=observability_context,
        )
        await tell("upload.watermark_failed")
        return

    logging.info(f"Uploading watermarked meme {meme['id']} content to Telegram")
    uploaded = await upload_meme_content_to_tg(
        dict(meme),
        watermarked,
        observability_context=observability_context,
    )
    if uploaded is None:
        logger.warning(
            "User upload could not be stored in Telegram",
            extra=sentry_log_extra(
                observability_context,
                phase="upload_to_storage",
            ),
        )
        await tell("upload.tg_upload_failed")
        return

    meme = MEME.validate_python(uploaded)
    duplicate_of = meme.get("duplicate_of")
    if meme.get("status") == MemeStatus.DUPLICATE.value and duplicate_of is not None:
        duplicate = UploadAutoReviewDuplicate(meme["id"], duplicate_of, "telegram_file_id")
        await _reject_duplicate_upload(bot, meme_upload, duplicate, uploader_lang)
        return

    logging.info(f"Updating meme {meme['id']} status to WAITING_REVIEW")
    meme = MEME.validate_python(await set_meme_status(meme["id"], MemeStatus.WAITING_REVIEW))

    meme, ocr_duplicate = await _deduplicate_upload_via_ocr(meme)
    if ocr_duplicate is not None:
        await _reject_duplicate_upload(bot, meme_upload, ocr_duplicate, uploader_lang)
        return

    await send_uploaded_meme_to_manual_review(meme, meme_upload, bot)


def _button(text: str, upload_id: int, action: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=f"upload:{upload_id}:review:{action}")


def review_keyboard(upload_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [_button("✅ Всё ок", upload_id, UPLOADED_MEME_REVIEW_APPROVE_ACTION)],
            [_button(r.button, upload_id, action) for action, r in REJECTIONS.items()],
        ]
    )


async def restore_review_keyboard(message: Message, upload_id: int) -> None:
    try:
        await message.edit_reply_markup(reply_markup=review_keyboard(upload_id))
    except BadRequest as exc:
        if "Message is not modified" not in str(exc):
            raise


async def send_uploaded_meme_to_manual_review(meme: Meme, meme_upload: Upload, bot: Bot) -> None:
    tg_user = await get_tg_user_by_id(meme_upload["user_id"])
    if tg_user is None:
        raise LookupError(f"No tg user #{meme_upload['user_id']}")
    if tg_user.get("username"):
        name = "@" + tg_user["username"]
    else:
        name = " ".join(filter(None, (tg_user["first_name"], tg_user.get("last_name"))))
    language = meme.get("language_code")
    meme_lang = SUPPORTED_LANGUAGES.get(str(language)) or language
    text = f"""
👨‍✈️ REVIEW MEME #{meme["id"]}
<b>Uploaded by</b>: {name} {tg_user["language_code"]}
<b>Meme language</b>: {meme_lang}
    """

    origin = meme_upload["forward_origin"]
    if origin:
        author = origin.get("chat") or origin.get("sender_user") or {}
        if origin["type"] in ("channel", "user") and author.get("username"):
            text += f"\n<b>Forwarded from</b>: @{author['username']}"

    chat_id = str(settings.UPLOADED_MEMES_REVIEW_CHAT_ID)
    if meme["type"] == MemeType.IMAGE:
        await bot.send_photo(
            chat_id=chat_id,
            photo=meme["telegram_file_id"],
            caption=text,
            parse_mode=ParseMode.HTML,
            reply_markup=review_keyboard(meme_upload["id"]),
        )
    elif meme["type"] in (MemeType.VIDEO, MemeType.ANIMATION):
        await bot.send_video(
            chat_id=chat_id,
            video=meme["telegram_file_id"],
            caption=text,
            parse_mode=ParseMode.HTML,
            reply_markup=review_keyboard(meme_upload["id"]),
        )


async def _publish_approved_upload(
    bot: Bot, meme_upload: Upload, reviewer_id: int, meme_id: int
) -> None:
    await _auto_like(meme_upload["user_id"], meme_id)
    await _auto_like(reviewer_id, meme_id)
    stats = asyncio.create_task(calculate_meme_reactions_and_engagement(meme_ids=[meme_id]))
    await pay_if_not_paid_with_alert(
        bot,
        meme_upload["user_id"],
        TrxType.MEME_UPLOADER,
        external_id=str(meme_id),
    )
    uploader_lang = await _get_uploader_lang(meme_upload["user_id"])
    await _notify_uploader(bot, meme_upload, localizer.t("upload.approved", uploader_lang))
    await asyncio.wait([stats])


async def handle_uploaded_meme_review_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    query, reviewer = update.callback_query, update.effective_user
    if query is None or query.data is None or reviewer is None:
        return
    message = query.message
    if not isinstance(message, Message) or str(message.chat_id) != str(
        settings.UPLOADED_MEMES_REVIEW_CHAT_ID
    ):
        await query.answer("This review button belongs to the upload review chat")
        return

    _, raw_upload_id, _, action = query.data.split(":")
    upload_id = int(raw_upload_id)
    rejection = REJECTIONS.get(action)
    if rejection is None and action != UPLOADED_MEME_REVIEW_APPROVE_ACTION:
        await query.answer("Unknown upload review action")
        await restore_review_keyboard(message, upload_id)
        return

    meme_upload = await get_meme_raw_upload_by_id(upload_id)
    if meme_upload["user_id"] == reviewer.id:
        await query.answer("You can't review your own memes")
        await restore_review_keyboard(message, upload_id)
        return

    await query.answer()

    meme_id = await get_meme_id_by_upload_id(upload_id)
    await set_meme_status(meme_id, MemeStatus.REJECTED if rejection else MemeStatus.OK)
    await pay_if_not_paid_with_alert(
        context.bot,
        reviewer.id,
        TrxType.MEME_UPLOAD_REVIEWER,
        external_id=str(meme_id),
    )

    if rejection is None:
        verdict = f"✅ Approved by {reviewer.name}"
    else:
        verdict = f"❌ Rejected by {reviewer.name}: {rejection.reason}"
    try:
        await message.edit_caption(caption=f"{message.caption}\n{verdict}", reply_markup=None)
    except BadRequest as exc:
        if "Message is not modified" not in str(exc):
            raise

    match rejection:
        case None:
            await _publish_approved_upload(context.bot, meme_upload, reviewer.id, meme_id)
        case Rejection(message_key=key):
            uploader_lang = await _get_uploader_lang(meme_upload["user_id"])
            await _notify_uploader(context.bot, meme_upload, localizer.t(key, uploader_lang))
