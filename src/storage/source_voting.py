import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection
from telegram import Bot
from telegram.error import TelegramError

from src.database import (
    engine,
    execute,
    fetch_one,
    meme_source,
    meme_source_candidate,
    meme_source_candidate_poll,
    meme_source_candidate_vote,
)
from src.storage.constants import MemeSourceStatus, MemeSourceType
from src.storage.etl import insert_parsed_posts_from_telegram
from src.storage.moderation import advance_meme_source
from src.storage.parsers.schemas import TgChannelPostParsingResult
from src.storage.parsers.tg import TelegramChannelScraper
from src.storage.source_vote_reports import post_next_day_source_report
from src.tgbot.constants import TELEGRAM_MODERATOR_CHAT_ID
from src.tgbot.senders.keyboards import source_candidate_vote_keyboard

POLL_STATUS_DRAFT = "draft"
POLL_STATUS_OPEN = "open"
POLL_STATUS_PASSED = "passed"
POLL_STATUS_REJECTED = "rejected"
POLL_STATUS_EXPIRED_NO_QUORUM = "expired_no_quorum"
POLL_STATUS_CANCELLED = "cancelled"

CANDIDATE_STATUS_DISCOVERED = "discovered"
CANDIDATE_STATUS_PREPARED = "prepared"
CANDIDATE_STATUS_PROMOTED = "promoted"
CANDIDATE_STATUS_DISMISSED = "dismissed"

VOTE_ADD_SOURCE = 1
VOTE_SKIP_SOURCE = 2

SOURCE_VOTE_QUORUM = 3
SOURCE_VOTE_MIN_LIKES = 2
SOURCE_VOTE_LIKE_SHARE_THRESHOLD = 0.30
SOURCE_VOTE_WINDOW = timedelta(days=6)
CANDIDATE_POSTS = 20

logger = logging.getLogger(__name__)
_CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")


def _utcnow() -> datetime:
    return datetime.utcnow()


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
    reason: Literal["invalid_vote", "not_found", "wrong_chat", "closed"]


@dataclass(frozen=True, slots=True)
class PollClosed:
    status: str
    counts: VoteCounts


@dataclass(frozen=True, slots=True)
class PollNotClosed:
    reason: Literal["not_found", "already_closed", "not_due"]


def extract_cyrillic_evidence(posts: list[TgChannelPostParsingResult]) -> str | None:
    for post in posts:
        preview = post.link_preview or {}
        for fragment in (post.content, *map(preview.get, ("siteName", "title", "description"))):
            if isinstance(fragment, str) and _CYRILLIC_RE.search(fragment):
                return " ".join(fragment.split())[:240]
    return None


async def fetch_telegram_candidate_posts(source_url: str) -> list[TgChannelPostParsingResult]:
    username = source_url.rstrip("/").split("/")[-1]
    return await TelegramChannelScraper(username).get_items(CANDIDATE_POSTS)


async def _get_meme_source_by_url(url: str) -> dict[str, Any] | None:
    return await fetch_one(select(meme_source).where(meme_source.c.url == url))


async def _mark_candidate(
    candidate_id: int,
    *,
    status: str,
    dismissed_reason: str | None = None,
    promoted_meme_source_id: int | None = None,
    expected_status: str | None = None,
) -> dict[str, Any] | None:
    update_stmt = meme_source_candidate.update().where(meme_source_candidate.c.id == candidate_id)
    if expected_status is not None:
        update_stmt = update_stmt.where(meme_source_candidate.c.status == expected_status)

    values: dict[str, Any] = {
        "status": status,
        "updated_at": _utcnow(),
    }
    if dismissed_reason is not None:
        values["dismissed_reason"] = dismissed_reason
    if promoted_meme_source_id is not None:
        values["promoted_meme_source_id"] = promoted_meme_source_id

    return await fetch_one(update_stmt.values(**values).returning(meme_source_candidate))


async def _create_or_reuse_prepared_source(
    candidate: dict[str, Any],
) -> dict[str, Any] | None:
    existing = await _get_meme_source_by_url(candidate["url"])
    if existing is not None:
        return existing

    insert_statement = (
        insert(meme_source)
        .values(
            {
                "url": candidate["url"],
                "type": candidate["type"],
                "status": MemeSourceStatus.IN_MODERATION.value,
            }
        )
        .on_conflict_do_update(
            index_elements=(meme_source.c.url,),
            set_={"updated_at": _utcnow()},
        )
        .returning(meme_source)
    )
    return await fetch_one(insert_statement)


