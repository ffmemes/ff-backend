"""
Background job: describe memes using OpenRouter FREE vision models only.

Populates meme.ocr_result JSONB with:
- description: what the meme shows, the joke
- text: raw OCR text extracted from the image
- language: detected language (ISO 639-1)
- described_by: model used
- calculated_at: timestamp (use this field, NOT meme.created_at, for monitoring)

Processes recent crosspost top-N candidates first (the channel model reads their OCR text),
then recent user uploads, then most popular memes (by nlikes DESC).
Runs every 15 min via Prefect cron, 18 memes per scheduled batch.

IMPORTANT — OpenRouter free tier rules:
- Need $10+ lifetime purchases for 1,000 free-model req/day (otherwise 50/day).
- NEVER add paid models — this client refuses any model not ending in ":free".
- Current balance must stay >= $0. Monitor at https://openrouter.ai/settings/credits
- Free model rate limit: 20 rpm across all free models.
- Daily safety budgets are per verified OpenRouter account (900 at $10+ lifetime
  credits, otherwise 45), plus a shared aggregate guard that includes uploads.
- Each run spends at most remaining_budget / runs_left_today served calls, so the
  daily budget lasts until midnight UTC instead of burning out by noon.
- Refused calls (429/503) are free: the batch keeps retrying until the run's share is used.
- Free-model 429s/timeouts are normal. Cool down the model and retry in later runs.
- See specs/describe-memes.md for full constraints.

Circuit breaker: auto-paused after 3 failures in 1 hour.
  Resume: prefect deployment resume "describe-memes-flow/describe-memes"
"""

import asyncio
import base64
import time
from datetime import datetime, timezone

from prefect import flow, get_run_logger
from prefect.states import Completed

