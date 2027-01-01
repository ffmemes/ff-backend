import logging
import re
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import Table, select, text
from sqlalchemy.dialects.postgresql import insert

from src.database import (
    execute,
    fetch_all,
    meme,
    meme_raw_telegram,
    meme_raw_vk,
    meme_source_candidate,
)
from src.storage.constants import MemeSourceType
from src.storage.meme_status import retry_broken_memes
from src.storage.parsers.schemas import (
    TgChannelPostParsingResult,
    VkGroupPostParsingResult,
)

logger = logging.getLogger(__name__)
_TG_FORWARD_URL_PATTERN = re.compile(
    r"^(?:https?://)?(?:t\.me|telegram\.me)/(?:s/)?([a-zA-Z0-9_]+)(?:/\d+)?/?$",
    re.IGNORECASE,
)
TG_RECENT_POSTS_WINDOW = 10
TG_TOP_VIEWED_POSTS_LIMIT = 5


def normalize_telegram_channel_url(forwarded_url: str) -> str | None:
    """Canonical https://t.me/<channel>, or None for private, invite and other links."""
    cleaned = forwarded_url.strip().split("?", 1)[0].split("#", 1)[0]
    match = _TG_FORWARD_URL_PATTERN.match(cleaned)
    if not match:
        return None
    username = match.group(1).lower()
    if username in {"joinchat", "addstickers", "share", "proxy"}:
        return None
    return f"https://t.me/{username}"


async def _upsert_raw_posts[Post: (TgChannelPostParsingResult, VkGroupPostParsingResult)](
    table: Table,
    meme_source_id: int,
    posts: list[Post],
) -> list[Post]:
    """Store the posts and return those that were not stored before."""
    by_id = {post.post_id: post for post in posts}
    stored = await fetch_all(
        select(table.c.post_id)
        .where(table.c.meme_source_id == meme_source_id)
        .where(table.c.post_id.in_(list(by_id)))
    )
    new_ids = by_id.keys() - {row["post_id"] for row in stored}
    logger.info("Going to insert %s new posts.", len(new_ids))

    rows = [post.model_dump() | {"meme_source_id": meme_source_id} for post in by_id.values()]
    statement = insert(table).values(rows)
    keys = ("meme_source_id", "post_id")
    changed: dict[str, object] = {
        name: statement.excluded[name] for name in rows[0] if name not in keys
    }
    changed["updated_at"] = datetime.now(UTC).replace(tzinfo=None)
    await execute(statement.on_conflict_do_update(index_elements=keys, set_=changed))
    return [post for post_id, post in by_id.items() if post_id in new_ids]


async def insert_parsed_posts_from_telegram(
    meme_source_id: int,
    telegram_posts: list[TgChannelPostParsingResult],
    *,
    discover_candidates: bool = True,
) -> None:
    new_posts = await _upsert_raw_posts(meme_raw_telegram, meme_source_id, telegram_posts)
    if discover_candidates:
        await _discover_source_candidates(meme_source_id, new_posts)


async def insert_parsed_posts_from_vk(
    meme_source_id: int,
    vk_posts: list[VkGroupPostParsingResult],
) -> None:
    await _upsert_raw_posts(meme_raw_vk, meme_source_id, vk_posts)


async def _discover_source_candidates(
    meme_source_id: int,
    new_posts: list[TgChannelPostParsingResult],
) -> None:
    """Count forwards from channels we do not track; only new posts, so nothing counts twice."""
    forwards: defaultdict[str, list[int]] = defaultdict(list)
    for post in new_posts:
        url = normalize_telegram_channel_url(post.forwarded_url or "")
        if url is not None:
            forwards[url].append(post.post_id)
    if not forwards:
        return

    tracked_rows = await fetch_all(
        text("SELECT url FROM meme_source WHERE url = ANY(:urls)"),
        {"urls": list(forwards)},
    )
    tracked = {row["url"] for row in tracked_rows}

    for url, post_ids in forwards.items():
        if url in tracked:
            continue
        await execute(
            insert(meme_source_candidate)
            .values(
                type=MemeSourceType.TELEGRAM.value,
                url=url,
                status="discovered",
                times_forwarded=len(post_ids),
                sample_meme_source_id=meme_source_id,
                sample_meme_raw_telegram_post_id=post_ids[0],
            )
            .on_conflict_do_update(
                index_elements=[meme_source_candidate.c.url],
                set_={
                    "times_forwarded": meme_source_candidate.c.times_forwarded + len(post_ids),
                    "last_seen_at": text("now()"),
                    "updated_at": text("now()"),
                },
            )
        )


