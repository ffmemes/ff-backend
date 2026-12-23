from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram.error import BadRequest

from src.tgbot.handlers import onboarding


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("languages", "meme", "from_list"),
    [
        ({"ru"}, "ok", True),
        ({"en"}, "ok", True),
        ({"uk"}, "ok", False),  # no list for this language: the normal feed
        ({"ru"}, "removed", False),
        ({"ru"}, "refused by Telegram", False),
    ],
)
async def test_newcomer_gets_one_meme_and_no_text(monkeypatch, languages, meme, from_list):
    update = SimpleNamespace(effective_user=SimpleNamespace(id=42, send_message=AsyncMock()))
    asked: list[int] = []

    async def get_meme(meme_id):
        asked.append(meme_id)
        if meme == "removed":
            return None
        return {
            "id": meme_id,
            "type": "image",
            "telegram_file_id": "file",
            "caption": None,
            "recommended_by": "share_link",
        }

    monkeypatch.setattr(onboarding, "get_user_languages", AsyncMock(return_value=languages))
    monkeypatch.setattr(onboarding, "get_shareable_meme_by_id", get_meme)
    fill_queue = AsyncMock()
    monkeypatch.setattr(onboarding, "check_queue", fill_queue)
    send = AsyncMock(side_effect=BadRequest("file") if meme == "refused by Telegram" else None)
    feed = AsyncMock()
    monkeypatch.setattr(onboarding, "send_meme_to_user", send)
    monkeypatch.setattr(onboarding, "next_message", feed)

    await onboarding.send_first_meme(update, bot=object())

    assert fill_queue.call_count == int(from_list)
    assert feed.await_count == int(not from_list)
    if from_list:
        assert asked[0] in onboarding.FIRST_MEMES[languages.pop()]
        assert send.await_args.kwargs["recommended_by"] == "first_meme"
    update.effective_user.send_message.assert_not_called()
