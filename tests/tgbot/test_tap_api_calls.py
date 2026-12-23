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
from src.tgbot.senders.meme import get_input_media
from src.tgbot.utils import is_skip_callback

USER = {"id": 12001, "is_bot": False, "first_name": "Test"}
SHARE_BUTTON = {"text": "Share", "url": "https://t.me/share"}
MESSAGE = {
    "message_id": 5,
    "date": 1,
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

    def __init__(self, rejected: tuple[str, ...] = ()) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.rejected = rejected

    async def initialize(self) -> None: ...

    async def shutdown(self) -> None: ...

    async def do_request(self, url, method, request_data=None, *args, **kwargs):
        endpoint = url.rsplit("/", 1)[1]
        self.calls.append((endpoint, request_data.parameters))
        if endpoint in self.rejected:
            error = {
                "ok": False,
                "error_code": 400,
                "description": "Bad Request: MESSAGE_ID_INVALID",
            }
            return 400, json.dumps(error).encode()
        result = True if endpoint in ("answerCallbackQuery", "deleteMessage") else MESSAGE
        if endpoint.startswith("send"):
            result = MESSAGE | {"message_id": 6}
        return 200, json.dumps({"ok": True, "result": result}).encode()


async def _tap(
    monkeypatch, reaction_id: int, *, webhook=True, popup=None, message=None, rejected=()
):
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

    request = RecordingRequest(rejected)
    bot = Bot("1:token", request=request)
    query = {
        "id": "1",
        "from": USER,
        "chat_instance": "1",
        "data": f"r:1:{reaction_id}",
        "message": message or MESSAGE,
    }
    payload = {"update_id": 1, "callback_query": query}
    context = AsyncMock()
    context.bot = bot
    context.application.updater = None if webhook else object()

    await reaction.handle_reaction(Update.de_json(payload, bot), context)
    await asyncio.gather(*(asyncio.all_tasks() - {asyncio.current_task()}))
    if not webhook:
        return None, request.calls
    reply = await tgbot_webhook_events(copy.deepcopy(payload), BackgroundTasks())
    return reply, request.calls


def _methods(calls: list[tuple[str, dict]]) -> list[str]:
    return sorted(method for method, _ in calls)


def _assert_shows_next_meme(sent: dict, content: dict) -> None:
    assert content["caption"] == "<b>caption</b>"
    assert content["parse_mode"] == "HTML"
    assert "r:2:2" in json.dumps(sent["reply_markup"])


@pytest.mark.asyncio
async def test_skip_takes_one_request_and_the_webhook_reply(monkeypatch):
    reply, calls = await _tap(monkeypatch, 2)

    assert reply == {"method": "answerCallbackQuery", "callback_query_id": "1"}
    [(method, sent)] = calls
    assert method == "editMessageMedia"
    _assert_shows_next_meme(sent, sent["media"])


@pytest.mark.asyncio
async def test_like_removes_old_buttons_in_the_webhook_reply(monkeypatch):
    reply, calls = await _tap(monkeypatch, 1)

    assert reply["method"] == "editMessageReplyMarkup"
    assert reply["message_id"] == MESSAGE["message_id"]
    assert reply["reply_markup"] == {"inline_keyboard": [[SHARE_BUTTON]]}
    assert _methods(calls) == ["answerCallbackQuery", "sendPhoto"]
    sent = dict(calls)["sendPhoto"]
    _assert_shows_next_meme(sent, sent)


@pytest.mark.asyncio
async def test_skip_is_answered_without_a_webhook(monkeypatch):
    _, calls = await _tap(monkeypatch, 2, webhook=False)

    assert _methods(calls) == ["answerCallbackQuery", "editMessageMedia"]


@pytest.mark.asyncio
async def test_skip_followed_by_a_popup_removes_old_buttons(monkeypatch):
    _, calls = await _tap(monkeypatch, 2, popup=object())

    [(method, sent)] = calls
    assert method == "editMessageReplyMarkup"
    assert sent["reply_markup"]["inline_keyboard"] == [[SHARE_BUTTON]]


@pytest.mark.asyncio
async def test_rejected_edit_still_delivers_the_meme(monkeypatch):
    _, calls = await _tap(monkeypatch, 2, rejected=("editMessageMedia", "editMessageReplyMarkup"))

    assert [method for method, _ in calls][:3] == ["editMessageMedia", "deleteMessage", "sendPhoto"]


OLD_MESSAGE = {"message_id": 5, "date": 0, "chat": MESSAGE["chat"]}  # Telegram sends only the id


@pytest.mark.asyncio
async def test_skip_replaces_an_old_message_by_its_id(monkeypatch):
    _, calls = await _tap(monkeypatch, 2, message=OLD_MESSAGE)

    [(method, sent)] = calls
    assert (method, sent["message_id"]) == ("editMessageMedia", 5)


@pytest.mark.asyncio
async def test_skip_on_an_old_message_that_cannot_be_edited_delivers_the_meme(monkeypatch):
    rejected = ("editMessageMedia", "deleteMessage", "editMessageReplyMarkup")
    _, calls = await _tap(monkeypatch, 2, message=OLD_MESSAGE, rejected=rejected)

    assert "sendPhoto" in _methods(calls)


@pytest.mark.asyncio
async def test_like_removes_the_buttons_of_an_old_message(monkeypatch):
    reply, calls = await _tap(monkeypatch, 1, message=OLD_MESSAGE)

    assert "method" not in reply
    assert _methods(calls) == ["answerCallbackQuery", "editMessageReplyMarkup", "sendPhoto"]
    sent = dict(calls)["editMessageReplyMarkup"]
    [[share]] = sent["reply_markup"]["inline_keyboard"]
    assert sent["message_id"] == 5 and "callback_data" not in share


@pytest.mark.asyncio
async def test_late_like_keeps_the_buttons_of_the_next_meme(monkeypatch):
    """Skip, then like before the client shows the next meme in the same message."""
    keyboard = [[{"text": "Like", "callback_data": "r:2:1"}]]
    message = MESSAGE | {"reply_markup": {"inline_keyboard": keyboard}}
    reply, _ = await _tap(monkeypatch, 1, message=message)

    assert "method" not in reply


@pytest.mark.parametrize("meme_type", [MemeType.IMAGE, MemeType.VIDEO, MemeType.ANIMATION])
def test_replacing_media_keeps_the_html_caption(meme_type):
    meme = MemeData(id=2, type=meme_type, telegram_file_id="new", caption="<b>caption</b>")

    assert get_input_media(meme).parse_mode == "HTML"


@pytest.mark.parametrize(
    ("data", "expected"),
    [("r:1:2", True), ("r:1:2:onboard", True), ("r:1:1", False), ("r:2:1:onboard", False)]
    + [("r:1:22", False), ("p:popup", False), (None, False)],
)
def test_is_skip_callback(data, expected):
    assert is_skip_callback(data) is expected
