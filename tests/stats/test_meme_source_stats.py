import pytest
from sqlalchemy import select
from tests.factories import (
    cleanup_test_data,
    create_meme,
    create_meme_source,
    create_reaction,
    create_user,
)

from src.database import engine, meme_source_stats
from src.stats.meme_source import calculate_meme_source_stats

SOURCE = 10001


async def _stats() -> dict:
    async with engine.connect() as conn:
        row = await conn.execute(
            select(meme_source_stats).where(meme_source_stats.c.meme_source_id == SOURCE)
        )
        return row.first()._asdict()


@pytest.mark.asyncio
async def test_meme_source_stats_counts_and_skips_unchanged_rows():
    async with engine.connect() as conn:
        await cleanup_test_data(conn)
        for user_id in (10001, 10002):
            await create_user(conn, id=user_id)
        await create_meme_source(conn, id=SOURCE)
        for meme_id in (10001, 10002, 10003):  # 10003 is never sent
            await create_meme(conn, id=meme_id, meme_source_id=SOURCE)
        await create_reaction(conn, 10001, 10001, reaction_id=1)
        await create_reaction(conn, 10002, 10001, reaction_id=2)
        await create_reaction(conn, 10001, 10002)  # sent, no reaction
        await create_reaction(conn, 10002, 10002, 1, recommended_by="friend_challenge")
        await conn.commit()

    try:
        await calculate_meme_source_stats()
        first = await _stats()
        assert (
            first["nlikes"],
            first["ndislikes"],
            first["nmemes_sent_events"],
            first["nmemes_parsed"],
            first["nmemes_sent"],
        ) == (1, 1, 3, 3, 2)

        await calculate_meme_source_stats()
        assert await _stats() == first  # unchanged values are not rewritten
    finally:
        async with engine.connect() as conn:
            await cleanup_test_data(conn)
            await conn.commit()
