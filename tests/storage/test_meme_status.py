import logging

import pytest
import pytest_asyncio
from sqlalchemy import select

from src.database import engine, meme
from src.storage.constants import MemeStatus
from src.storage.etl import create_new_memes
from src.storage.meme_status import (
    move_locked_meme,
    move_source_memes,
    promote_if_ready,
    set_meme_status,
)
from src.tgbot.handlers.upload.service import get_meme_id_by_upload_id
from tests.factories import TEST_ID_START, cleanup_test_data, create_meme, create_meme_source

SOURCE_ID = TEST_ID_START + 7100
UPLOAD_ID = TEST_ID_START + 7101


@pytest_asyncio.fixture
async def add_meme():
    async with engine.connect() as conn:

        async def add(status, source_type="telegram", **columns):
            await create_meme_source(conn, id=SOURCE_ID, type=source_type)
            await create_meme(
                conn, id=SOURCE_ID, meme_source_id=SOURCE_ID, status=status, **columns
            )
            await conn.commit()

        yield add
        await cleanup_test_data(conn)


async def stored():
    async with engine.connect() as conn:
        return (await conn.execute(select(meme).where(meme.c.id == SOURCE_ID))).one()


@pytest.mark.parametrize(
    ("source_type", "file_id", "expected"),
    [
        ("telegram", None, "created"),
        ("telegram", "refused-by-telegram", "broken_content_link"),
        ("user upload", "not-reviewed", "broken_content_link"),
        ("instagram", None, "broken_content_link"),
    ],
)
async def test_only_memes_without_a_file_are_retried(add_meme, source_type, file_id, expected):
    await add_meme("broken_content_link", source_type, telegram_file_id=file_id)
    await create_new_memes([], [])
    assert (await stored()).status == expected


async def test_expected_move_is_silent_and_returns_the_new_row(add_meme, caplog):
    await add_meme("created", telegram_file_id=None)
    row = await set_meme_status(SOURCE_ID, MemeStatus.CREATED, telegram_file_id="new")
    assert row == (await stored())._asdict()
    assert (row["telegram_file_id"], row["status"]) == ("new", "created")
    assert row["updated_at"] is not None
    assert not caplog.records


async def test_unexpected_move_happens_and_is_logged(add_meme, caplog):
    await add_meme("snoozed")
    with caplog.at_level(logging.WARNING):
        await set_meme_status(SOURCE_ID, MemeStatus.PUBLISHED)
    assert (await stored()).status == "published"
    assert f"snoozed -> published, meme {SOURCE_ID}" in caplog.text


async def test_missing_meme_is_an_error():
    with pytest.raises(LookupError):
        await set_meme_status(SOURCE_ID, MemeStatus.OK)


@pytest.mark.parametrize(
    ("status", "file_id", "expected"),
    [("created", "file", "ok"), ("created", None, "created"), ("ad", "file", "ad")],
)
async def test_only_a_new_meme_with_a_file_is_promoted(add_meme, status, file_id, expected):
    await add_meme(status, telegram_file_id=file_id)
    await promote_if_ready(SOURCE_ID)
    assert (await stored()).status == expected


@pytest.mark.parametrize(("allowed", "moved"), [({"ok"}, True), ({"created"}, False), (None, True)])
async def test_locked_meme_moves_only_from_an_allowed_status(add_meme, allowed, moved):
    await add_meme("ok")
    async with engine.begin() as conn:
        assert await move_locked_meme(conn, SOURCE_ID, MemeStatus.REJECTED, allowed) is moved
    assert (await stored()).status == ("rejected" if moved else "ok")


async def test_source_memes_move_only_from_the_old_status(add_meme):
    await add_meme("ok")
    assert await move_source_memes(SOURCE_ID, MemeStatus.SNOOZED, MemeStatus.OK) == 0
    assert await move_source_memes(SOURCE_ID, MemeStatus.OK, MemeStatus.SNOOZED) == 1
    assert (await stored()).status == "snoozed"


async def test_upload_id_finds_the_meme_only_among_uploads(add_meme):
    await add_meme("waiting_review", "user upload", raw_meme_id=UPLOAD_ID)
    assert await get_meme_id_by_upload_id(UPLOAD_ID) == SOURCE_ID
    with pytest.raises(LookupError):
        await get_meme_id_by_upload_id(SOURCE_ID)
