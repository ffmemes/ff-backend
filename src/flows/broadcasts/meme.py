import asyncio
from datetime import UTC, datetime

from prefect import flow, get_run_logger

from src.broadcasts.exploration import MAX_ENROLLMENTS_PER_RUN, dispatch_opportunity
from src.broadcasts.service import (
    HEAVY_USER_MIN_TAPS,
    drop_holdout,
    get_monthly_reminder_user_ids,
    get_push_capped_user_ids,
    get_user_ids_active_minutes_ago,
    send_meme_broadcast,
)
from src.config import settings
from src.flows.hooks import notify_telegram_on_failure
from src.recommendations.broadcast_pick import pick_reengagement_meme
from src.recommendations.service import log_recommendation_batch
from src.tgbot.bot import bot
from src.tgbot.senders.meme import send_meme_to_user

CADENCE_HOLDOUT_EXPERIMENT = "broadcast_cadence_holdout_v1"
CADENCE_HOLDOUT_PCT = {"15m": 15, "24h": 15, "1w": 20, "2w_100taps": 20}
MONTHLY_REMINDER_EXPERIMENT = "monthly_meme_heavy_users_v1"
MONTHLY_REMINDER_HOLDOUT_PCT = 50
PUSH_CAP_EXPERIMENT = "push_cap_v1"
PUSH_CAP_HOLDOUT_PCT = 15
DAY = 24 * 60

_BROADCAST_FLOW_OPTS = dict(
    retries=1,
    retry_delay_seconds=30,
    timeout_seconds=600,
    on_failure=[notify_telegram_on_failure],
)


async def _push(user_id: int, step: str) -> None:
    meme, label = await pick_reengagement_meme(user_id)
    if meme and await send_meme_to_user(bot, user_id, meme, recommended_by=label):
        await log_recommendation_batch(user_id, f"push_{step}", 0, [meme.model_dump()])


async def _cadence_step(
    step: str, from_minutes_ago: int, to_minutes_ago: int, min_taps: int = 0
) -> None:
    logger = get_run_logger()
    user_ids = await get_user_ids_active_minutes_ago(from_minutes_ago, to_minutes_ago, min_taps)
    holdout_pct = CADENCE_HOLDOUT_PCT.get(step)
    if holdout_pct and settings.BROADCAST_CADENCE_HOLDOUT_ENABLED:
        user_ids = await drop_holdout(f"{CADENCE_HOLDOUT_EXPERIMENT}_{step}", user_ids, holdout_pct)
    cap = settings.BROADCAST_PUSH_CAP_ENABLED and step != "1w"
    if cap and (capped := await get_push_capped_user_ids(user_ids)):
        skip = await drop_holdout(PUSH_CAP_EXPERIMENT, capped, PUSH_CAP_HOLDOUT_PCT)
        user_ids = [u for u in user_ids if u not in skip]
    logger.info("Push %s to %d users", step, len(user_ids))
    for index, user_id in enumerate(user_ids):
        try:
            if step == "1w":
                await dispatch_opportunity(user_id, index < MAX_ENROLLMENTS_PER_RUN)
            else:
                await asyncio.wait_for(_push(user_id, step), timeout=20)
        except Exception:
            logger.exception("Push %s failed for user %s", step, user_id)
        await asyncio.sleep(0.2)


@flow(**_BROADCAST_FLOW_OPTS)
async def broadcast_next_meme_to_active_15m_ago():
    await _cadence_step("15m", 15, 30)


@flow(**_BROADCAST_FLOW_OPTS)
async def broadcast_next_meme_to_active_24h_ago():
    await _cadence_step("24h", DAY, DAY + 60)


@flow(**_BROADCAST_FLOW_OPTS)
async def broadcast_next_meme_to_active_48h_ago():
    await _cadence_step("48h", 48 * 60, 48 * 60 + 60)


@flow(**_BROADCAST_FLOW_OPTS)
async def broadcast_next_meme_to_active_1w_ago():
    await _cadence_step("1w", 7 * DAY, 7 * DAY + 60)


@flow(**_BROADCAST_FLOW_OPTS)
async def broadcast_next_meme_to_active_2w_ago():
    await _cadence_step("2w_100taps", 14 * DAY, 14 * DAY + 60, HEAVY_USER_MIN_TAPS)


@flow(**{**_BROADCAST_FLOW_OPTS, "timeout_seconds": 3 * 60 * 60})
async def broadcast_monthly_reminder():
    """One HQ meme to users with 100+ taps who went quiet 29-365 days ago."""
    logger = get_run_logger()
    if not settings.MONTHLY_REMINDER_ENABLED:
        logger.info("MONTHLY_REMINDER_ENABLED is off; skipping")
        return
    user_ids = await drop_holdout(
        MONTHLY_REMINDER_EXPERIMENT,
        await get_monthly_reminder_user_ids(),
        MONTHLY_REMINDER_HOLDOUT_PCT,
    )
    broadcast_id = f"monthly-reminder-{datetime.now(UTC):%Y-%m}"
    result = await send_meme_broadcast(broadcast_id, user_ids)
    logger.info("%s: %s", broadcast_id, result)
