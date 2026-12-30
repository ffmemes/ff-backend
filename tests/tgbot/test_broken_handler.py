from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest
from telegram import Chat, Message, MessageEntity, Update, User
from telegram.ext import ApplicationBuilder, ExtBot

from src.tgbot.app import add_handlers, handle_show_user_info
from src.tgbot.handlers import broken, start
from src.tgbot.handlers.help import handle_last


def _private_message(text: str) -> Update:
    user = User(id=62517080, first_name="u", is_bot=False)
    message = Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=user.id, type=Chat.PRIVATE),
        from_user=user,
        text=text,
        entities=[MessageEntity(MessageEntity.BOT_COMMAND, 0, len(text.split()[0]))]
        if text.startswith("/")
        else [],
    )
    return Update(update_id=1, message=message)


def _routed_callback(update: Update):
    app = ApplicationBuilder().token("123:abc").build()
    add_handlers(app)
    update.message.set_bot(app.bot)
    with patch.object(ExtBot, "username", new_callable=PropertyMock, return_value="ffmemesbot"):
        for handler in app.handlers[0]:
            if handler.check_update(update) not in (None, False):
                return handler.callback
    return None


def test_unknown_command_sends_next_meme_via_start() -> None:
    assert _routed_callback(_private_message("/get_meme")) is start.handle_start


def test_plain_text_sends_next_meme_via_start() -> None:
    assert _routed_callback(_private_message("привет")) is start.handle_start


def test_username_text_keeps_its_handler() -> None:
    assert _routed_callback(_private_message("@someone")) is handle_show_user_info


def test_known_command_keeps_its_handler() -> None:
    assert _routed_callback(_private_message("/last")) is handle_last


@pytest.mark.asyncio
async def test_broken_callback_query_continues_the_feed() -> None:
    update = SimpleNamespace(
        callback_query=SimpleNamespace(data="ms:203:set_status:old-value", answer=AsyncMock()),
        effective_chat=SimpleNamespace(type=Chat.PRIVATE),
    )
    context = SimpleNamespace()

    with patch("src.tgbot.handlers.broken.handle_start", new=AsyncMock()) as handle_start:
        await broken.handle_broken_callback_query(update, context)

    update.callback_query.answer.assert_awaited_once()
    handle_start.assert_awaited_once_with(update, context)


@pytest.mark.asyncio
@pytest.mark.parametrize("known", [True, False])
async def test_username_text_from_a_regular_user_continues_the_feed(monkeypatch, known):
    from src.tgbot.exceptions import UserNotFound
    from src.tgbot.handlers.admin import user_info

    lookup = AsyncMock(return_value={"type": "user"})
    if not known:
        lookup.side_effect = UserNotFound(1)
    handle_start = AsyncMock()
    monkeypatch.setattr(user_info, "get_user_info", lookup)
    monkeypatch.setattr(user_info, "handle_start", handle_start)
    update, context = _private_message("@someone"), SimpleNamespace()

    await user_info.handle_show_user_info(update, context)

    handle_start.assert_awaited_once_with(update, context)
