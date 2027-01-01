from collections import defaultdict
from unittest.mock import AsyncMock, patch

import pytest

from src.tgbot.user_info import get_user_info


@pytest.mark.asyncio
async def test_get_user_info_refreshes_cache_without_cold_start_age_keys():
    cached_user_info = {"nmemes_sent": 8, "nsessions": 1}
    refreshed_user_info = defaultdict(
        lambda: None,
        {
            "nmemes_sent": 8,
            "nsessions": 1,
            "account_age_days": 30,
            "cold_start_account_too_old": True,
        },
    )

    with (
        patch(
            "src.tgbot.user_info.get_cached_user_info",
            new_callable=AsyncMock,
            return_value=cached_user_info,
        ),
        patch(
            "src.tgbot.user_info.update_user_info_cache",
            new_callable=AsyncMock,
            return_value=refreshed_user_info,
        ) as update_cache,
    ):
        user_info = await get_user_info(123)

    update_cache.assert_awaited_once_with(123)
    assert user_info["id"] == 123
    assert user_info["account_age_days"] == 30
    assert user_info["cold_start_account_too_old"] is True


@pytest.mark.asyncio
async def test_get_user_info_uses_cache_with_required_cold_start_age_keys():
    cached_user_info = {
        "nmemes_sent": 8,
        "nsessions": 1,
        "account_age_days": 12,
        "cold_start_account_too_old": False,
    }

    with (
        patch(
            "src.tgbot.user_info.get_cached_user_info",
            new_callable=AsyncMock,
            return_value=cached_user_info,
        ),
        patch("src.tgbot.user_info.update_user_info_cache", new_callable=AsyncMock) as update_cache,
    ):
        user_info = await get_user_info(123)

    update_cache.assert_not_awaited()
    assert user_info["id"] == 123
    assert user_info["account_age_days"] == 12
    assert user_info["cold_start_account_too_old"] is False


@pytest.mark.asyncio
async def test_db_user_info_has_the_keys_the_cache_requires():
    # Without them every get_user_info call skips Redis and queries Postgres.
    from tests.factories import cleanup_test_data, create_user

    from src.database import engine
    from src.tgbot.repo import users
    from src.tgbot.user_info import USER_INFO_CACHE_REQUIRED_KEYS

    async with engine.connect() as conn:
        await create_user(conn, id=10001)
        await conn.commit()
    try:
        row = await users.get_user_info(10001)
        assert USER_INFO_CACHE_REQUIRED_KEYS <= row.keys()
    finally:
        async with engine.connect() as conn:
            await cleanup_test_data(conn)
