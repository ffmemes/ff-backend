from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from telegram import CallbackQuery, Chat, Message, Update, User
from telegram.ext import ApplicationBuilder

from src.database import execute, fetch_all, user_action
from src.tgbot.app import add_handlers
from src.tgbot.handlers.user_action_log import describe_action, log_user_action

USER = User(id=990_555_001, first_name="u", is_bot=False)


def _message(text: str | None, chat_type: str = Chat.PRIVATE) -> Update:
    chat = Chat(id=USER.id, type=chat_type)
    message = Message(1, datetime.now(UTC), chat, from_user=USER, text=text)
    return Update(1, message=message)


def test_what_is_logged() -> None:
    assert describe_action(_message("/start s_1_2")) == ("command", "/start s_1_2")
    assert describe_action(_message("привет")) == ("message", "text")
    assert describe_action(_message(None)) == ("message", "media")
    assert describe_action(_message("привет", Chat.SUPERGROUP)) is None


@pytest.mark.asyncio
async def test_a_button_press_of_an_unknown_user_is_saved() -> None:
    press = Update(1, callback_query=CallbackQuery("1", USER, "x", data="ol:en"))
    await log_user_action(press, SimpleNamespace())
    where = user_action.c.user_id == USER.id
    rows = await fetch_all(user_action.select().where(where))
    await execute(user_action.delete().where(where))
    assert [(r["kind"], r["data"]) for r in rows] == [("button", "ol:en")]


def test_logging_never_blocks_the_real_handler() -> None:
    app = ApplicationBuilder().token("123:abc").build()
    add_handlers(app)
    (handler,) = app.handlers[-2]
    assert handler.callback is log_user_action
    assert handler.block is False
