from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.flows.storage import describe_memes
from src.flows.storage.openrouter_vision import run_attempt_cap


class _Log:
    def __init__(self):
        self.messages = []

    def warning(self, message, *args):
        self.messages.append(message % args if args else message)

    info = warning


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
    keys = (SimpleNamespace(account_id="a", daily_budget=900),) * 2 + (
        SimpleNamespace(account_id="b", daily_budget=900),
    )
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

    async def fake_describe(meme_row, _log, **_kwargs):
        described.append(meme_row["id"])
        used["n"] += 2  # primary model failed, fallback succeeded
        return "ok"

    async def usable(_log):
        return ("key",)

    async def memes(limit):
        return [{"id": i, "ocr_result": None} for i in range(limit)]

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
        return [{"id": i, "ocr_result": None} for i in (100, 7)][:limit]

    async def memes(limit):
        seen_limits["memes"] = limit
        return [{"id": i, "ocr_result": None} for i in range(limit)]

    async def fake_describe(meme_row, _log, **_kwargs):
        described.append(meme_row["id"])
        return "ok"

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
    answers = [("rate_limited", 10.0), ("rate_limited", 10.0), "ok", ("rate_limited", 900.0)]
    tried = []

    async def usable(_log):
        return ("key",)

    async def memes(limit):
        return [{"id": i, "ocr_result": None} for i in (1, 2, 3)]

    async def no_candidates(limit):
        return []

    async def used_today():
        return len(tried)

    async def fake_describe(meme_row, log, *, deadline, keys):
        tried.append(meme_row["id"])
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
