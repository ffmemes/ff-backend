import pytest
import pytest_asyncio
from sqlalchemy import select, text, update
from tests.factories import cleanup_test_data, create_meme, create_meme_source, create_meme_stats

from src.database import engine, meme, meme_stats
from src.stats.meme import reconcile_meme_stats_ranking_columns

MEME_ID = 10001
OCR_RESULT = {"text": "  one two\nthree  "}
RAW_OCR_RESULT = {"raw_result": {"ocr_text": "a b c d e"}}


@pytest_asyncio.fixture()
async def conn():
    async with engine.connect() as conn:
        await create_meme_source(conn, id=10001)
        await create_meme_source(conn, id=10002)
        await create_meme(conn, id=MEME_ID, meme_source_id=10001, ocr_result=OCR_RESULT)
        await conn.commit()
        yield conn
        await cleanup_test_data(conn)
        await conn.commit()


async def _ranking_columns(conn) -> tuple:
    row = (
        await conn.execute(
            select(
                meme_stats.c.language_code,
                meme_stats.c.meme_source_id,
                meme_stats.c.status,
                meme_stats.c.ocr_words,
            ).where(meme_stats.c.meme_id == MEME_ID)
        )
    ).one()
    return tuple(row)


@pytest.mark.asyncio
async def test_new_stats_row_copies_meme_columns(conn):
    await create_meme_stats(conn, meme_id=MEME_ID)
    await conn.commit()

    assert await _ranking_columns(conn) == ("ru", 10001, "ok", 3)


@pytest.mark.asyncio
async def test_meme_changes_reach_stats_row(conn):
    await create_meme_stats(conn, meme_id=MEME_ID)
    await conn.execute(
        update(meme)
        .where(meme.c.id == MEME_ID)
        .values(
            status="rejected",
            language_code="en",
            meme_source_id=10002,
            ocr_result=RAW_OCR_RESULT,
        )
    )
    await conn.commit()
    assert await _ranking_columns(conn) == ("en", 10002, "rejected", 5)

    await conn.execute(update(meme).where(meme.c.id == MEME_ID).values(ocr_result=None))
    await conn.commit()
    assert await _ranking_columns(conn) == ("en", 10002, "rejected", 0)


@pytest.mark.asyncio
async def test_reconcile_repairs_a_stale_copy(conn):
    await create_meme_stats(conn, meme_id=MEME_ID)
    await conn.execute(text("ALTER TABLE meme DISABLE TRIGGER USER"))
    await conn.execute(update(meme).where(meme.c.id == MEME_ID).values(status="rejected"))
    await conn.execute(text("ALTER TABLE meme ENABLE TRIGGER USER"))
    await conn.commit()
    assert await _ranking_columns(conn) == ("ru", 10001, "ok", 3)

    await reconcile_meme_stats_ranking_columns()

    assert await _ranking_columns(conn) == ("ru", 10001, "rejected", 3)
