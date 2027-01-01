import hashlib
import json
import logging
import re
import time
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from http import HTTPStatus

import httpx
from redis.exceptions import RedisError

from src.config import settings
from src.redis import redis_client

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_KEY_HEALTH_TIMEOUT_SECONDS = 10.0
OPENROUTER_FREE_DAILY_REQUEST_LIMIT = 1000
OPENROUTER_FREE_DAILY_REQUEST_BUDGET = 900
OPENROUTER_FREE_TIER_DAILY_REQUEST_BUDGET = 45
OPENROUTER_FREE_REQUEST_COUNTER_TTL_SECONDS = 60 * 60 * 48
OPENROUTER_FREE_STATS_TTL_SECONDS = 60 * 60 * 24 * 14
OPENROUTER_DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS = 60 * 15
OPENROUTER_MIN_RATE_LIMIT_COOLDOWN_SECONDS = 3
OPENROUTER_MAX_RATE_LIMIT_COOLDOWN_SECONDS = 60 * 60
OPENROUTER_TRANSIENT_MODEL_COOLDOWN_SECONDS = 60 * 15
OPENROUTER_FORBIDDEN_MODEL_COOLDOWN_SECONDS = 60 * 60 * 6
RUN_INTERVAL_SECONDS = 15 * 60

VISION_MODELS = [
    "nvidia/nemotron-3.5-super-vl:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "particle-ai/particle-1:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
]

BOOL_TAGS = (
    "addressable",
    "needs_context",
    "timely",
    "it_work",
    "stock_template",
    "fits_ru_audience",
    "fits_en_audience",
)

DESCRIBE_PROMPT = (
    "You are analyzing a meme image. Extract the following:\n\n"
    "1. OCR_TEXT: ALL text visible in the image, exactly as written. "
    "Preserve original language and line breaks. "
    "Ignore the @ffmemesbot watermark. If no other text, return empty string.\n\n"
    "2. DESCRIPTION: Describe the meme in 1-3 sentences in English. "
    "What's happening visually? What's the joke? "
    "Be specific (panels, characters, reactions, meme format).\n\n"
    "3. LANGUAGE: Primary language of the meme text as ISO 639-1 code "
    '(e.g. "ru", "en"). If no text, return "none". '
    "If mixed, return dominant language.\n\n"
    "4. FORMAT: one of single_caption, multi_panel, tweet_screenshot "
    "(tweet/Threads/X post), chat_screenshot, photo_no_text, drawing_comic, other.\n\n"
    "5. RELATABLE: true if the main joke is recognizing an ordinary everyday "
    'situation ("that\'s me/us"), else false.\n\n'
    "6. POLITICS_NEWS: true if about politics, government, laws/bans "
    "or a news event, else false.\n\n"
    "7. ADDRESSABLE: true if a typical viewer would send it to a SPECIFIC person "
    '("this is us", "you do this", tag-a-friend, couple/friend/family dynamics).\n\n'
    "8. NEEDS_CONTEXT: true if it needs niche knowledge to get "
    "(a specific game, programming, a news event, a subculture).\n\n"
    "9. TIMELY: true if tied to a current event or date (news, holiday, season).\n\n"
    "10. VULGARITY: 0 clean, 1 mild innuendo or swearing, 2 explicit or crude.\n\n"
    "11. VALENCE: emotional tone, one of positive, negative, neutral.\n\n"
    "12. IT_WORK: true if the joke is about programming, IT, AI tools or office work "
    "(job, colleagues, interviews, calls).\n\n"
    "13. STOCK_TEMPLATE: true if built on a widely known reusable meme template "
    "or a stock photo (distracted boyfriend, drake, office stock).\n\n"
    "14. FITS_RU_AUDIENCE / FITS_EN_AUDIENCE: true if a typical 18-35 Russian-speaking "
    "/ English-speaking Telegram user would understand and enjoy it.\n\n"
    "Respond with ONLY valid JSON, no markdown fences:\n"
    '{"ocr_text": "...", "description": "...", "language": "...", '
    '"format": "...", "relatable": true or false, "politics_news": true or false, '
    '"addressable": true or false, "needs_context": true or false, '
    '"timely": true or false, "vulgarity": 0, 1 or 2, "valence": "...", '
    '"it_work": true or false, "stock_template": true or false, '
    '"fits_ru_audience": true or false, "fits_en_audience": true or false}'
)