def _source_is_parsing_enabled(source: dict[str, Any] | None) -> bool:
    return source is not None and source["status"] == MemeSourceStatus.PARSING_ENABLED.value


async def _already_enabled_candidate_result(
    candidate: dict[str, Any],
    source: dict[str, Any],
    *,
    expected_status: str,
) -> dict[str, Any]:
    await _mark_candidate(
        candidate["id"],
        status=CANDIDATE_STATUS_PROMOTED,
        promoted_meme_source_id=source["id"],
        expected_status=expected_status,
    )
    return {"status": "already_enabled", "candidate": candidate, "source": source}


async def _prepared_candidate_result(candidate: dict[str, Any]) -> dict[str, Any]:
    source = None
    if candidate["promoted_meme_source_id"]:
        source = await fetch_one(
            select(meme_source).where(meme_source.c.id == candidate["promoted_meme_source_id"])
        )
    if _source_is_parsing_enabled(source):
        return await _already_enabled_candidate_result(
            candidate,
            source,
            expected_status=CANDIDATE_STATUS_PREPARED,
        )
    return {"status": CANDIDATE_STATUS_PREPARED, "candidate": candidate, "source": source}


async def _dismiss_unsupported_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    await _mark_candidate(
        candidate["id"],
        status=CANDIDATE_STATUS_DISMISSED,
        dismissed_reason="daily_source_vote:unsupported_type",
        expected_status=CANDIDATE_STATUS_DISCOVERED,
    )
    return {"status": "unsupported_type", "candidate": candidate, "source": None}


async def _disabled_source_candidate_result(
    candidate: dict[str, Any],
    source: dict[str, Any],
    *,
    status: str,
    reason: str,
    posts_count: int,
) -> dict[str, Any]:
    await advance_meme_source(
        source["id"],
        moderator_id="source-vote:prepare",
        status=MemeSourceStatus.PARSING_DISABLED.value,
        trigger_parse=False,
    )
    await _mark_candidate(
        candidate["id"],
        status=CANDIDATE_STATUS_DISMISSED,
        dismissed_reason=reason,
        promoted_meme_source_id=source["id"],
        expected_status=CANDIDATE_STATUS_DISCOVERED,
    )
    return {
        "status": status,
        "candidate": candidate,
        "source": source,
        "posts_count": posts_count,
    }


async def _prepare_candidate_with_posts(
    candidate: dict[str, Any],
    source: dict[str, Any],
    posts: list[TgChannelPostParsingResult],
) -> dict[str, Any]:
    evidence = extract_cyrillic_evidence(posts)
    if not posts:
        return await _disabled_source_candidate_result(
            candidate,
            source,
            status="no_public_posts",
            reason="daily_source_vote:no_public_posts",
            posts_count=0,
        )
    if evidence is None:
        return await _disabled_source_candidate_result(
            candidate,
            source,
            status="non_ru_no_cyrillic",
            reason="non_ru_no_cyrillic",
            posts_count=len(posts),
        )

    await insert_parsed_posts_from_telegram(source["id"], posts, discover_candidates=False)
    source_result = await advance_meme_source(
        source["id"],
        moderator_id="source-vote:prepare",
        language_code="ru",
        trigger_parse=False,
    )
    prepared_candidate = await _mark_candidate(
        candidate["id"],
        status=CANDIDATE_STATUS_PREPARED,
        promoted_meme_source_id=source["id"],
        expected_status=CANDIDATE_STATUS_DISCOVERED,
    )

    return {
        "status": "prepared",
        "candidate": prepared_candidate or candidate,
        "source": source_result["source"],
        "posts_count": len(posts),
        "cyrillic_evidence": evidence,
    }


