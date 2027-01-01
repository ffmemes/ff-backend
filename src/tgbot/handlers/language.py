from contextlib import suppress

import telegram
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, User
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden
from telegram.ext import ContextTypes

from src import localizer
from src.recommendations.meme_queue import (
    clear_meme_queue_for_user,
    generate_recommendations,
)
from src.recommendations.service import get_user_reactions
from src.tgbot.constants import (
    LANG_SETTINGS_END_CALLBACK_DATA,
    ONBOARDING_LANG_CALLBACK_DATA_PATTERN,
)
from src.tgbot.exceptions import UserNotFound
from src.tgbot.repo.languages import (
    add_user_languages,
    del_user_language,
    get_user_languages,
    set_user_languages_exclusive,
)
from src.tgbot.senders.next_message import next_message
from src.tgbot.user_info import get_user_info, update_user_info_cache

RUSSIAN_ALPHABET = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"

SUPPORTED_MEME_LANGUAGES = {
    "ru": "🇷🇺 Русский",
    "en": "🇺🇸 English",
    "uk": "🇺🇦 Українська",
    "es": "🇪🇸 Español",
}

OTHER_LANGUAGE = "other"
ONBOARDING_LANGUAGES = SUPPORTED_MEME_LANGUAGES | {OTHER_LANGUAGE: "🌍 Другой · Other"}


def _has_russian_letters(name: str | None) -> bool:
    return bool(set(name or "") & set(RUSSIAN_ALPHABET))


async def init_user_languages_from_tg_user(tg_user: User):
    """Several languages at once, for existing users left without any."""
    languages_to_add = {"ru" if tg_user.language_code in localizer.ALMOST_CIS_LANGUAGES else "en"}
    if _has_russian_letters(tg_user.full_name):
        languages_to_add.add("ru")
    if tg_user.language_code:
        languages_to_add.add(tg_user.language_code)

    await add_user_languages(tg_user.id, languages_to_add)


def _normalize_tg_lang(language_code: str | None) -> str | None:
    if not language_code:
        return None
    return language_code.lower().replace("_", "-").split("-", 1)[0]


def resolve_onboarding_auto_language(tg_user: User) -> str | None:
    """The language to set without asking, or None to show the picker.
    Bare `en` is a weak signal (Telegram default, VPN), so it asks.
    """
    if _has_russian_letters(tg_user.full_name):
        return "ru"
    base = _normalize_tg_lang(tg_user.language_code)
    if base in ("uk", "es"):
        return base
    return "ru" if base in localizer.ALMOST_CIS_LANGUAGES else None


def app_language_has_no_memes(tg_user: User) -> bool:
    if _has_russian_letters(tg_user.full_name):
        return False
    return _normalize_tg_lang(tg_user.language_code) not in SUPPORTED_MEME_LANGUAGES


def create_onboarding_language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup.from_column(
        [
            InlineKeyboardButton(
                label, callback_data=ONBOARDING_LANG_CALLBACK_DATA_PATTERN.format(lang=code)
            )
            for code, label in ONBOARDING_LANGUAGES.items()
        ]
    )


async def _reply(update: telegram.Update, text: str, keyboard: InlineKeyboardMarkup) -> None:
    if update.message:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    elif update.effective_chat:
        await update.effective_chat.send_message(
            text, parse_mode=ParseMode.HTML, reply_markup=keyboard
        )


async def send_onboarding_language_picker(
    update: telegram.Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    text = localizer.t(
        "onboarding.pick_language", _normalize_tg_lang(update.effective_user.language_code)
    )
    with suppress(Forbidden):
        await _reply(update, text, create_onboarding_language_keyboard())


async def handle_onboarding_language_selected(
    update: telegram.Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    query = update.callback_query
    if query is None or not query.data:
        return

    await query.answer()
    code = query.data.removeprefix("ol:")
    lang = "en" if code == OTHER_LANGUAGE else code
    if lang not in SUPPORTED_MEME_LANGUAGES:
        return

    user_id = update.effective_user.id
    await set_user_languages_exclusive(user_id, [lang])
    await update_user_info_cache(user_id)
    await clear_meme_queue_for_user(user_id)
    await generate_recommendations(user_id, limit=5)

    with suppress(BadRequest):
        await query.message.delete()

    await next_message(context.bot, user_id, prev_update=update)


def create_language_keyboard(
    user_languages: set[str], interface_lang: str | None
) -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(f"✅ {name} ✅".upper(), callback_data=f"l:{lang}:del")
        if lang in user_languages
        else InlineKeyboardButton(name, callback_data=f"l:{lang}:add")
        for lang, name in SUPPORTED_MEME_LANGUAGES.items()
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]

    if user_languages & set(SUPPORTED_MEME_LANGUAGES):
        end_button = InlineKeyboardButton(
            localizer.t("onboarding.language_settings_end_button", interface_lang),
            callback_data=LANG_SETTINGS_END_CALLBACK_DATA,
        )
        rows.append([end_button])

    return InlineKeyboardMarkup(rows)


async def handle_language_settings(
    update: telegram.Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    user_id = update.effective_user.id
    try:
        user_info = await get_user_info(user_id)
    except UserNotFound:
        from src.tgbot.handlers.start import handle_start  # avoid cycle

        await handle_start(update, context)
        return

    keyboard = create_language_keyboard(
        await get_user_languages(user_id), user_info["interface_lang"]
    )
    text = localizer.t("onboarding.language_settings", user_info["interface_lang"])

    with suppress(Forbidden):
        if update.callback_query:
            await update.callback_query.answer()
            with suppress(BadRequest):
                await update.callback_query.edit_message_text(
                    text, parse_mode=ParseMode.HTML, reply_markup=keyboard
                )
        else:
            await _reply(update, text, keyboard)


async def handle_language_settings_button(
    update: telegram.Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    _, lang_code, action = update.callback_query.data.split(":")
    user_id = update.effective_user.id

    if action == "add":
        await add_user_languages(user_id, [lang_code])
    else:
        await del_user_language(user_id, lang_code)

    await update_user_info_cache(user_id)
    await clear_meme_queue_for_user(user_id)
    await handle_language_settings(update, context)


async def handle_language_settings_end(
    update: telegram.Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    await update.callback_query.answer()
    with suppress(BadRequest):
        await update.callback_query.message.delete()

    user_id = update.effective_user.id
    await clear_meme_queue_for_user(user_id)
    await generate_recommendations(user_id, limit=5)

    if not await get_user_reactions(user_id):
        await next_message(context.bot, user_id, prev_update=update)
