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
from math import inf
from typing import Literal

import httpx
from redis.exceptions import RedisError

from src.config import settings
from src.redis import redis_client

BASE_URL = "https://openrouter.ai/api/v1"
DAILY_BUDGET = 900
FREE_TIER_DAILY_BUDGET = 45
PAID_TIER_CREDITS = 10
COUNTER_TTL_SECONDS = 60 * 60 * 48
STATS_TTL_SECONDS = 60 * 60 * 24 * 14
SHORT_COOLDOWN_SECONDS = 60 * 15
LONG_COOLDOWN_SECONDS = 60 * 60 * 6
MIN_RATE_LIMIT_COOLDOWN_SECONDS = 3
MAX_RATE_LIMIT_COOLDOWN_SECONDS = 60 * 60
SAME_MEME_RETRY_SECONDS = 60
MODEL_CALL_SECONDS = 35
RUN_INTERVAL_SECONDS = 15 * 60
DAY_SECONDS = 60 * 60 * 24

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
class TryAgain:
    seconds: int


@dataclass(frozen=True, slots=True)
class StopBatch:
    reason: str


@dataclass(frozen=True, slots=True)
class MemeFailed:
    reason: str


@dataclass(frozen=True, slots=True)
class ModelFailure:
    metric: str
    cooldown: int = 0
    rests: Literal["model", "model for every key", "key"] = "model"
    passes: bool = False
    detail: str = ""


HTTP_FAILURES: dict[int, ModelFailure] = {
    HTTPStatus.UNAUTHORIZED: ModelFailure("unauthorized", LONG_COOLDOWN_SECONDS, "key"),
    HTTPStatus.PAYMENT_REQUIRED: ModelFailure("quota_exhausted", LONG_COOLDOWN_SECONDS, "key"),
    HTTPStatus.FORBIDDEN: ModelFailure("forbidden", LONG_COOLDOWN_SECONDS),
    HTTPStatus.NOT_FOUND: ModelFailure("forbidden", LONG_COOLDOWN_SECONDS),
}


@dataclass(frozen=True, slots=True)
class OpenRouterKey:
    label: str
    secret: str = field(repr=False)
    account_id: str
    daily_budget: int = FREE_TIER_DAILY_BUDGET


def _digest(value: str) -> str:
    return hashlib.blake2s(value.encode(), digest_size=8).hexdigest()


def get_configured_openrouter_keys() -> tuple[OpenRouterKey, ...]:
    primary = (settings.OPENROUTER_API_KEY or "").strip()
    secondary = (settings.OPENROUTER_API_KEY_SECONDARY or "").strip()
    labels = {secondary: "secondary", primary: "primary"}
    return tuple(
        OpenRouterKey(labels[secret], secret, _digest(secret))
        for secret in dict.fromkeys((primary, secondary))
        if secret
    )


def _spend_limit_used_up(limit: object, remaining: object) -> bool:
    """``limit=0, limit_remaining=0`` means no paid credit, and free models still work."""
    return (
        isinstance(limit, int | float)
        and isinstance(remaining, int | float)
        and limit > 0 >= remaining
    )


def _daily_budget(total_credits: object) -> int:
    paid = isinstance(total_credits, int | float) and total_credits >= PAID_TIER_CREDITS
    return DAILY_BUDGET if paid else FREE_TIER_DAILY_BUDGET


def _response_data(response: httpx.Response) -> dict[str, object]:
    data: dict[str, object] = response.raise_for_status().json()["data"]
    return data


async def _check_key(key: OpenRouterKey, log: Log) -> OpenRouterKey | None:
    """None for an unusable key. An unavailable check keeps the key, so OCR goes on."""
    headers = {"Authorization": f"Bearer {key.secret}"}
    async with httpx.AsyncClient(timeout=10.0, headers=headers) as client:
        try:
            response = await client.get(f"{BASE_URL}/key")
            if response.status_code in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
                log.error("OpenRouter %s key is invalid or unauthorized.", key.label)
                return None
            account = _response_data(response)
        except (httpx.HTTPError, ValueError, LookupError) as e:
            log.warning("OpenRouter %s key health check unavailable: %r", key.label, e)
            return key
        if _spend_limit_used_up(account.get("limit"), account.get("limit_remaining")):
            log.error("OpenRouter %s key spend limit exhausted.", key.label)
            return None
        try:
            credit = _response_data(await client.get(f"{BASE_URL}/credits")).get("total_credits")
        except (httpx.HTTPError, ValueError, LookupError) as e:
            log.warning("OpenRouter %s key credits check unavailable: %r", key.label, e)
            credit = None

    owner = account.get("creator_user_id")
    checked = replace(
        key,
        account_id=key.account_id if owner is None else _digest(str(owner)),
        daily_budget=_daily_budget(credit),
    )
    log.info("OpenRouter key health ok: %s, daily budget %d", key.label, checked.daily_budget)
    return checked


