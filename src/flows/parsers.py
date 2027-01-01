from collections.abc import Awaitable, Callable

from prefect import flow, get_run_logger

from src.flows.hooks import notify_telegram_on_failure
from src.storage.constants import MemeSourceType
from src.storage.service import get_sources_to_parse
from src.storage.source_parsing import parse_telegram_source, parse_vk_source


@flow(
    name="Parse Telegram Channels",
    description="Flow for parsing telegram channels to get posts",
    retries=2,
    retry_delay_seconds=60,
    timeout_seconds=1800,
    on_failure=[notify_telegram_on_failure],
)
async def parse_telegram_sources(sources_batch_size: int = 25, nposts: int = 10) -> None:
    await _parse_sources(MemeSourceType.TELEGRAM, parse_telegram_source, sources_batch_size, nposts)


@flow(
    name="Parse VK Groups",
    description="Flow for parsing vk groups to get posts",
    retries=2,
    retry_delay_seconds=60,
    timeout_seconds=900,
    on_failure=[notify_telegram_on_failure],
)
async def parse_vk_sources(sources_batch_size: int = 10, nposts: int = 10) -> None:
    await _parse_sources(MemeSourceType.VK, parse_vk_source, sources_batch_size, nposts)


async def _parse_sources(
    source_type: MemeSourceType,
    parse: Callable[[int, str, int], Awaitable[None]],
    sources_batch_size: int,
    nposts: int,
) -> None:
    logger = get_run_logger()
    sources = await get_sources_to_parse(source_type, sources_batch_size)
    failed = 0
    for source in sources:
        try:
            await parse(source["id"], source["url"], nposts)
        except Exception:
            failed += 1
            logger.exception("Source %s (%s) failed", source["id"], source["url"])
    logger.info("Parsed %s sources, %s of them failed", len(sources), failed)
