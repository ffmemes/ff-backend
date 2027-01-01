import io
import re
from dataclasses import dataclass
from typing import NamedTuple, TypedDict

from PIL import Image
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from src.database import fetch_all, fetch_one, run_in_transaction
from src.stats.user_meme_source import refresh_user_meme_source_stats_on_connection
from src.storage.constants import MemeStatus
from src.storage.meme_status import move_locked_meme

MIN_OCR_DUPLICATE_TEXT_LENGTH = 12
MIN_OCR_DUPLICATE_SIMILARITY = 0.6
OCR_WATERMARK_PATTERN = r"@?[a-z]*mes[a-z]*bot|imgflip\.com"


class PendingMeme(TypedDict):
    id: int
    type: str
    caption: str | None
    language_code: str | None
    telegram_file_id: str
    image_hash: int | None
    ocr_result: dict[str, object] | None


@dataclass(frozen=True, slots=True)
class Merge:
    dupe_id: int
    original_id: int
    reactions_moved: int


class _LockedMeme(NamedTuple):
    id: int
    status: str
    meme_source_id: int
    duplicate_of: int | None


def dhash(content: bytes) -> int:
    """64-bit difference hash as a signed int64 (fits Postgres BIGINT)."""
    with Image.open(io.BytesIO(content)) as img:
        pixels = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes()
    value = 0
    for row in range(8):
        for left in range(row * 9, row * 9 + 8):
            value = (value << 1) | (pixels[left] > pixels[left + 1])
    return value - (1 << 64) if value >= 1 << 63 else value


def ocr_text_from_meme(ocr_result: dict[str, object] | None) -> str:
    """The text of a described meme; old rows keep it only in the raw model answer."""
    stored = ocr_result or {}
    raw = stored.get("raw_result")
    found = stored.get("text") or (raw.get("ocr_text") if isinstance(raw, dict) else None)
    return found if isinstance(found, str) else ""


async def find_duplicate_by_file_id(meme_id: int, telegram_file_id: str) -> int | None:
    found = await fetch_one(
        text(
            """
            SELECT id FROM meme
            WHERE telegram_file_id = :file_id
              AND status IN ('ok', 'published', 'created')
              AND id < :meme_id
            ORDER BY status != 'published', id
            LIMIT 1
            """
        ),
        {"file_id": telegram_file_id, "meme_id": meme_id},
    )
    return found["id"] if found else None


def same_caption_sql(a: str, b: str) -> str:
    """Two different captions on one picture are two jokes; an empty or shorter one is not."""
    a, b = (f"regexp_replace(lower(coalesce({column}, '')), '\\W', '', 'g')" for column in (a, b))
    return f"(strpos({a}, {b}) > 0 OR strpos({b}, {a}) > 0)"


async def find_duplicate_by_image_hash(meme_id: int, image_hash: int | None) -> int | None:
    """Find the same picture in the same language; a removed meme is the last choice."""
    if image_hash in (None, 0, -1):
        return None
    found = await fetch_one(
        text(
            f"""
            SELECT old.id FROM meme old
            JOIN meme new ON new.id = :meme_id
            WHERE old.image_hash = :image_hash
              AND old.id != new.id
              AND old.type = new.type
              AND old.language_code IS NOT DISTINCT FROM new.language_code
              AND old.status IN ('ok', 'published', 'rejected')
              AND {same_caption_sql("old.caption", "new.caption")}
            ORDER BY array_position(ARRAY['published', 'ok', 'rejected'], old.status::text), old.id
            LIMIT 1
            """
        ),
        {"image_hash": image_hash, "meme_id": meme_id},
    )
    return found["id"] if found else None


