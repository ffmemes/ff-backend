import asyncio
from datetime import UTC, datetime

from prefect import flow, get_run_logger

from src.storage.etl import insert_parsed_posts_from_telegram, insert_parsed_posts_from_vk
from src.storage.moderation import maybe_auto_snooze_source
from src.storage.parsers.tg import fetch_telegram_posts
from src.storage.parsers.vk import fetch_vk_posts
from src.storage.service import update_meme_source
from src.tgbot.logs import log


@flow(name="Parse Telegram Source", timeout_seconds=300)
async def parse_telegram_source(
    meme_source_id: int, meme_source_url: str, nposts: int = 10
) -> None:
    channel = meme_source_url.rsplit("/", 1)[-1]
    posts = await fetch_telegram_posts(channel, nposts)
    if posts:
        await insert_parsed_posts_from_telegram(meme_source_id, posts)
    await _finish_parse(meme_source_id, f"TG source <b>@{channel}</b>", len(posts))


@flow(name="Parse VK Source", timeout_seconds=300)
async def parse_vk_source(meme_source_id: int, meme_source_url: str, nposts: int = 10) -> None:
    posts = await fetch_vk_posts(meme_source_url, nposts)
    if posts:
        await insert_parsed_posts_from_vk(meme_source_id, posts)
    await _finish_parse(meme_source_id, f"VK source <b>{meme_source_url}</b>", len(posts))


async def _finish_parse(meme_source_id: int, label: str, posts_count: int) -> None:
    get_run_logger().info("Received %s posts from %s", posts_count, label)
    await update_meme_source(meme_source_id, parsed_at=datetime.now(UTC).replace(tzinfo=None))
    snooze_reason = await maybe_auto_snooze_source(meme_source_id, posts_count)
    if snooze_reason:
        await log(
            f"🔕 Auto-snoozed {label} (id={meme_source_id})\nReason: <code>{snooze_reason}</code>"
        )
    await asyncio.sleep(5)
