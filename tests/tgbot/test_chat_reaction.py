from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram.constants import ReactionEmoji
from telegram.error import BadRequest

from src.tgbot.handlers.chat import chat


def _make_message(set_reaction: AsyncMock) -> SimpleNamespace:
    return SimpleNamespace(set_reaction=set_reaction)


@pytest.mark.asyncio
async def test_give_random_reaction_uses_only_supported_standard_reactions(monkeypatch):
    set_reaction = AsyncMock()
    message = _make_message(set_reaction)

    monkeypatch.setattr(chat.random, "choice", lambda reactions: reactions[0])
    monkeypatch.setattr(chat.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(chat, "MESSAGE_REACTIONS", ("👍",))

    await chat.give_random_reaction(message)

    set_reaction.assert_awaited_once_with(reaction="👍", is_big=True)


@pytest.mark.asyncio
async def test_give_random_reaction_skips_badrequest_from_telegram(monkeypatch):
    set_reaction = AsyncMock(
        side_effect=BadRequest(
            'Can\'t parse reactiontype: field "custom_emoji_id" must be a valid number'
        )
    )
    message = _make_message(set_reaction)

    monkeypatch.setattr(chat.random, "choice", lambda reactions: reactions[0])
    monkeypatch.setattr(chat.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(chat, "MESSAGE_REACTIONS", ("👍",))

    await chat.give_random_reaction(message)

    set_reaction.assert_awaited_once_with(reaction="👍", is_big=True)


def test_supported_message_reactions_are_standard_telegram_reactions():
    assert chat.MESSAGE_REACTIONS
    assert set(chat.MESSAGE_REACTIONS) <= set(ReactionEmoji)
