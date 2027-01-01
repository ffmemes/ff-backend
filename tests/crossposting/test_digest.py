"""The channel digest — no DB."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.flows.crossposting import model_loop
from src.flows.crossposting.model_loop import format_digest


def test_digest_shows_yesterdays_posts_and_forwards_by_algorithm():
    now = datetime(2026, 11, 30, 6)

    def post(hours, f24, msg, version=None):
        return {
            "posted_at": now - timedelta(hours=hours),
            "f24": f24,
            "telegram_message_id": msg,
            "model_version": version,
            "score_version": 9,
            "policy": None,
            "candidate_pool_size": None,
        }

    ru = [post(200, 9, 1), post(190, 11, 2), post(30, 12, 3, 1), post(28, 7, 4)]
    health = {"last_snapshot": now - timedelta(minutes=14), "posts_24h": 5, "decisions_24h": 5}
    text = format_digest(
        [
            {
                "channel": "tgchannelru",
                "now": now,
                "posts": ru,
                **health,
                "posts_to_label": 2,
            },
            {
                "channel": "tgchannelen",
                "now": now,
                "posts": [],
                **health,
                "last_snapshot": None,
                "posts_to_label": 0,
            },
        ]
    )
    assert "<b>RU</b> · сейчас выбирает дуэль формула / источник" in text
    assert '/3">12</a> (модель v1) · <a href="https://t.me/fastfoodmemes/4">7</a> (формула)' in text
    assert "За 30 дней: формула 9.0 (n=3) · модель v1 12.0 (n=1)" in text
    assert "<b>EN</b> · сейчас выбирает дуэль формула / техно" in text
    assert text.count("⚠️") == 1 and "⚠️ снапшоты не обновляются" in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "snapshot_age_hours,posts,fallbacks,verdict,sent",
    [
        (0, 5, 0, "", 0),
        (0, 5, 1, "", 0),
        (0, 5, 2, "", 1),
        (3, 5, 0, "", 1),
        (0, 0, 0, "", 1),
        (0, 5, 0, "Дуэль: → ФИНИШ: B не лучше, закрыть", 1),
    ],
)
async def test_digest_is_sent_only_when_something_is_broken(
    monkeypatch, snapshot_age_hours, posts, fallbacks, verdict, sent
):
    now = datetime(2026, 12, 28, 6)

    async def digest(channel):
        health = {
            "last_snapshot": now - timedelta(hours=snapshot_age_hours),
            "posts_24h": posts,
            "decisions_24h": posts,
            "posts_to_label": 0,
        }
        slot = {
            "posted_at": now - timedelta(hours=30),
            "policy": model_loop.FALLBACK,
            "f24": 1,
            "telegram_message_id": 1,
            "model_version": None,
            "score_version": 2,
        }
        posts_ = [slot] * fallbacks if channel == "tgchannelen" else []
        return {"channel": channel, "now": now, "posts": posts_, **health}

    send = AsyncMock()
    monkeypatch.setattr(model_loop, "_channel_digest", digest)
    monkeypatch.setattr(model_loop, "duel_line", lambda *_: verdict or None)
    monkeypatch.setattr(model_loop, "bot", SimpleNamespace(send_message=send))
    await model_loop.send_channel_digest.fn()
    assert send.await_count == sent
