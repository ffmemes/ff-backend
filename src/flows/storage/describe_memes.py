import asyncio
import base64
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from prefect import flow, get_run_logger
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
    AllFailed,
    DailyBudgetExhausted,
    Described,
    Log,
    OpenRouterKey,
    QuotaExhausted,
    RateLimited,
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

SHORT_RETRY_SECONDS = 60
SILENCE_ALERT_SECONDS = 24 * 60 * 60
BATCH_SECONDS = 780
PER_MEME_TIMEOUT_SECONDS = 120
MIN_REQUEST_INTERVAL_SECONDS = 3.5

__all__ = ["QueuedMeme", "Saved", "describe_memes_flow", "describe_single_meme"]


@dataclass(frozen=True, slots=True)
class Saved:
    pass


@dataclass(frozen=True, slots=True)
class Failed:
    pass


type DescribeOutcome = Saved | Failed | RateLimited | QuotaExhausted | DailyBudgetExhausted


async def describe_single_meme(
    queued: QueuedMeme,
    log: Log,
    *,
    deadline: float | None = None,
    keys: Sequence[OpenRouterKey] | None = None,
) -> DescribeOutcome:
    """Download, analyze, and update a single meme."""
    existing_ocr = queued.ocr_result or {}

    if queued.image_b64 is None:
        try:
            image_bytes = await download_meme_content_from_tg(queued.telegram_file_id)
        except Exception as e:
            log.warning("Meme %s: download failed: %s", queued.id, e)
            await increment_describe_failures(queued.id, existing_ocr, str(e))
            return Failed()
        queued.image_b64 = base64.b64encode(image_bytes).decode("utf-8")

    try:
        result = await call_openrouter_vision(queued.image_b64, log, deadline=deadline, keys=keys)
    except Exception as e:
        log.warning("Meme %s: OpenRouter error: %s", queued.id, e)
        await increment_describe_failures(queued.id, existing_ocr, str(e))
        return Failed()

    match result:
        case RateLimited() | QuotaExhausted() | DailyBudgetExhausted():
            return result
        case AllFailed():
            await increment_describe_failures(queued.id, existing_ocr, "all models failed")
            return Failed()
        case Described():
            merged = await save_meme_description(queued.id, existing_ocr, result)
            if not is_tag_backfill(existing_ocr):
                await _deduplicate_by_text(queued, str(merged.get("text") or ""), log)
            return Saved()


