from datetime import datetime
from typing import TypedDict

from sqlalchemy import select, text

from src.database import execute, fetch_all_as, meme, meme_source
from src.storage.constants import MemeSourceType, MemeStatus
from src.storage.deduplication import PendingMeme


class SourceData(TypedDict, total=False):
    consecutive_empty_parses: int
    last_moderated_by: str
    moderation_log: list[dict[str, object]]
    source_vote: dict[str, object]


class Source(TypedDict):
    id: int
    type: str
    url: str
    status: str
    language_code: str | None
    data: SourceData | None
    parsed_at: datetime | None


async def get_sources_to_parse(source_type: MemeSourceType, limit: int) -> list[Source]:
    """The longest waiting sources; among the never parsed ones the best liked go first."""
    query = text(
        """
        SELECT ms.*
        FROM meme_source ms
        LEFT JOIN meme_source_stats mss ON mss.meme_source_id = ms.id
        WHERE ms.type = :source_type
          AND ms.status = 'parsing_enabled'
        ORDER BY
            ms.parsed_at NULLS FIRST,
            COALESCE(
                mss.nlikes::float / NULLIF(mss.nlikes + mss.ndislikes, 0), 0.5
            ) * LN(COALESCE(mss.nmemes_sent, 0) + 2) DESC
        LIMIT :limit
        """
    )
    return await fetch_all_as(query, {"source_type": source_type, "limit": limit}, row=Source)


async def update_meme_source(meme_source_id: int, **columns: object) -> None:
    await execute(meme_source.update().where(meme_source.c.id == meme_source_id).values(**columns))


async def update_meme(meme_id: int, **columns: object) -> None:
    await execute(meme.update().where(meme.c.id == meme_id).values(**columns))


async def get_pending_memes() -> list[PendingMeme]:
    """New memes to check and promote; user uploads are promoted only by a moderator."""
    query = (
        select(meme)
        .join(meme_source, meme_source.c.id == meme.c.meme_source_id)
        .where(meme_source.c.type != MemeSourceType.USER_UPLOAD)
        .where(meme.c.status == MemeStatus.CREATED)
        .where(meme.c.telegram_file_id.is_not(None))
        .order_by(meme.c.created_at.desc())
        .limit(500)
    )
    return await fetch_all_as(query, {}, row=PendingMeme)
