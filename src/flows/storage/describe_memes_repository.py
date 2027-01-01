import re
from dataclasses import dataclass
from datetime import UTC, datetime
from operator import attrgetter

from sqlalchemy import case, text

from src.database import execute, fetch_all_as, meme
from src.flows.storage.openrouter_vision import BOOL_TAGS, Described
from src.storage.deduplication.models import OCR_WATERMARK_PATTERN

LANGUAGES = {"ru", "en", "uk", "es", "fa", "pl", "hi", "am", "de", "fr", "pt-br", "ar", "uz"}
LOCAL_AUDIENCE_LANGUAGES = {"fa", "hi", "am"}
CHOICE_TAGS = {
    "format": (
        "single_caption",
        "multi_panel",
        "tweet_screenshot",
        "chat_screenshot",
        "photo_no_text",
        "drawing_comic",
        "other",
    ),
    "valence": ("positive", "negative", "neutral"),
}
TAGS_VERSION = 2
V2_TAGS = {*BOOL_TAGS, "vulgarity", "valence"}
RECENT_WINDOW_DAYS = 7
RECENT_DELIVERY_SCAN_MINIMUM = 500
CROSSPOST_CANDIDATE_DAYS = 3


@dataclass(slots=True)
class QueuedMeme:
    id: int
    telegram_file_id: str
    ocr_result: dict[str, object] | None
    status: str | None
    image_b64: str | None = None


@dataclass(slots=True, kw_only=True)
class TierMeme(QueuedMeme):
    tier: int
    queue_time: datetime


def _describe_queue_shares(limit: int) -> tuple[int, int, int, int]:
    """Uploads, just sent, fresh and the backlog share the batch 2:5:1:1."""
    backlog = limit // 9
    recent = limit - backlog
    uploads, served = recent * 2 // 8, recent * 5 // 8
    return uploads, served, recent - uploads - served, backlog


async def get_memes_to_describe(limit: int = 30) -> list[QueuedMeme]:
    """Undescribed images with under 3 failures: uploads, just sent, fresh, then the backlog.

    A tier's unused slots go to the next one. `published` counts like `ok`.
    """
    uploads, served, fresh, backlog = _describe_queue_shares(limit)
    query = text(
        """
        WITH pending AS NOT MATERIALIZED (
            SELECT
                M.id, M.telegram_file_id, M.ocr_result, M.status, M.created_at,
                M.created_at >= now() - (:recent_window_days * INTERVAL '1 day') AS is_recent,
                SRC.type IS NOT DISTINCT FROM 'user upload' AS is_upload
            FROM meme M
            LEFT JOIN meme_source SRC ON SRC.id = M.meme_source_id
            WHERE M.type = 'image'
                AND M.status IN ('ok', 'published')
                AND M.telegram_file_id IS NOT NULL
                AND (M.ocr_result IS NULL OR M.ocr_result->>'description' IS NULL)
                AND COALESCE((M.ocr_result->>'describe_failures')::int, 0) < 3
        ),
        delivered AS MATERIALIZED (
            SELECT meme_id, MAX(sent_at) AS sent_at
            FROM (
                SELECT meme_id, sent_at
                FROM user_meme_reaction
                WHERE sent_at >= now() - (:recent_window_days * INTERVAL '1 day')
                ORDER BY sent_at DESC
                LIMIT :recent_delivery_scan_limit
            ) events
            GROUP BY meme_id
        )
        SELECT *
        FROM (
            (
                SELECT 0 AS tier, created_at AS queue_time, id, telegram_file_id, ocr_result, status
                FROM pending
                WHERE is_recent AND is_upload
                ORDER BY queue_time DESC
                LIMIT :limit
            )
            UNION ALL
            (
                SELECT 1, D.sent_at AS queue_time, id, telegram_file_id, ocr_result, status
                FROM delivered D
                INNER JOIN pending ON id = D.meme_id
                ORDER BY queue_time DESC
                LIMIT :limit
            )
            UNION ALL
            (
                SELECT 2, created_at AS queue_time, id, telegram_file_id, ocr_result, status
                FROM pending
                WHERE is_recent AND NOT is_upload
                    AND NOT EXISTS (SELECT 1 FROM delivered D WHERE D.meme_id = id)
                ORDER BY queue_time DESC
                LIMIT :limit
            )
            UNION ALL
            (
                SELECT 3, created_at AS queue_time, id, telegram_file_id, ocr_result, status
                FROM pending
                WHERE NOT is_recent
                ORDER BY (status = 'published') DESC, queue_time
                LIMIT :limit
            )
        ) tiers
        ORDER BY
            tier,
            (tier = 3 AND status = 'published') DESC,
            CASE WHEN tier = 3 THEN queue_time END,
            queue_time DESC
    """
    ).bindparams(
        limit=limit,
        recent_window_days=RECENT_WINDOW_DAYS,
        recent_delivery_scan_limit=max(RECENT_DELIVERY_SCAN_MINIMUM, served * 100),
    )
    rows = await fetch_all_as(query, {}, row=TierMeme)
    chosen: dict[int, TierMeme] = {}
    quota = 0
    for tiers, share in (({0}, uploads), ({1}, served), ({2}, fresh), ({3}, backlog), ({1, 2}, 0)):
        quota += share
        for row in rows:
            if row.tier in tiers and len(chosen) < quota:
                chosen.setdefault(row.id, row)
    newest_first = sorted(chosen.values(), key=attrgetter("queue_time"), reverse=True)
    return sorted(newest_first, key=attrgetter("tier"))


