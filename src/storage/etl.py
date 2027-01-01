import logging
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TypedDict

from sqlalchemy import (
    ColumnElement,
    String,
    Table,
    and_,
    case,
    cast,
    func,
    literal,
    or_,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import insert

from src.database import (
    execute,
    fetch_all,
    fetch_all_as,
    meme,
    meme_raw_telegram,
    meme_raw_vk,
    meme_source,
    meme_source_candidate,
)
from src.storage.constants import MemeSourceStatus, MemeSourceType, MemeStatus, MemeType
from src.storage.meme_status import retry_broken_memes
from src.storage.parsers.schemas import TgChannelPostParsingResult, VkGroupPostParsingResult

logger = logging.getLogger(__name__)
_TG_FORWARD_URL_PATTERN = re.compile(
    r"^(?:https?://)?(?:t\.me|telegram\.me)/(?:s/)?([a-zA-Z0-9_]+)(?:/\d+)?/?$",
    re.IGNORECASE,
)
RECENT_POSTS = 10
TOP_VIEWED_POSTS = 5
MIN_SHARE_OF_MEDIAN_VIEWS = 0.3
MIN_SHARE_WITH_LINKS = 0.5
_MEME_COLUMNS = (
    "meme_source_id",
    "raw_meme_id",
    "caption",
    "status",
    "type",
    "language_code",
    "published_at",
)


class UnloadedMeme(TypedDict):
    id: int
    type: MemeType
    content_url: str


@dataclass(frozen=True, slots=True)
class _Platform:
    posts: Table
    media_type: ColumnElement[str]
    media_url: ColumnElement[str]
    min_share_of_median_views: ColumnElement[float]
    original_post: ColumnElement[str]


_TG = meme_raw_telegram.c
_PLATFORMS = {
    MemeSourceType.TELEGRAM: _Platform(
        posts=meme_raw_telegram,
        media_type=case(
            (_TG.media[0]["duration"].astext.is_not(None), "video"),
            (_TG.media[0]["url"].astext.contains(".mp4"), "animation"),
            else_="image",
        ),
        media_url=_TG.media[0]["url"].astext,
        min_share_of_median_views=case(
            (
                and_(func.jsonb_typeof(_TG.out_links) == "array", _TG.out_links[0].is_not(None)),
                MIN_SHARE_WITH_LINKS,
            ),
            else_=MIN_SHARE_OF_MEDIAN_VIEWS,
        ),
        original_post=func.coalesce(_TG.forwarded_url, cast(_TG.id, String)),
    ),
    MemeSourceType.VK: _Platform(
        posts=meme_raw_vk,
        media_type=literal("image"),
        media_url=meme_raw_vk.c.media[0].astext,
        min_share_of_median_views=literal(MIN_SHARE_OF_MEDIAN_VIEWS),
        original_post=cast(meme_raw_vk.c.id, String),
    ),
}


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
    table: Table, meme_source_id: int, posts: list[Post]
) -> list[Post]:
    """Store the posts and return those that were not stored before."""
    by_id = {post.post_id: post for post in posts}
    stored = await fetch_all(
        select(table.c.post_id)
        .where(table.c.meme_source_id == meme_source_id)
        .where(table.c.post_id.in_(list(by_id)))
    )
    new_ids = by_id.keys() - {row["post_id"] for row in stored}

    rows = [post.model_dump() | {"meme_source_id": meme_source_id} for post in by_id.values()]
    statement = insert(table).values(rows)
    changed = {name: statement.excluded[name] for name in rows[0]}
    updated_at = datetime.now(UTC).replace(tzinfo=None)
    await execute(
        statement.on_conflict_do_update(
            index_elements=("meme_source_id", "post_id"),
            set_={**changed, "updated_at": updated_at},
        )
    )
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
    meme_source_id: int, vk_posts: list[VkGroupPostParsingResult]
) -> None:
    await _upsert_raw_posts(meme_raw_vk, meme_source_id, vk_posts)


