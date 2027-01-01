import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from scripts.admin.merge_image_hash_duplicates import merge
from sqlalchemy import insert, select

from src.database import (
    chat_meme_reaction,
    engine,
    meme,
    meme_stats,
    user_meme_reaction,
    user_meme_reaction_merged,
    user_meme_source_stats,
)
from src.stats.meme import calculate_meme_reactions_and_engagement, calculate_meme_scores
from src.storage.constants import MemeStatus
from src.storage.deduplication.finder import (
    find_duplicate_by_file_id,
    find_duplicate_by_ocr_text,
    ocr_text_from_meme,
)
from src.storage.deduplication.policies import deduplicate_described_meme, deduplicate_pending_meme
from src.storage.deduplication.resolver import resolve_duplicate
from src.storage.deduplication.sweep import sweep_file_id_duplicates
from tests.factories import (
    cleanup_test_data,
    create_meme,
    create_meme_source,
    create_meme_stats,
    create_reaction,
    create_user,
    create_user_meme_source_stats,
)


@pytest_asyncio.fixture()
async def dedup_setup():
    async with engine.connect() as conn:
        await create_meme_source(conn, id=10001)
        for user_id in range(10001, 10008):
            await create_user(conn, id=user_id)
        await conn.commit()

    yield

    async with engine.connect() as conn:
        await cleanup_test_data(conn)


async def _row(table, **where):
    async with engine.connect() as conn:
        query = select(table)
        for column, value in where.items():
            query = query.where(getattr(table.c, column) == value)
        result = await conn.execute(query)
        row = result.first()
        return row._asdict() if row else None


