import pytest
from sqlalchemy import select

from src.database import engine, meme
from src.storage.etl import create_new_memes
from tests.factories import TEST_ID_START, cleanup_test_data, create_meme, create_meme_source

SOURCE_ID = TEST_ID_START + 7100


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("source_type", "file_id", "expected"),
    [
        ("telegram", None, "created"),
        ("telegram", "refused-by-telegram", "broken_content_link"),
        ("user upload", "not-reviewed", "broken_content_link"),
        ("instagram", None, "broken_content_link"),
    ],
)
async def test_only_memes_without_a_file_are_retried(source_type, file_id, expected):
    async with engine.connect() as conn:
        await create_meme_source(conn, id=SOURCE_ID, type=source_type)
        await create_meme(
            conn,
            id=SOURCE_ID,
            meme_source_id=SOURCE_ID,
            status="broken_content_link",
            telegram_file_id=file_id,
        )
        await conn.commit()
        try:
            await create_new_memes([], [])
            status = await conn.scalar(select(meme.c.status).where(meme.c.id == SOURCE_ID))
        finally:
            await cleanup_test_data(conn)
    assert status == expected
