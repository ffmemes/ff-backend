from urllib.parse import parse_qs, urlparse

import pytest

from src.tgbot.sharing import (
    build_meme_share_button,
    get_inline_share_link,
    get_inline_share_query,
    get_meme_share_link,
    get_meme_share_url,
    parse_inline_share_query,
    parse_meme_share_deep_link,
)


def test_parse_meme_share_deep_link():
    parsed = parse_meme_share_deep_link("m_10001_20002")

    assert parsed is not None
    assert parsed.sharer_user_id == 10001
    assert parsed.meme_id == 20002

    legacy_parsed = parse_meme_share_deep_link("s_10001_20002")
    assert legacy_parsed is not None
    assert legacy_parsed.sharer_user_id == 10001
    assert legacy_parsed.meme_id == 20002

    assert parse_meme_share_deep_link("m_10001_20002_extra") is None
    assert parse_meme_share_deep_link("ir_10001_20002") is None


def test_get_meme_share_url_wraps_start_deep_link():
    share_url = get_meme_share_url(10001, 20002, "en")
    parsed = urlparse(share_url)
    query = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.netloc == "t.me"
    assert parsed.path == "/share/url"
    assert query["url"] == [get_meme_share_link(10001, 20002)]
    assert query["text"] == ["Check out this meme"]
    assert "start=m_10001_20002" in query["url"][0]


def test_share_button_is_a_link_with_the_kill_switch_off(monkeypatch):
    monkeypatch.setattr("src.tgbot.sharing.settings.INLINE_SHARE_ENABLED", False)
    button = build_meme_share_button(
        meme_id=20002,
        user_id=10001,
        text="Send to a friend",
        interface_lang="en",
    )

    assert button.text == "Send to a friend"
    assert button.url.startswith("https://t.me/share/url?")
    assert button.switch_inline_query_chosen_chat is None


@pytest.mark.parametrize("meme_id", [20001, 20002])
def test_share_button_sends_every_meme_itself_by_default(meme_id):
    button = build_meme_share_button(
        meme_id=meme_id,
        user_id=10001,
        text="Send to a friend",
        interface_lang="en",
    )

    assert button.text == "Send to a friend"
    assert button.url is None
    chosen_chat = button.switch_inline_query_chosen_chat
    assert chosen_chat.query == f"m{meme_id}"
    assert chosen_chat.allow_user_chats and chosen_chat.allow_group_chats
    assert chosen_chat.allow_channel_chats


def test_inline_share_query_and_link_round_trip():
    assert parse_inline_share_query(get_inline_share_query(20001)) == 20001
    assert parse_inline_share_query(" m20001 ") == 20001
    assert parse_inline_share_query("cats") is None
    assert parse_inline_share_query("m20001x") is None
    assert parse_inline_share_query(None) is None

    link = get_inline_share_link(10001, 20001)
    deep_link = link.split("start=", 1)[1]
    assert deep_link == "s_10001_20001"
    assert parse_meme_share_deep_link(deep_link).sharer_user_id == 10001
