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
    # raw_impr_rank: quartile within source x meme type by reaction rate.
    # Changes only when new memes arrive (parsers run hourly), so hourly is sufficient.
    await meme.calculate_meme_raw_impressions_stats()

    await meme.reconcile_meme_stats_ranking_columns()

    # invited_count: full scan of user_deep_link_log. Hourly is more than enough.
    await meme.calculate_meme_invited_count()

    await meme.calculate_meme_share_weight()

    # channel_invited_count: bot starts from channel crosspost links (sc_% deep links).
    # Separate from invited_count which only counts in-bot shares (s_% links).
    await meme.calculate_channel_invited_count()

    # lr_smoothed + engagement_score: user baselines need each rater's whole
    # history, so this is one pass over user_meme_reaction (~1 min).
    await meme.calculate_meme_scores()