async def _discover_source_candidates(
    meme_source_id: int, new_posts: list[TgChannelPostParsingResult]
) -> None:
    """Count forwards from channels we do not track; only new posts, so nothing counts twice."""
    forwards: defaultdict[str, list[int]] = defaultdict(list)
    for post in new_posts:
        url = normalize_telegram_channel_url(post.forwarded_url or "")
        if url is not None:
            forwards[url].append(post.post_id)
    known = await fetch_all(select(meme_source.c.url).where(meme_source.c.url.in_(list(forwards))))
    tracked = {row["url"] for row in known}

    for url, post_ids in forwards.items():
        if url in tracked:
            continue
        await execute(
            insert(meme_source_candidate)
            .values(
                type=MemeSourceType.TELEGRAM,
                url=url,
                times_forwarded=len(post_ids),
                sample_meme_source_id=meme_source_id,
                sample_meme_raw_telegram_post_id=post_ids[0],
            )
            .on_conflict_do_update(
                index_elements=["url"],
                set_={
                    "times_forwarded": meme_source_candidate.c.times_forwarded + len(post_ids),
                    "last_seen_at": text("now()"),
                    "updated_at": text("now()"),
                },
            )
        )


def _is_wanted(posts: Table, meme_source_id: int | None) -> ColumnElement[bool]:
    """Fresh posts of every source, or all stored posts of the given one."""
    if meme_source_id is not None:
        return posts.c.meme_source_id == meme_source_id
    return func.coalesce(posts.c.updated_at, posts.c.created_at) >= func.now() - timedelta(days=1)


async def create_memes_from_posts(
    source_type: MemeSourceType, meme_source_id: int | None = None
) -> None:
    """The gates are in ADR-0010; an existing meme keeps its corrected caption and language."""
    platform = _PLATFORMS[source_type]
    post = platform.posts.c
    usual = (
        select(
            post.meme_source_id,
            func.percentile_cont(0.5).within_group(post.views).label("median_views"),
        )
        .where(_is_wanted(platform.posts, None), post.views > 0)
        .group_by(post.meme_source_id)
        .cte()
        .prefix_with("MATERIALIZED")
    )
    by_date = (post.date.desc(), post.post_id.desc(), post.id.desc())
    recent = (
        select(
            post.meme_source_id,
            post.id.label("raw_meme_id"),
            post.content.label("caption"),
            literal(MemeStatus.CREATED.value).label("status"),
            platform.media_type.label("type"),
            meme_source.c.language_code,
            post.date.label("published_at"),
            post.views,
            post.media,
            platform.original_post.label("original_post"),
            platform.min_share_of_median_views.label("min_share"),
            func.row_number().over(partition_by=post.meme_source_id, order_by=by_date).label("age"),
        )
        .join(meme_source)
        .where(meme_source.c.status == MemeSourceStatus.PARSING_ENABLED)
        .where(_is_wanted(platform.posts, meme_source_id))
        .subquery()
    ).c
    place = func.row_number().over(
        partition_by=recent.meme_source_id, order_by=(recent.views.desc(), recent.age)
    )
    top = select(*recent, place.label("place")).where(recent.age <= RECENT_POSTS).subquery().c
    new_memes = (
        select(*(top[column] for column in _MEME_COLUMNS))
        .outerjoin(usual, usual.c.meme_source_id == top.meme_source_id)
        .where(top.place <= TOP_VIEWED_POSTS)
        .where(func.jsonb_typeof(top.media) == "array")
        .where(top.media[0].is_not(None), top.media[1].is_(None))
        .where(
            or_(
                top.views == 0,
                usual.c.median_views.is_(None),
                top.views >= usual.c.median_views * top.min_share,
            )
        )
        .distinct(top.original_post)
    )
    await execute(
        insert(meme)
        .from_select(_MEME_COLUMNS, new_memes)
        .on_conflict_do_nothing(index_elements=["meme_source_id", "raw_meme_id"])
    )
    await retry_broken_memes()


async def get_unloaded_memes(
    source_type: MemeSourceType, meme_source_id: int | None = None
) -> list[UnloadedMeme]:
    """Memes of parsing_enabled sources that are not stored in Telegram yet."""
    platform = _PLATFORMS[source_type]
    post = platform.posts.c
    query = (
        select(meme.c.id, meme.c.type, platform.media_url.label("content_url"))
        .join(meme_source, meme_source.c.id == meme.c.meme_source_id)
        .join(
            platform.posts,
            and_(post.id == meme.c.raw_meme_id, post.meme_source_id == meme.c.meme_source_id),
        )
        .where(meme_source.c.type == source_type)
        .where(meme_source.c.status == MemeSourceStatus.PARSING_ENABLED)
        .where(
            or_(
                meme.c.telegram_file_id.is_(None),
                meme.c.status == MemeStatus.BROKEN_CONTENT_LINK,
            )
        )
        .where(platform.media_url.is_not(None))
        .where(_is_wanted(platform.posts, meme_source_id))
        .order_by(meme.c.published_at.desc())
        .limit(100)
    )
    return await fetch_all_as(query, {}, row=UnloadedMeme)
