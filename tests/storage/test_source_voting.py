import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from src.database import (
    engine,
    fetch_all,
    fetch_one,
    meme_raw_telegram,
    meme_source,
    meme_source_candidate,
    meme_source_candidate_poll,
    meme_source_candidate_vote,
)
from src.flows.moderator import source_voting
from src.storage.constants import MemeSourceStatus
from src.storage.parsers.schemas import TgChannelPostParsingResult
from src.storage.source_voting import (
    VOTE_ADD_SOURCE,
    VOTE_SKIP_SOURCE,
    VoteCounts,
    VoteRecorded,
    VoteRefused,
    prepare_source,
    record_source_candidate_vote,
    select_source_candidate,
)
from src.tgbot.constants import TELEGRAM_MODERATOR_CHAT_ID
from src.tgbot.handlers.moderator.source_candidates import handle_source_candidate_vote
from tests.factories import TEST_ID_START, cleanup_test_data

CANDIDATE_ID = TEST_ID_START + 2200
CANDIDATE_URL = "https://t.me/ffm_source_vote_candidate"
CANDIDATE = {
    "id": CANDIDATE_ID,
    "url": CANDIDATE_URL,
    "status": "discovered",
    "times_forwarded": 5,
}


def _post(post_id: int, content: str = "смешной мем") -> TgChannelPostParsingResult:
    return TgChannelPostParsingResult(
        post_id=post_id,
        url=f"{CANDIDATE_URL}/{post_id}",
        content=content,
        media=[{"url": "https://example.com/meme.jpg"}],
        views=100,
        date=datetime.utcnow(),
    )


async def _create_candidate(conn: AsyncConnection) -> None:
    await conn.execute(
        insert(meme_source_candidate)
        .values(
            id=CANDIDATE_ID,
            type="telegram",
            url=CANDIDATE_URL,
            status="discovered",
            times_forwarded=5,
            first_seen_at=datetime(2026, 5, 1, 10, 0, 0),
            last_seen_at=datetime(2026, 5, 2, 10, 0, 0),
        )
        .on_conflict_do_nothing()
    )


@pytest_asyncio.fixture()
async def conn():
    async with engine.connect() as conn:
        yield conn
        await conn.execute(
            delete(meme_source_candidate_vote).where(
                meme_source_candidate_vote.c.user_id >= TEST_ID_START
            )
        )
        await conn.execute(
            delete(meme_source_candidate_poll).where(
                meme_source_candidate_poll.c.candidate_id == CANDIDATE_ID
            )
        )
        await conn.execute(
            delete(meme_source_candidate).where(meme_source_candidate.c.id == CANDIDATE_ID)
        )
        await conn.execute(delete(meme_source).where(meme_source.c.url == CANDIDATE_URL))
        await conn.commit()
        await cleanup_test_data(conn)


async def _prepare(conn: AsyncConnection, **posts: object) -> int | None:
    await _create_candidate(conn)
    await conn.commit()
    with patch("src.storage.source_voting.fetch_telegram_posts", new=AsyncMock(**posts)):
        return await prepare_source(CANDIDATE)


async def _draft(conn: AsyncConnection, now: datetime) -> source_voting.Poll:
    assert await _prepare(conn, return_value=[_post(4003)]) is not None
    poll = await source_voting._draft_poll(now)
    assert poll is not None
    return poll


async def _open(conn: AsyncConnection, now: datetime, **columns: object) -> source_voting.Poll:
    poll = await _draft(conn, now)
    await conn.execute(
        meme_source_candidate_poll.update()
        .where(meme_source_candidate_poll.c.id == poll.id)
        .values(status="open", message_id=123, opened_at=now, **columns)
    )
    await conn.commit()
    return poll


async def _stored_candidate() -> dict:
    return await fetch_one(
        select(meme_source_candidate).where(meme_source_candidate.c.id == CANDIDATE_ID)
    )


async def _stored_polls() -> list[dict]:
    return await fetch_all(
        select(meme_source_candidate_poll).where(
            meme_source_candidate_poll.c.candidate_id == CANDIDATE_ID
        )
    )


@pytest.fixture
def bot(monkeypatch):
    bot = SimpleNamespace(
        send_message=AsyncMock(return_value=SimpleNamespace(message_id=555)),
        pin_chat_message=AsyncMock(),
        edit_message_text=AsyncMock(),
    )
    monkeypatch.setattr(source_voting, "bot", bot)
    monkeypatch.setattr(source_voting, "post_source_report", AsyncMock())
    return bot


