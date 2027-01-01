import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.flows.storage import describe_memes
from src.flows.storage.describe_memes_repository import QueuedMeme
from src.flows.storage.openrouter_vision import MemeFailed, StopBatch, TryAgain, run_attempt_cap


class _Log:
    def __init__(self):
        self.messages = []

    def warning(self, message, *args):
        self.messages.append(message % args if args else message)

    info = warning


def _queued(meme_id):
    return QueuedMeme(meme_id, "file-id", None, "ok")


@pytest.fixture(autouse=True)
def silent_alert(monkeypatch):
    calls = []

    async def record(described):
        calls.append(described)

    monkeypatch.setattr(describe_memes, "_alert_if_silent", record)
    return calls


@pytest.mark.asyncio
async def test_flow_completes_without_work_when_no_ocr_key_is_configured(monkeypatch):
    log = _Log()
    monkeypatch.setattr(describe_memes, "get_run_logger", lambda: log)
    monkeypatch.setattr(describe_memes, "get_configured_openrouter_keys", lambda: ())

    state = await describe_memes.describe_memes_flow.fn()

    assert "No work performed" in log.messages[0]
    assert state.name == "OCR unavailable"
    assert state.message == "no OpenRouter OCR key is configured"


@pytest.mark.asyncio
async def test_flow_completes_without_work_when_all_keys_are_unusable(monkeypatch):
    log = _Log()
    monkeypatch.setattr(describe_memes, "get_run_logger", lambda: log)
    monkeypatch.setattr(describe_memes, "get_configured_openrouter_keys", lambda: (object(),))

    async def no_usable_keys(_log):
        return ()

    monkeypatch.setattr(describe_memes, "get_usable_openrouter_keys", no_usable_keys)

    state = await describe_memes.describe_memes_flow.fn()

    assert "No work performed" in log.messages[0]
    assert state.name == "OCR unavailable"
    assert state.message == "no usable OpenRouter OCR key"


def test_run_attempt_cap_spreads_remaining_budget_over_runs_left():
    keys = (SimpleNamespace(daily_budget=900),) * 2
    midnight = datetime(2026, 10, 30, tzinfo=timezone.utc)
    noon = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)

    assert run_attempt_cap(keys, 0, midnight) == 19  # ceil(1800 / 96)
    assert run_attempt_cap(keys, 1200, noon) == 13  # ceil(600 / 48)
    assert run_attempt_cap(keys, 1800, noon) == 0


@pytest.mark.asyncio
async def test_flow_stops_when_run_attempt_cap_is_used(monkeypatch):
    log = _Log()
    used = {"n": 100}
    described = []

    async def fake_used_today():
        return used["n"]

    async def fake_describe(queued, _log, **_kwargs):
        described.append(queued.id)
        used["n"] += 2  # primary model failed, fallback succeeded
        return describe_memes.Saved()

    async def usable(_log):
        return ("key",)

    async def memes(limit):
        return [_queued(i) for i in range(limit)]

    async def no_candidates(limit):
        return []

    async def no_sleep(_s):
        return None

    monkeypatch.setattr(describe_memes, "get_run_logger", lambda: log)
    monkeypatch.setattr(describe_memes, "get_configured_openrouter_keys", lambda: ("key",))
    monkeypatch.setattr(describe_memes, "get_usable_openrouter_keys", usable)
    monkeypatch.setattr(describe_memes, "get_memes_to_describe", memes)
    monkeypatch.setattr(describe_memes, "get_crosspost_candidates_to_describe", no_candidates)
    monkeypatch.setattr(describe_memes, "get_free_requests_used_today", fake_used_today)
    monkeypatch.setattr(describe_memes, "run_attempt_cap", lambda *_a: 5)
    monkeypatch.setattr(describe_memes, "describe_single_meme", fake_describe)
    monkeypatch.setattr(describe_memes.asyncio, "sleep", no_sleep)

    await describe_memes.describe_memes_flow.fn(batch_size=18)

    assert described == [0, 1, 2]  # 6 attempts >= cap 5 after the third meme


