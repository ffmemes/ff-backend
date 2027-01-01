from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import delete, insert, select
from sqlalchemy.dialects import postgresql

from src.database import crossposting, crossposting_decision_log, engine, meme
from src.flows.storage import describe_memes_repository as repository
from src.flows.storage.openrouter_vision import Described
from tests.factories import (
    cleanup_test_data,
    create_meme,
    create_meme_source,
    create_reaction,
    create_user,
)


def _described(fields):
    return Described("m:free", fields)


@pytest_asyncio.fixture()
async def describe_queue_data():
    async with engine.connect() as conn:
        await create_meme_source(conn, id=120000, type="telegram")
        await create_meme_source(
            conn,
            id=120001,
            type="user upload",
            url="https://t.me/test_upload_describe_queue",
        )
        for user_id in range(120000, 120020):
            await create_user(conn, id=user_id)
        await conn.commit()

    yield

    async with engine.connect() as conn:
        await cleanup_test_data(conn)


def test_describe_queue_limits_reserve_recent_delivery_majority_and_fairness():
    assert repository._describe_queue_limits(9) == {
        "recent_served": 5,
        "recent_uploads": 2,
        "fresh": 1,
        "oldest": 1,
    }
    assert repository._describe_queue_limits(30) == {
        "recent_served": 16,
        "recent_uploads": 6,
        "fresh": 5,
        "oldest": 3,
    }


@pytest.mark.asyncio
async def test_get_memes_to_describe_uses_bounded_recent_delivery_tiers(monkeypatch):
    fetch_all = AsyncMock(return_value=[])
    monkeypatch.setattr(repository, "fetch_all", fetch_all)

    assert await repository.get_memes_to_describe(limit=9) == []

    query = fetch_all.await_args.args[0]
    compiled = query.compile(dialect=postgresql.dialect())
    sql = str(compiled)
    params = compiled.params

    assert "meme_stats" not in sql.lower()
    assert "nlikes" not in sql.lower()
    assert "recent_delivery_events" in sql
    assert "LIMIT %(recent_delivery_scan_limit)s" in sql
    assert "ORDER BY R.sent_at DESC" in sql
    assert "NOT EXISTS (SELECT 1 FROM recent_uploads" in sql
    assert "NOT EXISTS (SELECT 1 FROM selected_recent_served" in sql
    assert "selected_active_backfill" in sql
    assert params["recent_delivery_scan_limit"] == 500
    assert params["recent_served_limit"] == 5
    assert params["recent_uploads_limit"] == 2
    assert params["fresh_limit"] == 1
    assert params["oldest_limit"] == 1