@pytest.mark.asyncio
async def test_prepare_source_caches_raw_posts_without_enabling_source(conn: AsyncConnection):
    source_id = await _prepare(conn, return_value=[_post(4001)])

    source = await fetch_one(select(meme_source).where(meme_source.c.url == CANDIDATE_URL))
    assert source["id"] == source_id
    assert source["status"] == MemeSourceStatus.IN_MODERATION.value
    assert source["language_code"] == "ru"

    candidate = await _stored_candidate()
    assert candidate["status"] == "prepared"
    assert candidate["promoted_meme_source_id"] == source_id

    raw = await fetch_one(
        select(meme_raw_telegram).where(meme_raw_telegram.c.meme_source_id == source_id)
    )
    assert raw is not None
    assert raw["post_id"] == 4001


@pytest.mark.parametrize(
    ("posts", "reason"),
    [
        ([_post(4002, content="hello")], "non_ru_no_cyrillic"),
        ([], "daily_source_vote:no_public_posts"),
    ],
)
@pytest.mark.asyncio
async def test_prepare_source_dismisses_candidate(conn: AsyncConnection, posts, reason):
    assert await _prepare(conn, return_value=posts) is None

    candidate = await _stored_candidate()
    assert candidate["status"] == "dismissed"
    assert candidate["dismissed_reason"] == reason
    source = await fetch_one(select(meme_source).where(meme_source.c.url == CANDIDATE_URL))
    assert source["status"] == MemeSourceStatus.PARSING_DISABLED.value


@pytest.mark.asyncio
async def test_scrape_failure_does_not_strand_the_candidate(conn: AsyncConnection):
    assert await _prepare(conn, side_effect=RuntimeError("scrape failed")) is None

    candidate = await _stored_candidate()
    assert candidate["status"] == "discovered"
    assert candidate["promoted_meme_source_id"] is None
    picked = await select_source_candidate()
    assert picked is not None
    assert picked["id"] == CANDIDATE_ID


@pytest.mark.asyncio
async def test_source_candidate_vote_is_unique_and_mutable(conn: AsyncConnection):
    poll = await _open(conn, datetime.utcnow())

    first = await record_source_candidate_vote(poll.id, TEST_ID_START + 1, VOTE_ADD_SOURCE)
    second = await record_source_candidate_vote(poll.id, TEST_ID_START + 2, VOTE_SKIP_SOURCE)
    changed = await record_source_candidate_vote(poll.id, TEST_ID_START + 1, VOTE_SKIP_SOURCE)

    assert first == VoteRecorded(VoteCounts(1, 0), changed=False)
    assert second == VoteRecorded(VoteCounts(1, 1), changed=False)
    assert changed == VoteRecorded(VoteCounts(0, 2), changed=True)


@pytest.mark.asyncio
async def test_vote_is_refused_for_unknown_and_due_polls(conn: AsyncConnection):
    now = datetime.utcnow()
    poll = await _open(conn, now, closes_at=now - timedelta(minutes=1))

    user_id = TEST_ID_START + 1
    assert await record_source_candidate_vote(0, user_id, VOTE_ADD_SOURCE) == VoteRefused(
        "not_found"
    )
    assert await record_source_candidate_vote(poll.id, user_id, VOTE_ADD_SOURCE) == VoteRefused(
        "closed"
    )


@pytest.mark.asyncio
async def test_source_candidate_vote_does_not_early_reject_on_sixth_skip_racing_first_add(
    conn: AsyncConnection,
):
    now = datetime.utcnow()
    poll = await _open(conn, now)
    for offset in range(1, 6):
        await record_source_candidate_vote(poll.id, TEST_ID_START + offset, VOTE_SKIP_SOURCE)

    sixth_skip, first_add, close_attempt = await asyncio.gather(
        record_source_candidate_vote(poll.id, TEST_ID_START + 6, VOTE_SKIP_SOURCE),
        record_source_candidate_vote(poll.id, TEST_ID_START + 7, VOTE_ADD_SOURCE),
        source_voting.close_source_poll(poll.id, now),
    )

    assert isinstance(sixth_skip, VoteRecorded)
    assert not sixth_skip.changed
    assert isinstance(first_add, VoteRecorded)
    assert not first_add.changed
    assert close_attempt is None
    votes = await fetch_all(
        select(meme_source_candidate_vote.c.vote).where(
            meme_source_candidate_vote.c.poll_id == poll.id
        )
    )
    expected = [VOTE_ADD_SOURCE] + [VOTE_SKIP_SOURCE] * 6
    assert sorted(row["vote"] for row in votes) == sorted(expected)
    [stored_poll] = await _stored_polls()
    assert stored_poll["status"] == "open"


@pytest.mark.asyncio
async def test_vote_outside_moderator_chat_is_not_counted():
    query = SimpleNamespace(data="sc_vote:1:1", answer=AsyncMock())
    update = SimpleNamespace(
        callback_query=query,
        effective_user=SimpleNamespace(id=TEST_ID_START + 10),
        effective_chat=SimpleNamespace(id=TELEGRAM_MODERATOR_CHAT_ID + 99),
    )
    with patch(
        "src.tgbot.handlers.moderator.source_candidates.record_source_candidate_vote"
    ) as record:
        await handle_source_candidate_vote(update, None)

    record.assert_not_called()
    query.answer.assert_awaited_once_with("Это голосование работает только в модераторском чате")


