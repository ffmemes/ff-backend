from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, insert
from telegram import Chat, Message, MessageOriginChannel, PhotoSize, User
from tests.factories import (
    create_meme,
    create_meme_source,
    create_meme_stats,
    create_reaction,
    create_user,
)

from src.database import (
    engine,
    meme,
    meme_raw_telegram,
    meme_raw_upload,
    meme_source,
    treasury_trx,
    user,
    user_deep_link_log,
)
from src.tgbot.handlers.chat import mod_chat_stat
from src.tgbot.handlers.treasury import service as treasury
from src.tgbot.handlers.upload import service as uploads

RICH, POOR, MEME_ID, SOURCE_ID = 77001, 77002, 77001, 77001


@pytest.fixture
async def users():
    async with engine.begin() as conn:
        await create_user(conn, RICH)
        await create_user(conn, POOR)
    yield
    async with engine.begin() as conn:
        ids = (RICH, POOR)
        await conn.execute(delete(treasury_trx).where(treasury_trx.c.user_id.in_(ids)))
        await conn.execute(delete(user_deep_link_log).where(user_deep_link_log.c.user_id == POOR))
        uploaded = meme_source.c.added_by.in_(ids) | (meme_source.c.id == SOURCE_ID)
        await conn.execute(delete(meme_source).where(uploaded))
        await conn.execute(delete(meme_raw_upload).where(meme_raw_upload.c.user_id.in_(ids)))
        await conn.execute(delete(user).where(user.c.id.in_(ids)))


async def test_leaderboard_counts_only_what_was_earned_this_week(users):
    now, old = datetime.now(UTC).replace(tzinfo=None), datetime(2024, 1, 1)
    trxs = [(RICH, 900, now), (RICH, -500, now), (POOR, 300, now), (POOR, 5000, old)]
    async with engine.begin() as conn:
        for user_id, amount, at in trxs:
            trx = {"user_id": user_id, "type": "giveaway", "amount": amount, "created_at": at}
            await conn.execute(insert(treasury_trx).values(trx))

    assert [row["weekly_earned"] for row in await treasury.get_leaderboard()] == [900, 300]
    place = await treasury.get_user_place_in_leaderboard(POOR)
    assert place is not None
    assert (place["nickname"], place["weekly_earned"], place["place"]) == (None, 300, 2)


async def test_forwarded_meme_stats_link_to_the_original_post(users):
    async with engine.begin() as conn:
        await create_meme_source(conn, SOURCE_ID, url="https://t.me/some_channel")
        raw = {"meme_source_id": SOURCE_ID, "post_id": 42, "url": "x", "views": 1}
        raw_id = await conn.scalar(
            insert(meme_raw_telegram)
            .values(**raw, date=datetime(2024, 1, 1))
            .returning(meme_raw_telegram.c.id)
        )
        await create_meme(conn, MEME_ID, SOURCE_ID, raw_meme_id=raw_id)
        await create_meme_stats(conn, MEME_ID, sec_to_react=7.0)
        await create_reaction(conn, RICH, MEME_ID, reaction_id=1)
        await create_reaction(conn, POOR, MEME_ID, reaction_id=2)
        link = {"user_id": POOR, "deep_link": f"m_{RICH}_{MEME_ID}"}
        await conn.execute(insert(user_deep_link_log).values(link))

    assert await mod_chat_stat._build_stat_reply(MEME_ID) == (
        "👁 2 · 👍 1 · 👎 1 · ⏱ 7.0s\n🔗 1 click\nsrc: https://t.me/some_channel/42"
    )


async def test_an_upload_becomes_a_meme_of_its_uploader(users):
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    message = Message(
        message_id=5,
        date=now,
        chat=Chat(RICH, "private"),
        from_user=User(RICH, "u", False),
        photo=[PhotoSize("small", "s", 1, 1), PhotoSize("big", "b", 9, 9)],
        forward_origin=MessageOriginChannel(now, Chat(-100, "channel", username="memes"), 1),
    )
    created = await uploads.create_meme_raw_upload(message)
    upload = await uploads.set_upload_language(created["id"], "en")
    assert await uploads.get_meme_raw_upload_by_id(created["id"]) == upload
    assert upload["forward_origin"]["chat"]["username"] == "memes"

    stored = await uploads.create_meme_from_meme_raw_upload(upload)
    assert (stored["type"], stored["telegram_file_id"]) == ("image", "big")
    assert stored["language_code"] == "en"
    assert await uploads.get_meme_id_by_upload_id(upload["id"]) == stored["id"]
    assert await uploads.get_meme_uploader_user_id(stored["id"]) == RICH
    assert await uploads.count_24h_uploaded_not_approved_memes(RICH) == 1
    async with engine.begin() as conn:
        published = await conn.scalar(meme.select().with_only_columns(meme.c.published_at))
    assert published == now.replace(tzinfo=None)
    assert await uploads.get_uploaded_memes_of_user_id(RICH) == []
    assert await uploads.get_fans_of_user_id(RICH) == 0