@pytest.mark.asyncio
async def test_find_duplicate_by_file_id_uses_older_ok_or_created_memes(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(
            conn,
            id=10001,
            meme_source_id=10001,
            status=MemeStatus.OK.value,
            telegram_file_id="same-file-id",
        )
        await create_meme(
            conn,
            id=10002,
            meme_source_id=10001,
            status=MemeStatus.CREATED.value,
            telegram_file_id="same-file-id",
        )
        await conn.commit()

    assert await find_duplicate_by_file_id(10002, "same-file-id") == 10001
    assert await find_duplicate_by_file_id(10001, "same-file-id") is None


@pytest.mark.asyncio
async def test_find_duplicate_by_file_id_prefers_published_original(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(
            conn,
            id=10001,
            meme_source_id=10001,
            status=MemeStatus.OK.value,
            telegram_file_id="same-file-id",
        )
        await create_meme(
            conn,
            id=10002,
            meme_source_id=10001,
            status=MemeStatus.PUBLISHED.value,
            telegram_file_id="same-file-id",
        )
        await conn.commit()

    assert await find_duplicate_by_file_id(10003, "same-file-id") == 10002


@pytest.mark.asyncio
async def test_find_duplicate_by_ocr_text_skips_short_text(dedup_setup):
    assert await find_duplicate_by_ocr_text(10001, "too short") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("image_text", [None, 123, {"text": "visible meme text"}])
async def test_find_duplicate_by_ocr_text_skips_non_string_text(image_text):
    assert await find_duplicate_by_ocr_text(10001, image_text) is None


@pytest.mark.asyncio
async def test_find_duplicate_by_ocr_text_ignores_watermark_and_loose_matches(dedup_setup):
    contract = "когда устроился на работу и подписал трудовой договор"
    async with engine.begin() as conn:
        await create_meme(
            conn,
            id=10002,
            meme_source_id=10001,
            status=MemeStatus.PUBLISHED.value,
            ocr_result={"text": "ИНТЕРСЕТЕЛЯР @ffmemesbot"},
        )
        await create_meme(
            conn,
            id=10003,
            meme_source_id=10001,
            ocr_result={"text": f"{contract} @ffmemesbot"},
        )
        await create_meme(
            conn,
            id=10004,
            meme_source_id=10001,
            ocr_result={"text": "кот смотрит в окно и думает о вечном"},
        )

    # Shares only the watermark with a published meme: not a duplicate.
    assert await find_duplicate_by_ocr_text(10001, "ПРИВЕТ ПОДПИСЧИКИ @ffmemesbot") is None
    # Same template, different punchline: below the similarity threshold.
    assert (
        await find_duplicate_by_ocr_text(
            10001, "когда устроился на работу и узнал про темку мыться @ffmemesbot"
        )
        is None
    )
    # Same text with a misread watermark is still the same meme.
    assert await find_duplicate_by_ocr_text(10001, f"{contract} @ffemesbot") == 10003
    assert await find_duplicate_by_ocr_text(10001, "кот смотрит в окно и думает о вечном!") == 10004


def test_ocr_text_from_meme_skips_non_string_values():
    assert ocr_text_from_meme({"ocr_result": {"text": None, "raw_result": {"ocr_text": 123}}}) == ""


@pytest.mark.asyncio
async def test_resolve_duplicate_moves_reactions_and_refreshes_stats(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001)
        await create_meme(conn, id=10002, meme_source_id=10001)
        await create_meme_stats(
            conn,
            meme_id=10001,
            nlikes=1,
            ndislikes=1,
            nmemes_sent=2,
            lr_smoothed=99,
            engagement_score=99,
        )
        await create_meme_stats(conn, meme_id=10002, nlikes=2, ndislikes=1, nmemes_sent=3)
        await create_reaction(conn, user_id=10001, meme_id=10001, reaction_id=1)
        await create_reaction(conn, user_id=10002, meme_id=10001, reaction_id=2)
        await create_reaction(conn, user_id=10002, meme_id=10002, reaction_id=1)
        await create_reaction(conn, user_id=10003, meme_id=10002, reaction_id=1)
        await create_reaction(conn, user_id=10004, meme_id=10002, reaction_id=2)
        await conn.commit()

    result = await resolve_duplicate(10002, 10001, reason="test")

    assert result.reactions_moved == 2
    assert result.reactions_archived == 3

    # The merge itself no longer recomputes the original's stats inline: the
    # pre-merge row survives until the scheduled incremental flow runs.
    original_stats = await _row(meme_stats, meme_id=10001)
    assert original_stats["nlikes"] == 1
    assert original_stats["ndislikes"] == 1
    assert original_stats["nmemes_sent"] == 2
    assert original_stats["lr_smoothed"] == 99
    assert original_stats["engagement_score"] == 99
    assert await _row(meme_stats, meme_id=10002) is None

    await calculate_meme_reactions_and_engagement(lookback_hours=3)
    await calculate_meme_scores()

    original_stats = await _row(meme_stats, meme_id=10001)
    assert original_stats["nlikes"] == 2
    assert original_stats["ndislikes"] == 2
    assert original_stats["nmemes_sent"] == 4
    assert original_stats["lr_smoothed"] == 0
    assert original_stats["engagement_score"] == 0

    dupe = await _row(meme, id=10002)
    assert dupe["status"] == MemeStatus.DUPLICATE.value
    assert dupe["duplicate_of"] == 10001
    assert await _row(meme_stats, meme_id=10002) is None

    async with engine.connect() as conn:
        reaction_rows = await conn.execute(
            select(user_meme_reaction).where(user_meme_reaction.c.meme_id == 10002)
        )
        assert reaction_rows.all() == []

    # Live rows leave the feed tables, but every delivery of the dupe is kept.
    archived = await _row(user_meme_reaction_merged, user_id=10004, meme_id=10002)
    assert archived["reaction_id"] == 2
    async with engine.connect() as conn:
        archived_rows = await conn.execute(
            select(user_meme_reaction_merged).where(user_meme_reaction_merged.c.meme_id == 10002)
        )
        assert len(archived_rows.all()) == 3


@pytest.mark.asyncio
async def test_resolve_duplicate_recomputes_derived_original_stats(dedup_setup):
    # Naive UTC, matching the DateTime (no tz) columns and the UTC test DB.
    base_sent_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=2)
    affected_users = [10001, 10002, 10003]

    async with engine.connect() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001)
        await create_meme(conn, id=10002, meme_source_id=10001)
        await create_meme_stats(conn, meme_id=10001, lr_smoothed=-9.0)
        await conn.execute(
            meme_stats.update().where(meme_stats.c.meme_id == 10001).values(engagement_score=-9.0)
        )

        for index in range(9):
            other_meme_id = 10100 + index
            sent_at = base_sent_at + timedelta(minutes=index)
            await create_meme(conn, id=other_meme_id, meme_source_id=10001)
            for user_id in affected_users:
                await create_reaction(
                    conn,
                    user_id=user_id,
                    meme_id=other_meme_id,
                    reaction_id=2,
                    sent_at=sent_at,
                    reacted_at=sent_at + timedelta(seconds=5),
                )

        target_sent_at = base_sent_at + timedelta(minutes=9)
        for user_id in affected_users:
            await create_reaction(
                conn,
                user_id=user_id,
                meme_id=10002,
                reaction_id=1,
                sent_at=target_sent_at,
                reacted_at=target_sent_at + timedelta(seconds=5),
            )
        await conn.commit()

    await resolve_duplicate(10002, 10001, reason="test")
    await calculate_meme_reactions_and_engagement(lookback_hours=3)
    await calculate_meme_scores()

    original_stats = await _row(meme_stats, meme_id=10001)
    assert original_stats["nlikes"] == 3
    assert original_stats["nmemes_sent"] == 3
    assert original_stats["lr_smoothed"] == pytest.approx(1.8)
    assert original_stats["engagement_score"] == pytest.approx(1.8)