async def find_duplicate_by_ocr_text(meme_id: int, ocr_text: str) -> int | None:
    """Find an approved image with the same text; `%` only narrows it down by the index."""
    visible_text = re.sub(OCR_WATERMARK_PATTERN, "", ocr_text, flags=re.IGNORECASE).strip()
    if len(visible_text) < MIN_OCR_DUPLICATE_TEXT_LENGTH:
        return None
    found = await fetch_one(
        text(
            """
            SELECT id FROM (
                SELECT id, status, similarity(
                    regexp_replace(ocr_result ->> 'text', :watermark, '', 'gi'), :visible_text
                ) AS likeness
                FROM meme
                WHERE id != :meme_id
                  AND status IN ('ok', 'published')
                  AND type = 'image'
                  AND (ocr_result ->> 'text') % :visible_text
            ) candidates
            WHERE likeness >= :min_likeness
            ORDER BY likeness DESC, status != 'published', id
            LIMIT 1
            """
        ),
        {
            "meme_id": meme_id,
            "visible_text": visible_text,
            "watermark": OCR_WATERMARK_PATTERN,
            "min_likeness": MIN_OCR_DUPLICATE_SIMILARITY,
        },
    )
    return found["id"] if found else None


async def _lock_meme(conn: AsyncConnection, meme_id: int) -> _LockedMeme | None:
    query = "SELECT id, status, meme_source_id, duplicate_of FROM meme WHERE id = :id FOR UPDATE"
    row = (await conn.execute(text(query), {"id": meme_id})).first()
    return None if row is None else _LockedMeme(*row)


async def _lock_original(conn: AsyncConnection, meme_id: int) -> _LockedMeme | None:
    """Follow duplicate_of links so a new duplicate points at a real original."""
    seen: set[int] = set()
    found = await _lock_meme(conn, meme_id)
    while found is not None and found.duplicate_of is not None:
        if found.id in seen:
            raise ValueError("Existing cycle in meme duplicate links")
        seen.add(found.id)
        found = await _lock_meme(conn, found.duplicate_of)
    return found


_MOVE_REACTIONS = text(
    """
    INSERT INTO user_meme_reaction
        (user_id, meme_id, recommended_by, sent_at, reaction_id, reacted_at)
    SELECT user_id, :original_id, recommended_by, sent_at, reaction_id, reacted_at
    FROM user_meme_reaction
    WHERE meme_id = :dupe_id
    ON CONFLICT (user_id, meme_id) DO UPDATE SET
        recommended_by = EXCLUDED.recommended_by,
        sent_at = EXCLUDED.sent_at,
        reaction_id = EXCLUDED.reaction_id,
        reacted_at = EXCLUDED.reacted_at
    WHERE (
        EXCLUDED.reaction_id IS NULL,
        CASE WHEN EXCLUDED.reaction_id IS NOT NULL
            THEN COALESCE(EXCLUDED.reacted_at, 'infinity') ELSE 'infinity' END,
        EXCLUDED.sent_at
    ) < (
        user_meme_reaction.reaction_id IS NULL,
        CASE WHEN user_meme_reaction.reaction_id IS NOT NULL
            THEN COALESCE(user_meme_reaction.reacted_at, 'infinity') ELSE 'infinity' END,
        user_meme_reaction.sent_at
    )
    """
)
_ARCHIVE_REACTIONS = text(
    """
    WITH deleted AS (
        DELETE FROM user_meme_reaction WHERE meme_id = :dupe_id RETURNING *
    ), archived AS (
        INSERT INTO user_meme_reaction_merged
            (user_id, meme_id, recommended_by, sent_at, reaction_id, reacted_at)
        SELECT user_id, meme_id, recommended_by, sent_at, reaction_id, reacted_at FROM deleted
        ON CONFLICT DO NOTHING
    )
    SELECT user_id FROM deleted
    """
)
_MOVE_THE_REST = (
    text(
        """
        INSERT INTO chat_meme_reaction (chat_id, meme_id, user_id, reaction, reacted_at)
        SELECT chat_id, :original_id, user_id, reaction, reacted_at
        FROM chat_meme_reaction
        WHERE meme_id = :dupe_id
        ON CONFLICT (chat_id, meme_id, user_id) DO UPDATE SET
            reaction = EXCLUDED.reaction,
            reacted_at = EXCLUDED.reacted_at
        WHERE COALESCE(EXCLUDED.reacted_at, 'infinity')
            < COALESCE(chat_meme_reaction.reacted_at, 'infinity')
        """
    ),
    text("DELETE FROM chat_meme_reaction WHERE meme_id = :dupe_id"),
    text("DELETE FROM meme_stats WHERE meme_id = :dupe_id"),
    text("UPDATE meme SET duplicate_of = :original_id WHERE duplicate_of = :dupe_id"),
)


