from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram import User

from src.tgbot.handlers import language
from src.tgbot.handlers.language import (
    app_language_has_no_memes,
    create_onboarding_language_keyboard,
    resolve_onboarding_auto_language,
)


def _user(**kwargs) -> User:
    defaults = dict(
        id=1,
        first_name="Alex",
        last_name="Smith",
        is_bot=False,
        language_code="en",
    )
    defaults.update(kwargs)
    return User(**defaults)


def test_cyrillic_name_auto_ru_even_if_tg_en():
    user = _user(first_name="Бот", last_name="Test", language_code="en")
    assert resolve_onboarding_auto_language(user) == "ru"


def test_tg_ru_auto_ru():
    assert resolve_onboarding_auto_language(_user(language_code="ru")) == "ru"


def test_tg_uk_auto_uk():
    assert resolve_onboarding_auto_language(_user(language_code="uk")) == "uk"


def test_tg_en_asks():
    assert resolve_onboarding_auto_language(_user(language_code="en")) is None


@pytest.mark.parametrize("code", ["fa", "hi"])
def test_language_without_memes_is_never_offered(code):
    assert resolve_onboarding_auto_language(_user(language_code=code)) is None
    assert code not in str(create_onboarding_language_keyboard().to_dict())


def test_tg_es_auto():
    assert resolve_onboarding_auto_language(_user(language_code="es")) == "es"


@pytest.mark.parametrize(
    ("user", "asked"),
    [
        (_user(language_code="uz"), True),
        (_user(language_code="uz", first_name="Алишер"), False),
        (_user(language_code="ru"), False),
    ],
)
def test_app_in_a_language_without_memes_is_asked(user, asked):
    assert app_language_has_no_memes(user) is asked


@pytest.mark.asyncio
async def test_other_language_continues_with_english_memes(monkeypatch):
    assert "ol:other" in str(create_onboarding_language_keyboard().to_dict())
    saved, sent = AsyncMock(), AsyncMock()
    monkeypatch.setattr(language, "set_user_languages_exclusive", saved)
    monkeypatch.setattr(language, "next_message", sent)
    for name in ("update_user_info_cache", "clear_meme_queue_for_user", "generate_recommendations"):
        monkeypatch.setattr(language, name, AsyncMock())
    query = SimpleNamespace(
        data="ol:other", answer=AsyncMock(), message=SimpleNamespace(delete=AsyncMock())
    )
    update = SimpleNamespace(callback_query=query, effective_user=SimpleNamespace(id=1))

    await language.handle_onboarding_language_selected(update, SimpleNamespace(bot=None))

    saved.assert_awaited_once_with(1, ["en"])
    sent.assert_awaited_once()
