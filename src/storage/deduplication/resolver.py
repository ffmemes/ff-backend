from collections.abc import Collection

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from src.database import run_in_transaction
from src.stats.user_meme_source import refresh_user_meme_source_stats_on_connection
from src.storage.constants import MemeStatus
from src.storage.deduplication.models import DuplicateResolution
from src.storage.meme_status import move_locked_meme


async def _canonical_original_id(conn: AsyncConnection, meme_id: int) -> int:
    """Follow duplicate_of links so new duplicates point at a real original."""
    current_id = meme_id
    seen = {meme_id}

    while True:
        result = await conn.execute(
            text("SELECT duplicate_of FROM meme WHERE id = :meme_id FOR UPDATE"),
            {"meme_id": current_id},
        )
        duplicate_of = result.scalar_one_or_none()
        if duplicate_of is None:
            return current_id

        current_id = duplicate_of
        if current_id in seen:
            raise ValueError("Existing cycle in meme duplicate links")
        seen.add(current_id)


async def resolve_duplicate(
    dupe_id: int,
    original_id: int,
    *,
    reason: str,
) -> DuplicateResolution:
    """Mark a meme as duplicate and move all safe reaction history to the original."""
    resolution = await resolve_duplicate_if_current_status(
        dupe_id, original_id, reason=reason, allowed_dupe_statuses=None
    )
    assert resolution is not None
    return resolution


async def resolve_duplicate_if_current_status(
    dupe_id: int,
    original_id: int,
    *,
    reason: str,
    allowed_dupe_statuses: Collection[str] | None,
    prefer_canonical: bool = False,
) -> DuplicateResolution | None:
    """The same, but only while the dupe has one of the expected statuses (None: any)."""

    async def _resolve(conn: AsyncConnection) -> DuplicateResolution | None:
        # Dedup runs infrequently. One transaction lock also covers file-id and
        # upload merges, preventing two workers from creating opposite links.
        await conn.execute(text("SELECT pg_advisory_xact_lock(1179012429, 1)"))
        locked = text("SELECT status, meme_source_id FROM meme WHERE id = :meme_id FOR UPDATE")
        current = (await conn.execute(locked, {"meme_id": dupe_id})).first()
        if allowed_dupe_statuses is not None and (
            current is None or current.status not in allowed_dupe_statuses
        ):
            return None

        canonical_original_id = await _canonical_original_id(conn, original_id)
        if dupe_id == canonical_original_id:
            # A stale candidate may already have been merged into this meme.
            # Never turn an original into its own duplicate or move/delete its history.
            if allowed_dupe_statuses is not None:
                return None
            return DuplicateResolution(dupe_id, canonical_original_id, reason, 0, 0, 0, 0)

        original = (await conn.execute(locked, {"meme_id": canonical_original_id})).first()
        if current is None or original is None:
            return None

        resolved_dupe_id = dupe_id
        if prefer_canonical:
            if original.status not in {"ok", "published"}:
                return None
            # Two approved copies: preserve published identity, otherwise the
            # oldest ID. Unreviewed uploads keep their existing directional policy.
            if (current.status != "published", dupe_id) < (
                original.status != "published",
                canonical_original_id,
            ):
                resolved_dupe_id, canonical_original_id = canonical_original_id, dupe_id

        if not await move_locked_meme(
            conn,
            resolved_dupe_id,
            MemeStatus.DUPLICATE,
            allowed_dupe_statuses,
            duplicate_of=canonical_original_id,
        ):
            return None

        affected_user_ids = await _affected_user_ids(conn, resolved_dupe_id)
        reactions_moved = await _move_user_reactions(conn, resolved_dupe_id, canonical_original_id)
        chat_reactions_moved = await _move_chat_reactions(
            conn, resolved_dupe_id, canonical_original_id
        )
        reactions_archived = await _archive_user_reactions(conn, resolved_dupe_id)
        chat_reactions_dropped = await _delete_chat_reactions(conn, resolved_dupe_id)

        await conn.execute(
            text("DELETE FROM meme_stats WHERE meme_id = :dupe_id"),
            {"dupe_id": resolved_dupe_id},
        )
        await conn.execute(
            text(
                """
                UPDATE meme
                SET duplicate_of = :original_id
                WHERE duplicate_of = :dupe_id
            """
            ),
            {"dupe_id": resolved_dupe_id, "original_id": canonical_original_id},
        )
        # No inline meme_stats refresh for the original: the full-user-history
        # recompute scanned every reaction of every user who ever touched the
        # original (millions of rows per merge). The scheduled
        # "Calculate meme_stats" flow recounts the original within its
        # lookback_hours window via meme.duplicate_of + meme.updated_at, and
        # the hourly heavy flow rescores every meme. Until then the original
        # keeps its pre-merge stats row.
        await refresh_user_meme_source_stats_on_connection(
            conn,
            user_ids=affected_user_ids,
            meme_source_ids=(current.meme_source_id, original.meme_source_id),
        )

        return DuplicateResolution(
            dupe_id=resolved_dupe_id,
            original_id=canonical_original_id,
            reason=reason,
            reactions_moved=reactions_moved,
            reactions_archived=reactions_archived,
            chat_reactions_moved=chat_reactions_moved,
            chat_reactions_dropped=chat_reactions_dropped,
        )

    return await run_in_transaction(_resolve)