async def etl_memes_from_raw_telegram_posts(
    meme_source_ids: list[int] | None = None,
    *,
    fresh_only: bool = True,
) -> None:
    """Promote raw posts of parsing_enabled sources that pass the gates (ADR-0010)."""
    transformed_memes = await fetch_all(
        text(
            """
                WITH source_medians AS (
                    SELECT
                        meme_source_id,
                        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY views) AS median_views
                    FROM meme_raw_telegram
                    WHERE COALESCE(updated_at, created_at) >= NOW() - INTERVAL '24 hours'
                      AND views > 0
                    GROUP BY meme_source_id
                ),
                latest_source_posts AS (
                    SELECT
                        MRT.id,
                        ROW_NUMBER() OVER (
                            PARTITION BY MRT.meme_source_id
                            ORDER BY MRT.date DESC, MRT.post_id DESC, MRT.id DESC
                        ) AS recent_rank
                    FROM meme_raw_telegram MRT
                    INNER JOIN meme_source MS
                        ON MS.id = MRT.meme_source_id
                    WHERE MS.status = 'parsing_enabled'
                        AND (
                            NOT :filter_meme_source_ids
                            OR MRT.meme_source_id = ANY(:meme_source_ids)
                        )
                        AND (
                            NOT :fresh_only
                            OR COALESCE(MRT.updated_at, MRT.created_at) >= NOW() - INTERVAL '24 hours'
                        )
                ),
                top_viewed_recent_posts AS (
                    SELECT id
                    FROM (
                        SELECT
                            MRT.id,
                            ROW_NUMBER() OVER (
                                PARTITION BY MRT.meme_source_id
                                ORDER BY MRT.views DESC, MRT.date DESC, MRT.post_id DESC, MRT.id DESC
                            ) AS views_rank
                        FROM meme_raw_telegram MRT
                        INNER JOIN latest_source_posts LSP
                            ON LSP.id = MRT.id
                        WHERE LSP.recent_rank <= :recent_posts_window
                    ) ranked_recent
                    WHERE views_rank <= :top_viewed_posts_limit
                )
                SELECT
                    DISTINCT ON (COALESCE(MRT.forwarded_url, random()::text))
                    MRT.meme_source_id,
                    MRT.id AS raw_meme_id,
                    MRT.content AS caption,
                    'created' AS status,
                    CASE
                        WHEN media->0->>'duration' IS NOT NULL THEN 'video'
                        WHEN media->0->>'url' LIKE '%.mp4%' THEN 'animation'
                        ELSE 'image'
                    END AS type,
                    MS.language_code AS language_code,
                    MRT.date AS published_at
                FROM meme_raw_telegram MRT
                INNER JOIN meme_source MS
                    ON MS.id = MRT.meme_source_id
                LEFT JOIN source_medians SM
                    ON SM.meme_source_id = MRT.meme_source_id
                INNER JOIN top_viewed_recent_posts TVRP
                    ON TVRP.id = MRT.id
                WHERE 1=1
                    AND MS.status = 'parsing_enabled'
                    AND (
                        NOT :filter_meme_source_ids
                        OR MRT.meme_source_id = ANY(:meme_source_ids)
                    )
                    AND JSONB_ARRAY_LENGTH(
                        CASE
                            WHEN JSONB_TYPEOF(MRT.media) = 'array' THEN MRT.media
                            ELSE '[]'::jsonb
                        END
                    ) = 1
                    AND (
                        NOT :fresh_only
                        OR COALESCE(MRT.updated_at, MRT.created_at) >= NOW() - INTERVAL '24 hours'
                    )
                    AND (
                        MRT.views = 0
                        OR SM.median_views IS NULL
                        OR MRT.views >= SM.median_views * 0.3
                    )
                    AND NOT (
                        JSONB_ARRAY_LENGTH(
                            CASE
                                WHEN JSONB_TYPEOF(COALESCE(MRT.out_links, '[]'::jsonb)) = 'array'
                                THEN COALESCE(MRT.out_links, '[]'::jsonb)
                                ELSE '[]'::jsonb
                            END
                        ) > 0
                        AND MRT.views > 0
                        AND SM.median_views IS NOT NULL
                        AND MRT.views < SM.median_views * 0.5
                    )
            """  # noqa: E501
        ),
        {
            "filter_meme_source_ids": meme_source_ids is not None,
            "meme_source_ids": meme_source_ids or [],
            "fresh_only": fresh_only,
            "recent_posts_window": TG_RECENT_POSTS_WINDOW,
            "top_viewed_posts_limit": TG_TOP_VIEWED_POSTS_LIMIT,
        },
    )

    await create_new_memes(transformed_memes)


