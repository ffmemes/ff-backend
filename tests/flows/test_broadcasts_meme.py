import logging
from unittest.mock import AsyncMock

import pytest

from src.flows.broadcasts import meme as broadcast_meme
from src.storage.constants import MemeType
from src.storage.schemas import MemeData


@pytest.fixture(autouse=True)
def quick_runs_outside_prefect(monkeypatch):
    monkeypatch.setattr(broadcast_meme.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(broadcast_meme, "get_run_logger", logging.getLogger)


@pytest.mark.asyncio
async def test_send_to_user_uses_picker_label(monkeypatch):
    meme = MemeData(
        id=55,
        type=MemeType.IMAGE,
        telegram_file_id="tg",
        caption=None,
        recommended_by="broadcast_reengagement_hq",
    )
    send = AsyncMock()
    pick = AsyncMock(return_value=(meme, "broadcast_reengagement_hq"))
    monkeypatch.setattr(broadcast_meme, "pick_reengagement_meme", pick)
    monkeypatch.setattr(broadcast_meme, "send_meme_to_user", send)
    monkeypatch.setattr(broadcast_meme, "bot", object())
    log = AsyncMock()
    monkeypatch.setattr(broadcast_meme, "log_recommendation_batch", log)

    await broadcast_meme._push(99, "24h")

    pick.assert_awaited_once_with(99)
    assert send.await_args.kwargs["recommended_by"] == "broadcast_reengagement_hq"
    log.assert_awaited_once_with(99, "push_24h", 0, [meme.model_dump()])


@pytest.mark.asyncio
async def test_weekly_content_enrollment_respects_existing_silent_holdout(monkeypatch):
    monkeypatch.setattr(broadcast_meme.settings, "BROADCAST_CADENCE_HOLDOUT_ENABLED", True)
    monkeypatch.setattr(
        broadcast_meme, "get_user_ids_active_minutes_ago", AsyncMock(return_value=[11, 22, 33])
    )
    holdout = AsyncMock(return_value=[11, 33])
    dispatch = AsyncMock(side_effect=[RuntimeError("single-user failure"), "accepted"])
    monkeypatch.setattr(broadcast_meme, "drop_holdout", holdout)
    monkeypatch.setattr(broadcast_meme, "get_push_capped_user_ids", AsyncMock(return_value=[]))
    monkeypatch.setattr(broadcast_meme, "dispatch_opportunity", dispatch)
    await broadcast_meme._cadence_step("1w", 10080, 10140)
    holdout.assert_awaited_once_with("broadcast_cadence_holdout_v1_1w", [11, 22, 33], 20)
    assert [call.args[0] for call in dispatch.await_args_list] == [11, 33]


@pytest.mark.asyncio
async def test_push_cap_skips_capped_users_except_holdout(monkeypatch):
    monkeypatch.setattr(broadcast_meme.settings, "BROADCAST_CADENCE_HOLDOUT_ENABLED", False)
    monkeypatch.setattr(broadcast_meme.settings, "BROADCAST_PUSH_CAP_ENABLED", True)
    monkeypatch.setattr(
        broadcast_meme, "get_user_ids_active_minutes_ago", AsyncMock(return_value=[1, 2, 3])
    )
    monkeypatch.setattr(broadcast_meme, "get_push_capped_user_ids", AsyncMock(return_value=[2, 3]))
    # 3 lands in the uncapped holdout, so only 2 is skipped
    holdout = AsyncMock(return_value=[2])
    send = AsyncMock()
    monkeypatch.setattr(broadcast_meme, "drop_holdout", holdout)
    monkeypatch.setattr(broadcast_meme, "_push", send)

    await broadcast_meme._cadence_step("15m", 15, 30)

    holdout.assert_awaited_once_with("push_cap_v1", [2, 3], 15)
    assert [call.args for call in send.await_args_list] == [(1, "15m"), (3, "15m")]


@pytest.mark.asyncio
async def test_2w_push_goes_only_to_heavy_users_outside_the_holdout(monkeypatch):
    monkeypatch.setattr(broadcast_meme.settings, "BROADCAST_CADENCE_HOLDOUT_ENABLED", True)
    select = AsyncMock(return_value=[1, 2])
    holdout = AsyncMock(return_value=[2])
    send = AsyncMock()
    monkeypatch.setattr(broadcast_meme, "get_user_ids_active_minutes_ago", select)
    monkeypatch.setattr(broadcast_meme, "get_push_capped_user_ids", AsyncMock(return_value=[]))
    monkeypatch.setattr(broadcast_meme, "drop_holdout", holdout)
    monkeypatch.setattr(broadcast_meme, "_push", send)

    await broadcast_meme.broadcast_next_meme_to_active_2w_ago.fn()

    select.assert_awaited_once_with(20160, 20220, 100)
    holdout.assert_awaited_once_with("broadcast_cadence_holdout_v1_2w_100taps", [1, 2], 20)
    send.assert_awaited_once_with(2, "2w_100taps")
