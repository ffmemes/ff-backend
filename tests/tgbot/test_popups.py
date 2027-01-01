from unittest.mock import AsyncMock

import pytest

from src.tgbot.senders import popups


@pytest.mark.asyncio
async def test_hundred_memes_achievement_popup(monkeypatch):
    monkeypatch.setattr(popups, "user_popup_already_sent", AsyncMock(return_value=False))

    # a text at meme 10 made newcomers leave
    assert not await popups.get_popup_to_send(12002, {"nmemes_sent": 10, "interface_lang": "ru"})

    popup = await popups.get_popup_to_send(12002, {"nmemes_sent": 100, "interface_lang": "ru"})

    assert popup is not None
    assert popup.id == "achievement.nmemes_sent_100"
