from datetime import UTC, datetime
from typing import TypedDict

from sqlalchemy import select, text

from src.database import fetch_all_as, fetch_one_as, meme_source
from src.storage.constants import MemeSourceStatus, MemeStatus
from src.storage.meme_status import move_source_memes
from src.storage.service import Source, SourceData, update_meme_source

EMPTY_PARSES_LIMIT = 3
MIN_RATED_REACTIONS = 100
MIN_LIKE_RATE = 0.10
MIN_AD_SAMPLE = 10
EXTREME_AD_RATE = 0.80
HIGH_AD_SAMPLE = 30
HIGH_AD_RATE = 0.30


class MemeSourceNotFoundError(LookupError):
    pass


class AdvancedSource(TypedDict):
    source: Source
    before_status: str
    before_language_code: str | None
    snoozed_count: int
    unsnoozed_count: int


class StaleSource(TypedDict):
    id: int
    type: str
    url: str
    data: dict[str, object] | None
    parsed_at: datetime | None
    last_raw_insert_at: datetime | None


class _SourceQuality(TypedDict):
    likes: int
    dislikes: int
    ads: int
    processed: int


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def get_source(meme_source_id: int) -> Source | None:
    return await fetch_one_as(
        select(meme_source).where(meme_source.c.id == meme_source_id), {}, row=Source
    )


async def advance_meme_source(
    meme_source_id: int,
    moderator_id: str,
    *,
    language_code: str | None = None,
    status: str | None = None,
) -> AdvancedSource:
    """Set the language or status, (un)snooze the memes and log who did it in `data`.

    The memes move first, so a run that stops halfway is repeated, not lost.
    """
    if status is not None and status not in MemeSourceStatus:
        valid = [s.value for s in MemeSourceStatus]
        raise ValueError(f"invalid status {status!r}; valid: {valid}")
    source = await get_source(meme_source_id)
    if source is None:
        raise MemeSourceNotFoundError(f"meme_source(id={meme_source_id}) not found")

    snoozed_count = unsnoozed_count = 0
    if status == MemeSourceStatus.SNOOZED:
        snoozed_count = await move_source_memes(meme_source_id, MemeStatus.OK, MemeStatus.SNOOZED)
    elif (source["status"], status) == (MemeSourceStatus.SNOOZED, MemeSourceStatus.PARSING_ENABLED):
        unsnoozed_count = await move_source_memes(meme_source_id, MemeStatus.SNOOZED, MemeStatus.OK)

    updated: Source = {
        **source,
        "language_code": language_code or source["language_code"],
        "status": status or source["status"],
    }
    changed = {
        field: {"from": before, "to": after}
        for field, before, after in (
            ("language_code", source["language_code"], updated["language_code"]),
            ("status", source["status"], updated["status"]),
        )
        if before != after
    }
    if changed:
        columns = {field: change["to"] for field, change in changed.items()}
        data: SourceData = source["data"] or {}
        entry: dict[str, object] = {
            "moderator": moderator_id,
            "ts": _utcnow().isoformat(),
            "changed": changed,
        }
        data = {
            **data,
            "moderation_log": [*(data.get("moderation_log") or []), entry],
            "last_moderated_by": moderator_id,
        }
        updated["data"] = data
        await update_meme_source(meme_source_id, data=data, **columns)
    return {
        "source": updated,
        "before_status": source["status"],
        "before_language_code": source["language_code"],
        "snoozed_count": snoozed_count,
        "unsnoozed_count": unsnoozed_count,
    }


def _snooze_reason(empty_parses: int, quality: _SourceQuality) -> str | None:
    if empty_parses >= EMPTY_PARSES_LIMIT:
        return "no_posts_3x"
    reactions = quality["likes"] + quality["dislikes"]
    if reactions >= MIN_RATED_REACTIONS and quality["likes"] / reactions < MIN_LIKE_RATE:
        return "low_like_rate"
    if quality["processed"] < MIN_AD_SAMPLE:
        return None
    ad_rate = quality["ads"] / quality["processed"]
    if ad_rate >= EXTREME_AD_RATE:
        return "extreme_ad_rate"
    if quality["processed"] >= HIGH_AD_SAMPLE and ad_rate > HIGH_AD_RATE:
        return "high_ad_rate"
    return None