type Log = logging.Logger | logging.LoggerAdapter[logging.Logger]


@dataclass(frozen=True, slots=True)
class Described:
    model: str
    fields: dict[str, object]


@dataclass(frozen=True, slots=True)
class RateLimited:
    retry_after: float | None


@dataclass(frozen=True, slots=True)
class QuotaExhausted:
    pass


@dataclass(frozen=True, slots=True)
class DailyBudgetExhausted:
    pass


@dataclass(frozen=True, slots=True)
class AllFailed:
    pass


type VisionResult = Described | RateLimited | QuotaExhausted | DailyBudgetExhausted | AllFailed


@dataclass(frozen=True, slots=True)
class Skip:
    retry_after: float | None


@dataclass(frozen=True, slots=True)
class KeyRefused:
    quota_exhausted: bool


@dataclass(frozen=True, slots=True)
class Reserved:
    pass


@dataclass(frozen=True, slots=True)
class AccountFull:
    used: int | None


@dataclass(frozen=True, slots=True)
class SharedFull:
    used: int | None


@dataclass(frozen=True, slots=True)
class OpenRouterKey:
    """One configured key, with a non-secret identifier for Redis accounting."""

    label: str
    secret: str = field(repr=False)
    account_id: str
    daily_budget: int = OPENROUTER_FREE_TIER_DAILY_REQUEST_BUDGET


def _digest(value: str) -> str:
    return hashlib.blake2s(value.encode(), digest_size=8).hexdigest()


def get_configured_openrouter_keys() -> tuple[OpenRouterKey, ...]:
    configured = (
        ("primary", settings.OPENROUTER_API_KEY),
        ("secondary", settings.OPENROUTER_API_KEY_SECONDARY),
    )
    keys: dict[str, OpenRouterKey] = {}
    for label, value in configured:
        secret = (value or "").strip()
        if secret and secret not in keys:
            keys[secret] = OpenRouterKey(label=label, secret=secret, account_id=_digest(secret))
    return tuple(keys.values())


class UnsafeOpenRouterModelError(ValueError):
    """Raised when a non-free OpenRouter model is configured."""


def _validate_free_vision_models(model_ids: list[str]) -> None:
    paid_model_ids = [model_id for model_id in model_ids if not model_id.endswith(":free")]
    if paid_model_ids:
        raise UnsafeOpenRouterModelError(
            "OpenRouter paid models are forbidden in VISION_MODELS: " + ", ".join(paid_model_ids)
        )


def _validate_openrouter_free_budget() -> None:
    if OPENROUTER_FREE_DAILY_REQUEST_BUDGET >= OPENROUTER_FREE_DAILY_REQUEST_LIMIT:
        raise ValueError(
            "OpenRouter local safety budget must stay below the documented "
            f"{OPENROUTER_FREE_DAILY_REQUEST_LIMIT}/day free-model cap"
        )


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _request_counter_key() -> str:
    return f"openrouter:free_requests:{_today()}"


def _account_counter_key(account_id: str) -> str:
    return f"openrouter:free_requests:{account_id}:{_today()}"


_RESERVE_OPENROUTER_FREE_REQUEST_LUA = """
local global_current = tonumber(redis.call("GET", KEYS[1]) or "0")
local account_current = tonumber(redis.call("GET", KEYS[2]) or "0")
local global_budget = tonumber(ARGV[1])
local account_budget = tonumber(ARGV[2])
if global_current >= global_budget then
    return {0, global_current, account_current, "global"}
end
if account_current >= account_budget then
    return {0, global_current, account_current, "account"}
end

global_current = redis.call("INCR", KEYS[1])
account_current = redis.call("INCR", KEYS[2])
if global_current == 1 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[3]))
end
if account_current == 1 then
    redis.call("EXPIRE", KEYS[2], tonumber(ARGV[3]))
end

return {1, global_current, account_current, "reserved"}
"""