@pytest.mark.asyncio
async def test_get_memes_to_describe_reassigns_unused_tier_capacity(monkeypatch):
    fetch_all = AsyncMock(return_value=[])
    monkeypatch.setattr(repository, "fetch_all", fetch_all)

    await repository.get_memes_to_describe(limit=9)

    sql = str(fetch_all.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "- (SELECT COUNT(*) FROM recent_uploads)" in sql
    assert "- (SELECT COUNT(*) FROM selected_recent_served)" in sql
    assert "- (SELECT COUNT(*) FROM selected_fresh)" in sql
    assert "- (SELECT COUNT(*) FROM selected_oldest)" in sql


@pytest.mark.asyncio
async def test_get_memes_to_describe_reserves_tiers_and_excludes_upload_overlap(
    describe_queue_data,
):
    now = datetime.now(UTC).replace(tzinfo=None)
    async with engine.connect() as conn:
        # Upload 120010 is also a recent delivery. It must occupy an upload slot
        # only, leaving all five delivery slots for other images.
        await create_meme(
            conn,
            id=120010,
            meme_source_id=120001,
            created_at=now - timedelta(minutes=30),
        )
        await create_meme(
            conn,
            id=120011,
            meme_source_id=120001,
            created_at=now - timedelta(minutes=20),
        )
        await create_reaction(conn, 120000, 120010, sent_at=now - timedelta(seconds=5))

        recent_served_ids = list(range(120020, 120025))
        for offset, meme_id in enumerate(recent_served_ids, start=1):
            await create_meme(conn, id=meme_id, meme_source_id=120000, created_at=now)
            await create_reaction(
                conn,
                user_id=120000 + offset,
                meme_id=meme_id,
                sent_at=now - timedelta(minutes=offset),
            )

        await create_meme(
            conn,
            id=120030,
            meme_source_id=120000,
            created_at=now - timedelta(hours=2),
        )
        await create_meme(
            conn,
            id=120031,
            meme_source_id=120000,
            created_at=now - timedelta(days=8),
        )
        await conn.commit()

    selected = await repository.get_memes_to_describe(limit=9)

    assert [row.id for row in selected] == [
        120011,
        120010,
        *recent_served_ids,
        120030,
        120031,
    ]
    assert len({row.id for row in selected}) == 9


@pytest.mark.asyncio
async def test_get_memes_to_describe_reassigns_empty_upload_and_delivery_slots(
    describe_queue_data,
):
    now = datetime.now(UTC).replace(tzinfo=None)
    async with engine.connect() as conn:
        recent_served_ids = list(range(120040, 120043))
        for offset, meme_id in enumerate(recent_served_ids, start=1):
            await create_meme(conn, id=meme_id, meme_source_id=120000, created_at=now)
            await create_reaction(
                conn,
                user_id=120010 + offset,
                meme_id=meme_id,
                sent_at=now - timedelta(minutes=offset),
            )

        fresh_ids = list(range(120050, 120055))
        for offset, meme_id in enumerate(fresh_ids, start=1):
            await create_meme(
                conn,
                id=meme_id,
                meme_source_id=120000,
                created_at=now - timedelta(hours=offset),
            )

        await create_meme(
            conn,
            id=120060,
            meme_source_id=120000,
            created_at=now - timedelta(days=8),
        )
        await conn.commit()

    selected = await repository.get_memes_to_describe(limit=9)

    assert [row.id for row in selected] == [
        *recent_served_ids,
        *fresh_ids,
        120060,
    ]


@pytest.mark.asyncio
async def test_get_memes_to_describe_backfills_an_empty_oldest_tier(describe_queue_data):
    now = datetime.now(UTC).replace(tzinfo=None)
    async with engine.connect() as conn:
        recent_served_ids = list(range(120070, 120078))
        for offset, meme_id in enumerate(recent_served_ids, start=1):
            await create_meme(conn, id=meme_id, meme_source_id=120000, created_at=now)
            await create_reaction(
                conn,
                user_id=120010 + offset,
                meme_id=meme_id,
                sent_at=now - timedelta(minutes=offset),
            )

        await create_meme(
            conn,
            id=120080,
            meme_source_id=120000,
            created_at=now - timedelta(hours=2),
        )
        await conn.commit()

    selected = await repository.get_memes_to_describe(limit=9)

    assert [row.id for row in selected] == [*recent_served_ids, 120080]


@pytest.mark.asyncio
async def test_get_memes_to_describe_serves_published_backlog_first(describe_queue_data):
    now = datetime.now(UTC).replace(tzinfo=None)
    async with engine.connect() as conn:
        old = now - timedelta(days=30)
        await create_meme(conn, id=120090, meme_source_id=120000, created_at=old)
        await create_meme(
            conn,
            id=120091,
            meme_source_id=120000,
            status="published",
            created_at=now - timedelta(days=10),
        )
        await conn.commit()

    selected = await repository.get_memes_to_describe(limit=1)

    assert [row.id for row in selected] == [120091]


@pytest.mark.asyncio
async def test_get_crosspost_candidates_to_describe_ranks_top_n_then_posted_backfill(
    describe_queue_data,
):
    now = datetime.now(UTC).replace(tzinfo=None)
    tagged = {"description": "x", "tags_version": 2}
    async with engine.connect() as conn:
        for meme_id in range(120100, 120106):
            await create_meme(conn, id=meme_id, meme_source_id=120000)
        # described before the v2 tags: queued again for the tags
        await create_meme(conn, id=120106, meme_source_id=120000, ocr_result={"description": "x"})
        await create_meme(conn, id=120107, meme_source_id=120000, status="published")
        await create_meme(conn, id=120108, meme_source_id=120000, ocr_result=tagged)
        for meme_id in (120110, 120111, 120112, 120113):
            await create_meme(conn, id=meme_id, meme_source_id=120000, status="published")
        await create_meme(
            conn, id=120114, meme_source_id=120000, status="published", ocr_result=tagged
        )

        def cand(meme_id, rank, pool_sample=False):
            return {"meme_id": meme_id, "policy_rank": rank, "pool_sample": pool_sample}

        logs = [
            (now, [cand(120101, 3), cand(120102, 1), cand(120106, 2), cand(120103, 4, True)]),
            (now, [cand(120104, 5), cand(120107, 6), cand(120101, 2), cand(120108, 1)]),
            (now - timedelta(days=4), [cand(120105, 1)]),  # stale log
        ]
        for decided_at, cands in logs:
            await conn.execute(
                insert(crossposting_decision_log).values(
                    decided_at=decided_at,
                    channel="test_ocr_queue",
                    score_version=4,
                    candidates=cands,
                )
            )
        posts = [
            (120110, now - timedelta(days=30)),
            (120111, now - timedelta(days=2)),
            (120112, datetime(2026, 3, 1)),  # before the backfill window
            (120113, now - timedelta(days=10)),
            (120114, now - timedelta(days=1)),  # already tagged
        ]
        for meme_id, posted_at in posts:
            await conn.execute(
                insert(crossposting).values(
                    channel="test_ocr_queue", meme_id=meme_id, created_at=posted_at
                )
            )
        await conn.commit()

    try:
        selected = await repository.get_crosspost_candidates_to_describe(limit=20)
        assert [row.id for row in selected] == [
            120102,
            120101,
            120106,
            120104,
            120107,
            120111,
            120113,
            120110,
        ]
        assert len(await repository.get_crosspost_candidates_to_describe(limit=1)) == 1
    finally:
        async with engine.connect() as conn:
            for table in (crossposting_decision_log, crossposting):
                await conn.execute(delete(table).where(table.c.channel == "test_ocr_queue"))
            await conn.commit()


@pytest.mark.parametrize(
    "result",
    [
        {"ocr_text": "visible text", "description": "a meme"},
        {"ocr_text": "visible text", "description": "a meme", "language": None},
        {"ocr_text": None, "description": {"unexpected": "object"}, "language": 123},
    ],
)
@pytest.mark.asyncio
async def test_save_meme_description_normalizes_missing_or_non_string_fields(monkeypatch, result):
    fetch_one = AsyncMock(return_value={})
    monkeypatch.setattr(repository, "fetch_one", fetch_one)
    merged = await repository.save_meme_description(
        42,
        {},
        Described("test-model:free", result),
    )

    update_query = fetch_one.await_args.args[0]
    update_params = update_query.compile(dialect=postgresql.dialect()).params

    assert isinstance(merged["text"], str)
    assert isinstance(merged["description"], str)
    assert merged["raw_result"]["language"] == ""
    assert merged["language"] == ("" if merged["text"] else "none")
    assert "language_code" not in update_params


@pytest.mark.asyncio
async def test_save_meme_description_normalizes_known_string_language(monkeypatch):
    fetch_one = AsyncMock(return_value={})
    monkeypatch.setattr(repository, "fetch_one", fetch_one)

    await repository.save_meme_description(
        42,
        {},
        Described(
            "test-model:free",
            {"ocr_text": "visible text", "description": "a meme", "language": " RU "},
        ),
    )

    update_query = fetch_one.await_args.args[0]
    update_params = update_query.compile(dialect=postgresql.dialect()).params

    assert "ru" in update_params.values()
    assert update_params["ocr_result"]["language"] == "ru"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("before", "after"), [("fa", "fa"), ("hi", "hi"), ("am", "am"), ("ru", "en"), (None, "en")]
)
async def test_detected_language_never_moves_local_audience_memes(
    describe_queue_data, before, after
):
    async with engine.connect() as conn:
        await create_meme(conn, id=120130, meme_source_id=120000, language_code=before)
        await conn.commit()

    merged = await repository.save_meme_description(
        120130, {}, _described({"ocr_text": "Nov 1381", "description": "d", "language": "en"})
    )

    async with engine.connect() as conn:
        stored = (
            await conn.execute(select(meme.c.language_code).where(meme.c.id == 120130))
        ).scalar_one()
    assert stored == after
    assert merged["language"] == "en"