@pytest.mark.asyncio
async def test_flow_describes_crosspost_candidates_first_within_a_third(monkeypatch):
    seen_limits = {}
    described = []

    async def candidates(limit):
        seen_limits["candidates"] = limit
        return [_queued(i) for i in (100, 7)][:limit]

    async def memes(limit):
        seen_limits["memes"] = limit
        return [_queued(i) for i in range(limit)]

    async def fake_describe(queued, _log, **_kwargs):
        described.append(queued.id)
        return describe_memes.Saved()

    async def usable(_log):
        return ("key",)

    async def zero():
        return 0

    async def no_sleep(_s):
        return None

    monkeypatch.setattr(describe_memes, "get_run_logger", _Log)
    monkeypatch.setattr(describe_memes, "get_configured_openrouter_keys", lambda: ("key",))
    monkeypatch.setattr(describe_memes, "get_usable_openrouter_keys", usable)
    monkeypatch.setattr(describe_memes, "get_crosspost_candidates_to_describe", candidates)
    monkeypatch.setattr(describe_memes, "get_memes_to_describe", memes)
    monkeypatch.setattr(describe_memes, "get_free_requests_used_today", zero)
    monkeypatch.setattr(describe_memes, "run_attempt_cap", lambda *_a: 100)
    monkeypatch.setattr(describe_memes, "describe_single_meme", fake_describe)
    monkeypatch.setattr(describe_memes.asyncio, "sleep", no_sleep)

    await describe_memes.describe_memes_flow.fn(batch_size=9)

    assert seen_limits == {"candidates": 3, "memes": 7}
    assert described == [100, 7, 0, 1, 2, 3, 4, 5, 6]  # meme 7 not described twice


@pytest.mark.asyncio
async def test_flow_retries_the_same_meme_after_a_short_rate_limit(monkeypatch, silent_alert):
    answers = [
        TryAgain(10),
        TryAgain(10),
        describe_memes.Saved(),
        StopBatch("every model rests"),
    ]
    tried = []

    async def usable(_log):
        return ("key",)

    async def memes(limit):
        return [_queued(i) for i in (1, 2, 3)]

    async def no_candidates(limit):
        return []

    async def used_today():
        return len(tried)

    async def fake_describe(queued, log, *, deadline, keys):
        tried.append(queued.id)
        return answers[len(tried) - 1]

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(describe_memes, "get_run_logger", _Log)
    monkeypatch.setattr(describe_memes, "get_configured_openrouter_keys", lambda: ("key",))
    monkeypatch.setattr(describe_memes, "get_usable_openrouter_keys", usable)
    monkeypatch.setattr(describe_memes, "get_crosspost_candidates_to_describe", no_candidates)
    monkeypatch.setattr(describe_memes, "get_memes_to_describe", memes)
    monkeypatch.setattr(describe_memes, "get_free_requests_used_today", used_today)
    monkeypatch.setattr(describe_memes, "run_attempt_cap", lambda *_a: 100)
    monkeypatch.setattr(describe_memes, "describe_single_meme", fake_describe)
    monkeypatch.setattr(describe_memes.asyncio, "sleep", no_sleep)

    await describe_memes.describe_memes_flow.fn()

    # Meme 1 is retried until it works; a long cooldown on meme 2 ends the batch.
    assert tried == [1, 1, 1, 2]
    assert silent_alert == [1]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "counted"),
    [
        (RuntimeError("boom"), "boom"),
        (MemeFailed("all models failed"), "all models failed"),
        (TryAgain(5), None),
        (StopBatch("budget"), None),
    ],
)
async def test_only_a_failed_meme_gets_a_counted_failure(monkeypatch, answer, counted):
    increment = AsyncMock()
    monkeypatch.setattr(describe_memes, "increment_describe_failures", increment)
    monkeypatch.setattr(
        describe_memes, "download_meme_content_from_tg", AsyncMock(return_value=b"image")
    )
    monkeypatch.setattr(
        describe_memes, "call_openrouter_vision", AsyncMock(side_effect=[answer, answer])
    )

    outcome = await describe_memes.describe_single_meme(_queued(1), logging.getLogger(__name__))

    assert outcome == (answer if counted is None else MemeFailed(counted))
    assert [call.args[2] for call in increment.await_args_list] == [counted] * bool(counted)