async def prepare_source_candidate(
    candidate_id: int,
    *,
    posts: list[TgChannelPostParsingResult] | None = None,
) -> dict[str, Any]:
    candidate = await fetch_one(
        select(meme_source_candidate).where(meme_source_candidate.c.id == candidate_id)
    )
    if candidate is None:
        return {"status": "not_found", "candidate": None, "source": None}
    if candidate["status"] == CANDIDATE_STATUS_PREPARED:
        return await _prepared_candidate_result(candidate)
    if candidate["status"] != CANDIDATE_STATUS_DISCOVERED:
        return {"status": candidate["status"], "candidate": candidate, "source": None}
    if candidate["type"] != MemeSourceType.TELEGRAM.value:
        return await _dismiss_unsupported_candidate(candidate)

    source = await _get_meme_source_by_url(candidate["url"])
    if _source_is_parsing_enabled(source):
        return await _already_enabled_candidate_result(
            candidate,
            source,
            expected_status=CANDIDATE_STATUS_DISCOVERED,
        )

    if posts is None:
        try:
            posts = await fetch_telegram_candidate_posts(candidate["url"])
        except Exception:
            return {"status": "prepare_failed", "candidate": candidate, "source": source}

    source = source or await _create_or_reuse_prepared_source(candidate)
    if source is None:
        return {"status": "source_create_failed", "candidate": candidate, "source": None}
    if _source_is_parsing_enabled(source):
        return await _already_enabled_candidate_result(
            candidate,
            source,
            expected_status=CANDIDATE_STATUS_DISCOVERED,
        )
    return await _prepare_candidate_with_posts(candidate, source, posts)


async def _vote_counts(conn: AsyncConnection, poll_id: int) -> VoteCounts:
    result = await conn.execute(
        text(
            """
            SELECT vote, COUNT(*) AS voters
            FROM meme_source_candidate_vote
            WHERE poll_id = :poll_id
            GROUP BY vote
            """
        ),
        {"poll_id": poll_id},
    )
    voters = {row.vote: row.voters for row in result}
    return VoteCounts(voters.get(VOTE_ADD_SOURCE, 0), voters.get(VOTE_SKIP_SOURCE, 0))


async def get_source_candidate_poll(poll_id: int) -> dict[str, Any] | None:
    return await fetch_one(
        select(meme_source_candidate_poll).where(meme_source_candidate_poll.c.id == poll_id)
    )


async def _get_source_candidate_poll_for_update(
    conn: AsyncConnection,
    poll_id: int,
) -> dict[str, Any] | None:
    result = await conn.execute(
        select(meme_source_candidate_poll)
        .where(meme_source_candidate_poll.c.id == poll_id)
        .with_for_update()
    )
    row = result.first()
    return row._asdict() if row is not None else None


async def get_active_source_candidate_poll() -> dict[str, Any] | None:
    return await fetch_one(
        select(meme_source_candidate_poll)
        .where(meme_source_candidate_poll.c.status.in_([POLL_STATUS_DRAFT, POLL_STATUS_OPEN]))
        .order_by(meme_source_candidate_poll.c.created_at.asc())
        .limit(1)
    )


async def get_due_source_candidate_poll(now: datetime | None = None) -> dict[str, Any] | None:
    now = now or _utcnow()
    return await fetch_one(
        select(meme_source_candidate_poll)
        .where(meme_source_candidate_poll.c.status == POLL_STATUS_OPEN)
        .where(meme_source_candidate_poll.c.closes_at <= now)
        .order_by(meme_source_candidate_poll.c.closes_at.asc())
        .limit(1)
    )


async def record_source_candidate_vote(
    *,
    poll_id: int,
    user_id: int,
    vote: int,
    chat_id: int,
    now: datetime | None = None,
) -> VoteRecorded | VoteRefused:
    now = now or _utcnow()
    if vote not in (VOTE_ADD_SOURCE, VOTE_SKIP_SOURCE):
        return VoteRefused("invalid_vote")

    async with engine.begin() as conn:
        poll = await _get_source_candidate_poll_for_update(conn, poll_id)
        if poll is None:
            return VoteRefused("not_found")
        if chat_id != TELEGRAM_MODERATOR_CHAT_ID or poll["chat_id"] != chat_id:
            return VoteRefused("wrong_chat")
        if poll["status"] != POLL_STATUS_OPEN or poll["closes_at"] <= now:
            return VoteRefused("closed")

        previous = await conn.scalar(
            select(meme_source_candidate_vote.c.vote)
            .where(meme_source_candidate_vote.c.poll_id == poll_id)
            .where(meme_source_candidate_vote.c.user_id == user_id)
        )
        stmt = (
            insert(meme_source_candidate_vote)
            .values(
                {
                    "poll_id": poll_id,
                    "user_id": user_id,
                    "vote": vote,
                }
            )
            .on_conflict_do_update(
                index_elements=(
                    meme_source_candidate_vote.c.poll_id,
                    meme_source_candidate_vote.c.user_id,
                ),
                set_={"vote": vote, "updated_at": now},
            )
        )
        await conn.execute(stmt)

        counts = await _vote_counts(conn, poll_id)
    return VoteRecorded(counts, changed=previous is not None and previous != vote)


