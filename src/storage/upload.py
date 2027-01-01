import asyncio
import logging
from datetime import timedelta

import httpx
from telegram import Animation, Document, PhotoSize, Video
from telegram.error import BadRequest, RetryAfter, TimedOut

from src.config import settings
from src.observability.sentry import capture_telegram_storage_upload_failure
from src.storage.constants import MemeStatus, MemeType
from src.storage.deduplication import dhash, find_duplicate_by_file_id
from src.storage.meme_status import set_meme_status
from src.storage.parsers.base import USER_AGENT
from src.tgbot.bot import bot

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
SECONDS_BETWEEN_ATTEMPTS = 3
DEAD_LINK_STATUSES = (400, 403, 404, 500)

type StoredMedia = PhotoSize | Video | Animation | Document


async def download_meme_content_file(url: str) -> bytes | None:
    """None when the link is dead or too slow; another failure is raised and tried again later."""
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        try:
            response = await client.get(url, headers={"User-Agent": USER_AGENT})
        except (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.ConnectError):
            return None
    if response.status_code in DEAD_LINK_STATUSES:
        return None
    response.raise_for_status()
    return response.content or None


async def download_meme_content_from_tg(file_id: str) -> bytes:
    file = await bot.get_file(file_id)
    return bytes(await file.download_as_bytearray())


async def _image_hash(content: bytes, media: StoredMedia) -> int | None:
    """Hash the picture or the video thumbnail; a failure must not break the upload."""
    try:
        if isinstance(media, PhotoSize):
            return dhash(content)
        if media.thumbnail:
            return dhash(await download_meme_content_from_tg(media.thumbnail.file_id))
    except Exception:
        logger.warning("image_hash failed for file %s", media.file_id, exc_info=True)
    return None


async def _send_to_storage(meme_type: MemeType, content: bytes) -> StoredMedia | None:
    chat_id = str(settings.MEME_STORAGE_TELEGRAM_CHAT_ID)
    try:
        match meme_type:
            case MemeType.IMAGE:
                return (await bot.send_photo(chat_id=chat_id, photo=content)).photo[-1]
            case MemeType.VIDEO:
                return (await bot.send_video(chat_id=chat_id, video=content)).video
            case MemeType.ANIMATION:
                message = await bot.send_animation(
                    chat_id=chat_id, animation=content, filename="animation.mp4"
                )
                return message.animation or message.video or message.document
    except TimedOut:
        return None


async def _store(meme_id: int, meme_type: MemeType, content: bytes) -> dict[str, object] | None:
    media = await _send_to_storage(meme_type, content)
    if media is None:
        return None
    file_id = media.file_id
    image_hash = await _image_hash(content, media)
    duplicate_of = await find_duplicate_by_file_id(meme_id, file_id)
    status, link = MemeStatus.CREATED, {}
    if duplicate_of is not None:
        status, link = MemeStatus.DUPLICATE, {"duplicate_of": duplicate_of}
    return await set_meme_status(
        meme_id, status, telegram_file_id=file_id, image_hash=image_hash, **link
    )


async def upload_meme_content_to_tg(
    meme_id: int,
    meme_type: MemeType,
    content: bytes,
    *,
    observability_context: dict[str, object] | None = None,
) -> dict[str, object] | None:
    """Store the file in Telegram and return the meme row; None means the meme is now broken."""
    rejected = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        pause = SECONDS_BETWEEN_ATTEMPTS
        try:
            stored = await _store(meme_id, meme_type, content)
            if stored is not None:
                return stored
        except RetryAfter as error:
            logger.warning("Meme %s, attempt %s: %s", meme_id, attempt, error)
            asked = error.retry_after
            pause += int(asked.total_seconds() if isinstance(asked, timedelta) else asked)
        except BadRequest as error:
            rejected = error
            break
        await asyncio.sleep(pause)

    logger.warning("Meme %s is not stored after %s attempts: %s", meme_id, attempt, rejected)
    capture_telegram_storage_upload_failure(
        {"id": meme_id, "type": meme_type},
        reason="bad_request" if rejected else "retry_exhausted",
        attempt=attempt if rejected else None,
        max_attempts=MAX_ATTEMPTS,
        content_size=len(content),
        error=rejected,
        observability_context=observability_context,
    )
    await set_meme_status(meme_id, MemeStatus.BROKEN_CONTENT_LINK)
    return None
