"""Budget of Bot API calls per tap: every extra call makes the next meme slower."""

import asyncio
import copy
import json
from unittest.mock import AsyncMock

import pytest
from fastapi import BackgroundTasks
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.request import BaseRequest

from src.storage.constants import MemeType
from src.storage.schemas import MemeData
from src.tgbot.handlers import reaction
from src.tgbot.router import tgbot_webhook_events
from src.tgbot.senders import next_message
from src.tgbot.senders.delivery import PreparedMemeDelivery
from src.tgbot.utils import is_skip_callback

USER = {"id": 12001, "is_bot": False, "first_name": "Test"}
SHARE_BUTTON = {"text": "Share", "url": "https://t.me/share"}
MESSAGE = {
    "message_id": 5,
    "date": 0,
    "chat": {"id": 12001, "type": "private"},
    "photo": [{"file_id": "old", "file_unique_id": "old", "width": 1, "height": 1}],
    "reply_markup": {
        "inline_keyboard": [
            [SHARE_BUTTON],
            [
                {"text": "Like", "callback_data": "r:1:1"},
                {"text": "Skip", "callback_data": "r:1:2"},
            ],
        ]
    },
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


async def _tap(monkeypatch, reaction_id: int, *, webhook: bool = True, popup=None):
    """Tap a button and return (method in the webhook reply, API calls of the handler)."""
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
    monkeypatch.setattr(next_message, "get_popup_to_send", AsyncMock(return_value=popup))
    monkeypatch.setattr(next_message, "send_popup", AsyncMock(return_value=None))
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
    payload = {"update_id": 1, "callback_query": query}
    context = AsyncMock()
    context.bot = bot
    context.application.updater = None if webhook else object()

    await reaction.handle_reaction(Update.de_json(payload, bot), context)
    await asyncio.gather(*(asyncio.all_tasks() - {asyncio.current_task()}))
    if not webhook:
        return None, dict(request.calls)
    reply = await tgbot_webhook_events(copy.deepcopy(payload), BackgroundTasks())
    return reply, dict(request.calls)


def _assert_shows_next_meme(sent: dict, content: dict) -> None:
    assert content["caption"] == "<b>caption</b>"
    assert content["parse_mode"] == "HTML"
    assert "r:2:2" in json.dumps(sent["reply_markup"])


@pytest.mark.asyncio
async def test_skip_takes_one_request_and_the_webhook_reply(monkeypatch):
    reply, calls = await _tap(monkeypatch, 2)

    assert reply == {"method": "answerCallbackQuery", "callback_query_id": "1"}
    assert list(calls) == ["editMessageMedia"]
    _assert_shows_next_meme(calls["editMessageMedia"], calls["editMessageMedia"]["media"])


@pytest.mark.asyncio
async def test_like_removes_old_buttons_in_the_webhook_reply(monkeypatch):
    reply, calls = await _tap(monkeypatch, 1)

    assert reply["method"] == "editMessageReplyMarkup"
    assert reply["message_id"] == MESSAGE["message_id"]
    assert reply["reply_markup"] == {"inline_keyboard": [[SHARE_BUTTON]]}
    assert set(calls) == {"answerCallbackQuery", "sendPhoto"}
    _assert_shows_next_meme(calls["sendPhoto"], calls["sendPhoto"])


@pytest.mark.asyncio
async def test_skip_is_answered_without_a_webhook(monkeypatch):
    _, calls = await _tap(monkeypatch, 2, webhook=False)

    assert set(calls) == {"answerCallbackQuery", "editMessageMedia"}


@pytest.mark.asyncio
async def test_skip_followed_by_a_popup_removes_old_buttons(monkeypatch):
    _, calls = await _tap(monkeypatch, 2, popup=object())

    assert list(calls) == ["editMessageReplyMarkup"]
    keyboard = calls["editMessageReplyMarkup"]["reply_markup"]["inline_keyboard"]
    assert keyboard == [[SHARE_BUTTON]]


@pytest.mark.parametrize(
    ("data", "expected"),
    [("r:1:2", True), ("r:1:2:onboard", True), ("r:1:1", False), ("r:2:1:onboard", False)]
    + [("r:1:22", False), ("p:popup", False), (None, False)],
)
def test_is_skip_callback(data, expected):
    assert is_skip_callback(data) is expected
