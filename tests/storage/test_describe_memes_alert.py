import pytest

from src.flows.storage import describe_memes
from src.redis import redis_client

KEYS = ("describe_memes:alive", "describe_memes:alerted")


@pytest.mark.asyncio
async def test_silence_alert_fires_once_and_only_without_recent_success(monkeypatch):
    sent = []

    async def fake_log(text):
        sent.append(text)

    monkeypatch.setattr(describe_memes, "admin_log", fake_log)
    await redis_client.delete(*KEYS)
    try:
        await describe_memes._alert_if_silent(described=3)
        await describe_memes._alert_if_silent(described=0)
        assert sent == []

        await redis_client.delete("describe_memes:alive")
        await describe_memes._alert_if_silent(described=0)
        await describe_memes._alert_if_silent(described=0)
        assert len(sent) == 1
    finally:
        await redis_client.delete(*KEYS)