async def _deduplicate_by_text(queued: QueuedMeme, ocr_text: str, log: Log) -> None:
    result = await deduplicate_described_meme(queued.id, ocr_text, status=queued.status)
    if result.duplicate_found:
        log.info(
            "Meme %s resolved as OCR duplicate of %s after describe: %s",
            result.meme_id,
            result.duplicate_of,
            result.resolution,
        )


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
async def describe_memes_flow(batch_size: int = 20) -> None:
    log = get_run_logger()

    # Anchor to flow start, not batch start — the Prefect flow timeout (900s)
    # ticks from here, so our deadline must be relative to this moment.
    flow_start = time.monotonic()

    if not get_configured_openrouter_keys():
        log.warning("No OpenRouter OCR key is configured. No work performed.")
        return Completed(name="OCR unavailable", message="no OpenRouter OCR key is configured")

    usable_keys = await get_usable_openrouter_keys(log)
    if not usable_keys:
        log.warning("No usable OpenRouter OCR key. No work performed; inspect key-health logs.")
        await _alert_if_silent(described=0)
        return Completed(name="OCR unavailable", message="no usable OpenRouter OCR key")

    # Crosspost candidates first, capped at a third so the feed tiers keep most of the batch.
    memes = await get_crosspost_candidates_to_describe(limit=batch_size // 3)
    seen = {m.id for m in memes}
    rest = await get_memes_to_describe(limit=batch_size - len(memes))
    memes += [m for m in rest if m.id not in seen]
    log.info("Found %d memes to describe.", len(memes))

    if not memes:
        return

    ok = 0
    failed = 0
    consecutive_fails = 0
    batch_deadline = flow_start + BATCH_SECONDS
    used_at_start = await get_free_requests_used_today()
    attempt_cap = run_attempt_cap(usable_keys, used_at_start, datetime.now(UTC))
    log.info("Run attempt cap: %d (used today: %d).", attempt_cap, used_at_start)

    i = 0
    while i < len(memes):
        queued = memes[i]
        # ponytail: checked between memes, so one meme's fallback chain can overshoot
        # by a few attempts; the next run's cap absorbs it.
        run_attempts = await get_free_requests_used_today() - used_at_start
        if run_attempts >= attempt_cap:
            log.info(
                "Run attempt cap reached (%d/%d). Stopping batch at %d/%d.",
                run_attempts,
                attempt_cap,
                i,
                len(memes),
            )
            break
        remaining = batch_deadline - time.monotonic()
        if remaining < PER_MEME_TIMEOUT_SECONDS + 15:
            log.warning(
                "Approaching timeout (%.0fs remaining, need %ds). Stopping batch at %d/%d.",
                remaining,
                PER_MEME_TIMEOUT_SECONDS + 15,
                i,
                len(memes),
            )
            break

        request_start = time.monotonic()
        try:
            outcome = await asyncio.wait_for(
                describe_single_meme(
                    queued,
                    log,
                    deadline=request_start + PER_MEME_TIMEOUT_SECONDS,
                    keys=usable_keys,
                ),
                timeout=PER_MEME_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            log.warning(
                "Meme %d timed out after %ds (%d/%d)",
                queued.id,
                PER_MEME_TIMEOUT_SECONDS,
                i + 1,
                len(memes),
            )
            await increment_describe_failures(
                queued.id,
                queued.ocr_result or {},
                f"per-meme timeout ({PER_MEME_TIMEOUT_SECONDS}s)",
            )
            outcome = Failed()

        match outcome:
            case Saved():
                ok += 1
                consecutive_fails = 0
                log.info("Described meme %d (%d/%d)", queued.id, i + 1, len(memes))
            case RateLimited(retry_after) if retry_after and retry_after <= SHORT_RETRY_SECONDS:
                # Busy for seconds, not minutes: try the same meme again. The attempt cap and
                # the batch deadline at the top of the loop bound the retries.
                await asyncio.sleep(max(retry_after, MIN_REQUEST_INTERVAL_SECONDS))
                continue
            case RateLimited(retry_after):
                log.info(
                    "All currently usable free models are rate-limited/cooling down "
                    "at meme %d (%d/%d). Stopping batch; next scheduled run will retry "
                    "after cooldowns (next retry in %ss).",
                    queued.id,
                    i + 1,
                    len(memes),
                    int(retry_after) if retry_after is not None else "unknown",
                )
                break
            case DailyBudgetExhausted():
                log.warning(
                    "OpenRouter daily safety budget exhausted at meme %d (%d/%d). "
                    "Stopping batch before the 1,000/day free-model cap.",
                    queued.id,
                    i + 1,
                    len(memes),
                )
                break
            case QuotaExhausted():
                log.warning(
                    "OpenRouter quota exhausted at meme %d (%d/%d). "
                    "Stopping batch — balance likely below $0. "
                    "Top up at https://openrouter.ai/settings/credits",
                    queued.id,
                    i + 1,
                    len(memes),
                )
                break
            case Failed():
                failed += 1
                consecutive_fails += 1
                log.warning(
                    "Failed meme %d (%d/%d, %d consecutive)",
                    queued.id,
                    i + 1,
                    len(memes),
                    consecutive_fails,
                )
                if consecutive_fails >= 3:
                    log.warning("3 consecutive failures — stopping batch.")
                    break

        i += 1
        if i < len(memes):
            elapsed = time.monotonic() - request_start
            await asyncio.sleep(max(0, MIN_REQUEST_INTERVAL_SECONDS - elapsed))

    log.info("Batch: %d described, %d failed out of %d.", ok, failed, len(memes))
    await _alert_if_silent(described=ok)