async def _move_user_reactions(
    conn: AsyncConnection,
    dupe_id: int,
    original_id: int,
) -> int:
    result = await conn.execute(
        text(
            """
            WITH moved AS (
                INSERT INTO user_meme_reaction
                    (user_id, meme_id, recommended_by, sent_at, reaction_id, reacted_at)
                SELECT user_id, :original_id, recommended_by, sent_at, reaction_id, reacted_at
                FROM user_meme_reaction source
                WHERE source.meme_id = :dupe_id
                ON CONFLICT (user_id, meme_id) DO UPDATE SET
                    recommended_by = EXCLUDED.recommended_by,
                    sent_at = EXCLUDED.sent_at,
                    reaction_id = EXCLUDED.reaction_id,
                    reacted_at = EXCLUDED.reacted_at
                WHERE
                    -- An explicit reaction always beats a mere exposure.
                    (
                        user_meme_reaction.reaction_id IS NULL
                        AND EXCLUDED.reaction_id IS NOT NULL
                    )
                    OR (
                        user_meme_reaction.reaction_id IS NOT NULL
                        AND EXCLUDED.reaction_id IS NOT NULL
                        AND (
                            -- Prefer the first reaction event.  A malformed
                            -- explicit row with no timestamp loses to one
                            -- with a timestamp, then sent_at breaks ties.
                            (
                                user_meme_reaction.reacted_at IS NULL
                                AND EXCLUDED.reacted_at IS NOT NULL
                            )
                            OR EXCLUDED.reacted_at < user_meme_reaction.reacted_at
                            OR (
                                EXCLUDED.reacted_at IS NOT DISTINCT FROM
                                    user_meme_reaction.reacted_at
                                AND EXCLUDED.sent_at < user_meme_reaction.sent_at
                            )
                        )
                    )
                    OR (
                        user_meme_reaction.reaction_id IS NULL
                        AND EXCLUDED.reaction_id IS NULL
                        AND EXCLUDED.sent_at < user_meme_reaction.sent_at
                    )
                RETURNING 1
            )
            SELECT count(*) AS moved FROM moved
        """
        ),
        {"dupe_id": dupe_id, "original_id": original_id},
    )
    return int(result.scalar_one())


async def _move_chat_reactions(
    conn: AsyncConnection,
    dupe_id: int,
    original_id: int,
) -> int:
    result = await conn.execute(
        text(
            """
            WITH moved AS (
                INSERT INTO chat_meme_reaction
                    (chat_id, meme_id, user_id, reaction, reacted_at)
                SELECT chat_id, :original_id, user_id, reaction, reacted_at
                FROM chat_meme_reaction source
                WHERE source.meme_id = :dupe_id
                ON CONFLICT (chat_id, meme_id, user_id) DO UPDATE SET
                    reaction = EXCLUDED.reaction,
                    reacted_at = EXCLUDED.reacted_at
                WHERE
                    (
                        chat_meme_reaction.reacted_at IS NULL
                        AND EXCLUDED.reacted_at IS NOT NULL
                    )
                    OR EXCLUDED.reacted_at < chat_meme_reaction.reacted_at
                RETURNING 1
            )
            SELECT count(*) AS moved FROM moved
        """
        ),
        {"dupe_id": dupe_id, "original_id": original_id},
    )
    return int(result.scalar_one())


async def _affected_user_ids(conn: AsyncConnection, dupe_id: int) -> list[int]:
    result = await conn.execute(
        text(
            """
            SELECT DISTINCT user_id
            FROM user_meme_reaction
            WHERE meme_id = :dupe_id
            """
        ),
        {"dupe_id": dupe_id},
    )
    return [row.user_id for row in result]


async def _archive_user_reactions(conn: AsyncConnection, dupe_id: int) -> int:
    result = await conn.execute(
        text(
            """
            WITH deleted AS (
                DELETE FROM user_meme_reaction WHERE meme_id = :dupe_id RETURNING *
            ),
            archived AS (
                INSERT INTO user_meme_reaction_merged
                    (user_id, meme_id, recommended_by, sent_at, reaction_id, reacted_at)
                SELECT user_id, meme_id, recommended_by, sent_at, reaction_id, reacted_at
                FROM deleted
                ON CONFLICT DO NOTHING
            )
            SELECT count(*) AS deleted FROM deleted
        """
        ),
        {"dupe_id": dupe_id},
    )
    return int(result.scalar_one())


async def _delete_chat_reactions(conn: AsyncConnection, dupe_id: int) -> int:
    result = await conn.execute(
        text(
            """
            WITH deleted AS (
                DELETE FROM chat_meme_reaction WHERE meme_id = :dupe_id RETURNING 1
            )
            SELECT count(*) AS deleted FROM deleted
        """
        ),
        {"dupe_id": dupe_id},
    )
    return int(result.scalar_one())
