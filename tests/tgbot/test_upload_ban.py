from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import delete
from telegram.constants import ChatType
from tests.factories import create_user

from src.database import engine, user
from src.tgbot.constants import UserType
from src.tgbot.handlers.upload.service import get_invites_of_upload_banned
from src.tgbot.handlers.upload.upload_meme import (
    get_upload_banned_message,
    handle_message_with_meme,
)

UPLOAD_BANNED_USER_ID = 13001


def _make_private_upload_update(user_id: int = UPLOAD_BANNED_USER_ID):
    message = SimpleNamespace(
        reply_text=AsyncMock(),
        forward_from=None,
        forward_origin=None,
        text=None,
        caption=None,
    )
    return SimpleNamespace(
        message=message,
        effective_chat=SimpleNamespace(type=ChatType.PRIVATE),
        effective_user=SimpleNamespace(id=user_id),
    )


def _make_context():
    return SimpleNamespace(bot=SimpleNamespace(id=999))


async def test_invites_are_counted_only_for_an_upload_banned_user():
    async with engine.begin() as conn:
        await create_user(conn, UPLOAD_BANNED_USER_ID, type=UserType.UPLOAD_BANNED.value)
        for invited in (1, 2):
            await create_user(
                conn, UPLOAD_BANNED_USER_ID + invited, inviter_id=UPLOAD_BANNED_USER_ID
            )
    try:
        assert await get_invites_of_upload_banned(UPLOAD_BANNED_USER_ID) == 2
        assert await get_invites_of_upload_banned(UPLOAD_BANNED_USER_ID + 1) is None
    finally:
        async with engine.begin() as conn:
            ids = range(UPLOAD_BANNED_USER_ID, UPLOAD_BANNED_USER_ID + 3)
            await conn.execute(delete(user).where(user.c.id.in_(ids)))


@pytest.mark.asyncio
async def test_upload_banned_user_gets_invite_count_message():
    update = _make_private_upload_update()
    context = _make_context()

    with (
        patch(
            "src.tgbot.handlers.upload.upload_meme.get_user_info",
            new=AsyncMock(
                return_value={
                    "type": UserType.USER.value,
                    "nmemes_sent": 100,
                    "interface_lang": "ru",
                }
            ),
        ),
        patch(
            "src.tgbot.handlers.upload.upload_meme.get_invites_of_upload_banned",
            new=AsyncMock(return_value=1),
        ),
        patch(
            "src.tgbot.handlers.upload.upload_meme.create_meme_raw_upload",
            new=AsyncMock(),
        ) as create_meme_raw_upload,
    ):
        await handle_message_with_meme(update, context)

    update.message.reply_text.assert_awaited_once_with(get_upload_banned_message(1))
    create_meme_raw_upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_upload_banned_user_can_upload_after_invite_threshold():
    update = _make_private_upload_update()
    context = _make_context()

    with (
        patch(
            "src.tgbot.handlers.upload.upload_meme.get_user_info",
            new=AsyncMock(
                return_value={
                    "type": UserType.USER.value,
                    "nmemes_sent": 100,
                    "interface_lang": "ru",
                }
            ),
        ),
        patch(
            "src.tgbot.handlers.upload.upload_meme.get_invites_of_upload_banned",
            new=AsyncMock(return_value=20),
        ),
        patch(
            "src.tgbot.handlers.upload.upload_meme.count_24h_uploaded_not_approved_memes",
            new=AsyncMock(return_value=0),
        ),
        patch(
            "src.tgbot.handlers.upload.upload_meme.create_meme_raw_upload",
            new=AsyncMock(return_value={"id": 1}),
        ) as create_meme_raw_upload,
        patch(
            "src.tgbot.handlers.upload.upload_meme.check_if_user_chat_member",
            new=AsyncMock(return_value=False),
        ),
        patch("src.tgbot.handlers.upload.upload_meme.localizer.t", return_value="join {link}"),
    ):
        await handle_message_with_meme(update, context)

    create_meme_raw_upload.assert_awaited_once_with(update.message)
