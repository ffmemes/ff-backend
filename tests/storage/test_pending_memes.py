import pytest

from src.database import engine
from src.storage.meme_status import retry_broken_memes
from src.storage.service import get_pending_memes
from tests.factories import TEST_ID_START, cleanup_test_data, create_meme, create_meme_source

SOURCE_ID = TEST_ID_START + 7100


@pytest.mark.parametrize("status", ["created", "broken_content_link"])
@pytest.mark.parametrize(("source_type", "pending"), [("telegram", True), ("user upload", False)])
async def test_only_a_moderator_lets_an_upload_into_the_feed(source_type, pending, status):
    async with engine.connect() as conn:
        await create_meme_source(conn, id=SOURCE_ID, type=source_type)
        await create_meme(conn, id=SOURCE_ID, meme_source_id=SOURCE_ID, status=status)
        await conn.commit()
        try:
            await retry_broken_memes()
            assert (SOURCE_ID in [row["id"] for row in await get_pending_memes()]) is pending
        finally:
            await cleanup_test_data(conn)