async def _append_source_vote_metadata(
    source_id: int,
    *,
    poll: dict[str, Any],
    counts: VoteCounts,
    enabled_at: datetime,
) -> dict[str, Any] | None:
    source = await fetch_one(select(meme_source).where(meme_source.c.id == source_id))
    if source is None:
        return None
    data = dict(source.get("data") or {})
    data["source_vote"] = {
        **dict(data.get("source_vote") or {}),
        "poll_id": poll["id"],
        "candidate_id": poll["candidate_id"],
        "chat_id": poll["chat_id"],
        "message_id": poll["message_id"],
        "yes": counts.yes,
        "no": counts.no,
        "closed_at": enabled_at.isoformat(),
        "enabled_at": enabled_at.isoformat(),
    }
    return await fetch_one(
        meme_source.update()
        .where(meme_source.c.id == source_id)
        .values(data=data, updated_at=_utcnow())
        .returning(meme_source)
    )


async def enable_passed_source_poll(
    poll: dict[str, Any],
    counts: VoteCounts,
    now: datetime,
) -> dict[str, Any] | None:
    source_id = poll["prepared_meme_source_id"]
    if source_id is None:
        candidate = await fetch_one(
            select(meme_source_candidate).where(meme_source_candidate.c.id == poll["candidate_id"])
        )
        source_id = None if candidate is None else candidate["promoted_meme_source_id"]
    if source_id is None:
        return None

    await advance_meme_source(
        source_id,
        moderator_id=f"source-vote:{poll['id']}",
        language_code="ru",
        status=MemeSourceStatus.PARSING_ENABLED.value,
        trigger_parse=False,
    )
    await _mark_candidate(
        poll["candidate_id"],
        status=CANDIDATE_STATUS_PROMOTED,
        promoted_meme_source_id=source_id,
    )
    await _append_source_vote_metadata(source_id, poll=poll, counts=counts, enabled_at=now)

    from src.flows.storage.memes import process_cached_telegram_source

    await process_cached_telegram_source(source_id)
    return await fetch_one(select(meme_source).where(meme_source.c.id == source_id))


async def close_source_candidate_poll(
    poll_id: int,
    *,
    now: datetime,
) -> PollClosed | PollNotClosed:
    async with engine.begin() as conn:
        poll = await _get_source_candidate_poll_for_update(conn, poll_id)
        if poll is None:
            return PollNotClosed("not_found")
        if poll["status"] != POLL_STATUS_OPEN:
            return PollNotClosed("already_closed")
        if poll["closes_at"] > now:
            return PollNotClosed("not_due")

        counts = await _vote_counts(conn, poll_id)
        result_source = None
        if counts.total < SOURCE_VOTE_QUORUM:
            status = POLL_STATUS_EXPIRED_NO_QUORUM
        elif (
            counts.yes >= SOURCE_VOTE_MIN_LIKES
            and counts.yes / counts.total > SOURCE_VOTE_LIKE_SHARE_THRESHOLD
        ):
            status = POLL_STATUS_PASSED
            result_source = await enable_passed_source_poll(poll, counts, now)
        else:
            status = POLL_STATUS_REJECTED
            if poll["prepared_meme_source_id"]:
                await advance_meme_source(
                    poll["prepared_meme_source_id"],
                    moderator_id=f"source-vote:{poll_id}",
                    status=MemeSourceStatus.PARSING_DISABLED.value,
                    trigger_parse=False,
                )
            await _mark_candidate(
                poll["candidate_id"],
                status=CANDIDATE_STATUS_DISMISSED,
                dismissed_reason=f"source_vote:{poll_id}",
            )

        final_counts = {"yes": counts.yes, "no": counts.no, "total": counts.total}
        values: dict[str, object] = {
            "status": status,
            "closed_at": now,
            "updated_at": _utcnow(),
            "data": {**(poll["data"] or {}), "final_counts": final_counts},
        }
        if result_source is not None:
            values["result_meme_source_id"] = result_source["id"]
        await conn.execute(
            meme_source_candidate_poll.update()
            .where(meme_source_candidate_poll.c.id == poll_id)
            .values(**values)
        )
    return PollClosed(status, counts)