@pytest.mark.asyncio
@pytest.mark.parametrize("ocr_text", [" ", "@ffmemesbot"])
async def test_save_meme_description_marks_text_free_meme_language_none(monkeypatch, ocr_text):
    fetch_one = AsyncMock(return_value={})
    monkeypatch.setattr(repository, "fetch_one", fetch_one)

    merged = await repository.save_meme_description(
        42,
        {},
        _described({"ocr_text": ocr_text, "description": "a cat", "language": "en"}),
    )

    update_params = fetch_one.await_args.args[0].compile(dialect=postgresql.dialect()).params
    assert merged["language"] == "none"
    assert "language_code" not in update_params


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        (
            {"format": " Tweet_Screenshot ", "relatable": True, "politics_news": False},
            ("tweet_screenshot", True, False),
        ),
        ({}, (None, None, None)),
        ({"format": "meme", "relatable": "yes", "politics_news": 1}, (None, None, None)),
    ],
)
async def test_save_meme_description_stores_content_tags(monkeypatch, tags, expected):
    monkeypatch.setattr(repository, "fetch_one", AsyncMock(return_value={}))

    merged = await repository.save_meme_description(
        42, {}, _described({"ocr_text": "t", "description": "d", "language": "ru", **tags})
    )

    assert (merged["format"], merged["relatable"], merged["politics_news"]) == expected