@pytest.mark.asyncio
async def test_incremental_stats_pick_up_original_after_merge_outside_lookback(dedup_setup):
    # All reaction history is far outside the lookback window, so only the
    # duplicate_of + updated_at arm can make the original a recompute target.
    stale_sent_at = datetime(2024, 1, 1, 12, 0, 0)
    async with engine.begin() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001)
        await create_meme(conn, id=10002, meme_source_id=10001)
        await create_meme(conn, id=10003, meme_source_id=10001)
        await create_meme_stats(conn, meme_id=10001, nlikes=0, ndislikes=0, nmemes_sent=0)
        await create_meme_stats(conn, meme_id=10003, nlikes=7, ndislikes=7, nmemes_sent=7)
        await create_reaction(
            conn, user_id=10001, meme_id=10001, reaction_id=1, sent_at=stale_sent_at
        )
        await create_reaction(
            conn, user_id=10002, meme_id=10002, reaction_id=1, sent_at=stale_sent_at
        )
        await create_reaction(
            conn, user_id=10003, meme_id=10002, reaction_id=2, sent_at=stale_sent_at
        )
        # Unrelated control meme with equally stale history and stale stats.
        await create_reaction(
            conn, user_id=10004, meme_id=10003, reaction_id=1, sent_at=stale_sent_at
        )

    await resolve_duplicate(10002, 10001, reason="test")

    dupe = await _row(meme, id=10002)
    assert dupe["duplicate_of"] == 10001
    assert dupe["updated_at"] is not None
    assert dupe["updated_at"] > datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=5)

    await calculate_meme_reactions_and_engagement(lookback_hours=3)

    original_stats = await _row(meme_stats, meme_id=10001)
    assert original_stats["nlikes"] == 2
    assert original_stats["ndislikes"] == 1
    assert original_stats["nmemes_sent"] == 3
    control_stats = await _row(meme_stats, meme_id=10003)
    assert control_stats["nlikes"] == 7
    assert control_stats["ndislikes"] == 7
    assert control_stats["nmemes_sent"] == 7
    assert await _row(meme_stats, meme_id=10002) is None


@pytest.mark.asyncio
async def test_resolve_duplicate_reparents_existing_duplicate_children(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001)
        await create_meme(conn, id=10002, meme_source_id=10001)
        await create_meme(conn, id=10003, meme_source_id=10001, status=MemeStatus.DUPLICATE.value)
        await conn.execute(meme.update().where(meme.c.id == 10003).values(duplicate_of=10002))
        await create_reaction(conn, user_id=10001, meme_id=10002, reaction_id=1)
        await conn.commit()

    await resolve_duplicate(10002, 10001, reason="test")

    dupe = await _row(meme, id=10002)
    child = await _row(meme, id=10003)
    assert dupe["duplicate_of"] == 10001
    assert child["duplicate_of"] == 10001


@pytest.mark.asyncio
async def test_resolve_duplicate_moves_chat_reactions(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001)
        await create_meme(conn, id=10002, meme_source_id=10001)
        await conn.execute(
            insert(chat_meme_reaction),
            [
                {"chat_id": 1, "meme_id": 10001, "user_id": 10001, "reaction": 1},
                {"chat_id": 1, "meme_id": 10002, "user_id": 10001, "reaction": 2},
                {"chat_id": 1, "meme_id": 10002, "user_id": 10002, "reaction": 1},
            ],
        )
        await conn.commit()

    result = await resolve_duplicate(10002, 10001, reason="test")

    assert result.chat_reactions_moved == 1
    assert result.chat_reactions_dropped == 2

    async with engine.connect() as conn:
        original_rows = await conn.execute(
            select(chat_meme_reaction)
            .where(chat_meme_reaction.c.meme_id == 10001)
            .order_by(chat_meme_reaction.c.user_id)
        )
        dupe_rows = await conn.execute(
            select(chat_meme_reaction).where(chat_meme_reaction.c.meme_id == 10002)
        )

    assert [row._asdict()["user_id"] for row in original_rows.all()] == [10001, 10002]
    assert dupe_rows.all() == []


