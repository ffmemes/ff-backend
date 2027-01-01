import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, NamedTuple, TypedDict

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from src.database import (
    engine,
    execute,
    fetch_all_as,
    fetch_one_as,
    meme_source,
    meme_source_candidate,
    meme_source_candidate_poll,
    meme_source_candidate_vote,
)
from src.storage.constants import MemeSourceStatus
from src.storage.etl import insert_parsed_posts_from_telegram
from src.storage.moderation import advance_meme_source
from src.storage.parsers.schemas import TgChannelPostParsingResult
from src.storage.parsers.tg import fetch_telegram_posts
from src.storage.service import Source

VOTE_ADD_SOURCE = 1
VOTE_SKIP_SOURCE = 2
CANDIDATE_POSTS = 20

logger = logging.getLogger(__name__)
_CYRILLIC = re.compile(r"[\u0400-\u04FF]")


class Candidate(TypedDict):
    id: int
    url: str
    status: Literal["discovered", "prepared"]
    times_forwarded: int


class Poll(NamedTuple):
    id: int
    candidate_id: int
    chat_id: int
    message_id: int | None
    prepared_meme_source_id: int | None
    status: str
    closes_at: datetime


POLL_COLUMNS = [meme_source_candidate_poll.c[name] for name in Poll._fields]


@dataclass(frozen=True, slots=True)
class VoteCounts:
    yes: int
    no: int

    @property
    def total(self) -> int:
        return self.yes + self.no


@dataclass(frozen=True, slots=True)
class VoteRecorded:
    counts: VoteCounts
    changed: bool


@dataclass(frozen=True, slots=True)
class VoteRefused:
    reason: Literal["not_found", "closed"]


async def move_candidate(
    candidate_id: int,
    source_id: int | None,
    status: Literal["prepared", "promoted", "dismissed"],
    reason: str | None = None,
) -> None:
    """A candidate that a moderator promoted or dismissed meanwhile stays so."""
    await execute(
        meme_source_candidate.update()
        .where(meme_source_candidate.c.id == candidate_id)
        .where(meme_source_candidate.c.status.in_(("discovered", "prepared")))
        .values(status=status, promoted_meme_source_id=source_id, dismissed_reason=reason)
    )


async def dismiss_candidate(
    candidate_id: int, source_id: int | None, moderator_id: str, reason: str
) -> None:
    if source_id is not None:
        await advance_meme_source(source_id, moderator_id, status=MemeSourceStatus.PARSING_DISABLED)
    await move_candidate(candidate_id, source_id, "dismissed", reason)


async def select_source_candidate() -> Candidate | None:
    return await fetch_one_as(
        text(
            """
            SELECT c.*
            FROM meme_source_candidate c
            LEFT JOIN meme_source ms ON ms.url = c.url
            WHERE c.type = 'telegram'
              AND (
                  c.status = 'prepared'
                  OR (c.status = 'discovered' AND COALESCE(ms.status, '') IN ('', 'in_moderation'))
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM meme_source_candidate_poll p
                  WHERE p.candidate_id = c.id AND p.status != 'cancelled'
              )
            ORDER BY c.times_forwarded DESC, c.last_seen_at DESC
            LIMIT 1
            """
        ),
        {},
        row=Candidate,
    )


def _is_russian(posts: list[TgChannelPostParsingResult]) -> bool:
    texts = [post.content for post in posts]
    for post in posts:
        preview = post.link_preview or {}
        texts += [preview.get(key) for key in ("siteName", "title", "description")]
    return any(_CYRILLIC.search(text or "") for text in texts)


async def prepare_source(candidate: Candidate) -> int | None:
    """Store recent posts of a Russian channel for the vote; None if there is nothing to vote on."""
    by_url = select(meme_source).where(meme_source.c.url == candidate["url"])
    source = await fetch_one_as(by_url, {}, row=Source)
    if source is not None and source["status"] == MemeSourceStatus.PARSING_ENABLED:
        await move_candidate(candidate["id"], source["id"], "promoted")
        return None
    if candidate["status"] == "prepared":
        return None if source is None else source["id"]

    try:
        posts = await fetch_telegram_posts(candidate["url"].split("/")[-1], CANDIDATE_POSTS)
    except Exception:
        logger.exception("Could not read source candidate %s", candidate["url"])
        return None
    if source is None:
        added = {"url": candidate["url"], "type": "telegram", "status": "in_moderation"}
        await execute(insert(meme_source).values(added).on_conflict_do_nothing())
        [source] = await fetch_all_as(by_url, {}, row=Source)
    if not _is_russian(posts):
        reason = "non_ru_no_cyrillic" if posts else "daily_source_vote:no_public_posts"
        await dismiss_candidate(candidate["id"], source["id"], "source-vote:prepare", reason)
        return None

    await insert_parsed_posts_from_telegram(source["id"], posts, discover_candidates=False)
    await advance_meme_source(source["id"], "source-vote:prepare", language_code="ru")
    await move_candidate(candidate["id"], source["id"], "prepared")
    return source["id"]


async def lock_poll(conn: AsyncConnection, poll_id: int) -> Poll | None:
    query = select(*POLL_COLUMNS).where(meme_source_candidate_poll.c.id == poll_id)
    row = (await conn.execute(query.with_for_update())).first()
    return None if row is None else Poll(*row)


async def count_votes(conn: AsyncConnection, poll_id: int) -> VoteCounts:
    query = text("SELECT vote FROM meme_source_candidate_vote WHERE poll_id = :poll_id")
    votes = (await conn.scalars(query, {"poll_id": poll_id})).all()
    return VoteCounts(votes.count(VOTE_ADD_SOURCE), votes.count(VOTE_SKIP_SOURCE))


async def record_source_candidate_vote(
    poll_id: int, user_id: int, vote: int
) -> VoteRecorded | VoteRefused:
    now = datetime.now(UTC).replace(tzinfo=None)
    async with engine.begin() as conn:
        poll = await lock_poll(conn, poll_id)
        if poll is None:
            return VoteRefused("not_found")
        if poll.status != "open" or poll.closes_at <= now:
            return VoteRefused("closed")

        votes = meme_source_candidate_vote
        key = {"poll_id": poll_id, "user_id": user_id}
        previous = await conn.scalar(select(votes.c.vote).filter_by(**key))
        await conn.execute(
            insert(votes)
            .values(**key, vote=vote)
            .on_conflict_do_update(index_elements=list(key), set_={"vote": vote, "updated_at": now})
        )
        counts = await count_votes(conn, poll_id)
    return VoteRecorded(counts, changed=previous not in (None, vote))
