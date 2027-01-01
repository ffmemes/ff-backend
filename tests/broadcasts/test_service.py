from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import delete
from telegram.error import BadRequest, Forbidden, RetryAfter
from tests.factories import (
    create_meme,
    create_meme_source,
    create_reaction,
    create_user,
    create_user_language,
)

from src.broadcasts.service import (
    BroadcastUser,
    drop_holdout,
    get_all_non_blocked_users,
    get_monthly_reminder_user_ids,
    get_push_capped_user_ids,
    get_user_ids_active_minutes_ago,
    get_users_to_broadcast_from_tgchannelru,
    get_users_with_language,
    holdout_variant,
    send_broadcast,
    send_meme_broadcast,
)
from src.database import (
    engine,
    meme,
    meme_source,
    user,
    user_language,
    user_meme_reaction,
    user_stats,
    user_tg,
)
from src.storage.constants import MemeType
from src.storage.schemas import MemeData

ACTIVE_USER_ID = 311001
BLOCKED_ADMIN_ID = 311002
LEGACY_BLOCKED_USER_ID = 311003
WAITLIST_USER_ID = 311004
ACTIVE_ADMIN_ID = 311005
TEST_USER_IDS = (
    ACTIVE_USER_ID,
    BLOCKED_ADMIN_ID,
    LEGACY_BLOCKED_USER_ID,
    WAITLIST_USER_ID,
    ACTIVE_ADMIN_ID,
)


@pytest_asyncio.fixture()
async def cleanup_broadcast_users():
    await _cleanup()
    yield
    await _cleanup()


TEST_MEME_ID = 311101


async def _cleanup() -> None:
    async with engine.connect() as conn:
        await conn.execute(
            delete(user_meme_reaction).where(user_meme_reaction.c.user_id.in_(TEST_USER_IDS))
        )
        await conn.execute(delete(user_stats).where(user_stats.c.user_id.in_(TEST_USER_IDS)))
        await conn.execute(delete(meme).where(meme.c.id.between(TEST_MEME_ID, TEST_MEME_ID + 3)))
        await conn.execute(delete(meme_source).where(meme_source.c.id == TEST_MEME_ID))
        await conn.execute(delete(user_language).where(user_language.c.user_id.in_(TEST_USER_IDS)))
        await conn.execute(delete(user_tg).where(user_tg.c.id.in_(TEST_USER_IDS)))
        await conn.execute(delete(user).where(user.c.id.in_(TEST_USER_IDS)))
        await conn.commit()


@pytest.mark.asyncio
async def test_get_users_with_language_skips_blocked_transport_state(
    cleanup_broadcast_users,
) -> None:
    async with engine.connect() as conn:
        await create_user(conn, id=ACTIVE_USER_ID)
        await create_user(conn, id=BLOCKED_ADMIN_ID, type="admin")
        await create_user(conn, id=LEGACY_BLOCKED_USER_ID, type="blocked_bot")
        await create_user(conn, id=WAITLIST_USER_ID, type="waitlist")
        await create_user(conn, id=ACTIVE_ADMIN_ID, type="admin")
        for user_id in TEST_USER_IDS:
            await create_user_language(conn, user_id=user_id, language_code="ru")
        await conn.execute(
            user.update()
            .where(user.c.id == BLOCKED_ADMIN_ID)
            .values(blocked_bot_at=datetime(2026, 5, 25, 12, 0, 0))
        )
        await conn.commit()

    user_ids = await get_users_with_language("ru")

    assert set(user_ids) & set(TEST_USER_IDS) == {
        ACTIVE_USER_ID,
        ACTIVE_ADMIN_ID,
    }


@pytest.mark.asyncio
async def test_get_all_non_blocked_users_skips_blocked_transport_state(
    cleanup_broadcast_users,
) -> None:
    async with engine.connect() as conn:
        await create_user(conn, id=ACTIVE_USER_ID)
        await create_user(conn, id=BLOCKED_ADMIN_ID, type="admin")
        await create_user(conn, id=LEGACY_BLOCKED_USER_ID, type="blocked_bot")
        await create_user(conn, id=ACTIVE_ADMIN_ID, type="admin")
        for user_id in (
            ACTIVE_USER_ID,
            BLOCKED_ADMIN_ID,
            LEGACY_BLOCKED_USER_ID,
            ACTIVE_ADMIN_ID,
        ):
            await create_user_language(conn, user_id=user_id, language_code="ru")
        await conn.execute(
            user.update()
            .where(user.c.id == BLOCKED_ADMIN_ID)
            .values(blocked_bot_at=datetime(2026, 5, 25, 12, 0, 0))
        )
        await conn.commit()

    rows = await get_all_non_blocked_users()

    assert {row["user_id"] for row in rows if row["user_id"] in TEST_USER_IDS} == {
        ACTIVE_USER_ID,
        ACTIVE_ADMIN_ID,
    }


