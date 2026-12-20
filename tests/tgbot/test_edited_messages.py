"""Telegram sends a corrected message as `edited_message`; `update.message` is None then."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest
from telegram import Chat, Message, Update, User
from telegram.ext import ApplicationBuilder, ExtBot

from src.storage.constants import MemeSourceStatus, MemeSourceType
from src.tgbot.app import add_handlers
from src.tgbot.constants import TELEGRAM_FEEDBACK_CHAT_ID

USER = User(id=10001, first_name="u", is_bot=False)
PRIVATE_CHAT = Chat(id=USER.id, type=Chat.PRIVATE)
FEEDBACK_CHAT = Chat(id=TELEGRAM_FEEDBACK_CHAT_ID, type=Chat.SUPERGROUP)


async def _send_edit(text: str, chat: Chat = PRIVATE_CHAT, reply_to: str | None = None):
    """Route an edited message through the real handlers, return the bot's send_message mock."""
    now = datetime.now(UTC)
    app = ApplicationBuilder().token("123:abc").build()
    add_handlers(app)
    replied = reply_to and Message(message_id=1, date=now, chat=chat, text=reply_to)
    message = Message(
        message_id=2, date=now, chat=chat, from_user=USER, text=text, reply_to_message=replied
    )
    message.set_bot(app.bot)
    update = Update(update_id=1, edited_message=message)
    with (
        patch.object(ExtBot, "username", new_callable=PropertyMock, return_value="ffmemesbot"),
        patch.object(ExtBot, "send_message", new=AsyncMock()) as send_message,
        patch.object(ExtBot, "send_chat_action", new=AsyncMock()),
    ):
        for handler in app.handlers[0]:
            if handler.check_update(update) not in (None, False):
                await handler.callback(update, type("Context", (), {"bot": app.bot})())
                break
    return send_message


async def test_moderator_who_corrects_a_source_link_gets_the_source_card() -> None:
    source = {
        "id": 123,
        "url": "https://t.me/cozy_abomination",
        "type": MemeSourceType.TELEGRAM.value,
        "language_code": None,
        "added_by": USER.id,
        "status": MemeSourceStatus.IN_MODERATION.value,
    }
    module = "src.tgbot.handlers.moderator.meme_source"
    with (
        patch(
            f"{module}.get_moderator_user_info",
            new=AsyncMock(return_value={"type": "moderator", "interface_lang": "ru"}),
        ),
        patch(
            f"{module}.get_or_create_meme_source", new=AsyncMock(return_value=source)
        ) as get_or_create,
        patch(f"{module}.get_meme_source_stats_by_id", new=AsyncMock(return_value=None)),
    ):
        send_message = await _send_edit("https://t.me/cozy_abomination")

    assert get_or_create.await_args.kwargs["url"] == "https://t.me/cozy_abomination"
    send_message.assert_awaited_once()
    assert "https://t.me/cozy_abomination" in send_message.await_args.kwargs["text"]


@pytest.mark.parametrize(
    "edit",
    [
        {"text": "/c fixed a typo"},
        {"text": "@someone"},
        {"text": "fixed a typo", "chat": FEEDBACK_CHAT, "reply_to": "10001:5\nhello"},
    ],
    ids=["feedback", "user info", "feedback reply"],
)
async def test_other_edits_are_ignored(edit: dict) -> None:
    with patch(
        "src.tgbot.handlers.admin.user_info.get_user_info",
        new=AsyncMock(return_value={"type": "admin"}),
    ):
        send_message = await _send_edit(**edit)

    send_message.assert_not_awaited()
