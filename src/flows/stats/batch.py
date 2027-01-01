from prefect import flow

from src.flows.hooks import notify_telegram_on_failure
from src.stats import meme, meme_source, user, user_meme_source


@flow(
    name="Calculate meme_stats",
    retries=2,
    retry_delay_seconds=30,
    timeout_seconds=300,
    on_failure=[notify_telegram_on_failure],
)
async def calculate_meme_stats() -> None:
    await meme.calculate_meme_reactions_and_engagement(lookback_hours=3)


@flow(
    name="Calculate meme_stats (heavy)",
    retries=1,
    retry_delay_seconds=60,
    timeout_seconds=600,
    on_failure=[notify_telegram_on_failure],
)
async def calculate_meme_stats_heavy() -> None:
    await meme.calculate_meme_raw_impressions_stats()
    await meme.reconcile_meme_stats_ranking_columns()
    await meme.calculate_meme_invited_count()
    await meme.calculate_meme_share_weight()
    await meme.calculate_meme_scores()


@flow(
    name="Calculate meme_source_stats",
    retries=2,
    retry_delay_seconds=30,
    timeout_seconds=300,
    on_failure=[notify_telegram_on_failure],
)
async def calculate_meme_source_stats() -> None:
    await meme_source.calculate_meme_source_stats()


@flow(
    name="Calculate user_stats",
    retries=2,
    retry_delay_seconds=30,
    timeout_seconds=300,
    on_failure=[notify_telegram_on_failure],
)
async def calculate_user_stats() -> None:
    await user.calculate_user_stats()
    await user.calculate_inviter_stats()


@flow(
    name="Calculate user_meme_source_stats",
    retries=0,
    timeout_seconds=300,
    on_failure=[notify_telegram_on_failure],
)
async def calculate_user_meme_source_stats() -> None:
    await user_meme_source.calculate_user_meme_source_stats()
