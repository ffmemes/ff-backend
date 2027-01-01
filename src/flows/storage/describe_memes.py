import asyncio
import base64
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from math import inf

from prefect import State, flow, get_run_logger
from prefect.states import Completed

from src.flows.hooks import notify_telegram_on_failure
from src.flows.storage.describe_memes_repository import (
    QueuedMeme,
    get_crosspost_candidates_to_describe,
    get_memes_to_describe,
    increment_describe_failures,
    is_tag_backfill,
    save_meme_description,
)
from src.flows.storage.openrouter_vision import (
    Described,
    Log,
    MemeFailed,
    OpenRouterKey,
    StopBatch,
    TryAgain,
    call_openrouter_vision,
    get_configured_openrouter_keys,
    get_free_requests_used_today,
    get_usable_openrouter_keys,
    run_attempt_cap,
)
from src.redis import redis_client
from src.storage.deduplication.policies import deduplicate_described_meme
from src.storage.upload import download_meme_content_from_tg
from src.tgbot.logs import log as admin_log

SILENCE_ALERT_SECONDS = 24 * 60 * 60
BATCH_SECONDS = 780
PER_MEME_TIMEOUT_SECONDS = 120
MIN_REQUEST_INTERVAL_SECONDS = 3.5
MAX_CONSECUTIVE_FAILURES = 3

__all__ = ["QueuedMeme", "Saved", "describe_memes_flow", "describe_single_meme"]


@dataclass(frozen=True, slots=True)
class Saved:
    pass


async def describe_single_meme(
    queued: QueuedMeme,
    log: Log,
    *,
    deadline: float = inf,
    keys: tuple[OpenRouterKey, ...] | None = None,
) -> Saved | TryAgain | StopBatch | MemeFailed:
    ocr = queued.ocr_result or {}
    try:
        if queued.image_b64 is None:
            image = await download_meme_content_from_tg(queued.telegram_file_id)
            queued.image_b64 = base64.b64encode(image).decode()
        answer = await call_openrouter_vision(queued.image_b64, log, deadline=deadline, keys=keys)
    except Exception as e:
        log.warning("Meme %s was not described", queued.id, exc_info=True)
        answer = MemeFailed(str(e))

    match answer:
        case TryAgain() | StopBatch():
            return answer
        case MemeFailed(reason):
            await increment_describe_failures(queued.id, ocr, reason)
            return answer
        case Described():
            merged = await save_meme_description(queued.id, ocr, answer)
            if not is_tag_backfill(ocr):
                text = str(merged["text"])
                await deduplicate_described_meme(queued.id, text, status=queued.status)
            return Saved()


async def _alert_if_silent(described: int) -> None:
    """Tell the admin chat once a day while no meme gets described.

    Runs end as Completed when every free model is down, so the failure hook stays quiet.
    """
    if described:
        await redis_client.set("describe_memes:alive", "1", ex=SILENCE_ALERT_SECONDS)
        return
    if await redis_client.exists("describe_memes:alive"):
        return
    if await redis_client.set("describe_memes:alerted", "1", nx=True, ex=SILENCE_ALERT_SECONDS):
        await admin_log(
            "👁 Describe Memes: no meme described for 24 hours. "
            "Every free vision model fails; see the flow logs and VISION_MODELS."
        )


@flow(
    name="Describe Memes (OpenRouter Vision)",
    description="Analyze meme images with free vision models.",
    version="0.2.0",
    log_prints=True,
    retries=0,
    timeout_seconds=900,
    on_failure=[notify_telegram_on_failure],
)
async def describe_memes_flow(batch_size: int = 20) -> State[None] | None:
    log = get_run_logger()
    batch_deadline = time.monotonic() + BATCH_SECONDS

    if not get_configured_openrouter_keys():
        return _no_work("no OpenRouter OCR key is configured", log)
    keys = await get_usable_openrouter_keys(log)
    if not keys:
        await _alert_if_silent(described=0)
        return _no_work("no usable OpenRouter OCR key", log)

    memes = await get_crosspost_candidates_to_describe(limit=batch_size // 3)
    seen = {m.id for m in memes}
    rest = await get_memes_to_describe(limit=batch_size - len(memes))
    queue = deque([*memes, *(m for m in rest if m.id not in seen)])
    log.info("Found %d memes to describe.", len(queue))
    if not queue:
        return None

    used_at_start = await get_free_requests_used_today()
    attempt_cap = run_attempt_cap(keys, used_at_start, datetime.now(UTC))
    described = consecutive_failures = 0
    while queue and consecutive_failures < MAX_CONSECUTIVE_FAILURES:
        attempts = await get_free_requests_used_today() - used_at_start
        started = time.monotonic()
        if attempts >= attempt_cap or started > batch_deadline - PER_MEME_TIMEOUT_SECONDS - 15:
            log.info("This run's share is used: %d/%d attempts.", attempts, attempt_cap)
            break
        outcome = await _describe_in_time(queue[0], log, keys)
        match outcome:
            case TryAgain(seconds):
                await asyncio.sleep(max(seconds, MIN_REQUEST_INTERVAL_SECONDS))
                continue
            case StopBatch(reason):
                log.warning("Stopping the batch: %s.", reason)
                break
            case Saved():
                described += 1
                consecutive_failures = 0
            case MemeFailed(reason):
                consecutive_failures += 1
                log.warning("Failed meme %d: %s", queue[0].id, reason)
        queue.popleft()
        if queue:
            elapsed = time.monotonic() - started
            await asyncio.sleep(max(0, MIN_REQUEST_INTERVAL_SECONDS - elapsed))

    log.info("Batch: %d described, %d left.", described, len(queue))
    await _alert_if_silent(described=described)
    return None


def _no_work(reason: str, log: Log) -> State[None]:
    log.warning("No work performed: %s.", reason)
    return Completed(name="OCR unavailable", message=reason)


async def _describe_in_time(
    queued: QueuedMeme, log: Log, keys: tuple[OpenRouterKey, ...]
) -> Saved | TryAgain | StopBatch | MemeFailed:
    deadline = time.monotonic() + PER_MEME_TIMEOUT_SECONDS
    try:
        async with asyncio.timeout(PER_MEME_TIMEOUT_SECONDS):
            return await describe_single_meme(queued, log, deadline=deadline, keys=keys)
    except TimeoutError:
        reason = f"per-meme timeout ({PER_MEME_TIMEOUT_SECONDS}s)"
        await increment_describe_failures(queued.id, queued.ocr_result or {}, reason)
        return MemeFailed(reason)
