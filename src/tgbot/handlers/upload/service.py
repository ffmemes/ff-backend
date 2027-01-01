from datetime import datetime
from typing import NotRequired, TypedDict

from pydantic import TypeAdapter
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from telegram import Message

from src.database import (
    execute,
    fetch_all,
    fetch_one,
    meme,
    meme_raw_upload,
    meme_source,
)
from src.storage.constants import MemeSourceType, MemeStatus, MemeType
from src.tgbot.repo.meme_sources import get_or_create_meme_source


class ForwardAuthor(TypedDict):
    username: NotRequired[str]


class ForwardOrigin(TypedDict):
    type: str
    date: int
    chat: NotRequired[ForwardAuthor]
    sender_user: NotRequired[ForwardAuthor]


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
    type: str
    telegram_file_id: str
    meme_source_id: NotRequired[int]
    status: NotRequired[str]
    language_code: NotRequired[str | None]
    duplicate_of: NotRequired[int | None]
    ocr_result: NotRequired[dict[str, object] | None]


class UploadBanStatus(TypedDict):
    type: str
    invited_users: int


class UploadedMemeStats(TypedDict):
    meme_id: int
    status: str
    telegram_file_id: str
    type: str
    nmemes_sent: int
    nlikes: int
    ndislikes: int


UPLOAD = TypeAdapter(Upload)
MEME = TypeAdapter(Meme)
_BAN_STATUS = TypeAdapter(UploadBanStatus | None)
_UPLOADED_MEMES = TypeAdapter(list[UploadedMemeStats])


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
    return UPLOAD.validate_python(await fetch_one(query))


async def set_upload_language(upload_id: int, language_code: str) -> Upload:
    query = (
        meme_raw_upload.update()
        .where(meme_raw_upload.c.id == upload_id)
        .values(language_code=language_code)
        .returning(meme_raw_upload)
    )
    return UPLOAD.validate_python(await fetch_one(query))


async def get_meme_raw_upload_by_id(upload_id: int) -> Upload:
    query = meme_raw_upload.select().where(meme_raw_upload.c.id == upload_id)
    return UPLOAD.validate_python(await fetch_one(query))


async def get_user_upload_ban_status(user_id: int) -> UploadBanStatus | None:
    query = text(
        """
        SELECT
            u.type,
            COUNT(invited.id)::INT AS invited_users
        FROM "user" u
        LEFT JOIN "user" invited
            ON invited.inviter_id = u.id
        WHERE u.id = :user_id
        GROUP BY u.id, u.type
        """
    )
    return _BAN_STATUS.validate_python(await fetch_one(query, {"user_id": user_id}))


async def create_meme_from_meme_raw_upload(meme_upload: Upload) -> Meme:
    media = meme_upload["media"]
    published_at = (
        datetime.fromtimestamp(meme_upload["forward_origin"]["date"]).replace(tzinfo=None)
        if meme_upload["forward_origin"]
        else meme_upload["date"]
    )
    is_video = (
        bool(media.get("duration"))
        or media.get("mime_type") == "video/mp4"
        or ".mp4" in str(media.get("file_name", ""))
    )

    user_id = meme_upload["user_id"]
    upload_source = await get_or_create_meme_source(
        url=f"tg://user?id={user_id}",
        type=MemeSourceType.USER_UPLOAD,
        status=MemeStatus.CREATED,
        added_by=user_id,
    )

    query = (
        insert(meme)
        .values(
            meme_source_id=upload_source["id"],
            raw_meme_id=meme_upload["id"],
            status=MemeStatus.CREATED,
            type=MemeType.VIDEO if is_video else MemeType.IMAGE,
            telegram_file_id=media["file_id"],
            caption=None,
            language_code=meme_upload["language_code"],
            published_at=published_at,
        )
        .returning(meme)
    )
    return MEME.validate_python(await fetch_one(query))


async def get_meme_id_by_upload_id(upload_id: int) -> int:
    """Return the id of the meme made from this user upload."""
    row = await fetch_one(
        select(meme.c.id)
        .join(meme_source)
        .where(meme.c.raw_meme_id == upload_id, meme_source.c.type == MemeSourceType.USER_UPLOAD)
    )
    if row is None:
        raise LookupError(f"Upload {upload_id} has no meme")
    meme_id: int = row["id"]
    return meme_id


async def count_24h_uploaded_not_approved_memes(user_id: int) -> int:
    query = f"""
        SELECT COUNT(*)
        FROM meme
        LEFT JOIN meme_source ON meme.meme_source_id = meme_source.id
        WHERE meme_source.type = 'user upload'
        AND meme.created_at >= NOW() - INTERVAL '1 day'
        AND meme_source.added_by = {user_id}
    """
    res = await execute(text(query))
    return res.scalar()


async def get_uploaded_memes_of_user_id(user_id: int) -> list[UploadedMemeStats]:
    query = f"""
        SELECT
            M.id meme_id,
            M.status,
            M.telegram_file_id,
            M.type,
            COALESCE(MS.nmemes_sent, 0) nmemes_sent,
            COALESCE(MS.nlikes, 0) nlikes,
            COALESCE(MS.ndislikes, 0) ndislikes
        FROM meme M
        LEFT JOIN meme_source S
            ON M.meme_source_id = S.id
        LEFT JOIN meme_stats MS
            ON M.id = MS.meme_id
        WHERE 1=1
            AND S.added_by = {user_id}
            AND S.type = 'user upload'
            AND M.status IN ('ok', 'published')
        ORDER BY M.created_at DESC
    """
    return _UPLOADED_MEMES.validate_python(await fetch_all(text(query)))


async def get_fans_of_user_id(user_id: int) -> int:
    query = f"""
        SELECT
            COUNT(*) fans
        FROM user_meme_source_stats UMSS
        INNER JOIN meme_source S
            ON S.id = UMSS.meme_source_id
        WHERE 1=1
            AND S.type = 'user upload'
            AND S.added_by = {user_id}
            AND UMSS.nlikes >= UMSS.ndislikes
    """
    res = await execute(text(query))
    return res.scalar()


async def get_meme_uploader_user_id(meme_id: int) -> int | None:
    query = f"""
        SELECT
            S.added_by::BIGINT
        FROM meme M
        INNER JOIN meme_source S
            ON S.id = M.meme_source_id
        WHERE 1=1
            AND M.id = {meme_id}
            AND S.type = 'user upload'
    """
    res = await execute(text(query))
    return res.scalar()