from src.flows.hooks import notify_telegram_on_failure
from src.flows.storage.describe_memes_repository import (
    get_crosspost_candidates_to_describe,
    get_memes_to_describe,
    increment_describe_failures,
    is_tag_backfill,
    save_meme_description,
)
from src.flows.storage.openrouter_vision import (
    ALL_FAILED,
    DAILY_BUDGET_EXHAUSTED,
    QUOTA_EXHAUSTED,
    RATE_LIMITED,
    VISION_MODELS,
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

# A model that asks to wait at most this long is retried within the same batch.
SHORT_RETRY_SECONDS = 60
SILENCE_ALERT_SECONDS = 24 * 60 * 60

__all__ = ["VISION_MODELS", "describe_memes_flow", "describe_single_meme"]


async def describe_single_meme(
    meme_row: dict, log, *, deadline: float | None = None, keys=None
) -> str:
    """Download, analyze, and update a single meme.

    Returns: "ok", "rate_limited", "failed"
    """
    meme_id = meme_row["id"]
    file_id = meme_row["telegram_file_id"]
    existing_ocr = meme_row["ocr_result"] or {}

    # Download image from Telegram, once per meme: a busy model is retried every few seconds.
    if "image_b64" not in meme_row:
        try:
            image_bytes = await download_meme_content_from_tg(file_id)
        except Exception as e:
            log.warning("Meme %s: download failed: %s", meme_id, e)
            await increment_describe_failures(meme_id, existing_ocr, str(e))
            return "failed"
        meme_row["image_b64"] = base64.b64encode(image_bytes).decode("utf-8")
    image_b64 = meme_row["image_b64"]

    # Call vision model
    try:
        result = await call_openrouter_vision(image_b64, log, deadline=deadline, keys=keys)
    except Exception as e:
        log.warning("Meme %s: OpenRouter error: %s", meme_id, e)
        await increment_describe_failures(meme_id, existing_ocr, str(e))
        return "failed"

    if result is None:
        await increment_describe_failures(meme_id, existing_ocr, "no result")
        return "failed"

    if result.get(RATE_LIMITED):
        retry_after = result.get("__retry_after")
        if retry_after is not None:
            return ("rate_limited", retry_after)
        return "rate_limited"

    if result.get(QUOTA_EXHAUSTED):
        return "quota_exhausted"

    if result.get(DAILY_BUDGET_EXHAUSTED):
        return "daily_budget_exhausted"

    if result.get(ALL_FAILED):
        await increment_describe_failures(meme_id, existing_ocr, "all models failed")
        return "failed"

    merged = await save_meme_description(meme_id, existing_ocr, result)
    if is_tag_backfill(existing_ocr):
        return "ok"  # tag backfill: text unchanged, dedup already ran on the first describe
    dedup_result = await deduplicate_described_meme(
        meme_id,
        merged.get("text", ""),
        status=meme_row.get("status"),
    )
    if dedup_result.duplicate_found:
        log.info(
            "Meme %s resolved as OCR duplicate of %s after describe: %s",
            dedup_result.meme_id,
            dedup_result.duplicate_of,
            dedup_result.resolution,
        )
    return "ok"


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
    seen = {m["id"] for m in memes}
    rest = await get_memes_to_describe(limit=batch_size - len(memes))
    memes += [m for m in rest if m["id"] not in seen]
    log.info("Found %d memes to describe.", len(memes))

    if not memes:
        return

    ok = 0
    failed = 0
    consecutive_fails = 0
    # Hard deadline: stop 120s before the 900s flow timeout.
    # Anchored to flow_start so pre-batch query time is accounted for.
    batch_deadline = flow_start + 780
    # Per-meme timeout: no single meme should block the batch
    per_meme_timeout = 120
    # Minimum interval between request starts: 17 rpm, under the 20 rpm free limit.
    min_request_interval = 3.5
    used_at_start = await get_free_requests_used_today()
    attempt_cap = run_attempt_cap(usable_keys, used_at_start, datetime.now(timezone.utc))
    log.info("Run attempt cap: %d (used today: %d).", attempt_cap, used_at_start)

    i = 0
    while i < len(memes):
        meme_row = memes[i]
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
        if remaining < per_meme_timeout + 15:
            log.warning(
                "Approaching timeout (%.0fs remaining, need %ds). Stopping batch at %d/%d.",
                remaining,
                per_meme_timeout + 15,
                i,
                len(memes),
            )
            break

        request_start = time.monotonic()
        # Cap the per-meme timeout to actual remaining time minus a safety buffer
        effective_timeout = min(per_meme_timeout, remaining - 15)
        meme_deadline = min(time.monotonic() + effective_timeout, batch_deadline - 10)

        try:
            status = await asyncio.wait_for(
                describe_single_meme(meme_row, log, deadline=meme_deadline, keys=usable_keys),
                timeout=effective_timeout,
            )
        except asyncio.TimeoutError:
            log.warning(
                "Meme %d timed out after %ds (%d/%d)",
                meme_row["id"],
                effective_timeout,
                i + 1,
                len(memes),
            )
            await increment_describe_failures(
                meme_row["id"],
                meme_row["ocr_result"] or {},
                f"per-meme timeout ({effective_timeout:.0f}s)",
            )
            status = "failed"

        retry_after = None
        if isinstance(status, tuple):
            status, retry_after = status

        if status == "ok":
            ok += 1
            consecutive_fails = 0
            log.info("Described meme %d (%d/%d)", meme_row["id"], i + 1, len(memes))
        elif status == "rate_limited" and (retry_after or float("inf")) <= SHORT_RETRY_SECONDS:
            # Busy for seconds, not minutes: try the same meme again. The attempt cap and
            # the batch deadline at the top of the loop bound the retries.
            await asyncio.sleep(max(retry_after, min_request_interval))
            continue
        elif status == "rate_limited":
            log.info(
                "All currently usable free models are rate-limited/cooling down "
                "at meme %d (%d/%d). Stopping batch; next scheduled run will retry "
                "after cooldowns (next retry in %ss).",
                meme_row["id"],
                i + 1,
                len(memes),
                int(retry_after) if retry_after is not None else "unknown",
            )
            break
        elif status in {"quota_exhausted", "daily_budget_exhausted"}:
            if status == "daily_budget_exhausted":
                log.warning(
                    "OpenRouter daily safety budget exhausted at meme %d (%d/%d). "
                    "Stopping batch before the 1,000/day free-model cap.",
                    meme_row["id"],
                    i + 1,
                    len(memes),
                )
                break
            log.warning(
                "OpenRouter quota exhausted at meme %d (%d/%d). "
                "Stopping batch — balance likely below $0. "
                "Top up at https://openrouter.ai/settings/credits",
                meme_row["id"],
                i + 1,
                len(memes),
            )
            break
        else:
            failed += 1
            consecutive_fails += 1
            log.warning(
                "Failed meme %d (%d/%d, %d consecutive)",
                meme_row["id"],
                i + 1,
                len(memes),
                consecutive_fails,
            )
            if consecutive_fails >= 3:
                log.warning("3 consecutive failures — stopping batch.")
                break

        i += 1
        if i < len(memes):
            request_elapsed = time.monotonic() - request_start
            sleep_needed = max(0, min_request_interval - request_elapsed)
            if sleep_needed > 0:
                await asyncio.sleep(sleep_needed)

    log.info("Batch: %d described, %d failed out of %d.", ok, failed, len(memes))
    await _alert_if_silent(described=ok)
