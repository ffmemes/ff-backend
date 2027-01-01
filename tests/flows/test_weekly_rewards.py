from datetime import datetime

import pytest
from tests.factories import (
    cleanup_test_data,
    create_meme,
    create_meme_source,
    create_meme_stats,
    create_user,
)

from src.database import engine
from src.flows.rewards.uploaded_memes import get_weekly_uploaded_memes


@pytest.mark.asyncio
async def test_a_deleted_author_does_not_stop_the_weekly_rewards():
    try:
        async with engine.connect() as conn:
            await create_user(conn, id=10001)
            for source_id, author_id in ((10001, 10001), (10002, None)):
                await create_meme_source(
                    conn, id=source_id, type="user upload", added_by=author_id, url=f"u{source_id}"
                )
                await create_meme(
                    conn, id=source_id, meme_source_id=source_id, created_at=datetime.utcnow()
                )
                await create_meme_stats(conn, meme_id=source_id, nmemes_sent=10)
            await conn.commit()
        rows = await get_weekly_uploaded_memes("ru")
        assert [(row["meme_id"], row["author_id"]) for row in rows] == [(10001, 10001)]
    finally:
        async with engine.connect() as conn:
            await cleanup_test_data(conn)