@pytest.mark.asyncio
async def test_resolve_duplicate_keeps_first_explicit_user_reaction_and_refreshes_preferences(
    dedup_setup,
):
    base_time = datetime(2024, 1, 1, 12)
    async with engine.begin() as conn:
        await create_meme_source(conn, id=10002, url="https://t.me/test_source_10002")
        await create_meme_source(conn, id=10003, url="https://t.me/test_source_10003")
        await create_meme(conn, id=10001, meme_source_id=10001)
        await create_meme(conn, id=10002, meme_source_id=10002)

        # The duplicate was delivered later but has the earlier explicit
        # reaction.  Its whole row, including attribution, must survive.
        await create_reaction(
            conn,
            user_id=10001,
            meme_id=10001,
            reaction_id=2,
            recommended_by="canonical",
            sent_at=base_time,
            reacted_at=base_time + timedelta(seconds=30),
        )
        await create_reaction(
            conn,
            user_id=10001,
            meme_id=10002,
            reaction_id=1,
            recommended_by="duplicate",
            sent_at=base_time + timedelta(seconds=20),
            reacted_at=base_time + timedelta(seconds=10),
        )
        # A null exposure never replaces a reaction, even when sent first.
        await create_reaction(
            conn,
            user_id=10002,
            meme_id=10001,
            reaction_id=1,
            sent_at=base_time + timedelta(seconds=10),
            reacted_at=base_time + timedelta(seconds=20),
        )
        await create_reaction(
            conn,
            user_id=10002,
            meme_id=10002,
            sent_at=base_time,
        )
        # With no reaction, preserve the first exposure.
        await create_reaction(
            conn,
            user_id=10003,
            meme_id=10001,
            sent_at=base_time + timedelta(seconds=10),
        )
        await create_reaction(
            conn,
            user_id=10003,
            meme_id=10002,
            recommended_by="first-exposure",
            sent_at=base_time,
        )
        # Equal reaction events use sent_at, then retain the canonical row.
        for user_id, duplicate_sent_at in (
            (10004, base_time),
            (10005, base_time + timedelta(seconds=10)),
        ):
            await create_user(conn, id=user_id)
            await create_reaction(
                conn,
                user_id=user_id,
                meme_id=10001,
                reaction_id=2,
                recommended_by="canonical",
                sent_at=base_time + timedelta(seconds=10),
                reacted_at=base_time + timedelta(seconds=40),
            )
            await create_reaction(
                conn,
                user_id=user_id,
                meme_id=10002,
                reaction_id=1,
                recommended_by="duplicate",
                sent_at=duplicate_sent_at,
                reacted_at=base_time + timedelta(seconds=40),
            )

        await create_user_meme_source_stats(conn, 10001, 10001, nlikes=0, ndislikes=1)
        await create_user_meme_source_stats(conn, 10001, 10002, nlikes=1, ndislikes=0)
        await create_user_meme_source_stats(conn, 10001, 10003, nlikes=7, ndislikes=8)

    result = await resolve_duplicate(10002, 10001, reason="test")

    assert result.reactions_moved == 3
    assert result.reactions_archived == 5

    first_reaction = await _row(user_meme_reaction, user_id=10001, meme_id=10001)
    assert first_reaction["recommended_by"] == "duplicate"
    assert first_reaction["sent_at"] == base_time + timedelta(seconds=20)
    assert first_reaction["reaction_id"] == 1
    assert first_reaction["reacted_at"] == base_time + timedelta(seconds=10)
    assert (await _row(user_meme_reaction, user_id=10002, meme_id=10001))["reaction_id"] == 1
    first_exposure = await _row(user_meme_reaction, user_id=10003, meme_id=10001)
    assert first_exposure["recommended_by"] == "first-exposure"
    assert first_exposure["sent_at"] == base_time
    assert (await _row(user_meme_reaction, user_id=10004, meme_id=10001))["reaction_id"] == 1
    assert (await _row(user_meme_reaction, user_id=10005, meme_id=10001))["reaction_id"] == 2

    source_one = await _row(user_meme_source_stats, user_id=10001, meme_source_id=10001)
    assert source_one["nlikes"] == 1
    assert source_one["ndislikes"] == 0
    assert await _row(user_meme_source_stats, user_id=10001, meme_source_id=10002) is None
    source_three = await _row(user_meme_source_stats, user_id=10001, meme_source_id=10003)
    assert source_three["nlikes"] == 7
    assert source_three["ndislikes"] == 8

    await calculate_meme_reactions_and_engagement(lookback_hours=3)
    original_stats = await _row(meme_stats, meme_id=10001)
    assert original_stats["nlikes"] == 3
    assert original_stats["ndislikes"] == 1


@pytest.mark.asyncio
async def test_resolve_duplicate_keeps_first_chat_reaction(dedup_setup):
    base_time = datetime(2024, 1, 1, 12)
    async with engine.begin() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001)
        await create_meme(conn, id=10002, meme_source_id=10001)
        await conn.execute(
            insert(chat_meme_reaction),
            [
                {
                    "chat_id": 1,
                    "meme_id": 10001,
                    "user_id": 10001,
                    "reaction": 2,
                    "reacted_at": base_time + timedelta(seconds=20),
                },
                {
                    "chat_id": 1,
                    "meme_id": 10002,
                    "user_id": 10001,
                    "reaction": 1,
                    "reacted_at": base_time + timedelta(seconds=10),
                },
                {
                    "chat_id": 1,
                    "meme_id": 10001,
                    "user_id": 10002,
                    "reaction": 2,
                    "reacted_at": base_time + timedelta(seconds=10),
                },
                {
                    "chat_id": 1,
                    "meme_id": 10002,
                    "user_id": 10002,
                    "reaction": 1,
                    "reacted_at": base_time + timedelta(seconds=10),
                },
                {
                    "chat_id": 1,
                    "meme_id": 10002,
                    "user_id": 10003,
                    "reaction": 1,
                    "reacted_at": base_time,
                },
            ],
        )

    result = await resolve_duplicate(10002, 10001, reason="test")

    assert result.chat_reactions_moved == 2
    assert result.chat_reactions_dropped == 3
    first_chat_reaction = await _row(chat_meme_reaction, chat_id=1, user_id=10001, meme_id=10001)
    assert first_chat_reaction["reaction"] == 1
    assert first_chat_reaction["reacted_at"] == base_time + timedelta(seconds=10)
    tied_chat_reaction = await _row(chat_meme_reaction, chat_id=1, user_id=10002, meme_id=10001)
    assert tied_chat_reaction["reaction"] == 2
    assert tied_chat_reaction["reacted_at"] == base_time + timedelta(seconds=10)
    assert (await _row(chat_meme_reaction, chat_id=1, user_id=10003, meme_id=10001))[
        "reaction"
    ] == 1