async def etl_memes_from_raw_vk_posts(
    meme_source_ids: list[int] | None = None,
    *,
    fresh_only: bool = True,
) -> None:
    """The same gates as Telegram, without the ad filter (ADR-0010)."""
    media_len_sql = """
        JSONB_ARRAY_LENGTH(
            CASE
                WHEN JSONB_TYPEOF(MRV.media) = 'array' THEN MRV.media
                ELSE '[]'::jsonb
            END
        ) = 1
    """
    transformed_memes = await fetch_all(
        text(
            f"""
                WITH source_medians AS (
                    SELECT
                        meme_source_id,
                        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY views) AS median_views
                    FROM meme_raw_vk
                    WHERE COALESCE(updated_at, created_at) >= NOW() - INTERVAL '24 hours'
                      AND views > 0
                    GROUP BY meme_source_id
                ),
                latest_source_posts AS (
                    SELECT
                        MRV.id,
                        ROW_NUMBER() OVER (
                            PARTITION BY MRV.meme_source_id
                            ORDER BY MRV.date DESC, MRV.post_id DESC, MRV.id DESC
                        ) AS recent_rank
                    FROM meme_raw_vk MRV
                    INNER JOIN meme_source MS
                        ON MS.id = MRV.meme_source_id
                    WHERE MS.status = 'parsing_enabled'
                        AND MS.type = 'vk'
                        AND (
                            NOT :filter_meme_source_ids
                            OR MRV.meme_source_id = ANY(:meme_source_ids)
                        )
                        AND (
                            NOT :fresh_only
                            OR COALESCE(MRV.updated_at, MRV.created_at)
                                >= NOW() - INTERVAL '24 hours'
                        )
                ),
                top_viewed_recent_posts AS (
                    SELECT id
                    FROM (
                        SELECT
                            MRV.id,
                            ROW_NUMBER() OVER (
                                PARTITION BY MRV.meme_source_id
                                ORDER BY MRV.views DESC, MRV.date DESC,
                                         MRV.post_id DESC, MRV.id DESC
                            ) AS views_rank
                        FROM meme_raw_vk MRV
                        INNER JOIN latest_source_posts LSP
                            ON LSP.id = MRV.id
                        WHERE LSP.recent_rank <= :recent_posts_window
                    ) ranked_recent
                    WHERE views_rank <= :top_viewed_posts_limit
                )
                SELECT
                    MRV.meme_source_id,
                    MRV.id AS raw_meme_id,
                    MRV.content AS caption,
                    'created' AS status,
                    'image' AS type,
                    MS.language_code AS language_code,
                    MRV.date AS published_at
                FROM meme_raw_vk AS MRV
                INNER JOIN meme_source AS MS
                    ON MS.id = MRV.meme_source_id
                LEFT JOIN source_medians SM
                    ON SM.meme_source_id = MRV.meme_source_id
                INNER JOIN top_viewed_recent_posts TVRP
                    ON TVRP.id = MRV.id
                WHERE 1=1
                    AND MS.status = 'parsing_enabled'
                    AND MS.type = 'vk'
                    AND (
                        NOT :filter_meme_source_ids
                        OR MRV.meme_source_id = ANY(:meme_source_ids)
                    )
                    AND {media_len_sql}
                    AND (
                        NOT :fresh_only
                        OR COALESCE(MRV.updated_at, MRV.created_at)
                            >= NOW() - INTERVAL '24 hours'
                    )
                    AND (
                        MRV.views = 0
                        OR SM.median_views IS NULL
                        OR MRV.views >= SM.median_views * 0.3
                    )
            """
        ),
        {
            "filter_meme_source_ids": meme_source_ids is not None,
            "meme_source_ids": meme_source_ids or [],
            "fresh_only": fresh_only,
            "recent_posts_window": TG_RECENT_POSTS_WINDOW,
            "top_viewed_posts_limit": TG_TOP_VIEWED_POSTS_LIMIT,
        },
    )

    await create_new_memes(transformed_memes)


async def create_new_memes(new_memes: list[dict[str, object]]) -> None:
    """Insert posts as memes; an existing meme keeps its corrected caption and language."""
    if new_memes:
        await execute(
            insert(meme)
            .values(new_memes)
            .on_conflict_do_nothing(index_elements=["meme_source_id", "raw_meme_id"])
        )
    await retry_broken_memes()
