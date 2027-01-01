import html
from bisect import bisect_right
from itertools import accumulate

from prefect import flow

from src.flows.hooks import notify_telegram_on_failure
from src.stats import meme
from src.stats.meme import LowSentPoolAlert
from src.tgbot.logs import log

ALERT_LENGTH = 3900
ALERT_MAX_ROWS = 10
ALERT_FIELD_LENGTH = 64
ALERT_URL_LENGTH = 80


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _short_html(value: object, limit: int = ALERT_FIELD_LENGTH) -> str:
    """Escaped text cut between characters, so an entity like ``&amp;`` is never torn."""
    escaped = [html.escape(char) for char in str(value or "unknown")]
    lengths = list(accumulate(map(len, escaped)))
    kept = bisect_right(lengths, limit - len("..."))
    return "".join(escaped[:kept]) + ("..." if kept < len(escaped) else "")


def _low_sent_pool_row(row: LowSentPoolAlert) -> str:
    action = "already_rejected_or_snoozed" if row["already_rejected_or_snoozed"] else "needs_review"
    return (
        f"- #{row['meme_id']} "
        f"source=#{row['meme_source_id']}:{_short_html(row['source_type'])} "
        f"meme_status={_short_html(row['meme_status'])} "
        f"source_status={_short_html(row['source_status'])} "
        f"action={action} "
        f"sends={row['sends']} "
        f"reactions={row['explicit_reactions']} "
        f"likes={row['likes']} "
        f"skips={row['skips']} "
        f"like_rate={_pct(row['like_rate'])} "
        f"skip_rate={_pct(row['skip_rate'])} "
        f"age_days={row['published_age_days']:.1f} "
        f"last_sent={_short_html(row['last_sent_at'])} "
        f"<code>{_short_html(row['source_url'], ALERT_URL_LENGTH)}</code>"
    )


def _format_low_sent_pool_skip_rate_alert(
    rows: list[LowSentPoolAlert], skip_rate_threshold: float, min_sends: int, lookback_days: int
) -> str:
    shown = rows[:ALERT_MAX_ROWS]
    ids = " ".join(str(row["meme_id"]) for row in shown)
    message = (
        "Low-sent pool skip-rate alert\n"
        f"Rule: recommended_by=low_sent_pool, last {lookback_days}d, sends >= {min_sends}, "
        f"explicit down/skip rate > {_pct(skip_rate_threshold)}\n"
        f"Count: {len(rows)}\n"
        f"Review: use <code>/meme {ids}</code> in the moderator chat; "
        "reject/snooze only after manual inspection. No recommendation traffic changed.\n"
    )
    left = len(rows)
    for line in map(_low_sent_pool_row, shown):
        if len(f"{message}\n{line}") > ALERT_LENGTH:
            break
        message += f"\n{line}"
        left -= 1
    more = f"\n...and {left} more; rerun the flow with a larger limit."
    return message + more if left and len(message + more) <= ALERT_LENGTH else message


@flow(
    name="Alert low_sent_pool skip rate",
    retries=1,
    retry_delay_seconds=60,
    timeout_seconds=180,
    on_failure=[notify_telegram_on_failure],
)
async def alert_low_sent_pool_skip_rate(
    skip_rate_threshold: float = 0.5,
    min_sends: int = 10,
    lookback_days: int = 7,
    limit: int = 20,
) -> None:
    rows = await meme.get_low_sent_pool_skip_rate_alerts(
        skip_rate_threshold, min_sends, lookback_days, limit
    )
    if rows:
        await log(
            _format_low_sent_pool_skip_rate_alert(
                rows, skip_rate_threshold, min_sends, lookback_days
            )
        )