@pytest.mark.asyncio
async def test_sequential_duplicate_merges_keep_the_earliest_coherent_reaction(
    dedup_setup,
):
    base_time = datetime(2024, 1, 1, 12)
    async with engine.begin() as conn:
        for meme_id in (10001, 10002, 10003):
            await create_meme(conn, id=meme_id, meme_source_id=10001)

        await create_reaction(
            conn,
            user_id=10001,
            meme_id=10001,
            reaction_id=2,
            recommended_by="canonical",
            sent_at=base_time,
            reacted_at=base_time + timedelta(seconds=30),
        )
        await create_reaction(
            conn,
            user_id=10001,
            meme_id=10002,
            reaction_id=1,
            recommended_by="first-duplicate",
            sent_at=base_time + timedelta(seconds=10),
            reacted_at=base_time + timedelta(seconds=10),
        )
        await create_reaction(
            conn,
            user_id=10001,
            meme_id=10003,
            reaction_id=2,
            recommended_by="later-duplicate",
            sent_at=base_time + timedelta(seconds=20),
            reacted_at=base_time + timedelta(seconds=20),
        )
        await conn.execute(
            insert(chat_meme_reaction),
            [
                {
                    "chat_id": 1,
                    "meme_id": 10001,
                    "user_id": 10001,
                    "reaction": 2,
                    "reacted_at": base_time + timedelta(seconds=30),
                },
                {
                    "chat_id": 1,
                    "meme_id": 10002,
                    "user_id": 10001,
                    "reaction": 1,
                    "reacted_at": base_time + timedelta(seconds=10),
                },
                {
                    "chat_id": 1,
                    "meme_id": 10003,
                    "user_id": 10001,
                    "reaction": 2,
                    "reacted_at": base_time + timedelta(seconds=20),
                },
            ],
        )

    await resolve_duplicate(10002, 10001, reason="test")
    await resolve_duplicate(10003, 10001, reason="test")

    reaction = await _row(user_meme_reaction, user_id=10001, meme_id=10001)
    assert reaction["recommended_by"] == "first-duplicate"
    assert reaction["sent_at"] == base_time + timedelta(seconds=10)
    assert reaction["reaction_id"] == 1
    assert reaction["reacted_at"] == base_time + timedelta(seconds=10)
    chat_reaction = await _row(chat_meme_reaction, chat_id=1, user_id=10001, meme_id=10001)
    assert chat_reaction["reaction"] == 1
    assert chat_reaction["reacted_at"] == base_time + timedelta(seconds=10)


