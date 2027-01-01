from unittest.mock import AsyncMock

from telegram.error import NetworkError, TimedOut
from telegram.ext import ExtBot

from src.main import app, lifespan
from src.tgbot.app import setup_application


async def test_startup_survives_a_short_telegram_outage(monkeypatch):
    get_me = AsyncMock(side_effect=[NetworkError("Bad Gateway"), TimedOut(), None])
    monkeypatch.setattr(ExtBot, "get_me", get_me)
    monkeypatch.setattr("src.tgbot.telegram_retry.asyncio.sleep", AsyncMock())
    monkeypatch.setattr("src.tgbot.app.application", setup_application())

    async with lifespan(app):
        assert get_me.await_count == 3
