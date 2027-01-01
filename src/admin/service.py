"""Compact meme inspect payloads for agents and operators."""

from datetime import datetime
from typing import NotRequired, TypedDict

from src.database import engine
from src.redis import redis_client
from src.storage.constants import MemeStatus, MemeType
from src.storage.meme_status import move_locked_meme
from src.tgbot.repo.meme_sources import get_meme_source_by_id
from src.tgbot.repo.memes import get_meme_by_id, get_meme_stats

MAX_INLINE_MEDIA_BYTES = 4 * 1024 * 1024
SWITCHED_OFF_TTL_SECONDS = 90 * 24 * 3600

_MEDIA_FORMATS: dict[str | None, tuple[str, str]] = {
    MemeType.VIDEO: ("video/mp4", "mp4"),
    MemeType.ANIMATION: ("image/gif", "gif"),
}
_JPEG = ("image/jpeg", "jpg")
_MEME_KEYS = ("id", "status", "type", "language_code", "caption")
_DATE_KEYS = ("published_at", "created_at", "updated_at")
_LINK_KEYS = ("duplicate_of", "meme_source_id", "raw_meme_id")
_SOURCE_KEYS = ("id", "type", "url", "status", "language_code")
_STATS_KEYS = (
    "nlikes",
    "ndislikes",
    "nmemes_sent",
    "lr_smoothed",
    "engagement_score",
    "age_days",
    "raw_impr_rank",
    "sec_to_react",
    "invited_count",
)


class InspectMedia(TypedDict):
    available: bool
    download_path: str | None
    content_type: str | None
    filename: str | None
    inline_error: NotRequired[str]
    size_bytes: NotRequired[int]
    base64: NotRequired[str]


class InspectPayload(TypedDict):
    meme: dict[str, object]
    source: dict[str, object] | None
    stats: dict[str, object] | None
    ocr: dict[str, object]
    media: InspectMedia


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _compact_ocr(ocr_result: dict[str, object] | None) -> dict[str, object]:
    ocr = ocr_result or {}
    raw = ocr.get("raw_result")
    if not isinstance(raw, dict):
        raw = {}
    text = ocr.get("text") or raw.get("ocr_text")
    description = ocr.get("description") or raw.get("description")
    return {
        "has_ocr": bool(description or text or ocr.get("calculated_at")),
        "calculated_at": ocr.get("calculated_at"),
        "description": description,
        "text": text,
        "language": ocr.get("language") or raw.get("language"),
        "model": ocr.get("model") or ocr.get("described_by"),
        "describe_failures": int(str(ocr.get("describe_failures") or 0)),
        "last_failure_reason": ocr.get("last_failure_reason"),
    }


def media_content_type(meme_type: str | None) -> str:
    return _MEDIA_FORMATS.get(meme_type, _JPEG)[0]


def media_filename(meme_id: int, meme_type: str | None) -> str:
    return f"meme_{meme_id}.{_MEDIA_FORMATS.get(meme_type, _JPEG)[1]}"


async def switch_meme(meme_id: int, on: bool, reason: str) -> bool:
    """Take a live meme out of the feed, or bring back one that was taken out here.

    The marker is what tells our own `rejected` from a moderator's: those never come back.
    """
    marker = f"admin_switched_off:{meme_id}"
    old, new = (MemeStatus.REJECTED, MemeStatus.OK) if on else (MemeStatus.OK, MemeStatus.REJECTED)
    if on and not await redis_client.exists(marker):
        return False
    async with engine.begin() as conn:
        if not await move_locked_meme(conn, meme_id, new, {old}):
            return False
        if not on:  # before the commit: no marker, no change
            await redis_client.set(marker, reason, ex=SWITCHED_OFF_TTL_SECONDS)
    if on:
        await redis_client.delete(marker)
    return True


async def build_meme_inspect_payload(meme_id: int) -> InspectPayload | None:
    row = await get_meme_by_id(meme_id)
    if row is None:
        return None

    source = await get_meme_source_by_id(row["meme_source_id"])
    stats = await get_meme_stats(meme_id)
    available = bool(row.get("telegram_file_id"))
    meme_type = row.get("type")

    return {
        "meme": {
            **{key: row.get(key) for key in _MEME_KEYS},
            **{key: _iso(row.get(key)) for key in _DATE_KEYS},
            **{key: row.get(key) for key in _LINK_KEYS},
            "has_telegram_file_id": available,
        },
        "source": {
            **{key: source.get(key) for key in _SOURCE_KEYS},
            "parsed_at": _iso(source.get("parsed_at")),
        }
        if source
        else None,
        "stats": {
            **{key: stats.get(key) for key in _STATS_KEYS},
            "updated_at": _iso(stats.get("updated_at")),
        }
        if stats
        else None,
        "ocr": _compact_ocr(row.get("ocr_result")),
        "media": {
            "available": available,
            "download_path": f"/admin/memes/{meme_id}/media" if available else None,
            "content_type": media_content_type(meme_type) if available else None,
            "filename": media_filename(meme_id, meme_type) if available else None,
        },
    }
