from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from telegram import (
    InlineQueryResultCachedGif,
    InlineQueryResultCachedPhoto,
    InlineQueryResultCachedVideo,
)

from src.tgbot.exceptions import UserNotFound
from src.tgbot.handlers import inline_share

SHARER_ID = 10001
MEME_ID = 20001


def _inline_update(query: str):
    inline_query = SimpleNamespace(
        query=query,
        chat_type="private",
        from_user=SimpleNamespace(id=SHARER_ID),
        answer=AsyncMock(),
    )
    return SimpleNamespace(inline_query=inline_query), inline_query


def _meme(meme_type: str) -> dict:
    return {"id": MEME_ID, "type": meme_type, "telegram_file_id": "file-1"}


@pytest.mark.parametrize(
    ("meme_type", "result_class"),
    [
        ("image", InlineQueryResultCachedPhoto),
        ("video", InlineQueryResultCachedVideo),
        ("animation", InlineQueryResultCachedGif),
    ],
)
def test_build_inline_share_result_sends_meme_with_more_memes_button(meme_type, result_class):
    result = inline_share.build_inline_share_result(_meme(meme_type), MEME_ID, SHARER_ID, "ru")

    assert isinstance(result, result_class)
    assert result.id == str(MEME_ID)
    assert result.caption is None
    [[button]] = result.reply_markup.inline_keyboard
    assert button.text == "Ещё мемы 🍔"
    assert button.url.endswith(f"?start=s_{SHARER_ID}_{MEME_ID}")


@pytest.mark.asyncio
async def test_inline_query_answers_one_personal_result():
    update, inline_query = _inline_update(f"m{MEME_ID}")
    with (
        patch.object(
            inline_share,
            "get_user_info",
            AsyncMock(return_value=defaultdict(lambda: None, interface_lang="en")),
        ),
        patch.object(
            inline_share, "get_shareable_meme_by_id", AsyncMock(return_value=_meme("image"))
        ) as get_meme,
        patch.object(inline_share, "log_user_deep_link", AsyncMock()) as log_link,
    ):
        await inline_share.handle_inline_share_query(update, None)

    get_meme.assert_awaited_once_with(MEME_ID)
    log_link.assert_awaited_once_with(SHARER_ID, f"pick_{SHARER_ID}_{MEME_ID}_private")
    [results] = inline_query.answer.await_args.args
    assert len(results) == 1
    assert results[0].reply_markup.inline_keyboard[0][0].text == "More memes 🍔"
    assert inline_query.answer.await_args.kwargs["is_personal"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["", "cats", "m12x"])
async def test_inline_query_ignores_other_queries(query):
    update, inline_query = _inline_update(query)
    with patch.object(inline_share, "get_shareable_meme_by_id", AsyncMock()) as get_meme:
        await inline_share.handle_inline_share_query(update, None)

    get_meme.assert_not_awaited()
    assert inline_query.answer.await_args.args == ([],)


@pytest.mark.asyncio
async def test_inline_query_from_unknown_user_gets_nothing():
    update, inline_query = _inline_update(f"m{MEME_ID}")
    with (
        patch.object(inline_share, "get_user_info", AsyncMock(side_effect=UserNotFound(SHARER_ID))),
        patch.object(inline_share, "get_shareable_meme_by_id", AsyncMock()) as get_meme,
    ):
        await inline_share.handle_inline_share_query(update, None)

    get_meme.assert_not_awaited()
    assert inline_query.answer.await_args.args == ([],)


@pytest.mark.asyncio
async def test_chosen_inline_result_logs_sent_event():
    update = SimpleNamespace(
        chosen_inline_result=SimpleNamespace(
            result_id=str(MEME_ID), from_user=SimpleNamespace(id=SHARER_ID)
        )
    )
    with patch.object(inline_share, "log_user_deep_link", AsyncMock()) as log_link:
        await inline_share.handle_inline_share_chosen(update, None)

    log_link.assert_awaited_once_with(SHARER_ID, f"sent_{SHARER_ID}_{MEME_ID}")