@pytest.mark.asyncio
async def test_send_meme_broadcast_picks_per_user_and_dedups() -> None:
    meme = MemeData(
        id=11,
        type=MemeType.IMAGE,
        telegram_file_id="f",
        caption=None,
        recommended_by="broadcast_channel_viral",
    )
    pick = AsyncMock(return_value=(meme, "broadcast_channel_viral"))
    send = AsyncMock()
    seen: set[str] = set()

    async def sismember(_key, value):
        return value in seen

    async def sadd(_key, value):
        seen.add(value)
        return 1

    with (
        patch("src.broadcasts.service.redis_client.scard", AsyncMock(return_value=0)),
        patch("src.broadcasts.service.redis_client.sismember", sismember),
        patch("src.broadcasts.service.redis_client.sadd", sadd),
        patch("src.broadcasts.service.bot", object()),
        patch("src.broadcasts.service.asyncio.sleep", AsyncMock()),
        patch("src.recommendations.broadcast_pick.pick_reengagement_meme", pick),
        patch("src.tgbot.senders.meme.send_meme_to_user", send),
    ):
        result = await send_meme_broadcast("test-real", [7, 8])
        result_again = await send_meme_broadcast("test-real", [7, 8])

    assert pick.await_count == 2
    assert send.await_count == 2
    assert result["sent"] == 2
    assert send.await_args.kwargs["recommended_by"] == "broadcast_channel_viral"
    assert result_again["skipped"] == 2
    assert result_again["sent"] == 0


@pytest.mark.asyncio
async def test_cadence_targeting_requires_recent_reaction(cleanup_broadcast_users) -> None:
    now = datetime.utcnow()
    reacted_id, stale_id = ACTIVE_USER_ID, ACTIVE_ADMIN_ID
    async with engine.connect() as conn:
        await create_meme_source(conn, id=TEST_MEME_ID)
        await create_meme(conn, id=TEST_MEME_ID, meme_source_id=TEST_MEME_ID)
        for user_id, reacted_at in ((reacted_id, now), (stale_id, now - timedelta(days=40))):
            await create_user(conn, id=user_id)
            await conn.execute(
                user.update()
                .where(user.c.id == user_id)
                .values(last_active_at=now - timedelta(minutes=20))
            )
            await create_reaction(
                conn, user_id=user_id, meme_id=TEST_MEME_ID, reaction_id=1, reacted_at=reacted_at
            )
        await conn.commit()

    ids = set(await get_user_ids_active_minutes_ago(15, 30)) & set(TEST_USER_IDS)
    assert ids == {reacted_id}


@pytest.mark.asyncio
async def test_cadence_targeting_min_taps(cleanup_broadcast_users) -> None:
    now = datetime.utcnow()
    # user -> (likes, skips); None: no user_stats row yet
    taps = {ACTIVE_USER_ID: (60, 40), ACTIVE_ADMIN_ID: (60, 39), WAITLIST_USER_ID: None}
    async with engine.connect() as conn:
        await create_meme_source(conn, id=TEST_MEME_ID)
        await create_meme(conn, id=TEST_MEME_ID, meme_source_id=TEST_MEME_ID)
        for user_id, counts in taps.items():
            await create_user(conn, id=user_id)
            await conn.execute(
                user.update()
                .where(user.c.id == user_id)
                .values(last_active_at=now - timedelta(minutes=20))
            )
            await create_reaction(
                conn, user_id=user_id, meme_id=TEST_MEME_ID, reaction_id=1, reacted_at=now
            )
            if counts:
                await conn.execute(
                    user_stats.insert().values(
                        user_id=user_id, nlikes=counts[0], ndislikes=counts[1]
                    )
                )
        await conn.commit()

    async def selected(**kwargs) -> set[int]:
        return set(await get_user_ids_active_minutes_ago(15, 30, **kwargs)) & set(TEST_USER_IDS)

    assert await selected() == set(taps)
    assert await selected(min_taps=100) == {ACTIVE_USER_ID}


@pytest.mark.asyncio
async def test_monthly_reminder_selects_heavy_29_365d_reactors(cleanup_broadcast_users) -> None:
    now = datetime.utcnow()
    cases = {
        ACTIVE_USER_ID: (now - timedelta(days=60), 60),  # in
        ACTIVE_ADMIN_ID: (now - timedelta(days=10), 60),  # too recent
        WAITLIST_USER_ID: (now - timedelta(days=400), 60),  # too old
        BLOCKED_ADMIN_ID: (now - timedelta(days=60), 60),  # blocked
        LEGACY_BLOCKED_USER_ID: (now - timedelta(days=60), 59),  # 99 taps
    }
    async with engine.connect() as conn:
        for user_id, (last_reaction_at, nlikes) in cases.items():
            await create_user(conn, id=user_id)
            await conn.execute(
                user_stats.insert().values(
                    user_id=user_id,
                    last_reaction_at=last_reaction_at,
                    nlikes=nlikes,
                    ndislikes=40,
                )
            )
        await conn.execute(
            user.update().where(user.c.id == BLOCKED_ADMIN_ID).values(blocked_bot_at=now)
        )
        await conn.commit()

    ids = set(await get_monthly_reminder_user_ids()) & set(TEST_USER_IDS)
    assert ids == {ACTIVE_USER_ID}


