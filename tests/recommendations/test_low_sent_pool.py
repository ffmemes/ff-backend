from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection
from tests.factories import (
    cleanup_test_data,
    create_meme,
    create_meme_source,
    create_meme_stats,
    create_reaction,
    create_user,
    create_user_language,
)

from src.database import engine
from src.recommendations.meme_queue import _queued_meme_is_sendable
from src.recommendations.pipeline import _low_sent_query

LOW_SENT_USER_ID = 10020
LOW_SENT_SOURCE_ID = 10020


@pytest_asyncio.fixture()
async def conn():
    async with engine.connect() as conn:
        await cleanup_test_data(conn)
        await create_user(conn, id=LOW_SENT_USER_ID, type="moderator")
        await create_user_language(conn, user_id=LOW_SENT_USER_ID)
        await create_meme_source(conn, id=LOW_SENT_SOURCE_ID)
        yield conn
        await cleanup_test_data(conn)


async def _create_low_sent_meme(
    conn: AsyncConnection,
    meme_id: int,
    *,
    nlikes: int,
    ndislikes: int,
    nmemes_sent: int,
) -> None:
    await create_meme(conn, id=meme_id, meme_source_id=LOW_SENT_SOURCE_ID)
    await create_meme_stats(
        conn,
        meme_id=meme_id,
        nlikes=nlikes,
        ndislikes=ndislikes,
        nmemes_sent=nmemes_sent,
    )


async def _pool_ids(conn: AsyncConnection) -> list[int]:
    await conn.commit()
    rows = await conn.execute(text(_low_sent_query([])), {"user_id": LOW_SENT_USER_ID, "limit": 10})
    return [row.id for row in rows]


@pytest.mark.asyncio
async def test_pool_serves_unseen_then_liked_and_never_rejected_memes(
    conn: AsyncConnection,
) -> None:
    await _create_low_sent_meme(conn, 10021, nlikes=3, ndislikes=2, nmemes_sent=5)
    await _create_low_sent_meme(conn, 10022, nlikes=1, ndislikes=0, nmemes_sent=1)
    await _create_low_sent_meme(conn, 10023, nlikes=0, ndislikes=0, nmemes_sent=0)
    await _create_low_sent_meme(conn, 10024, nlikes=0, ndislikes=1, nmemes_sent=1)  # skipped
    await _create_low_sent_meme(conn, 10025, nlikes=1, ndislikes=2, nmemes_sent=3)  # skipped
    await _create_low_sent_meme(conn, 10026, nlikes=9, ndislikes=1, nmemes_sent=10)  # graded
    await create_meme(conn, id=10027, meme_source_id=LOW_SENT_SOURCE_ID)  # no stats row yet

    served = [10023, 10027, 10022, 10021]
    assert await _pool_ids(conn) == served
    # The queue lives for days: votes that came meanwhile stop a waiting meme too.
    for meme_id in range(10021, 10028):
        sendable = await _queued_meme_is_sendable(LOW_SENT_USER_ID, meme_id, "low_sent_pool")
        assert sendable is (meme_id in served), meme_id


@pytest.mark.asyncio
async def test_a_channel_with_many_new_memes_does_not_fill_the_pool(conn: AsyncConnection) -> None:
    for meme_id in range(10021, 10027):
        await create_meme(conn, id=meme_id, meme_source_id=LOW_SENT_SOURCE_ID)
    await create_meme_source(conn, id=LOW_SENT_SOURCE_ID + 1)
    await create_meme(conn, id=10027, meme_source_id=LOW_SENT_SOURCE_ID + 1)
    await create_meme_stats(conn, meme_id=10027, nlikes=1, ndislikes=0, nmemes_sent=1)

    assert await _pool_ids(conn) == [10021, 10022, 10023, 10024, 10027]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reaction_id", "minutes_ago", "served"),
    [
        (2, 5, False),  # fresh skip that meme_stats has not counted yet
        (None, 5, False),  # another moderator is looking at it right now
        (1, 5, True),  # liked: worth a second opinion
        (None, 180, True),  # shown long ago, no vote: give it to someone else
    ],
)
async def test_pool_reads_live_votes(conn, reaction_id, minutes_ago, served) -> None:
    await create_user(conn, id=LOW_SENT_USER_ID + 1, type="moderator")
    await _create_low_sent_meme(conn, 10021, nlikes=0, ndislikes=0, nmemes_sent=0)
    await create_reaction(
        conn,
        LOW_SENT_USER_ID + 1,
        10021,
        reaction_id=reaction_id,
        recommended_by="low_sent_pool",
        sent_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=minutes_ago),
    )

    assert await _pool_ids(conn) == ([10021] if served else [])
    # The same rule holds for a meme that already waits in this moderator's queue,
    # and never blocks memes that came from the regular engines.
    assert await _queued_meme_is_sendable(LOW_SENT_USER_ID, 10021, "low_sent_pool") is served
    assert await _queued_meme_is_sendable(LOW_SENT_USER_ID, 10021, "lr_smoothed") is True