@pytest.mark.asyncio
async def test_save_meme_description_stores_v2_shareability_tags(monkeypatch):
    monkeypatch.setattr(repository, "fetch_one", AsyncMock(return_value={}))
    tags = {
        "addressable": True,
        "needs_context": False,
        "timely": "no",
        "vulgarity": 2,
        "valence": " Negative ",
        "it_work": True,
        "stock_template": False,
        "fits_ru_audience": True,
        "fits_en_audience": False,
    }

    merged = await repository.save_meme_description(
        42, {}, _described({"ocr_text": "t", "description": "d", "language": "ru", **tags})
    )

    assert merged["tags_version"] == 2
    assert merged["timely"] is None and merged["valence"] == "negative"
    assert merged["vulgarity"] == 2 and merged["addressable"] is True
    for bad in (True, 3, -1, "1"):
        out = await repository.save_meme_description(
            42, {}, _described({"ocr_text": "t", "description": "d", "vulgarity": bad})
        )
        assert out["vulgarity"] is None


@pytest.mark.asyncio
async def test_tag_backfill_writes_only_v2_tags_to_db(describe_queue_data):
    existing = {
        "text": "old text",
        "description": "",  # described before, model returned no description
        "language": "ru",
        "model": "old-model:free",
        "format": "single_caption",
        "relatable": None,
        "describe_failures": 1,
    }
    async with engine.connect() as conn:
        await create_meme(conn, id=120120, meme_source_id=120000, ocr_result=existing)
        await conn.commit()
    result = {
        "ocr_text": "new text",
        "description": "new description",
        "language": "en",
        "format": "multi_panel",
        "relatable": True,
        "addressable": True,
        "vulgarity": 0,
    }

    merged = await repository.save_meme_description(
        120120, existing, Described("new-model:free", result)
    )

    async with engine.connect() as conn:
        stored = (
            await conn.execute(select(meme.c.ocr_result).where(meme.c.id == 120120))
        ).scalar_one()
    assert stored == merged
    assert {k: stored[k] for k in existing} == existing  # relatable stays None
    assert stored["addressable"] is True and stored["vulgarity"] == 0
    assert stored["tags_version"] == 2 and stored["tags_model"] == "new-model:free"


@pytest.mark.asyncio
async def test_tag_backfill_without_v2_tags_counts_a_failure(monkeypatch):
    execute = AsyncMock()
    monkeypatch.setattr(repository, "execute", execute)
    existing = {"text": "t", "description": "d"}

    merged = await repository.save_meme_description(42, existing, _described({"ocr_text": "t"}))

    assert merged == existing
    stored = execute.await_args.args[0].compile().params["ocr_result"]
    assert stored["describe_failures"] == 1 and "tags_version" not in stored


@pytest.mark.asyncio
async def test_first_describe_without_v2_tags_is_not_stamped(monkeypatch):
    monkeypatch.setattr(repository, "fetch_one", AsyncMock(return_value={}))

    merged = await repository.save_meme_description(
        42, {}, _described({"ocr_text": "t", "description": "d"})
    )

    assert merged["description"] == "d" and "tags_version" not in merged