@pytest.mark.asyncio
async def test_deduplicate_pending_meme_resolves_file_id_before_ok_promotion(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(
            conn,
            id=10001,
            meme_source_id=10001,
            status=MemeStatus.OK.value,
            telegram_file_id="same-file-id",
        )
        pending = await create_meme(
            conn,
            id=10002,
            meme_source_id=10001,
            status=MemeStatus.CREATED.value,
            telegram_file_id="same-file-id",
        )
        await conn.commit()

    result = await deduplicate_pending_meme(pending)

    assert result.duplicate_found is True
    assert result.duplicate_of == 10001
    assert result.reason == "telegram_file_id"
    dupe = await _row(meme, id=10002)
    assert dupe["status"] == MemeStatus.DUPLICATE.value


@pytest.mark.asyncio
async def test_deduplicate_described_meme_resolves_only_ok_memes(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(
            conn,
            id=10001,
            meme_source_id=10001,
            ocr_result={"text": "same visible meme text", "calculated_at": "2026-05-20T00:00:00Z"},
        )
        await create_meme(conn, id=10002, meme_source_id=10001, status=MemeStatus.OK.value)
        await create_meme(
            conn,
            id=10003,
            meme_source_id=10001,
            status=MemeStatus.WAITING_REVIEW.value,
        )
        await conn.commit()

    ok_result = await deduplicate_described_meme(
        10002,
        "same visible meme text",
        status=MemeStatus.OK.value,
    )
    review_result = await deduplicate_described_meme(
        10003,
        "same visible meme text",
        status=MemeStatus.WAITING_REVIEW.value,
    )

    assert ok_result.duplicate_found is True
    assert ok_result.duplicate_of == 10001
    assert review_result.duplicate_found is False
    review_meme = await _row(meme, id=10003)
    assert review_meme["status"] == MemeStatus.WAITING_REVIEW.value


@pytest.mark.asyncio
async def test_deduplicate_described_meme_skips_when_current_status_changed(monkeypatch):
    resolver = AsyncMock(return_value=None)
    monkeypatch.setattr(
        "src.storage.deduplication.policies.find_duplicate_by_ocr_text",
        AsyncMock(return_value=10001),
    )
    monkeypatch.setattr(
        "src.storage.deduplication.policies.resolve_duplicate_if_current_status",
        resolver,
    )

    result = await deduplicate_described_meme(
        10002,
        "same visible meme text",
        status=MemeStatus.OK.value,
    )

    assert result.duplicate_found is False
    resolver.assert_awaited_once_with(
        10002,
        10001,
        reason="ocr_text",
        allowed_dupe_statuses={MemeStatus.OK.value},
        prefer_canonical=True,
    )


@pytest.mark.asyncio
async def test_deduplicate_described_meme_rechecks_current_status(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(
            conn,
            id=10001,
            meme_source_id=10001,
            ocr_result={"text": "same visible meme text", "calculated_at": "2026-05-20T00:00:00Z"},
        )
        await create_meme(
            conn,
            id=10002,
            meme_source_id=10001,
            status=MemeStatus.PUBLISHED.value,
        )
        await conn.commit()

    result = await deduplicate_described_meme(
        10002,
        "same visible meme text",
        status=MemeStatus.OK.value,
    )

    assert result.duplicate_found is False
    published_meme = await _row(meme, id=10002)
    assert published_meme["status"] == MemeStatus.PUBLISHED.value
    assert published_meme["duplicate_of"] is None


@pytest.mark.asyncio
async def test_sweep_file_id_duplicates_resolves_ok_exact_duplicates(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(
            conn,
            id=10001,
            meme_source_id=10001,
            telegram_file_id="same-file-id",
        )
        await create_meme(
            conn,
            id=10002,
            meme_source_id=10001,
            telegram_file_id="same-file-id",
        )
        await create_reaction(conn, user_id=10001, meme_id=10001, reaction_id=1)
        await create_reaction(conn, user_id=10002, meme_id=10002, reaction_id=2)
        await conn.commit()

    result = await sweep_file_id_duplicates()

    assert result["resolved"] == 1
    assert result["reactions_moved"] == 1

    await calculate_meme_reactions_and_engagement(lookback_hours=3)
    original_stats = await _row(meme_stats, meme_id=10001)
    assert original_stats["nlikes"] == 1
    assert original_stats["ndislikes"] == 1
    assert original_stats["nmemes_sent"] == 2

    dupe = await _row(meme, id=10002)
    assert dupe["status"] == MemeStatus.DUPLICATE.value
    assert dupe["duplicate_of"] == 10001


@pytest.mark.asyncio
async def test_sweep_file_id_duplicates_resolves_ok_meme_to_published_original(dedup_setup):
    async with engine.connect() as conn:
        await create_meme(
            conn,
            id=10001,
            meme_source_id=10001,
            telegram_file_id="same-file-id",
        )
        await create_meme(
            conn,
            id=10002,
            meme_source_id=10001,
            status=MemeStatus.PUBLISHED.value,
            telegram_file_id="same-file-id",
        )
        await create_reaction(conn, user_id=10001, meme_id=10001, reaction_id=1)
        await conn.commit()

    result = await sweep_file_id_duplicates()

    assert result["resolved"] == 1
    dupe = await _row(meme, id=10001)
    assert dupe["status"] == MemeStatus.DUPLICATE.value
    assert dupe["duplicate_of"] == 10002

    await calculate_meme_reactions_and_engagement(lookback_hours=3)
    published_stats = await _row(meme_stats, meme_id=10002)
    assert published_stats["nlikes"] == 1
    assert published_stats["nmemes_sent"] == 1


@pytest.mark.asyncio
async def test_reverse_ocr_order_keeps_oldest_and_preserves_seen_history(dedup_setup):
    ocr_text = "a sufficiently distinctive visible meme text for the reverse order test"
    sent_at = datetime(2024, 6, 1, 12)
    async with engine.begin() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001, telegram_file_id="old-file")
        await create_meme(conn, id=10002, meme_source_id=10001, telegram_file_id="new-file")
        await create_reaction(conn, user_id=10001, meme_id=10001, reaction_id=1)
        await create_reaction(conn, user_id=10002, meme_id=10002, sent_at=sent_at)
        await create_reaction(conn, user_id=10003, meme_id=10002, reaction_id=1)
        await conn.execute(
            insert(chat_meme_reaction).values(chat_id=1, meme_id=10002, user_id=10003, reaction=1)
        )
        await conn.execute(
            meme.update().where(meme.c.id == 10002).values(ocr_result={"text": ocr_text})
        )

    first = await deduplicate_described_meme(10002, ocr_text, status="ok")
    assert not first.duplicate_found

    async with engine.begin() as conn:
        await conn.execute(
            meme.update().where(meme.c.id == 10001).values(ocr_result={"text": ocr_text})
        )

    second = await deduplicate_described_meme(10001, ocr_text, status="ok")

    assert second.meme_id == 10002
    assert second.duplicate_of == 10001
    assert (await _row(meme, id=10001))["status"] == "ok"
    assert (await _row(meme, id=10001))["duplicate_of"] is None
    assert (await _row(meme, id=10002))["duplicate_of"] == 10001
    seen = await _row(user_meme_reaction, user_id=10002, meme_id=10001)
    assert seen["sent_at"] == sent_at
    assert seen["reaction_id"] is None
    assert (await _row(user_meme_reaction, user_id=10003, meme_id=10001))["reaction_id"] == 1
    assert await _row(chat_meme_reaction, chat_id=1, user_id=10003, meme_id=10001)
    await calculate_meme_reactions_and_engagement(lookback_hours=3)
    assert (await _row(meme_stats, meme_id=10001))["nmemes_sent"] == 3


@pytest.mark.asyncio
async def test_ocr_dedup_prefers_newer_published_original(dedup_setup):
    ocr_text = "the same visible meme text in a newer published original"
    async with engine.begin() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001, ocr_result={"text": ocr_text})
        await create_meme(
            conn,
            id=10002,
            meme_source_id=10001,
            status="published",
            ocr_result={"text": ocr_text},
        )

    result = await deduplicate_described_meme(10001, ocr_text, status="ok")

    assert result.duplicate_of == 10002
    assert (await _row(meme, id=10001))["duplicate_of"] == 10002
    assert (await _row(meme, id=10002))["status"] == "published"
    assert (await _row(meme, id=10002))["duplicate_of"] is None


@pytest.mark.asyncio
async def test_pending_ocr_dedup_keeps_approved_match_over_older_pending_copy(dedup_setup):
    ocr_text = "a newer approved copy must survive the older unapproved upload"
    async with engine.begin() as conn:
        pending = await create_meme(
            conn,
            id=10001,
            meme_source_id=10001,
            status="created",
            telegram_file_id="pending-file",
            ocr_result={"text": ocr_text},
        )
        await create_meme(
            conn,
            id=10002,
            meme_source_id=10001,
            telegram_file_id="approved-file",
            ocr_result={"text": ocr_text},
        )

    result = await deduplicate_pending_meme(pending)

    assert result.duplicate_of == 10002
    assert (await _row(meme, id=10002))["status"] == "ok"


@pytest.mark.asyncio
async def test_concurrent_ocr_dedup_cannot_create_opposite_links(dedup_setup, monkeypatch):
    ocr_text = "both descriptions complete concurrently with identical visible text"
    async with engine.begin() as conn:
        for meme_id in (10001, 10002):
            await create_meme(conn, id=meme_id, meme_source_id=10001, ocr_result={"text": ocr_text})
        await create_reaction(conn, user_id=10001, meme_id=10002, reaction_id=1)

    both_selected = asyncio.Event()
    selections = []

    async def select_before_either_merge(meme_id, image_text):
        candidate = await find_duplicate_by_ocr_text(meme_id, image_text)
        selections.append(candidate)
        if len(selections) == 2:
            both_selected.set()
        await both_selected.wait()
        return candidate

    monkeypatch.setattr(
        "src.storage.deduplication.policies.find_duplicate_by_ocr_text",
        select_before_either_merge,
    )
    results = await asyncio.wait_for(
        asyncio.gather(
            deduplicate_described_meme(10001, ocr_text, status="ok"),
            deduplicate_described_meme(10002, ocr_text, status="ok"),
        ),
        timeout=10,
    )

    assert sum(result.duplicate_found for result in results) == 1
    assert (await _row(meme, id=10001))["status"] == "ok"
    assert (await _row(meme, id=10001))["duplicate_of"] is None
    assert (await _row(meme, id=10002))["duplicate_of"] == 10001
    assert (await _row(user_meme_reaction, user_id=10001, meme_id=10001))["reaction_id"] == 1


@pytest.mark.asyncio
async def test_stale_opposite_merge_preserves_original_and_history(dedup_setup):
    async with engine.begin() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001)
        await create_meme(conn, id=10002, meme_source_id=10001)
        await create_reaction(conn, user_id=10001, meme_id=10002, reaction_id=1)

    await resolve_duplicate(10002, 10001, reason="first")
    await resolve_duplicate(10001, 10002, reason="stale_opposite")

    assert (await _row(meme, id=10001))["status"] == "ok"
    assert (await _row(meme, id=10001))["duplicate_of"] is None
    assert (await _row(meme, id=10002))["duplicate_of"] == 10001
    assert (await _row(user_meme_reaction, user_id=10001, meme_id=10001))["reaction_id"] == 1


@pytest.mark.asyncio
async def test_ocr_dedup_rechecks_candidate_status(dedup_setup, monkeypatch):
    async with engine.begin() as conn:
        await create_meme(conn, id=10001, meme_source_id=10001)
        await create_meme(conn, id=10002, meme_source_id=10001, status="rejected")
    monkeypatch.setattr(
        "src.storage.deduplication.policies.find_duplicate_by_ocr_text",
        AsyncMock(return_value=10002),
    )

    result = await deduplicate_described_meme(10001, "some distinctive text", status="ok")

    assert not result.duplicate_found
    assert (await _row(meme, id=10001))["status"] == "ok"
    assert (await _row(meme, id=10002))["status"] == "rejected"


@pytest.mark.asyncio
async def test_existing_duplicate_cycle_aborts_without_losing_history(dedup_setup):
    async with engine.begin() as conn:
        for meme_id in (10001, 10002, 10003):
            await create_meme(conn, id=meme_id, meme_source_id=10001)
        await create_reaction(conn, user_id=10001, meme_id=10003, reaction_id=1)
        await conn.execute(meme.update().where(meme.c.id == 10001).values(duplicate_of=10002))
        await conn.execute(meme.update().where(meme.c.id == 10002).values(duplicate_of=10001))

    with pytest.raises(ValueError, match="cycle"):
        await resolve_duplicate(10003, 10001, reason="existing_cycle")

    assert (await _row(meme, id=10003))["status"] == "ok"
    assert (await _row(meme, id=10003))["duplicate_of"] is None
    assert (await _row(user_meme_reaction, user_id=10001, meme_id=10003))["reaction_id"] == 1


async def _hashed_meme(conn, meme_id: int, **values) -> None:
    values = {"status": "ok", "image_hash": 77, "language_code": "ru", "type": "image"} | values
    await create_meme(
        conn,
        id=meme_id,
        meme_source_id=10001,
        status=values["status"],
        telegram_file_id=str(meme_id),
    )
    await conn.execute(meme.update().where(meme.c.id == meme_id).values(**values))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("existing", "original_id"),
    [
        ([{}], 10001),
        ([{}, {"status": "published"}], 10002),  # what the channels showed stays
        ([{"status": "rejected"}], 10001),  # a removed picture does not come back
        ([{"status": "rejected"}, {}], 10002),
        ([{"status": "snoozed"}], None),
        ([{"language_code": "en"}], None),  # translation or another audience
        ([{"type": "video"}], None),
        ([{"image_hash": 78}], None),
        ([{"caption": "Когда починил прод!"}], 10001),  # same words, other punctuation
        ([{"caption": "Другая шутка"}], None),
        ([{"caption": "Другая шутка"}, {}], 10002),
    ],
)
async def test_new_copy_of_a_picture_is_merged_on_arrival(dedup_setup, existing, original_id):
    async with engine.connect() as conn:
        for n, values in enumerate(existing):
            await _hashed_meme(conn, 10001 + n, **values)
        await _hashed_meme(conn, 10009, status="created", caption="когда починил прод")
        await conn.commit()

    result = await deduplicate_pending_meme(await _row(meme, id=10009))

    assert result.duplicate_of == original_id
    stored = await _row(meme, id=10009)
    assert stored["duplicate_of"] == original_id
    assert stored["status"] == ("duplicate" if original_id else "created")