async def _close(conn: AsyncConnection, yes: int, no: int) -> tuple[source_voting.Poll, str]:
    now = datetime.utcnow()
    poll = await _open(conn, now)
    for offset, vote in enumerate([VOTE_ADD_SOURCE] * yes + [VOTE_SKIP_SOURCE] * no, start=1):
        await record_source_candidate_vote(poll.id, TEST_ID_START + offset, vote)
    result = await source_voting.close_source_poll(poll.id, now + timedelta(days=7))
    assert result is not None
    return poll, result


@pytest.mark.asyncio
async def test_close_passed_poll_enables_prepared_source_without_reparsing(
    conn: AsyncConnection, monkeypatch
):
    process_cached = AsyncMock()
    monkeypatch.setattr(source_voting, "process_cached_telegram_source", process_cached)

    poll, result = await _close(conn, yes=2, no=1)

    assert result == "Источник добавлен.\n\nЗа: 2\nПротив: 1\nВсего голосов: 3"
    source_id = poll.prepared_meme_source_id
    process_cached.assert_awaited_once_with(source_id)
    source = await fetch_one(select(meme_source).where(meme_source.c.id == source_id))
    assert source["status"] == MemeSourceStatus.PARSING_ENABLED.value
    assert source["data"]["source_vote"]["poll_id"] == poll.id
    assert (await _stored_candidate())["status"] == "promoted"
    [stored_poll] = await _stored_polls()
    assert (stored_poll["status"], stored_poll["result_meme_source_id"]) == ("passed", source_id)
    assert stored_poll["data"] == {"final_counts": {"yes": 2, "no": 1, "total": 3}}


@pytest.mark.parametrize(
    ("yes", "no", "poll_status", "candidate_status", "source_status"),
    [
        (1, 5, "rejected", "dismissed", "parsing_disabled"),
        (1, 1, "expired_no_quorum", "prepared", "in_moderation"),
    ],
)
@pytest.mark.asyncio
async def test_close_poll_without_support(
    conn: AsyncConnection, yes, no, poll_status, candidate_status, source_status
):
    poll, _ = await _close(conn, yes, no)

    [stored_poll] = await _stored_polls()
    assert (stored_poll["status"], stored_poll["result_meme_source_id"]) == (poll_status, None)
    assert (await _stored_candidate())["status"] == candidate_status
    source = await fetch_one(
        select(meme_source).where(meme_source.c.id == poll.prepared_meme_source_id)
    )
    assert source["status"] == source_status


@pytest.mark.asyncio
async def test_daily_voting_reuses_the_draft_after_send_failure(conn: AsyncConnection, bot):
    await _create_candidate(conn)
    await conn.commit()
    bot.send_message.side_effect = [
        RuntimeError("telegram is temporarily unavailable"),
        SimpleNamespace(message_id=555),
    ]
    with patch(
        "src.storage.source_voting.fetch_telegram_posts",
        new=AsyncMock(return_value=[_post(4005)]),
    ) as fetch_posts:
        with pytest.raises(RuntimeError):
            await source_voting.daily_moderator_source_voting.fn()
        await source_voting.daily_moderator_source_voting.fn()

    [poll] = await _stored_polls()
    assert (poll["status"], poll["message_id"]) == ("open", 555)
    assert bot.send_message.await_count == 2
    fetch_posts.assert_awaited_once()


@pytest.mark.asyncio
async def test_opening_draft_poll_refreshes_vote_window_and_pins_silently(
    conn: AsyncConnection, bot
):
    now = datetime.utcnow()
    poll = await _draft(conn, now - timedelta(days=1))

    await source_voting._open_poll(poll, now)

    [opened] = await _stored_polls()
    assert opened["status"] == "open"
    assert opened["opened_at"] == now
    assert opened["closes_at"] == now + timedelta(days=6)
    assert opened["message_id"] == 555
    assert bot.send_message.await_args.kwargs["text"] == (
        "Добавляем новый источник мемов?\n\n"
        f"🔗 {CANDIDATE_URL}\n\n"
        "Наши паблики пересылали мемы оттуда 5 раз.\n"
        "Откройте ссылку и проголосуйте ниже. Голосуем 6 дней.\n"
        "Голосование решит, начнем ли брать оттуда мемы на постоянке."
    )
    bot.pin_chat_message.assert_awaited_once_with(
        chat_id=TELEGRAM_MODERATOR_CHAT_ID,
        message_id=555,
        disable_notification=True,
    )
