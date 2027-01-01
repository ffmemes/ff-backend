import json
import logging
import time
from datetime import UTC, datetime

import httpx
import pytest
import pytest_asyncio
from redis.exceptions import RedisError

from src.flows.storage import openrouter_vision as vision
from src.redis import redis_client

LOG = logging.getLogger(__name__)
GOOD = {"choices": [{"message": {"content": '{"ocr_text":"x","description":"y"}'}}]}
KEY = vision.OpenRouterKey("primary", "one", "acc-a", daily_budget=900)
OTHER = vision.OpenRouterKey("secondary", "two", "acc-b", daily_budget=900)
MODELS = ["first:free", "second:free"]


class _OpenRouter:
    """Answers by path; a list is consumed call by call, its last item repeats."""

    def __init__(self):
        self.answers = {}
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        secret = request.headers["authorization"].removeprefix("Bearer ")
        path = request.url.path.rsplit("/", 1)[-1]
        answer = self.answers.get((secret, path), self.answers.get(path))
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, Exception):
            raise answer
        status, body, *headers = answer
        text = body if isinstance(body, str) else json.dumps(body)
        return httpx.Response(status, text=text, headers=dict(*headers))

    @property
    def models(self):
        return [json.loads(r.content)["model"] for r in self.requests if r.method == "POST"]


@pytest.fixture
def openrouter(monkeypatch):
    fake, client = _OpenRouter(), httpx.AsyncClient
    monkeypatch.setattr(
        vision.httpx,
        "AsyncClient",
        lambda **kwargs: client(transport=httpx.MockTransport(fake), **kwargs),
    )
    monkeypatch.setattr(vision, "VISION_MODELS", MODELS)
    monkeypatch.setattr(vision.settings, "OPENROUTER_API_KEY", "one")
    monkeypatch.setattr(vision.settings, "OPENROUTER_API_KEY_SECONDARY", None)
    return fake


@pytest_asyncio.fixture(autouse=True)
async def clean_redis():
    async def clean():
        async for name in redis_client.scan_iter("openrouter:*"):
            await redis_client.delete(name)

    await clean()
    yield
    await clean()


async def _ask(*keys, **kwargs):
    return await vision.call_openrouter_vision("image", LOG, keys=keys or (KEY,), **kwargs)


async def _used(account=""):
    day = datetime.now(UTC).date().isoformat()
    return int(await redis_client.get(f"openrouter:free_requests:{account}{day}") or 0)


async def _metrics(account="acc-a"):
    hour = datetime.now(UTC).strftime("%Y-%m-%d:%H")
    return await redis_client.hgetall(f"openrouter:free_ocr_stats:{account}:{hour}")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "usable"),
    [
        ((200, {"data": {"limit": 1, "limit_remaining": 0}}), False),
        ((401, {}), False),
        ((403, {}), False),
        ((200, {"data": {"limit": None, "limit_remaining": None}}), True),
        ((200, {"data": {"limit": 0, "limit_remaining": 0}}), True),
        ((200, {"data": {"limit": 1, "limit_remaining": "not-a-number"}}), True),
        ((500, {}), True),
        ((200, "not json"), True),
        (httpx.ConnectError("unavailable"), True),
    ],
)
async def test_key_health_blocks_only_refused_or_spent_keys(openrouter, answer, usable):
    openrouter.answers = {"key": answer, "credits": (200, {"data": {}})}
    assert bool(await vision.get_usable_openrouter_keys(LOG)) is usable


def test_configured_openrouter_keys_deduplicates_identical_values(monkeypatch):
    monkeypatch.setattr(vision.settings, "OPENROUTER_API_KEY", "same-key")
    monkeypatch.setattr(vision.settings, "OPENROUTER_API_KEY_SECONDARY", "same-key")

    keys = vision.get_configured_openrouter_keys()

    assert [(key.label, key.secret) for key in keys] == [("primary", "same-key")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("credit", "budget"),
    [
        ((200, {"data": {"total_credits": None}}), 45),
        ((200, {"data": {"total_credits": 9.99}}), 45),
        ((200, {"data": {"total_credits": 10}}), 900),
        ((200, {"data": {"total_credits": 40}}), 900),
        ((500, {}), 45),
    ],
)
async def test_daily_budget_uses_documented_lifetime_credit_threshold(openrouter, credit, budget):
    openrouter.answers = {"key": (200, {"data": {}}), "credits": credit}
    (key,) = await vision.get_usable_openrouter_keys(LOG)
    assert key.daily_budget == budget


@pytest.mark.asyncio
async def test_secondary_health_survives_primary_unauthorized(openrouter, monkeypatch):
    monkeypatch.setattr(vision.settings, "OPENROUTER_API_KEY_SECONDARY", "two")
    openrouter.answers = {
        ("one", "key"): (401, {}),
        "key": (200, {"data": {"limit": 0, "limit_remaining": 0}}),
        "credits": (200, {"data": {"total_credits": 10}}),
    }

    (key,) = await vision.get_usable_openrouter_keys(LOG)

    assert (key.label, key.daily_budget) == ("secondary", 900)


