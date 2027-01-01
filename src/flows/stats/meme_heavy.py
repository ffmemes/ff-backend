from prefect import flow

from src.flows.hooks import notify_telegram_on_failure
from src.stats import meme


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