async def get_usable_openrouter_keys(log: Log) -> tuple[OpenRouterKey, ...]:
    """One key per account: a second key of the same account adds no quota."""
    usable: dict[str, OpenRouterKey] = {}
    for key in get_configured_openrouter_keys():
        checked = await _check_key(key, log)
        if checked is not None:
            usable.setdefault(checked.account_id, checked)
    return tuple(usable.values())


async def _rotate_openrouter_keys(keys: tuple[OpenRouterKey, ...]) -> tuple[OpenRouterKey, ...]:
    if len(keys) < 2:
        return keys
    name = f"openrouter:free_key_rotation:{_today()}"
    try:
        turn = int(await redis_client.incr(name))
        await redis_client.expire(name, COUNTER_TTL_SECONDS)
    except RedisError:
        return keys
    offset = (turn - 1) % len(keys)
    return keys[offset:] + keys[:offset]


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _counters(key: OpenRouterKey) -> tuple[str, str]:
    return (
        f"openrouter:free_requests:{_today()}",
        f"openrouter:free_requests:{key.account_id}:{_today()}",
    )


_reserve = redis_client.register_script("""
for i, name in ipairs(KEYS) do
    if tonumber(redis.call("GET", name) or "0") >= tonumber(ARGV[i]) then
        return 0
    end
end
for _, name in ipairs(KEYS) do
    if redis.call("INCR", name) == 1 then
        redis.call("EXPIRE", name, ARGV[3])
    end
end
return 1
""")


async def _reserve_request(key: OpenRouterKey, shared_budget: int, log: Log) -> bool:
    """Count the attempt before it is made. Without Redis, refuse it."""
    limits = [shared_budget, key.daily_budget, COUNTER_TTL_SECONDS]
    try:
        return bool(await _reserve(keys=_counters(key), args=limits))
    except RedisError:
        log.exception("OpenRouter quota guard failed via Redis; refusing request")
        return False


async def _refund_request(key: OpenRouterKey) -> None:
    """OpenRouter charges the daily quota only for served calls, so give a refused one back."""
    with suppress(RedisError):
        for name in _counters(key):
            await redis_client.decr(name)


async def get_free_requests_used_today() -> int:
    try:
        return int(await redis_client.get(f"openrouter:free_requests:{_today()}") or 0)
    except RedisError:
        return 0


