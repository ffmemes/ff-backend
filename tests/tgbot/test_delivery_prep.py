from unittest.mock import MagicMock

from src.storage.constants import MemeType
from src.storage.schemas import MemeData
from src.tgbot.senders import delivery


def test_prepare_meme_delivery_builds_keyboard_and_caption(monkeypatch):
    meme = MemeData(
        id=42,
        type=MemeType.IMAGE,
        telegram_file_id="file-id",
        caption="hello & <b>",
        recommended_by="test",
        nlikes=7,
    )
    user_info = {"interface_lang": "en", "type": "moderator", "nmemes_sent": 10}

    monkeypatch.setattr(delivery, "get_meme_share_button_text", lambda lang: "Share")
    keyboard = MagicMock(name="keyboard")
    monkeypatch.setattr(delivery, "meme_reaction_keyboard", lambda *a, **k: keyboard)
    monkeypatch.setattr(delivery, "get_random_emoji", lambda: "⭐")
    monkeypatch.setattr(delivery, "get_meme_share_link", lambda user_id, meme_id: "link")

    prepared = delivery.prepare_meme_delivery(
        user_id=1001,
        meme=meme,
        user_info=user_info,
        reaction_context="onboard",
    )

    assert (
        prepared.caption
        == 'hello &amp; &lt;b&gt;\n\n⭐ <i><a href="link">Fast Food Memes</a></i> #42'
    )
    assert prepared.reply_markup is keyboard
