from datetime import UTC, datetime
from typing import NotRequired, TypedDict

from pydantic import TypeAdapter
from sqlalchemy import ColumnElement, Executable, Select, func, select, text
from sqlalchemy.dialects.postgresql import insert
from telegram import Message

from src.database import (
    execute,
    fetch_all_as,
    fetch_one,
    meme,
    meme_raw_upload,
    meme_source,
)
from src.storage.constants import MemeSourceType, MemeStatus, MemeType
from src.tgbot.constants import UserType
from src.tgbot.repo.meme_sources import get_or_create_meme_source

SUPPORTED_LANGUAGES = {
    "ru": "🇷🇺 Русский",
    "uk": "🇺🇦 Українська",
    "en": "🇺🇸 English 🇬🇧",
    "es": "🇪🇸 Español",
    "ar": "🇸🇦 العربية",
    "uz": "🇺🇿 O'zbekcha",
}


class ForwardOrigin(TypedDict):
    type: str
    date: int
    chat: NotRequired[dict[str, object]]
    sender_user: NotRequired[dict[str, object]]


class Upload(TypedDict):
    id: int
    user_id: int
    message_id: int
    forward_origin: ForwardOrigin | None
    media: dict[str, object]
    date: datetime
    language_code: str | None


class Meme(TypedDict):
    id: int
    meme_source_id: int
    type: str
    status: str
    telegram_file_id: str
    language_code: str | None


class UploadedMemeStats(TypedDict):
    telegram_file_id: str
    type: str
    nmemes_sent: int
    nlikes: int
    ndislikes: int


_UPLOAD = TypeAdapter(Upload)
_MEME = TypeAdapter(Meme)


async def create_meme_raw_upload(msg: Message) -> Upload:
    attachment = msg.photo[-1] if msg.photo else msg.animation or msg.video
    if attachment is None or msg.from_user is None:
        raise ValueError("Message must contain photo, animation or video from a user")

    query = (
        insert(meme_raw_upload)
        .values(
            user_id=msg.from_user.id,
            message_id=msg.message_id,
            forward_origin=msg.forward_origin.to_dict() if msg.forward_origin else None,
            media=attachment.to_dict(),
            date=msg.date.replace(tzinfo=None),
        )
        .returning(meme_raw_upload)
    )
    return await _one_upload(query)


async def set_upload_language(upload_id: int, language_code: str) -> Upload:
    query = (
        meme_raw_upload.update()
        .where(meme_raw_upload.c.id == upload_id)
        .values(language_code=language_code)
        .returning(meme_raw_upload)
    )
    return await _one_upload(query)


async def get_meme_raw_upload_by_id(upload_id: int) -> Upload:
    return await _one_upload(meme_raw_upload.select().where(meme_raw_upload.c.id == upload_id))


async def _one_upload(query: Executable) -> Upload:
    return _UPLOAD.validate_python(await fetch_one(query))


async def get_invites_of_upload_banned(user_id: int) -> int | None:
    """How many people the user invited; None if he may upload."""
    query = """
        SELECT COUNT(invited.id) AS invites
        FROM "user" u
        LEFT JOIN "user" invited ON invited.inviter_id = u.id
        WHERE u.id = :user_id AND u.type = :banned
        GROUP BY u.id
    """
    row = await fetch_one(text(query), {"user_id": user_id, "banned": UserType.UPLOAD_BANNED})
    return int(row["invites"]) if row else None


async def create_meme_from_meme_raw_upload(upload: Upload) -> Meme:
    media, origin, user_id = upload["media"], upload["forward_origin"], upload["user_id"]
    is_video = (
        bool(media.get("duration"))
        or media.get("mime_type") == "video/mp4"
        or ".mp4" in str(media.get("file_name", ""))
    )
    published_at = upload["date"]
    if origin:
        published_at = datetime.fromtimestamp(origin["date"], UTC).replace(tzinfo=None)
    source = await get_or_create_meme_source(
        url=f"tg://user?id={user_id}",
        type=MemeSourceType.USER_UPLOAD,
        status=MemeStatus.CREATED,
        added_by=user_id,
    )
    assert source is not None
    query = (
        insert(meme)
        .values(
            meme_source_id=source["id"],
            raw_meme_id=upload["id"],
            status=MemeStatus.CREATED,
            type=MemeType.VIDEO if is_video else MemeType.IMAGE,
            telegram_file_id=media["file_id"],
            language_code=upload["language_code"],
            published_at=published_at,
        )
        .returning(meme)
    )
    return _MEME.validate_python(await fetch_one(query))


async def get_meme_id_by_upload_id(upload_id: int) -> int:
    row = await fetch_one(_uploads(meme.c.id).where(meme.c.raw_meme_id == upload_id))
    if row is None:
        raise LookupError(f"Upload {upload_id} has no meme")
    return int(row["id"])


async def get_meme_uploader_user_id(meme_id: int) -> int | None:
    row = await fetch_one(_uploads(meme_source.c.added_by).where(meme.c.id == meme_id))
    return int(row["added_by"]) if row else None


async def count_24h_uploaded_not_approved_memes(user_id: int) -> int:
    day_ago = func.now() - text("INTERVAL '1 day'")
    query = _uploads(func.count()).where(
        meme_source.c.added_by == user_id, meme.c.created_at >= day_ago
    )
    return int((await execute(query)).scalar_one())


def _uploads(column: ColumnElement[int]) -> Select[tuple[int]]:
    from_uploads = meme_source.c.type == MemeSourceType.USER_UPLOAD
    return select(column).select_from(meme.join(meme_source)).where(from_uploads)


async def get_uploaded_memes_of_user_id(user_id: int) -> list[UploadedMemeStats]:
    query = """
        SELECT
            M.telegram_file_id,
            M.type,
            COALESCE(MS.nmemes_sent, 0) nmemes_sent,
            COALESCE(MS.nlikes, 0) nlikes,
            COALESCE(MS.ndislikes, 0) ndislikes
        FROM meme M
        JOIN meme_source S ON M.meme_source_id = S.id
        LEFT JOIN meme_stats MS ON M.id = MS.meme_id
        WHERE S.added_by = :user_id
            AND S.type = 'user upload'
            AND M.status IN ('ok', 'published')
        ORDER BY M.created_at DESC
    """
    return await fetch_all_as(text(query), {"user_id": user_id}, row=UploadedMemeStats)


async def get_fans_of_user_id(user_id: int) -> int:
    query = """
        SELECT COUNT(*) fans
        FROM user_meme_source_stats UMSS
        JOIN meme_source S ON S.id = UMSS.meme_source_id
        WHERE S.type = 'user upload'
            AND S.added_by = :user_id
            AND UMSS.nlikes >= UMSS.ndislikes
    """
    return int((await execute(text(query), {"user_id": user_id})).scalar_one())
