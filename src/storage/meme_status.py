"""The only writer of meme.status."""

import logging
from collections.abc import Collection

from sqlalchemy import ColumnElement, String, Update, literal_column
from sqlalchemy.ext.asyncio import AsyncConnection

from src.database import execute, fetch_one, meme, meme_source
from src.storage.constants import MemeSourceType, MemeStatus

logger = logging.getLogger(__name__)

NOT_STORED = {
    MemeStatus.CREATED,
    MemeStatus.BROKEN_CONTENT_LINK,
    MemeStatus.EXPIRED_CONTENT_LINK,
}
EXPECTED_BEFORE = {
    MemeStatus.CREATED: NOT_STORED,
    MemeStatus.DUPLICATE: NOT_STORED,
    MemeStatus.BROKEN_CONTENT_LINK: NOT_STORED | {MemeStatus.OK, MemeStatus.PUBLISHED},
    MemeStatus.AD: {MemeStatus.CREATED},
    MemeStatus.WAITING_REVIEW: {MemeStatus.CREATED},
    MemeStatus.OK: {MemeStatus.WAITING_REVIEW},
    MemeStatus.REJECTED: {MemeStatus.WAITING_REVIEW},
    MemeStatus.PUBLISHED: {MemeStatus.OK},
}


def _move(status: MemeStatus, *where: ColumnElement[bool], **columns: object) -> Update:
    return meme.update().where(*where).values(status=status, **columns)


async def set_meme_status(meme_id: int, status: MemeStatus, **columns: object) -> dict[str, object]:
    """Move one meme and return its row; an unexpected old status is logged, not refused."""
    old_status = literal_column("old.status", String).label("old_status")
    query = _move(status, meme.c.id == meme_id, **columns).returning(meme, old_status)
    row = await fetch_one(query)
    if row is None:
        raise LookupError(f"Meme {meme_id} does not exist")
    old = row.pop("old_status")
    if old not in EXPECTED_BEFORE[status]:
        logger.warning("Unexpected meme status: %s -> %s, meme %s", old, status.value, meme_id)
    return row


async def move_locked_meme(
    conn: AsyncConnection,
    meme_id: int,
    status: MemeStatus,
    allowed: Collection[str] | None,
    **columns: object,
) -> bool:
    """Inside the caller's transaction, move the meme if its status is allowed now."""
    where = [meme.c.id == meme_id]
    if allowed is not None:
        where.append(meme.c.status.in_(allowed))
    result = await conn.execute(_move(status, *where, **columns))
    return result.rowcount == 1


async def move_source_memes(meme_source_id: int, old: MemeStatus, new: MemeStatus) -> int:
    """Move every meme of the source that has the old status; return how many moved."""
    of_source = meme.c.meme_source_id == meme_source_id
    result = await execute(_move(new, of_source, meme.c.status == old))
    return result.rowcount


async def retry_failed_downloads() -> None:
    """Send memes without a stored file back to the upload queue, except Instagram ones."""
    await execute(
        _move(
            MemeStatus.CREATED,
            meme.c.status == MemeStatus.BROKEN_CONTENT_LINK,
            meme.c.telegram_file_id.is_(None),
            meme.c.meme_source_id == meme_source.c.id,
            meme_source.c.type != MemeSourceType.INSTAGRAM,
        )
    )


async def promote_if_ready(meme_id: int) -> None:
    """Show the meme in the feed if it is still new, has a file and is not a duplicate."""
    await execute(
        _move(
            MemeStatus.OK,
            meme.c.id == meme_id,
            meme.c.status == MemeStatus.CREATED,
            meme.c.telegram_file_id.is_not(None),
            meme.c.duplicate_of.is_(None),
        )
    )
