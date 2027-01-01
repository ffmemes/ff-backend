import html
import logging

from prefect import flow

from src.flows.hooks import notify_telegram_on_failure
from src.storage.moderation import StaleSource, auto_snooze_stale_sources
from src.tgbot.logs import log

logger = logging.getLogger(__name__)


def _format_alert(sources: list[StaleSource], stale_after_days: int) -> str:
    sample = "\n".join(
        f"- #{source['id']} {html.escape(source['type'])} "
        f"<code>{html.escape(source['url'])}</code> last_parse={source['parsed_at'] or 'never'}"
        for source in sources[:10]
    )
    return (
        "🔕 Auto-snoozed stale meme sources\n"
        "Reason: <code>stale_no_raw_posts_7d</code>\n"
        f"Rule: parsing_enabled, no successful parse/raw posts for {stale_after_days}+ days\n"
        f"Count: {len(sources)}\n"
        f"{sample}\n\n"
        "Recovery: open the source admin card and set status to "
        "<code>parsing_enabled</code>. TG/VK sources parse immediately after unsnooze; "
        "Instagram currently has no active parser deployment."
    )


@flow(
    name="Auto-snooze stale meme sources",
    retries=1,
    retry_delay_seconds=60,
    timeout_seconds=300,
    on_failure=[notify_telegram_on_failure],
)
async def auto_snooze_stale_sources_flow(stale_after_days: int = 7) -> None:
    sources = await auto_snooze_stale_sources(stale_after_days)
    if sources:
        logger.warning("Auto-snoozed %d stale sources", len(sources))
        await log(_format_alert(sources, stale_after_days))