@pytest.mark.asyncio
async def test_a_meme_marked_as_ad_meanwhile_stays_an_ad(dedup_setup):
    async with engine.connect() as conn:
        await _hashed_meme(conn, 10001)
        await _hashed_meme(conn, 10009, status="created")
        await conn.commit()
        pending = await _row(meme, id=10009)
        await conn.execute(meme.update().where(meme.c.id == 10009).values(status="ad"))
        await conn.commit()

    assert (await deduplicate_pending_meme(pending)).duplicate_of is None
    assert (await _row(meme, id=10009))["status"] == "ad"


@pytest.mark.asyncio
async def test_blank_frames_are_not_copies(dedup_setup):
    async with engine.connect() as conn:
        await _hashed_meme(conn, 10001, image_hash=0)
        await _hashed_meme(conn, 10002, image_hash=0, status="created")
        await conn.commit()

    assert (await deduplicate_pending_meme(await _row(meme, id=10002))).duplicate_of is None


@pytest.mark.asyncio
async def test_live_copies_are_merged_and_history_is_kept(dedup_setup):
    async with engine.connect() as conn:
        for meme_id in (10001, 10002, 10003):
            await _hashed_meme(conn, meme_id)
        await _hashed_meme(conn, 10004, status="published")
        await _hashed_meme(conn, 10005, language_code="en")
        await _hashed_meme(conn, 10006, caption="first joke", image_hash=79)
        await _hashed_meme(conn, 10007, caption="second joke", image_hash=79)
        await create_reaction(conn, 10001, 10002, reaction_id=1)
        await conn.commit()

    assert await merge(limit=10) == {"found": 3, "merged": 3, "reactions_moved": 1}
    assert await merge(limit=10) == {"found": 0, "merged": 0, "reactions_moved": 0}
    assert (await _row(meme, id=10002))["duplicate_of"] == 10004
    assert (await _row(meme, id=10005))["status"] == "ok"
    assert (await _row(user_meme_reaction, user_id=10001, meme_id=10004))["reaction_id"] == 1
    assert await _row(user_meme_reaction_merged, user_id=10001, meme_id=10002)