@pytest.mark.asyncio
async def test_health_deduplicates_distinct_keys_for_the_same_creator_account(
    openrouter, monkeypatch
):
    monkeypatch.setattr(vision.settings, "OPENROUTER_API_KEY_SECONDARY", "two")
    openrouter.answers = {
        "key": (200, {"data": {"creator_user_id": 123}}),
        "credits": (200, {"data": {"total_credits": 10}}),
    }
    assert [key.label for key in await vision.get_usable_openrouter_keys(LOG)] == ["primary"]


@pytest.mark.asyncio
async def test_key_rotation_alternates_preferred_account():
    turns = [await vision._rotate_openrouter_keys((KEY, OTHER)) for _ in range(3)]
    assert turns == [(KEY, OTHER), (OTHER, KEY), (KEY, OTHER)]


@pytest.mark.asyncio
async def test_vision_request_disables_reasoning_and_uses_larger_token_budget(openrouter):
    openrouter.answers = {"completions": (200, GOOD)}

    result = await _ask()

    assert result == vision.Described("first:free", {"ocr_text": "x", "description": "y"})
    sent = json.loads(openrouter.requests[0].content)
    assert sent["max_tokens"] == 2000
    assert sent["reasoning"] == {"effort": "none"}
    assert await _metrics() == {"first:free:attempt": "1", "first:free:success": "1"}


@pytest.mark.asyncio
async def test_paid_model_is_refused_before_the_request(openrouter, monkeypatch):
    monkeypatch.setattr(vision, "VISION_MODELS", ["openai/gpt-paid"])
    with pytest.raises(ValueError, match="non-free"):
        await _ask()
    assert openrouter.requests == []


@pytest.mark.asyncio
async def test_used_budget_stops_the_batch_without_a_model_call(openrouter):
    openrouter.answers = {"completions": (200, GOOD)}
    small = vision.OpenRouterKey("primary", "one", "acc-a", daily_budget=1)

    assert isinstance(await _ask(small), vision.Described)
    result = await _ask(small)

    assert isinstance(result, vision.StopBatch)
    assert "daily budget" in result.reason
    assert len(openrouter.requests) == 1
    assert await _used() == await _used("acc-a:") == 1
    ttl = await redis_client.ttl(vision._counters(small)[1])
    assert 0 < ttl <= vision.COUNTER_TTL_SECONDS


@pytest.mark.asyncio
async def test_shared_counter_stops_an_account_that_has_its_own_budget_left(openrouter):
    await redis_client.set(vision._counters(KEY)[0], 900)
    assert isinstance(await _ask(), vision.StopBatch)
    assert openrouter.requests == []


@pytest.mark.asyncio
async def test_full_account_gives_way_to_the_other_one(openrouter):
    openrouter.answers = {"completions": (200, GOOD)}
    await redis_client.set(vision._counters(KEY)[1], 900)

    assert isinstance(await _ask(KEY, OTHER), vision.Described)
    assert await _used("acc-b:") == 1


