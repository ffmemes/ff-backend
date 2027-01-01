from prefect import flow, get_run_logger

from src.flows.hooks import notify_telegram_on_failure
from src.storage import ads
from src.storage.constants import MemeSourceType, MemeStatus
from src.storage.deduplication import (
    PendingMeme,
    deduplicate_pending_meme,
    sweep_file_id_duplicates,
)
from src.storage.etl import UnloadedMeme, create_memes_from_posts, get_unloaded_memes
from src.storage.meme_status import promote_if_ready, set_meme_status
from src.storage.service import get_pending_memes, update_meme
from src.storage.upload import download_meme_content_file, upload_meme_content_to_tg
from src.storage.watermark import add_watermark_to_meme_content

RUSSIAN_LETTERS = set("йцукенгшщзхъёфывапролджэячсмитьбю")
MAX_CONSECUTIVE_FAILURES = 5


async def analyse_meme_caption(meme: PendingMeme) -> None:
    caption = meme["caption"]
    if caption is None:
        return
    if ads.text_is_adverisement(caption):
        await set_meme_status(meme["id"], MemeStatus.AD)
        return
    if ads.has_mention(caption):
        await update_meme(meme["id"], caption=None)
    if meme["language_code"] == "en" and RUSSIAN_LETTERS.intersection(caption):
        await update_meme(meme["id"], language_code="ru")


async def upload_meme_to_telegram(meme: UnloadedMeme) -> bool:
    original = await download_meme_content_file(meme["content_url"])
    if original is None:
        await set_meme_status(meme["id"], MemeStatus.BROKEN_CONTENT_LINK)
        return False
    watermarked = add_watermark_to_meme_content(original, meme["type"])
    if watermarked is None:
        return False
    return await upload_meme_content_to_tg(meme["id"], meme["type"], watermarked) is not None


async def _load_memes(source_type: MemeSourceType, meme_source_id: int | None = None) -> None:
    """Turn raw posts into memes and store their files; a row of failures stops the batch."""
    logger = get_run_logger()
    await create_memes_from_posts(source_type, meme_source_id)
    memes = await get_unloaded_memes(source_type, meme_source_id)
    uploaded = failures_in_a_row = 0
    for meme in memes:
        try:
            stored = await upload_meme_to_telegram(meme)
        except Exception:
            logger.warning("Meme %s: upload error", meme["id"], exc_info=True)
            stored = False
        uploaded += stored
        failures_in_a_row = 0 if stored else failures_in_a_row + 1
        if failures_in_a_row == MAX_CONSECUTIVE_FAILURES:
            logger.error("%s consecutive failures, stopping the batch", failures_in_a_row)
            break
    logger.info("Uploaded %s of %s %s memes", uploaded, len(memes), source_type.value)


@flow(
    name="Memes from Telegram Pipeline",
    description="Process raw memes parsed from Telegram",
    version="0.3.0",
    log_prints=True,
    retries=1,
    retry_delay_seconds=60,
    timeout_seconds=1800,
    on_failure=[notify_telegram_on_failure],
)
async def tg_meme_pipeline() -> None:
    await _load_memes(MemeSourceType.TELEGRAM)


async def process_cached_telegram_source(meme_source_id: int) -> None:
    """Show the stored posts of a source that was just enabled."""
    await _load_memes(MemeSourceType.TELEGRAM, meme_source_id)
    await final_meme_pipeline()


@flow(
    name="Memes from VK Pipeline",
    description="Process raw memes parsed from VK",
    version="0.3.0",
    retries=1,
    retry_delay_seconds=60,
    timeout_seconds=1800,
    on_failure=[notify_telegram_on_failure],
)
async def vk_meme_pipeline() -> None:
    await _load_memes(MemeSourceType.VK)


@flow(
    name="Final Memes Pipeline",
    retries=1,
    retry_delay_seconds=30,
    timeout_seconds=1800,
    on_failure=[notify_telegram_on_failure],
)
async def final_meme_pipeline() -> None:
    """Memes go one by one, so the second copy in the same batch finds the first."""
    logger = get_run_logger()
    memes = await get_pending_memes()
    logger.info("Final meme pipeline has %s pending memes.", len(memes))
    for meme in memes:
        await analyse_meme_caption(meme)
        merge = await deduplicate_pending_meme(meme)
        if merge is not None:
            logger.info("Duplicate before promotion: %s", merge)
        await promote_if_ready(meme["id"])
    merges = await sweep_file_id_duplicates()
    if merges:
        logger.info("Duplicates by file_id: %s", merges)
