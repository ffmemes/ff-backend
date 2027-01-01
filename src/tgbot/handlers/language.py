from contextlib import suppress

from telegram import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
    User,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden
from telegram.ext import ContextTypes

from src import localizer
from src.recommendations.meme_queue import clear_meme_queue_for_user, generate_recommendations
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
from src.tgbot.utils import press_of

RUSSIAN_ALPHABET = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"

SUPPORTED_MEME_LANGUAGES = {
    "ru": "🇷🇺 Русский",
    "en": "🇺🇸 English",
    "uk": "🇺🇦 Українська",
    "es": "🇪🇸 Español",
}

OTHER_LANGUAGE = "other"
ONBOARDING_LANGUAGES = SUPPORTED_MEME_LANGUAGES | {OTHER_LANGUAGE: "🌍 Другой · Other"}


def _has_russian_letters(name: str) -> bool:
    return bool(set(name) & set(RUSSIAN_ALPHABET))


async def init_user_languages_from_tg_user(tg_user: User) -> None:
    """Several languages at once, for existing users left without any."""
    languages_to_add = {"ru" if tg_user.language_code in localizer.ALMOST_CIS_LANGUAGES else "en"}
    if _has_russian_letters(tg_user.full_name):
        languages_to_add.add("ru")
    if tg_user.language_code:
        languages_to_add.add(tg_user.language_code)
    await add_user_languages(tg_user.id, languages_to_add)


def _normalize_tg_lang(language_code: str | None) -> str | None:
    return language_code.lower().replace("_", "-").split("-")[0] if language_code else None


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
    lang = _normalize_tg_lang(tg_user.language_code)
    return not _has_russian_letters(tg_user.full_name) and lang not in SUPPORTED_MEME_LANGUAGES


def create_onboarding_language_keyboard() -> InlineKeyboardMarkup:
    data = ONBOARDING_LANG_CALLBACK_DATA_PATTERN
    buttons = [
        InlineKeyboardButton(label, callback_data=data.format(lang=code))
        for code, label in ONBOARDING_LANGUAGES.items()
    ]
    return InlineKeyboardMarkup.from_column(buttons)


async def _reply(update: Update, text: str, keyboard: InlineKeyboardMarkup) -> None:
    assert update.effective_chat is not None
    send = update.message.reply_text if update.message else update.effective_chat.send_message
    with suppress(Forbidden):
        await send(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)


async def _delete_pressed(query: CallbackQuery) -> None:
    with suppress(BadRequest):
        if isinstance(query.message, Message):
            await query.message.delete()


async def send_onboarding_language_picker(update: Update) -> None:
    user = update.effective_user
    lang = _normalize_tg_lang(user.language_code if user else None)
    text = localizer.t("onboarding.pick_language", lang)
    await _reply(update, text, create_onboarding_language_keyboard())


async def handle_onboarding_language_selected(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query, data, user = press_of(update)
    await query.answer()
    code = data.removeprefix("ol:")
    lang = "en" if code == OTHER_LANGUAGE else code
    if lang not in SUPPORTED_MEME_LANGUAGES:
        return
    user_id = user.id
    await set_user_languages_exclusive(user_id, [lang])
    await update_user_info_cache(user_id)
    await clear_meme_queue_for_user(user_id)
    await generate_recommendations(user_id, limit=5)
    await _delete_pressed(query)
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
    rows = [buttons[:2], buttons[2:]]
    if user_languages & SUPPORTED_MEME_LANGUAGES.keys():
        end = localizer.t("onboarding.language_settings_end_button", interface_lang)
        rows.append([InlineKeyboardButton(end, callback_data=LANG_SETTINGS_END_CALLBACK_DATA)])
    return InlineKeyboardMarkup(rows)


async def handle_language_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.effective_user is not None
    user_id = update.effective_user.id
    try:
        lang = (await get_user_info(user_id))["interface_lang"]
    except UserNotFound:
        from src.tgbot.handlers.start import handle_start  # avoid cycle

        await handle_start(update, context)
        return

    keyboard = create_language_keyboard(await get_user_languages(user_id), lang)
    text = localizer.t("onboarding.language_settings", lang)
    query = update.callback_query
    if query is None:
        await _reply(update, text, keyboard)
        return
    with suppress(Forbidden):
        await query.answer()
        with suppress(BadRequest):
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)


async def handle_language_settings_button(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    _query, data, user = press_of(update)
    user_id = user.id
    _prefix, lang, action = data.split(":")
    if action == "add":
        await add_user_languages(user_id, [lang])
    else:
        await del_user_language(user_id, lang)
    await update_user_info_cache(user_id)
    await clear_meme_queue_for_user(user_id)
    await handle_language_settings(update, context)


async def handle_language_settings_end(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query, _data, user = press_of(update)
    await query.answer()
    await _delete_pressed(query)
    user_id = user.id
    await clear_meme_queue_for_user(user_id)
    await generate_recommendations(user_id, limit=5)
    if not await get_user_reactions(user_id):
        await next_message(context.bot, user_id, prev_update=update)