@pytest.mark.asyncio
async def test_no_request_without_redis_accounting(openrouter, monkeypatch):
    async def broken(**_kwargs):
        raise RedisError("down")

    monkeypatch.setattr(vision, "_reserve", broken)
    assert isinstance(await _ask(), vision.StopBatch)
    assert openrouter.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "metric", "cooldown", "shared", "charged", "result"),
    [
        (401, "unauthorized", 0, False, 1, vision.MemeFailed),
        (402, "quota_exhausted", 0, False, 1, vision.StopBatch),
        (403, "forbidden", 21600, False, 2, vision.MemeFailed),
        (404, "forbidden", 21600, False, 2, vision.MemeFailed),
        (418, "http_418", 0, False, 2, vision.MemeFailed),
        (429, "rate_limited", 900, True, 0, vision.StopBatch),
        (500, "http_500", 900, False, 2, vision.StopBatch),
        (503, "http_503", 900, False, 0, vision.StopBatch),
    ],
)
async def test_each_http_failure_rests_the_model_or_the_key(
    openrouter, status, metric, cooldown, shared, charged, result
):
    openrouter.answers = {"completions": (status, {"error": {"message": "no"}})}

    assert isinstance(await _ask(), result)

    key_refused = status in {401, 402}
    assert openrouter.models == (MODELS[:1] if key_refused else MODELS)
    assert (await _metrics())[f"first:free:{metric}"] == "1"
    assert await _used() == await _used("acc-a:") == charged
    prefix = "openrouter:free_model_cooldown"
    model_ttl = await redis_client.ttl(f"{prefix}:acc-a:first:free")
    assert cooldown - 5 <= max(0, model_ttl) <= cooldown
    assert await redis_client.exists(f"{prefix}:global:first:free") == shared
    assert await redis_client.exists("openrouter:free_key_cooldown:acc-a") == key_refused


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("body", "metric", "result"),
    [
        ("no json here", "bad_response", vision.StopBatch),
        ('{"broken', "bad_response", vision.StopBatch),
        ({"error": "busy"}, "bad_response", vision.StopBatch),
        ({"choices": [{"message": {"content": ""}}]}, "bad_response", vision.StopBatch),
        ({"choices": [{"message": {"content": '{"a": 1}'}}]}, "bad_response", vision.StopBatch),
        ({"choices": []}, "error", vision.MemeFailed),
    ],
)
async def test_unreadable_answer_tries_the_next_model(openrouter, body, metric, result):
    openrouter.answers = {"completions": (200, body)}
    assert isinstance(await _ask(), result)
    assert openrouter.models == MODELS
    assert (await _metrics())[f"first:free:{metric}"] == "1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "metric"),
    [(httpx.ReadTimeout("slow"), "timeout"), (httpx.ConnectError("no route"), "request_error")],
)
async def test_network_error_falls_back_to_the_next_model(openrouter, error, metric):
    openrouter.answers = {"completions": [error, (200, GOOD)]}
    assert (await _ask()).model == "second:free"
    assert (await _metrics())[f"first:free:{metric}"] == "1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("headers", "body", "seconds"),
    [
        ({"retry-after": "1"}, {}, 3),
        ({"retry-after": "40"}, {}, 40),
        ({"retry-after": "9999"}, {}, 3600),
        ({"x-ratelimit-reset": "50"}, {}, 50),
        ({"retry-after": "soon"}, {"error": {"metadata": {"ratelimit_reset": 30}}}, 30),
        ({}, {"error": {"metadata": {"ratelimit_reset": time.time() + 300}}}, 300),
        ({}, {"error": {}}, 900),
        ({}, "not json", 900),
    ],
)
async def test_rate_limit_waits_as_long_as_the_provider_asks(openrouter, headers, body, seconds):
    openrouter.answers = {"completions": (429, body, headers)}

    first, second = await _ask(), await _ask()

    assert len(openrouter.requests) == 2  # the second call finds both models at rest
    for result in (first, second):
        if seconds <= 60:
            assert isinstance(result, vision.TryAgain)
            assert seconds - 3 <= result.seconds <= seconds
        else:
            assert isinstance(result, vision.StopBatch)
    ttl = await redis_client.ttl("openrouter:free_model_cooldown:global:first:free")
    assert seconds - 60 <= ttl <= seconds


@pytest.mark.asyncio
async def test_close_deadline_stops_before_the_next_model(openrouter):
    assert isinstance(await _ask(deadline=time.monotonic() + 30), vision.StopBatch)
    assert openrouter.requests == []


@pytest.mark.asyncio
async def test_call_without_keys_checks_the_configured_ones(openrouter):
    openrouter.answers = {
        "key": (200, {"data": {}}),
        "credits": (200, {"data": {"total_credits": 10}}),
        "completions": (200, GOOD),
    }
    await redis_client.set(vision._counters(KEY)[0], 899)
    assert isinstance(await vision.call_openrouter_vision("image", LOG), vision.Described)
    assert isinstance(await vision.call_openrouter_vision("image", LOG), vision.StopBatch)


def test_parse_vision_response_reads_content_tags():
    out = vision._parse_vision_response(
        '```json\n{"ocr_text": "x", "description": "d", "language": "ru", '
        '"format": "tweet_screenshot", "relatable": true, "politics_news": false}\n```'
    )
    assert out["format"] == "tweet_screenshot"
    assert out["relatable"] is True and out["politics_news"] is False


def test_parse_vision_response_regex_fallback_keeps_content_tags():
    # Truncated JSON breaks json.loads; the regex fallback must still find the tags.
    out = vision._parse_vision_response(
        '{"ocr_text": "x", "description": "d", "format": "multi_panel", '
        '"relatable": false, "politics_news": true'
    )
    assert out["format"] == "multi_panel"
    assert out["relatable"] is False and out["politics_news"] is True


def test_parse_vision_response_regex_fallback_keeps_v2_tags():
    out = vision._parse_vision_response(
        '{"ocr_text": "x", "description": "d", "addressable": true, "vulgarity": 2, '
        '"valence": "positive", "it_work": "false", "fits_ru_audience": true'
    )
    assert out["addressable"] is True and out["it_work"] is False
    assert out["vulgarity"] == 2 and out["valence"] == "positive"
    assert out["fits_ru_audience"] is True and "fits_en_audience" not in out