async def get_crosspost_candidates_to_describe(limit: int) -> list[QueuedMeme]:
    """Recent crosspost top-N (best rank first), then posted memes (newest first), lacking a
    description or the v2 tags."""
    query = text(
        """
        WITH queue AS (
            SELECT meme_id, MIN(policy_rank) AS best_rank, MAX(posted_at) AS posted_at
            FROM (
                SELECT
                    (c->>'meme_id')::int AS meme_id,
                    (c->>'policy_rank')::int AS policy_rank,
                    NULL AS posted_at
                FROM crossposting_decision_log d
                CROSS JOIN LATERAL jsonb_array_elements(d.candidates) c
                WHERE d.decided_at >= now() - (:days * INTERVAL '1 day')
                    AND NOT COALESCE((c->>'pool_sample')::boolean, false)
                UNION ALL
                SELECT meme_id, NULL, created_at
                FROM crossposting
                WHERE created_at >= '2026-04-01'
            ) wanted
            GROUP BY meme_id
        )
        SELECT M.id, M.telegram_file_id, M.ocr_result, M.status
        FROM queue Q
        INNER JOIN meme M ON M.id = Q.meme_id
        WHERE M.type = 'image'
            AND M.status IN ('ok', 'published')
            AND M.telegram_file_id IS NOT NULL
            AND (
                M.ocr_result->>'description' IS NULL
                OR M.ocr_result->>'tags_version' IS NULL
            )
            AND COALESCE((M.ocr_result->>'describe_failures')::int, 0) < 3
        ORDER BY Q.best_rank NULLS LAST, Q.posted_at DESC NULLS LAST, M.id
        LIMIT :limit
    """
    ).bindparams(limit=limit, days=CROSSPOST_CANDIDATE_DAYS)
    return await fetch_all_as(query, {}, row=QueuedMeme)


def is_tag_backfill(existing_ocr: dict[str, object]) -> bool:
    """Already described (description key present, even ""): only the v2 tags may be added."""
    return existing_ocr.get("description") is not None


async def increment_describe_failures(
    meme_id: int, existing_ocr: dict[str, object], reason: str
) -> None:
    """Three counted failures take a permanently broken meme out of the queue."""
    previous = existing_ocr.get("describe_failures")
    failures = (previous if isinstance(previous, int) else 0) + 1
    ocr_result = {**existing_ocr, "describe_failures": failures, "last_failure_reason": reason}
    await execute(meme.update().where(meme.c.id == meme_id).values(ocr_result=ocr_result))


def _text(answer: dict[str, object], key: str) -> str:
    value = answer.get(key)
    return value if isinstance(value, str) else ""


def _content_tags(answer: dict[str, object]) -> dict[str, object]:
    """An invalid or missing tag is stored as None."""
    vulgarity = answer.get("vulgarity")
    tags: dict[str, object] = {
        "vulgarity": vulgarity if type(vulgarity) is int and vulgarity in {0, 1, 2} else None
    }
    for key, choices in CHOICE_TAGS.items():
        choice = _text(answer, key).strip().lower()
        tags[key] = choice if choice in choices else None
    for key in ("relatable", "politics_news", *BOOL_TAGS):
        flag = answer.get(key)
        tags[key] = flag if isinstance(flag, bool) else None
    return tags


async def save_meme_description(
    meme_id: int, existing_ocr: dict[str, object], described: Described
) -> dict[str, object]:
    answer = described.fields
    tags = _content_tags(answer)
    has_v2 = any(tags[key] is not None for key in V2_TAGS)
    update = meme.update().where(meme.c.id == meme_id)
    if is_tag_backfill(existing_ocr):
        if not has_v2:
            await increment_describe_failures(meme_id, existing_ocr, "no v2 tags")
            return existing_ocr
        merged = {
            **existing_ocr,
            **{key: tags[key] for key in V2_TAGS},
            "tags_version": TAGS_VERSION,
            "tags_model": described.model,
        }
        await execute(update.values(ocr_result=merged))
        return merged

    raw = {key: _text(answer, key) for key in ("ocr_text", "description", "language")}
    meme_text = re.sub(OCR_WATERMARK_PATTERN, "", raw["ocr_text"], flags=re.IGNORECASE).strip()
    language = raw["language"].strip().lower() if meme_text else "none"
    merged = {
        **existing_ocr,
        "model": described.model,
        "calculated_at": datetime.now(UTC).isoformat(),
        "raw_result": raw,
        "description": raw["description"],
        "language": language,
        "text": existing_ocr.get("text") or raw["ocr_text"],
        **tags,
    }
    if has_v2:
        merged["tags_version"] = TAGS_VERSION
    if language in LANGUAGES:
        is_local = meme.c.language_code.in_(LOCAL_AUDIENCE_LANGUAGES)
        update = update.values(language_code=case((is_local, meme.c.language_code), else_=language))
    await execute(update.values(ocr_result=merged))
    return merged