async def _reserve_openrouter_free_request(
    key: OpenRouterKey, log: Log, *, global_daily_budget: int
) -> Reserved | AccountFull | SharedFull:
    """Count the attempt before it is made. Without Redis, refuse it."""
    try:
        reserved, used_today, used_by_account, scope = await redis_client.eval(
            _RESERVE_OPENROUTER_FREE_REQUEST_LUA,
            2,
            _request_counter_key(),
            _account_counter_key(key.account_id),
            global_daily_budget,
            key.daily_budget,
            OPENROUTER_FREE_REQUEST_COUNTER_TTL_SECONDS,
        )
    except RedisError as e:
        log.error("OpenRouter quota guard failed via Redis; refusing request: %s", e)
        return SharedFull(None)
    if int(reserved):
        return Reserved()
    if str(scope) == "account":
        return AccountFull(int(used_by_account))
    return SharedFull(int(used_today))


async def _refund_openrouter_free_request(key: OpenRouterKey) -> None:
    """OpenRouter charges the daily quota only for served calls, so give a refused one back."""
    with suppress(RedisError):
        await redis_client.decr(_request_counter_key())
        await redis_client.decr(_account_counter_key(key.account_id))


async def get_free_requests_used_today() -> int:
    try:
        return int(await redis_client.get(_request_counter_key()) or 0)
    except RedisError:
        return 0


