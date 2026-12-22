"""Budget of Bot API calls per tap: every extra call makes the next meme slower."""

import json
from unittest.mock import AsyncMock

import pytest
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.request import BaseRequest

from src.storage.constants import MemeType
from src.storage.schemas import MemeData
from src.tgbot.handlers import reaction
from src.tgbot.senders import next_message
from src.tgbot.senders.delivery import PreparedMemeDelivery

USER = {"id": 12001, "is_bot": False, "first_name": "Test"}
MESSAGE = {
    "message_id": 5,
    "date": 0,
    "chat": {"id": 12001, "type": "private"},
    "photo": [{"file_id": "old", "file_unique_id": "old", "width": 1, "height": 1}],
}


class RecordingRequest(BaseRequest):
    read_timeout = 1

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def initialize(self) -> None: ...

    async def shutdown(self) -> None: ...

    async def do_request(self, url, method, request_data=None, *args, **kwargs):
        endpoint = url.rsplit("/", 1)[1]
        self.calls.append((endpoint, request_data.parameters))
        result = True if endpoint == "answerCallbackQuery" else MESSAGE
        return 200, json.dumps({"ok": True, "result": result}).encode()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reaction_id", "delivery"), [(1, "sendPhoto"), (2, "editMessageMedia")], ids=["like", "skip"]
)
async def test_tap_sends_the_next_meme_in_one_call(monkeypatch, reaction_id, delivery):
    for name in (
        "maybe_send_moderator_invite",
        "update_user_last_active_at",
        "reward_user_for_daily_activity",
    ):
        monkeypatch.setattr(reaction, name, AsyncMock())
    user_info = AsyncMock(return_value={"interface_lang": "en", "nmemes_sent": 1})
    monkeypatch.setattr(reaction, "update_user_info_counters", user_info)
    monkeypatch.setattr(reaction, "update_user_meme_reaction", AsyncMock(return_value=True))
    monkeypatch.setattr(next_message, "get_user_info", user_info)
    monkeypatch.setattr(next_message, "get_popup_to_send", AsyncMock(return_value=None))
    monkeypatch.setattr(next_message, "create_user_meme_reaction", AsyncMock())
    monkeypatch.setattr(next_message.meme_queue, "check_queue", AsyncMock())
    meme = MemeData(id=2, type=MemeType.IMAGE, telegram_file_id="new", caption=None)
    monkeypatch.setattr(next_message, "get_next_meme_for_user", AsyncMock(return_value=meme))
    keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("next", callback_data="r:2:2")]])
    prepared = PreparedMemeDelivery("<b>caption</b>", keyboard, frozenset({"en"}))
    monkeypatch.setattr(next_message, "prepare_meme_delivery", AsyncMock(return_value=prepared))

    request = RecordingRequest()
    bot = Bot("1:token", request=request)
    query = {
        "id": "1",
        "from": USER,
        "chat_instance": "1",
        "data": f"r:1:{reaction_id}",
        "message": MESSAGE,
    }
    update = Update.de_json({"update_id": 1, "callback_query": query}, bot)

    context = AsyncMock()
    context.bot = bot
    await reaction.handle_reaction(update, context)

    assert [endpoint for endpoint, _ in request.calls] == ["answerCallbackQuery", delivery]
    sent = request.calls[1][1]
    content = sent["media"] if delivery == "editMessageMedia" else sent
    assert content["caption"] == "<b>caption</b>"
    assert content["parse_mode"] == "HTML"
    assert "r:2:2" in json.dumps(sent["reply_markup"])
