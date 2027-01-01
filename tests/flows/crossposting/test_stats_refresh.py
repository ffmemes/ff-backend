"""Unit tests for crosspost stats persistence + single-msg / young refresh."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import text
from tests.factories import create_meme, create_meme_source

from src.database import crossposting, engine, fetch_all
from src.flows.crossposting import stats_collector


class _FakeLog:
    def info(self, *a, **k):
        pass

    def warning(self, *a, **k):
        pass

    def error(self, *a, **k):
        pass

    def exception(self, *a, **k):
        pass


class _Client:
    """Answers with the given messages, one per requested id."""

    def __init__(self, messages=()):
        self.messages = {m.id: m for m in messages}
        self.asked = []

    async def disconnect(self): ...

    async def get_messages(self, channel, ids):
        self.asked.append((channel, ids))
        return [self.messages.get(i) for i in ids]


def _message(message_id, reactions=None, views=5, forwards=1):
    return SimpleNamespace(
        id=message_id, views=views, forwards=forwards, reactions=reactions, replies=None, text="hi"
    )


@pytest_asyncio.fixture
async def posts(monkeypatch):
    """Two RU posts: 30001 is an hour old, 30002 ten days."""
    monkeypatch.setattr(stats_collector, "get_run_logger", _FakeLog)
    now = datetime.now(UTC).replace(tzinfo=None)
    async with engine.connect() as conn:
        await create_meme_source(conn, id=30000)
        for message_id, meme_id, age in ((10, 30001, 1), (20, 30002, 240)):
            await create_meme(conn, id=meme_id, meme_source_id=30000)
            await conn.execute(
                crossposting.insert().values(
                    channel="tgchannelru",
                    meme_id=meme_id,
                    telegram_message_id=message_id,
                    created_at=now - timedelta(hours=age),
                )
            )
        await conn.commit()
    yield
    async with engine.connect() as conn:
        await conn.execute(text("DELETE FROM meme_source WHERE id = 30000"))
        await conn.commit()


async def _saved(table):
    query = f"""
        SELECT meme_id, views, forwards, reactions, comments, reactions_detail
        FROM {table} WHERE meme_id IN (30001, 30002) AND views IS NOT NULL ORDER BY meme_id
    """
    return [tuple(r.values()) for r in await fetch_all(text(query))]


@pytest.mark.asyncio
async def test_first_snapshot_writes_history_and_live_columns(monkeypatch, posts):
    hearts = [SimpleNamespace(count=2, reaction=SimpleNamespace(emoticon="❤"))]
    message = _message(10, SimpleNamespace(results=hearts), views=50, forwards=3)
    client = _Client([message])
    monkeypatch.setattr(stats_collector, "_connect", AsyncMock(return_value=client))

    await stats_collector.snapshot_new_post("tgchannelru", 10, 30001)

    assert client.asked == [("fastfoodmemes", [10])]
    expected = [(30001, 50, 3, 2, 0, {"❤": 2})]
    assert await _saved("crossposting_snapshots") == expected
    assert await _saved("crossposting") == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("hours", "asked"),
    [(stats_collector.YOUNG_POST_HOURS, [10]), (stats_collector.FULL_SWEEP_HOURS, [10, 20])],
)
async def test_sweep_reads_recent_posts_and_skips_deleted_ones(posts, hours, asked):
    client = _Client([_message(10)])
    await stats_collector._snapshot_recent_posts("tgchannelru", hours, client)

    assert client.asked == [("fastfoodmemes", asked)]
    assert await _saved("crossposting") == [(30001, 5, 1, 0, 0, None)]


@pytest.mark.asyncio
@pytest.mark.parametrize("failing", ["_connect", "_snapshot_posts"])
async def test_a_failed_first_snapshot_does_not_fail_the_post(monkeypatch, failing):
    monkeypatch.setattr(stats_collector, "get_run_logger", _FakeLog)
    monkeypatch.setattr(stats_collector, "_connect", AsyncMock(return_value=_Client()))
    monkeypatch.setattr(stats_collector, failing, AsyncMock(side_effect=RuntimeError("boom")))
    await stats_collector.snapshot_new_post("tgchannelru", 1, 2)


def _src_rows():
    return [
        {
            "id": 1,
            "post_id": 11,
            "source_id": 5,
            "url": "https://t.me/a",
            "peer_id": None,
            "peer_hash": None,
            "old": 0,
        },
        {
            "id": 2,
            "post_id": 21,
            "source_id": 6,
            "url": "https://t.me/b",
            "peer_id": 77,
            "peer_hash": 88,
            "old": 0,
        },
        {
            "id": 3,
            "post_id": 31,
            "source_id": 7,
            "url": "https://t.me/c",
            "peer_id": None,
            "peer_hash": None,
            "old": 0,
        },
    ]


@pytest.mark.asyncio
async def test_source_post_stats_skips_failures_and_writes_rest(monkeypatch):
    from telethon.tl.types import InputPeerChannel

    class Client:
        async def get_input_entity(self, name):
            if name == "a":
                raise ValueError("no such channel")
            return InputPeerChannel(9, 10)

        async def get_messages(self, entity, ids=None):
            if ids == [21]:
                return [None]  # deleted post
            return [SimpleNamespace(views=500, forwards=7, reactions=None, replies=None)]

    execute = AsyncMock()
    monkeypatch.setattr(stats_collector, "fetch_all_as", AsyncMock(return_value=_src_rows()))
    monkeypatch.setattr(stats_collector, "execute", execute)
    monkeypatch.setattr(stats_collector, "get_run_logger", _FakeLog)
    monkeypatch.setattr(stats_collector.asyncio, "sleep", AsyncMock())

    await stats_collector._collect_source_post_stats(Client())
    updates = [c.args[1] for c in execute.await_args_list if "fwds" in c.args[1]]
    assert updates == [
        {"ids": [2], "fwds": [None]},
        {"ids": [3], "fwds": [7]},
    ]
    # source c was resolved by username → peer cached
    assert any(c.args[1].get("id") == 7 and "peer" in c.args[1] for c in execute.await_args_list)


@pytest.mark.asyncio
async def test_source_post_stats_stops_on_long_flood_wait(monkeypatch):
    from telethon.errors import FloodWaitError

    calls = []

    class Client:
        async def get_input_entity(self, name):
            calls.append(name)
            raise FloodWaitError(None, capture=600)

    monkeypatch.setattr(stats_collector, "fetch_all_as", AsyncMock(return_value=_src_rows()))
    monkeypatch.setattr(stats_collector, "execute", AsyncMock())
    monkeypatch.setattr(stats_collector, "get_run_logger", _FakeLog)
    sleep = AsyncMock()
    monkeypatch.setattr(stats_collector.asyncio, "sleep", sleep)

    await stats_collector._collect_source_post_stats(Client())
    assert calls == ["a"]  # stopped after the first long flood wait, no 600s sleep
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_source_post_stats_sql_roundtrip(monkeypatch):
    """Real DB: picks 20–48h posts, writes forwards (not views), caches the peer, then idles."""
    from telethon.tl.types import InputPeerChannel

    class Client:
        async def get_input_entity(self, name):
            return InputPeerChannel(123, 456)

        async def get_messages(self, entity, ids=None):
            msg = SimpleNamespace(views=900, forwards=9, reactions=None, replies=None)
            return [None] + [msg] * (len(ids) - 1)

    monkeypatch.setattr(stats_collector, "get_run_logger", _FakeLog)
    monkeypatch.setattr(stats_collector.asyncio, "sleep", AsyncMock())
    now = datetime.now(UTC).replace(tzinfo=None)
    async with engine.connect() as conn:
        await conn.execute(
            text(
                "INSERT INTO meme_source (id, type, url, status) "
                "VALUES (19900, 'telegram', 'https://t.me/zz', 'parsing_enabled')"
            )
        )
        for i, age_h in enumerate([30, 30, 5]):  # last one too young
            await conn.execute(
                text(
                    "INSERT INTO meme_raw_telegram (id, meme_source_id, post_id, url, date, views) "
                    "VALUES (:id, 19900, :p, 'u', :d, 5)"
                ),
                {"id": 19900 + i, "p": i, "d": now - timedelta(hours=age_h)},
            )
        await conn.commit()
    try:
        await stats_collector._collect_source_post_stats(Client())
        rows = await fetch_all(
            text(
                "SELECT views, forwards, stats_fetched_at IS NOT NULL AS done "
                "FROM meme_raw_telegram WHERE meme_source_id = 19900 ORDER BY id"
            )
        )
        assert [tuple(r.values()) for r in rows] == [
            (5, None, True),  # message gone: views kept, forwards NULL
            (5, 9, True),  # views stay the parser value
            (5, None, False),
        ]
        src = await fetch_all(text("SELECT data FROM meme_source WHERE id = 19900"))
        assert src[0]["data"]["tg_peer"] == {"id": 123, "hash": 456}
        idle = AsyncMock()
        monkeypatch.setattr(stats_collector, "_read_source", idle)
        await stats_collector._collect_source_post_stats(Client())
        idle.assert_not_awaited()
    finally:
        async with engine.connect() as conn:
            await conn.execute(text("DELETE FROM meme_source WHERE id = 19900"))
            await conn.commit()


@pytest.mark.asyncio
async def test_one_failed_step_does_not_stop_the_sweep(monkeypatch):
    channel = AsyncMock(side_effect=[RuntimeError("boom"), None, None])
    sources = AsyncMock(side_effect=RuntimeError("boom"))
    monkeypatch.setattr(stats_collector, "_connect", AsyncMock(return_value=_Client()))
    monkeypatch.setattr(stats_collector, "_sweep_channel", channel)
    monkeypatch.setattr(stats_collector, "_collect_source_post_stats", sources)
    monkeypatch.setattr(stats_collector, "get_run_logger", _FakeLog)

    await stats_collector.collect_channel_stats.fn()

    assert [c.args[0] for c in channel.await_args_list] == list(stats_collector.CHANNELS)
    sources.assert_awaited_once()


@pytest.mark.asyncio
async def test_source_post_stats_gives_up_on_old_posts_of_failing_source(monkeypatch):
    class Client:
        async def get_input_entity(self, name):
            raise ValueError("no such channel")

    rows = [{**r, "old": i > 0} for i, r in enumerate(_src_rows()) if r["peer_id"] is None]
    execute = AsyncMock()
    monkeypatch.setattr(stats_collector, "fetch_all_as", AsyncMock(return_value=rows))
    monkeypatch.setattr(stats_collector, "execute", execute)
    monkeypatch.setattr(stats_collector, "get_run_logger", _FakeLog)
    monkeypatch.setattr(stats_collector.asyncio, "sleep", AsyncMock())

    await stats_collector._collect_source_post_stats(Client())
    # the fresh post (source a) stays NULL for a retry; the old one (source c) is given up
    given_up = [c.args[1]["ids"] for c in execute.await_args_list if "ids" in c.args[1]]
    assert given_up == [[], [3]]