async def select_daily_source_candidate() -> dict[str, Any] | None:
    return await fetch_one(
        text(
            """
            SELECT c.*
            FROM meme_source_candidate c
            WHERE c.status IN ('discovered', 'prepared')
              AND c.type = 'telegram'
              AND NOT EXISTS (
                  SELECT 1
                  FROM meme_source_candidate_poll p
                  WHERE p.candidate_id = c.id
                    AND p.status IN (
                        'draft',
                        'open',
                        'passed',
                        'rejected',
                        'expired_no_quorum'
                    )
              )
              AND (
                  c.status = 'prepared'
                  OR NOT EXISTS (
                      SELECT 1 FROM meme_source ms WHERE ms.url = c.url
                  )
                  OR EXISTS (
                      SELECT 1
                      FROM meme_source ms
                      WHERE ms.url = c.url
                        AND ms.status = 'in_moderation'
                  )
              )
            ORDER BY c.times_forwarded DESC, c.last_seen_at DESC
            LIMIT 1
            """
        )
    )


def format_source_candidate_poll_message(
    candidate: dict[str, Any],
) -> str:
    return "\n".join(
        [
            "Добавляем новый источник мемов?",
            "",
            f"🔗 {candidate['url']}",
            "",
            f"Наши паблики пересылали мемы оттуда {candidate['times_forwarded']} раз.",
            "Откройте ссылку и проголосуйте ниже. Голосуем 6 дней.",
            "Голосование решит, начнем ли брать оттуда мемы на постоянке.",
        ]
    )


def format_closed_poll_message(closed: PollClosed) -> str:
    outcome = {
        POLL_STATUS_PASSED: "Источник добавлен.",
        POLL_STATUS_REJECTED: "Источник отклонён.",
        POLL_STATUS_EXPIRED_NO_QUORUM: "Недостаточно голосов. Автоматически не возвращаем.",
    }[closed.status]
    return (
        f"{outcome}\n\n"
        f"За: {closed.counts.yes}\n"
        f"Против: {closed.counts.no}\n"
        f"Всего голосов: {closed.counts.total}"
    )