def run_attempt_cap(keys: Sequence[OpenRouterKey], used_today: int, now: datetime) -> int:
    """Spread the remaining daily budget evenly over the scheduled runs left today."""
    seconds_left = 86400 - (now.hour * 3600 + now.minute * 60 + now.second)
    runs_left = max(1, -(-seconds_left // RUN_INTERVAL_SECONDS))
    remaining = max(0, _shared_daily_budget(keys) - used_today)
    return -(-remaining // runs_left)


async def _record_openrouter_metric(key: OpenRouterKey, model_id: str, outcome: str) -> None:
    hour = datetime.now(UTC).strftime("%Y-%m-%d:%H")
    stats_key = f"openrouter:free_ocr_stats:{key.account_id}:{hour}"
    field = f"{model_id}:{outcome}"
    with suppress(RedisError):
        async with redis_client.pipeline(transaction=True) as pipe:
            await pipe.hincrby(stats_key, field, 1)
            await pipe.expire(stats_key, OPENROUTER_FREE_STATS_TTL_SECONDS)
            await pipe.execute()


async def _cooldown_left(*names: str) -> int:
    try:
        return max(0, *[int(await redis_client.ttl(name)) for name in names])
    except RedisError:
        return 0


async def _set_cooldown(seconds: int, reason: str, *names: str) -> None:
    with suppress(RedisError):
        for name in names:
            await redis_client.set(name, reason, ex=max(1, int(seconds)))


def _model_cooldown_key(account_id: str, model_id: str) -> str:
    return f"openrouter:free_model_cooldown:{account_id}:{model_id}"


def _global_model_cooldown_key(model_id: str) -> str:
    return f"openrouter:free_model_cooldown:global:{model_id}"


def _key_cooldown_key(account_id: str) -> str:
    return f"openrouter:free_key_cooldown:{account_id}"


async def _get_openrouter_model_cooldown(key: OpenRouterKey, model_id: str) -> int:
    return await _cooldown_left(
        _model_cooldown_key(key.account_id, model_id), _global_model_cooldown_key(model_id)
    )


async def _cool_down_openrouter_model(
    key: OpenRouterKey, model_id: str, seconds: int, reason: str, *, shared: bool = False
) -> None:
    names = [_model_cooldown_key(key.account_id, model_id)]
    if shared:
        names.append(_global_model_cooldown_key(model_id))
    await _set_cooldown(seconds, reason, *names)


async def _get_openrouter_key_cooldown(key: OpenRouterKey) -> int:
    return await _cooldown_left(_key_cooldown_key(key.account_id))


async def _rotate_openrouter_keys(keys: tuple[OpenRouterKey, ...]) -> tuple[OpenRouterKey, ...]:
    """Round-robin the preferred account without using a key value as state."""
    if len(keys) < 2:
        return keys
    rotation_key = f"openrouter:free_key_rotation:{_today()}"
    try:
        turn = int(await redis_client.incr(rotation_key))
        if turn == 1:
            await redis_client.expire(rotation_key, OPENROUTER_FREE_REQUEST_COUNTER_TTL_SECONDS)
    except RedisError:
        return keys
    offset = (turn - 1) % len(keys)
    return keys[offset:] + keys[:offset]


def _shared_daily_budget(keys: Sequence[OpenRouterKey]) -> int:
    return sum({key.account_id: key.daily_budget for key in keys}.values())


def _is_exhausted_key_limit(limit: object, limit_remaining: object) -> bool:
    """``limit=0, limit_remaining=0`` means no paid credit, and free models still work."""
    if limit is None or limit_remaining is None:
        return False

    try:
        return float(limit) > 0 and float(limit_remaining) <= 0
    except (TypeError, ValueError):
        return False


def _daily_budget_from_total_credits(total_credits: object) -> int:
    try:
        return (
            OPENROUTER_FREE_DAILY_REQUEST_BUDGET
            if float(total_credits) >= 10
            else OPENROUTER_FREE_TIER_DAILY_REQUEST_BUDGET
        )
    except (TypeError, ValueError):
        return OPENROUTER_FREE_TIER_DAILY_REQUEST_BUDGET


def _response_data(response: httpx.Response) -> dict[str, object]:
    response.raise_for_status()
    payload = response.json()
    return payload.get("data", {}) if isinstance(payload, dict) else {}


async def _check_openrouter_key_health(key: OpenRouterKey, log: Log) -> OpenRouterKey | None:
    """None for an unusable key. An unavailable check keeps the key, so OCR goes on."""
    headers = {"Authorization": f"Bearer {key.secret}"}
    async with httpx.AsyncClient(timeout=OPENROUTER_KEY_HEALTH_TIMEOUT_SECONDS) as client:
        try:
            response = await client.get(f"{OPENROUTER_BASE_URL}/key", headers=headers)
            if response.status_code in {401, 403}:
                log.error(
                    "OpenRouter %s key health check failed with HTTP %s; "
                    "key is invalid or unauthorized.",
                    key.label,
                    response.status_code,
                )
                return None
            data = _response_data(response)
        except httpx.RequestError as e:
            log.warning(
                "OpenRouter key health check unavailable (%s); continuing with model calls.",
                type(e).__name__,
            )
            return key
        except (httpx.HTTPStatusError, json.JSONDecodeError) as e:
            log.warning("OpenRouter key health check returned unusable response: %s", e)
            return key

        limit = data.get("limit")
        limit_remaining = data.get("limit_remaining")
        limit_reset = data.get("limit_reset") or "never"
        if _is_exhausted_key_limit(limit, limit_remaining):
            log.error(
                "OpenRouter %s key spend limit exhausted (limit=%s, limit_remaining=%s, "
                "limit_reset=%s). Trying another configured key if available.",
                key.label,
                limit,
                limit_remaining,
                limit_reset,
            )
            return None

        total_credits = None
        try:
            credits_response = await client.get(f"{OPENROUTER_BASE_URL}/credits", headers=headers)
            total_credits = _response_data(credits_response).get("total_credits")
        except (httpx.RequestError, httpx.HTTPStatusError, json.JSONDecodeError) as e:
            log.warning(
                "OpenRouter %s key credits check unavailable (%s); "
                "using the 50/day free-tier guard.",
                key.label,
                type(e).__name__,
            )

    creator_user_id = data.get("creator_user_id")
    checked_key = replace(
        key,
        account_id=key.account_id if creator_user_id is None else _digest(str(creator_user_id)),
        daily_budget=_daily_budget_from_total_credits(total_credits),
    )
    log.info(
        "OpenRouter %s key health ok (limit=%s, limit_remaining=%s, limit_reset=%s, "
        "is_free_tier=%s, daily_budget=%s).",
        key.label,
        limit if limit is not None else "unlimited",
        limit_remaining if limit_remaining is not None else "unlimited",
        limit_reset,
        data.get("is_free_tier"),
        checked_key.daily_budget,
    )
    return checked_key


async def get_usable_openrouter_keys(log: Log) -> tuple[OpenRouterKey, ...]:
    usable: dict[str, OpenRouterKey] = {}
    for key in get_configured_openrouter_keys():
        checked_key = await _check_openrouter_key_health(key, log)
        if checked_key is None:
            continue
        if checked_key.account_id in usable:
            log.info(
                "Skipping OpenRouter %s key: it belongs to an already configured account.",
                key.label,
            )
        else:
            usable[checked_key.account_id] = checked_key
    return tuple(usable.values())


def _parse_vision_response(raw_content: str) -> dict[str, object]:
    """Model JSON, with or without fences; broken JSON is read field by field."""
    content = raw_content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[1] if "\n" in content else content[3:]
    if content.endswith("```"):
        content = content[:-3]
    content = content.strip()
    if content.startswith("json"):
        content = content[4:].strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    try:
        fixed = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", content)
        return json.loads(fixed)
    except json.JSONDecodeError:
        pass

    result: dict[str, object] = {}
    for key in ("ocr_text", "description", "language", "format", "valence"):
        match = re.search(rf'"{key}"\s*:\s*"((?:[^"\\]|\\.)*)"', content, re.DOTALL)
        if match:
            try:
                result[key] = json.loads(f'"{match.group(1)}"')
            except json.JSONDecodeError:
                result[key] = match.group(1)
    for key in ("relatable", "politics_news", *BOOL_TAGS):
        match = re.search(rf'"{key}"\s*:\s*"?(true|false)"?', content, re.IGNORECASE)
        if match:
            result[key] = match.group(1).lower() == "true"
    match = re.search(r'"vulgarity"\s*:\s*"?([012])(?![\d.])', content)
    if match:
        result["vulgarity"] = int(match.group(1))
    if result:
        return result

    raise json.JSONDecodeError("Could not parse model response", content, 0)


def _parse_retry_after(response: httpx.Response) -> float | None:
    """Seconds to wait; the provider sends either a delay or a Unix timestamp."""
    seconds = None
    header = response.headers.get("retry-after") or response.headers.get("x-ratelimit-reset")
    if header:
        with suppress(ValueError):
            seconds = float(header)
    if seconds is None:
        with suppress(ValueError, TypeError, KeyError, AttributeError):
            reset = response.json()["error"]["metadata"].get("ratelimit_reset")
            if reset:
                seconds = float(reset)
    if seconds is None:
        return None
    if seconds > 60 * 60 * 24:
        seconds -= time.time()
    return max(0.0, seconds)


async def _handle_status_response(
    response: httpx.Response, key: OpenRouterKey, model_id: str, log: Log
) -> Skip | KeyRefused | None:
    status = response.status_code
    if status in {HTTPStatus.UNAUTHORIZED, HTTPStatus.PAYMENT_REQUIRED}:
        reason = "unauthorized"
        if status == HTTPStatus.PAYMENT_REQUIRED:
            log.warning(
                "OpenRouter %s key returned HTTP 402; trying another configured key.", key.label
            )
            reason = "quota_exhausted"
        await _record_openrouter_metric(key, model_id, reason)
        await _set_cooldown(
            OPENROUTER_FORBIDDEN_MODEL_COOLDOWN_SECONDS, reason, _key_cooldown_key(key.account_id)
        )
        return KeyRefused(quota_exhausted=status == HTTPStatus.PAYMENT_REQUIRED)

    if status == HTTPStatus.TOO_MANY_REQUESTS:
        retry_after = _parse_retry_after(response)
        cooldown = OPENROUTER_DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS
        if retry_after is not None:
            cooldown = int(
                min(
                    max(retry_after, OPENROUTER_MIN_RATE_LIMIT_COOLDOWN_SECONDS),
                    OPENROUTER_MAX_RATE_LIMIT_COOLDOWN_SECONDS,
                )
            )
        await _record_openrouter_metric(key, model_id, "rate_limited")
        await _cool_down_openrouter_model(key, model_id, cooldown, "rate_limited", shared=True)
        log.info(
            "Rate-limited (429) on %s (retry-after: %ss, cooldown: %ss)",
            model_id,
            retry_after or "unknown",
            cooldown,
        )
        return Skip(cooldown)

    if status in {403, 404}:
        await _record_openrouter_metric(key, model_id, "forbidden")
        await _cool_down_openrouter_model(
            key, model_id, OPENROUTER_FORBIDDEN_MODEL_COOLDOWN_SECONDS, "forbidden"
        )
        log.warning("Model %s HTTP %s, trying next...", model_id, status)
        return Skip(None)

    return None


async def _transient_failure(key: OpenRouterKey, model_id: str, reason: str) -> Skip:
    await _record_openrouter_metric(key, model_id, reason)
    await _cool_down_openrouter_model(
        key, model_id, OPENROUTER_TRANSIENT_MODEL_COOLDOWN_SECONDS, reason
    )
    return Skip(OPENROUTER_TRANSIENT_MODEL_COOLDOWN_SECONDS)


async def _parse_success_response(
    response: httpx.Response, key: OpenRouterKey, model_id: str, log: Log
) -> Described | Skip:
    body = response.text.strip()
    json_start = body.find("{")
    if json_start < 0:
        log.warning("Model %s %s: %s", model_id, "returned no JSON", body[:100])
        return await _transient_failure(key, model_id, "bad_response")

    data = json.loads(body[json_start:])
    if "choices" not in data:
        log.warning("Model %s %s: %s", model_id, "no choices", str(data)[:200])
        return await _transient_failure(key, model_id, "bad_response")

    content = data["choices"][0]["message"]["content"]
    if not content:
        log.warning("Model %s %s: %s", model_id, "empty content", "")
        return await _transient_failure(key, model_id, "empty_content")

    fields = _parse_vision_response(content)
    if "description" not in fields and "ocr_text" not in fields:
        log.warning("Model %s %s: %s", model_id, "bad JSON", str(fields)[:200])
        return await _transient_failure(key, model_id, "bad_json")

    await _record_openrouter_metric(key, model_id, "success")
    return Described(model_id, fields)


async def _ask_model(
    client: httpx.AsyncClient, key: OpenRouterKey, model_id: str, image_b64: str, log: Log
) -> Described | Skip | KeyRefused:
    headers = {"Authorization": f"Bearer {key.secret}", "Content-Type": "application/json"}
    image = {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}
    payload = {
        "model": model_id,
        "messages": [
            {"role": "user", "content": [{"type": "text", "text": DESCRIBE_PROMPT}, image]}
        ],
        "max_tokens": 2000,
        "temperature": 0.2,
        "reasoning": {"effort": "none"},
    }
    await _record_openrouter_metric(key, model_id, "attempt")
    try:
        response = await client.post(
            f"{OPENROUTER_BASE_URL}/chat/completions", headers=headers, json=payload
        )
        if response.status_code in {429, 503}:
            await _refund_openrouter_free_request(key)
        refusal = await _handle_status_response(response, key, model_id, log)
        if refusal is not None:
            return refusal
        response.raise_for_status()
        return await _parse_success_response(response, key, model_id, log)
    except json.JSONDecodeError as e:
        log.warning("Model %s invalid JSON: %s", model_id, e)
        reason = "invalid_json"
    except httpx.HTTPStatusError as e:
        status = e.response.status_code
        log.warning("Model %s HTTP %s", model_id, status)
        reason = f"http_{status}"
        if status < HTTPStatus.INTERNAL_SERVER_ERROR:
            await _record_openrouter_metric(key, model_id, reason)
            return Skip(None)
    except (httpx.ReadTimeout, httpx.ConnectTimeout) as e:
        log.warning("Model %s timeout: %s", model_id, type(e).__name__)
        reason = "timeout"
    except httpx.RequestError as e:
        log.warning("Model %s request error: %s", model_id, type(e).__name__)
        reason = "request_error"
    except Exception as e:
        await _record_openrouter_metric(key, model_id, "error")
        log.warning("Model %s error: %s", model_id, e, exc_info=True)
        return Skip(None)
    return await _transient_failure(key, model_id, reason)


async def call_openrouter_vision(
    image_b64: str,
    log: Log,
    *,
    deadline: float | None = None,
    keys: Sequence[OpenRouterKey] | None = None,
) -> VisionResult:
    """Try the free models in order, key by key, until one answers or the deadline is near."""
    keys = tuple(keys) if keys is not None else await get_usable_openrouter_keys(log)
    if not keys:
        return AllFailed()
    keys = await _rotate_openrouter_keys(keys)
    global_daily_budget = _shared_daily_budget(keys)
    retry_afters: list[float] = []
    tried_models = 0
    quota_refused = account_full = False

    async with httpx.AsyncClient(timeout=30.0) as client:
        for key in keys:
            if await _get_openrouter_key_cooldown(key) > 0:
                continue
            for model_id in VISION_MODELS:
                if not model_id.endswith(":free"):
                    raise UnsafeOpenRouterModelError(
                        f"Refusing non-free OpenRouter model: {model_id}"
                    )
                cooldown = await _get_openrouter_model_cooldown(key, model_id)
                if cooldown > 0:
                    log.info(
                        "Skipping %s — free-model cooldown has %ss remaining.", model_id, cooldown
                    )
                    retry_afters.append(float(cooldown))
                    continue
                if deadline is not None and time.monotonic() > deadline - 35:
                    log.warning("Skipping remaining models — approaching deadline")
                    break

                match await _reserve_openrouter_free_request(
                    key, log, global_daily_budget=global_daily_budget
                ):
                    case AccountFull(used):
                        account_full = True
                        log.info(
                            "OpenRouter %s account guard exhausted (%s/%s attempts); "
                            "trying another key.",
                            key.label,
                            used if used is not None else "unknown",
                            key.daily_budget,
                        )
                        break
                    case SharedFull(used):
                        log.warning(
                            "OpenRouter free-model daily safety budget exhausted "
                            "(%s/%s attempts). Refusing request.",
                            used if used is not None else "unknown",
                            global_daily_budget,
                        )
                        return DailyBudgetExhausted()
                    case Reserved():
                        tried_models += 1

                match await _ask_model(client, key, model_id, image_b64, log):
                    case Described() as described:
                        return described
                    case Skip(retry_after):
                        if retry_after is not None:
                            retry_afters.append(retry_after)
                    case KeyRefused(quota_exhausted):
                        quota_refused = quota_refused or quota_exhausted
                        break

    if quota_refused:
        return QuotaExhausted()
    if account_full:
        return DailyBudgetExhausted()
    if tried_models == 0 or retry_afters:
        return RateLimited(min(retry_afters, default=None))
    return AllFailed()


_validate_free_vision_models(VISION_MODELS)
_validate_openrouter_free_budget()