def run_attempt_cap(keys: Sequence[OpenRouterKey], used_today: int, now: datetime) -> int:
    """Spread the remaining daily budget evenly over the scheduled runs left today."""
    seconds_left = DAY_SECONDS - (now.hour * 3600 + now.minute * 60 + now.second)
    runs_left = -(-seconds_left // RUN_INTERVAL_SECONDS)
    remaining = max(0, sum(key.daily_budget for key in keys) - used_today)
    return -(-remaining // runs_left)


async def _count(key: OpenRouterKey, model_id: str, outcome: str) -> None:
    hour = datetime.now(UTC).strftime("%Y-%m-%d:%H")
    name = f"openrouter:free_ocr_stats:{key.account_id}:{hour}"
    with suppress(RedisError):
        async with redis_client.pipeline(transaction=True) as pipe:
            pipe.hincrby(name, f"{model_id}:{outcome}", 1)
            pipe.expire(name, STATS_TTL_SECONDS)
            await pipe.execute()


async def _cooldown_left(*names: str) -> int:
    try:
        return max(0, *[int(await redis_client.ttl(name)) for name in names])
    except RedisError:
        return 0


async def _cool_down(seconds: int, reason: str, *names: str) -> None:
    with suppress(RedisError):
        for name in names:
            await redis_client.set(name, reason, ex=seconds)


def _rate_limit_cooldown(response: httpx.Response) -> int:
    """The provider sends either a delay or a Unix timestamp, in a header or in the body."""
    headers = response.headers
    values = [headers.get("retry-after") or headers.get("x-ratelimit-reset")]
    with suppress(ValueError, TypeError, LookupError):
        values.append(response.json()["error"]["metadata"]["ratelimit_reset"])
    for value in filter(None, values):
        with suppress(ValueError, TypeError):
            seconds = float(value)
            if seconds > DAY_SECONDS:
                seconds -= time.time()
            at_least = max(seconds, MIN_RATE_LIMIT_COOLDOWN_SECONDS)
            return int(min(at_least, MAX_RATE_LIMIT_COOLDOWN_SECONDS))
    return SHORT_COOLDOWN_SECONDS


def _http_failure(response: httpx.Response) -> ModelFailure:
    status = response.status_code
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        cooldown = _rate_limit_cooldown(response)
        return ModelFailure("rate_limited", cooldown, "model for every key", passes=True)
    if status >= HTTPStatus.INTERNAL_SERVER_ERROR:
        return _transient_failure(f"http_{status}")
    return HTTP_FAILURES.get(status, ModelFailure(f"http_{status}"))


def _transient_failure(metric: str, detail: str = "") -> ModelFailure:
    return ModelFailure(metric, SHORT_COOLDOWN_SECONDS, passes=True, detail=detail)


def _parse_vision_response(raw_content: str) -> dict[str, object]:
    """Model JSON, with or without fences; broken JSON is read field by field."""
    content = re.sub(r"^```(?:[^\n]*\n)?|```$", "", raw_content.strip()).strip()
    content = content.removeprefix("json")
    for candidate in (content, re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", content)):
        with suppress(json.JSONDecodeError):
            parsed: dict[str, object] = json.loads(candidate)
            return parsed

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
    return result


def _read_answer(body: str, model_id: str) -> Described | ModelFailure:
    bad_answer = _transient_failure("bad_response", body.strip()[:200])
    try:
        data = json.loads(body[body.index("{") :])
        if "choices" not in data:
            return bad_answer
        fields = _parse_vision_response(data["choices"][0]["message"]["content"] or "")
        if "description" in fields or "ocr_text" in fields:
            return Described(model_id, fields)
    except ValueError:
        return bad_answer
    except (LookupError, TypeError, AttributeError) as e:
        return ModelFailure("error", detail=repr(e))
    return bad_answer


async def _ask_model(
    client: httpx.AsyncClient, key: OpenRouterKey, model_id: str, image_b64: str
) -> Described | ModelFailure:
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
    try:
        response = await client.post(
            f"{BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {key.secret}"},
            json=payload,
        )
    except httpx.TimeoutException:
        return _transient_failure("timeout")
    except httpx.RequestError as e:
        return _transient_failure("request_error", type(e).__name__)
    if response.status_code in {HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.SERVICE_UNAVAILABLE}:
        await _refund_request(key)
    if not response.is_success:
        return _http_failure(response)
    return _read_answer(response.text, model_id)


async def call_openrouter_vision(
    image_b64: str,
    log: Log,
    *,
    deadline: float = inf,
    keys: tuple[OpenRouterKey, ...] | None = None,
) -> Described | TryAgain | StopBatch | MemeFailed:
    """Try the free models in order, key by key, until one answers or the deadline is near."""
    if keys is None:
        keys = await get_usable_openrouter_keys(log)
    shared_budget = sum(key.daily_budget for key in keys)
    waits: list[int] = []
    asked = 0
    stop_reason = None

    async with httpx.AsyncClient(timeout=30.0) as client:
        for key in await _rotate_openrouter_keys(keys):
            key_rest = f"openrouter:free_key_cooldown:{key.account_id}"
            if await _cooldown_left(key_rest):
                continue
            for model_id in VISION_MODELS:
                if not model_id.endswith(":free"):
                    raise ValueError(f"Refusing non-free OpenRouter model: {model_id}")
                model_rest = f"openrouter:free_model_cooldown:{key.account_id}:{model_id}"
                shared_rest = f"openrouter:free_model_cooldown:global:{model_id}"
                if wait := await _cooldown_left(model_rest, shared_rest):
                    waits.append(wait)
                    continue
                if time.monotonic() > deadline - MODEL_CALL_SECONDS:
                    break
                if not await _reserve_request(key, shared_budget, log):
                    stop_reason = "the daily budget of free requests is used"
                    break
                asked += 1
                await _count(key, model_id, "attempt")
                answer = await _ask_model(client, key, model_id, image_b64)
                if isinstance(answer, Described):
                    await _count(key, model_id, "success")
                    return answer

                log.warning("Model %s: %s %s", model_id, answer.metric, answer.detail)
                await _count(key, model_id, answer.metric)
                if answer.cooldown:
                    rests = {
                        "model": (model_rest,),
                        "model for every key": (model_rest, shared_rest),
                        "key": (key_rest,),
                    }
                    await _cool_down(answer.cooldown, answer.metric, *rests[answer.rests])
                if answer.passes:
                    waits.append(answer.cooldown)
                if answer.metric == "quota_exhausted":
                    stop_reason = "HTTP 402, the balance is likely below $0: top it up"
                if answer.rests == "key":
                    break

    if stop_reason:
        return StopBatch(stop_reason)
    if keys and (waits or not asked):
        wait = min(waits, default=0)
        if 0 < wait <= SAME_MEME_RETRY_SECONDS:
            return TryAgain(wait)
        return StopBatch(f"every free model is rate-limited or cooling down, next retry in {wait}s")
    return MemeFailed("all models failed")