async def maybe_auto_snooze_source(meme_source_id: int, new_posts_count: int) -> str | None:
    """After a parse attempt: snooze a bad source and return why (ADR-0010)."""
    source = await get_source(meme_source_id)
    if source is None or source["status"] != MemeSourceStatus.PARSING_ENABLED:
        return None
    [quality] = await fetch_all_as(
        text(
            """
            SELECT
                COALESCE((SELECT nlikes FROM meme_source_stats WHERE meme_source_id = :id), 0)
                    AS likes,
                COALESCE((SELECT ndislikes FROM meme_source_stats WHERE meme_source_id = :id), 0)
                    AS dislikes,
                COUNT(*) FILTER (WHERE status = 'ad') AS ads,
                COUNT(*) FILTER (WHERE status IN ('ok', 'published', 'duplicate', 'ad'))
                    AS processed
            FROM meme
            WHERE meme_source_id = :id
              AND created_at > NOW() - INTERVAL '7 days'
            """
        ),
        {"id": meme_source_id},
        row=_SourceQuality,
    )
    data = source["data"] or {}
    empty_parses = 0 if new_posts_count else data.get("consecutive_empty_parses", 0) + 1
    reason = _snooze_reason(empty_parses, quality)
    if reason is not None:
        snooze = {"snoozed_reason": reason, "snoozed_at": _utcnow().isoformat()}
        await update_meme_source(
            meme_source_id,
            status=MemeSourceStatus.SNOOZED,
            data={**data, "consecutive_empty_parses": empty_parses, **snooze},
        )
    elif empty_parses != data.get("consecutive_empty_parses"):
        await update_meme_source(
            meme_source_id, data={**data, "consecutive_empty_parses": empty_parses}
        )
    return reason


async def auto_snooze_stale_sources(stale_after_days: int) -> list[StaleSource]:
    """Snooze sources with no raw posts for a full window, e.g. when their parser fails."""
    stale = await fetch_all_as(
        text(
            """
            SELECT ms.id, ms.type, ms.url, ms.data, ms.parsed_at, raw.last_raw_insert_at
            FROM meme_source ms
            CROSS JOIN LATERAL (
                SELECT GREATEST(
                    (SELECT MAX(created_at) FROM meme_raw_telegram WHERE meme_source_id = ms.id),
                    (SELECT MAX(created_at) FROM meme_raw_vk WHERE meme_source_id = ms.id)
                ) AS last_raw_insert_at
            ) raw
            WHERE ms.status = 'parsing_enabled'
              AND GREATEST(ms.created_at, ms.parsed_at, raw.last_raw_insert_at)
                  < NOW() - make_interval(days => :days)
            ORDER BY ms.parsed_at NULLS FIRST, ms.id
            LIMIT 50
            """
        ),
        {"days": stale_after_days},
        row=StaleSource,
    )
    for source in stale:
        parsed_at, inserted_at = source["parsed_at"], source["last_raw_insert_at"]
        await move_source_memes(source["id"], MemeStatus.OK, MemeStatus.SNOOZED)
        await update_meme_source(
            source["id"],
            status=MemeSourceStatus.SNOOZED,
            data={
                **(source["data"] or {}),
                "snoozed_reason": "stale_no_raw_posts_7d",
                "snoozed_at": _utcnow().isoformat(),
                "stale_after_days": stale_after_days,
                "stale_last_parsed_at": parsed_at and parsed_at.isoformat(),
                "stale_last_raw_insert_at": inserted_at and inserted_at.isoformat(),
            },
        )
    return stale