async def create_source_candidate_poll(
    candidate_id: int,
    *,
    prepared_meme_source_id: int,
    chat_id: int,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    now = now or _utcnow()
    stmt = (
        insert(meme_source_candidate_poll)
        .values(
            {
                "candidate_id": candidate_id,
                "prepared_meme_source_id": prepared_meme_source_id,
                "chat_id": chat_id,
                "status": POLL_STATUS_DRAFT,
                "closes_at": now + SOURCE_VOTE_WINDOW,
            }
        )
        .returning(meme_source_candidate_poll)
    )
    return await fetch_one(stmt)


async def mark_source_candidate_poll_open(
    poll_id: int,
    *,
    message_id: int,
    opened_at: datetime | None = None,
) -> dict[str, Any] | None:
    opened_at = opened_at or _utcnow()
    return await fetch_one(
        meme_source_candidate_poll.update()
        .where(meme_source_candidate_poll.c.id == poll_id)
        .where(meme_source_candidate_poll.c.status == POLL_STATUS_DRAFT)
        .values(
            message_id=message_id,
            opened_at=opened_at,
            closes_at=opened_at + SOURCE_VOTE_WINDOW,
            status=POLL_STATUS_OPEN,
            updated_at=_utcnow(),
        )
        .returning(meme_source_candidate_poll)
    )


async def cancel_source_candidate_poll(poll_id: int) -> None:
    await execute(
        meme_source_candidate_poll.update()
        .where(meme_source_candidate_poll.c.id == poll_id)
        .values(status=POLL_STATUS_CANCELLED, updated_at=_utcnow())
    )


async def post_source_candidate_poll_message(
    bot: Bot,
    poll: dict[str, Any],
    *,
    now: datetime | None = None,
    prepared: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = now or _utcnow()
    if poll["chat_id"] != TELEGRAM_MODERATOR_CHAT_ID:
        await cancel_source_candidate_poll(poll["id"])
        return {
            "status": "wrong_chat_target",
            "poll": await get_source_candidate_poll(poll["id"]) or poll,
        }

    candidate = await fetch_one(
        select(meme_source_candidate).where(meme_source_candidate.c.id == poll["candidate_id"])
    )
    if candidate is None:
        await cancel_source_candidate_poll(poll["id"])
        return {"status": "candidate_not_found", "poll": poll}

    source_id = poll["prepared_meme_source_id"] or candidate["promoted_meme_source_id"]
    if source_id is None:
        await cancel_source_candidate_poll(poll["id"])
        return {"status": "prepared_source_not_found", "poll": poll, "candidate": candidate}

    source = await fetch_one(select(meme_source).where(meme_source.c.id == source_id))
    if source is None:
        await cancel_source_candidate_poll(poll["id"])
        return {"status": "prepared_source_not_found", "poll": poll, "candidate": candidate}

    message = await bot.send_message(
        chat_id=poll["chat_id"],
        text=format_source_candidate_poll_message(candidate),
        reply_markup=source_candidate_vote_keyboard(poll["id"]),
        disable_web_page_preview=True,
    )
    try:
        await bot.pin_chat_message(
            chat_id=poll["chat_id"],
            message_id=message.message_id,
            disable_notification=True,
        )
    except TelegramError:
        logger.warning("Could not pin source poll %s", poll["id"], exc_info=True)
    opened = await mark_source_candidate_poll_open(
        poll["id"],
        message_id=message.message_id,
        opened_at=now,
    )
    return {
        "status": "posted",
        "poll": opened or await get_source_candidate_poll(poll["id"]),
        "candidate": candidate,
        "prepared": prepared or {"source": source},
    }


async def post_new_source_candidate_poll(
    bot: Bot,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or _utcnow()
    draft_poll = await fetch_one(
        select(meme_source_candidate_poll)
        .where(meme_source_candidate_poll.c.status == POLL_STATUS_DRAFT)
        .order_by(meme_source_candidate_poll.c.created_at.asc())
        .limit(1)
    )
    if draft_poll is not None:
        return await post_source_candidate_poll_message(bot, draft_poll, now=now)

    candidate = await select_daily_source_candidate()
    if candidate is None:
        return {"status": "no_candidate"}

    prepared = await prepare_source_candidate(candidate["id"])
    if prepared["status"] != "prepared":
        return {"status": prepared["status"], "candidate": candidate, "prepared": prepared}
    if prepared["source"] is None:
        return {"status": "prepared_source_not_found", "candidate": candidate, "prepared": prepared}

    poll = await create_source_candidate_poll(
        candidate["id"],
        prepared_meme_source_id=prepared["source"]["id"],
        chat_id=TELEGRAM_MODERATOR_CHAT_ID,
        now=now,
    )
    if poll is None:
        return {"status": "poll_create_failed", "candidate": candidate}

    return await post_source_candidate_poll_message(bot, poll, now=now, prepared=prepared)


async def advance_daily_source_cycle(
    bot: Bot,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or _utcnow()
    result: dict[str, Any] = {}

    result["report"] = await post_next_day_source_report(bot, now=now)

    due_poll = await get_due_source_candidate_poll(now)
    if due_poll is not None:
        closed = await close_source_candidate_poll(due_poll["id"], now=now)
        result["closed_poll"] = closed
        if due_poll["message_id"]:
            if not isinstance(closed, PollClosed):
                raise TypeError(f"Poll {due_poll['id']} was not closed: {closed.reason}")
            await bot.edit_message_text(
                chat_id=due_poll["chat_id"],
                message_id=due_poll["message_id"],
                text=format_closed_poll_message(closed),
                disable_web_page_preview=True,
            )

    active_poll = await get_active_source_candidate_poll()
    if active_poll is not None and active_poll["status"] != POLL_STATUS_DRAFT:
        result["new_poll"] = {"status": "active_poll_exists", "poll": active_poll}
        return result

    result["new_poll"] = await post_new_source_candidate_poll(bot, now=now)
    return result