@pytest.mark.asyncio
async def test_drop_holdout_is_deterministic_and_logged() -> None:
    share = sum(holdout_variant("exp", uid, 15) == "holdout" for uid in range(10_000)) / 10_000
    assert 0.13 < share < 0.17
    assert all(holdout_variant("exp", uid, 0) == "treatment" for uid in range(1000))

    user_ids = list(range(100))
    assign = AsyncMock()
    with patch("src.broadcasts.service.assign_experiment", assign):
        treated = await drop_holdout("exp", user_ids, 20)

    assert treated == [u for u in user_ids if holdout_variant("exp", u, 20) == "treatment"]
    assert 0 < len(treated) < 100
    assert assign.await_count == 100
    assert {c.args[2] for c in assign.await_args_list} == {"treatment", "holdout"}


@pytest.mark.asyncio
async def test_push_cap_by_daily_count_and_gap(cleanup_broadcast_users) -> None:
    now = datetime.utcnow()
    # user -> hours ago of broadcast pushes (an organic row must not count)
    pushes = {
        ACTIVE_USER_ID: [3, 5, 7],  # 3 in 24h -> capped
        ACTIVE_ADMIN_ID: [1],  # last push 1h ago -> capped
        WAITLIST_USER_ID: [3, 30],  # 1 in 24h, 3h ago -> free
    }
    async with engine.connect() as conn:
        await create_meme_source(conn, id=TEST_MEME_ID)
        for i in range(4):
            await create_meme(conn, id=TEST_MEME_ID + i, meme_source_id=TEST_MEME_ID)
        for user_id, hours in pushes.items():
            await create_user(conn, id=user_id)
            for i, h in enumerate(hours):
                await create_reaction(
                    conn,
                    user_id=user_id,
                    meme_id=TEST_MEME_ID + i,
                    recommended_by="broadcast_reengagement_hq",
                    sent_at=now - timedelta(hours=h),
                )
        await create_reaction(conn, user_id=WAITLIST_USER_ID, meme_id=TEST_MEME_ID + 3, sent_at=now)
        await conn.commit()

    assert await get_push_capped_user_ids(list(pushes)) == sorted([ACTIVE_USER_ID, ACTIVE_ADMIN_ID])
    assert await get_push_capped_user_ids([]) == []


@pytest.mark.asyncio
async def test_send_broadcast_counts_every_outcome_and_remembers_who_got_it() -> None:
    chat = AsyncMock()
    chat.send_message.side_effect = [
        None,
        Forbidden("bot was blocked"),
        BadRequest("message is too long"),
        RetryAfter(1),
        None,
        RetryAfter(1),
        Forbidden("bot was blocked"),
    ]
    sadd, mark_blocked = AsyncMock(), AsyncMock()
    users = [BroadcastUser(user_id=i, language_code="ru") for i in range(1, 7)]
    with (
        patch("src.broadcasts.service.redis_client.scard", AsyncMock(return_value=1)),
        patch(
            "src.broadcasts.service.redis_client.sismember",
            AsyncMock(side_effect=lambda _key, member: member == "6"),
        ),
        patch("src.broadcasts.service.redis_client.sadd", sadd),
        patch("src.broadcasts.service.bot", chat),
        patch("src.broadcasts.service.mark_user_blocked", mark_blocked),
        patch("src.broadcasts.service.asyncio.sleep", AsyncMock()),
    ):
        result = await send_broadcast(
            "test", users, {"ru": "r", "en": "e"}, lambda code: code, delay=0, dry_run=False
        )

    assert result == {"sent": 2, "blocked": 1, "failed": 2, "skipped": 1}
    assert [call.args[1] for call in sadd.await_args_list] == ["1", "2", "4"]
    mark_blocked.assert_awaited_once_with(2, source="forbidden_broadcast")


@pytest.mark.asyncio
async def test_channel_audience_query_runs_with_and_without_a_meme() -> None:
    assert isinstance(await get_users_to_broadcast_from_tgchannelru(None), list)
    assert isinstance(await get_users_to_broadcast_from_tgchannelru(1), list)


@pytest.mark.asyncio
async def test_one_users_error_never_stops_a_meme_broadcast() -> None:
    send = AsyncMock(side_effect=["sent", TypeError("bad row"), "sent", "sent"])
    sadd = AsyncMock(side_effect=[1, ConnectionError("redis blip"), 1])
    with (
        patch("src.broadcasts.service.redis_client.sismember", AsyncMock(return_value=False)),
        patch("src.broadcasts.service.redis_client.sadd", sadd),
        patch("src.broadcasts.service._send_picked_meme", send),
        patch("src.broadcasts.service.asyncio.sleep", AsyncMock()),
    ):
        result = await send_meme_broadcast("test", [1, 2, 3, 4])

    assert result == {"sent": 3, "blocked": 0, "failed": 1, "skipped": 0, "no_meme": 0}
    assert [call.args[1] for call in sadd.await_args_list] == ["1", "3", "4"]