async def resolve_duplicate(
    dupe_id: int, original_id: int, *, expected: MemeStatus | None = None
) -> Merge | None:
    """Each user's first reaction wins. Of two `ok` memes the published or the older one stays."""

    async def merge(conn: AsyncConnection) -> Merge | None:
        await conn.execute(text("SELECT pg_advisory_xact_lock(1179012429, 1)"))
        dupe = await _lock_meme(conn, dupe_id)
        if dupe is None or (expected is not None and dupe.status != expected):
            return None
        original = await _lock_original(conn, original_id)
        if original is None or original.id == dupe.id:
            return None
        if expected is MemeStatus.OK:
            if original.status not in (MemeStatus.OK, MemeStatus.PUBLISHED):
                return None
            if original.status == MemeStatus.OK and dupe.id < original.id:
                dupe, original = original, dupe

        await move_locked_meme(
            conn, dupe.id, MemeStatus.DUPLICATE, {dupe.status}, duplicate_of=original.id
        )
        ids = {"dupe_id": dupe.id, "original_id": original.id}
        moved = await conn.execute(_MOVE_REACTIONS, ids)
        for statement in _MOVE_THE_REST:
            await conn.execute(statement, ids)
        user_ids = await conn.scalars(_ARCHIVE_REACTIONS, ids)
        await refresh_user_meme_source_stats_on_connection(
            conn,
            user_ids=user_ids.all(),
            meme_source_ids=(dupe.meme_source_id, original.meme_source_id),
        )
        return Merge(dupe.id, original.id, moved.rowcount)

    return await run_in_transaction(merge)


async def deduplicate_pending_meme(meme: PendingMeme) -> Merge | None:
    """Merge a new meme before it is shown, unless it became an ad or went to review meanwhile."""
    original_id = (
        await find_duplicate_by_file_id(meme["id"], meme["telegram_file_id"])
        or await find_duplicate_by_image_hash(meme["id"], meme["image_hash"])
        or await find_duplicate_by_ocr_text(meme["id"], ocr_text_from_meme(meme["ocr_result"]))
    )
    if original_id is None:
        return None
    return await resolve_duplicate(meme["id"], original_id, expected=MemeStatus.CREATED)


async def deduplicate_described_meme(
    meme_id: int, ocr_text: str, *, status: str | None
) -> Merge | None:
    if status != MemeStatus.OK:
        return None
    original_id = await find_duplicate_by_ocr_text(meme_id, ocr_text)
    if original_id is None:
        return None
    return await resolve_duplicate(meme_id, original_id, expected=MemeStatus.OK)


async def sweep_file_id_duplicates() -> list[Merge]:
    copies = await fetch_all(
        text(
            """
            WITH repeated AS (
                SELECT telegram_file_id,
                    COALESCE(MIN(id) FILTER (WHERE status = 'published'), MIN(id)) AS original_id
                FROM meme
                WHERE status IN ('ok', 'published')
                  AND telegram_file_id IS NOT NULL
                GROUP BY telegram_file_id
                HAVING COUNT(*) > 1
            )
            SELECT meme.id, repeated.original_id
            FROM meme
            JOIN repeated USING (telegram_file_id)
            WHERE meme.status = 'ok' AND meme.id != repeated.original_id
            """
        )
    )
    merges = [await resolve_duplicate(copy["id"], copy["original_id"]) for copy in copies]
    return [merge for merge in merges if merge is not None]
