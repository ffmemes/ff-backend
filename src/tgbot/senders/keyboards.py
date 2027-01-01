import random

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src import localizer
from src.storage.constants import MemeSourceStatus
from src.tgbot.buttons import (
    select_random_inline_keyboard_button_style,
    styled_inline_keyboard_button,
)
from src.tgbot.constants import (
    MEME_BUTTON_CALLBACK_DATA_PATTERN,
    MEME_SOURCE_SET_LANG_PATTERN,
    MEME_SOURCE_SET_STATUS_PATTERN,
    SOURCE_CANDIDATE_ACTION_PATTERN,
    SOURCE_CANDIDATE_VOTE_PATTERN,
    Reaction,
)
from src.tgbot.sharing import build_meme_share_button

HEART_EMOJI = ["❤️", "♥️", "💙", "💜", "💛", "🧡", "💚", "🩵"]
SOURCE_LANGUAGES = ("ru", "uk", "en", "es", "fr", "de", "fa")


def meme_reaction_keyboard(
    meme_id: int,
    user_id: int,
    share_button_text: str,
    interface_lang: str | None,
    reaction_context: str | None = None,
) -> InlineKeyboardMarkup:
    share = build_meme_share_button(
        meme_id=meme_id,
        user_id=user_id,
        text=share_button_text,
        interface_lang=interface_lang,
        style=select_random_inline_keyboard_button_style(),
    )
    suffix = f":{reaction_context}" if reaction_context else ""
    labels = {Reaction.LIKE: random.choice(HEART_EMOJI), Reaction.DISLIKE: "⏬"}
    reactions = [
        styled_inline_keyboard_button(
            label,
            callback_data=MEME_BUTTON_CALLBACK_DATA_PATTERN.format(
                meme_id=meme_id, reaction_id=reaction.value
            )
            + suffix,
            style=select_random_inline_keyboard_button_style(),
        )
        for reaction, label in labels.items()
    ]
    return InlineKeyboardMarkup([[share], reactions])


def meme_source_language_selection_keyboard(meme_source_id: int) -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(
            lang_code,
            callback_data=MEME_SOURCE_SET_LANG_PATTERN.format(
                meme_source_id=meme_source_id, lang_code=lang_code
            ),
        )
        for lang_code in SOURCE_LANGUAGES
    ]
    return InlineKeyboardMarkup([buttons[:4], buttons[4:]])


def meme_source_change_status_keyboard(
    meme_source_id: int, current_status: str, lang: str | None
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup.from_column(
        [
            InlineKeyboardButton(
                localizer.t(f"moderator.meme_source.action.{status.value}", lang),
                callback_data=MEME_SOURCE_SET_STATUS_PATTERN.format(
                    meme_source_id=meme_source_id, status=status.value
                ),
            )
            for status in MemeSourceStatus
            if status.value != current_status
        ]
    )


def source_candidate_actions_keyboard(candidate_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup.from_row(
        [
            InlineKeyboardButton(
                label,
                callback_data=SOURCE_CANDIDATE_ACTION_PATTERN.format(
                    candidate_id=candidate_id, action=action
                ),
            )
            for label, action in (("✅ Promote", "promote"), ("🗑 Dismiss", "dismiss"))
        ]
    )


def source_candidate_vote_keyboard(
    poll_id: int, yes_count: int = 0, no_count: int = 0
) -> InlineKeyboardMarkup:
    labels = {
        Reaction.LIKE: f"✅ Добавить {yes_count}",
        Reaction.DISLIKE: f"❌ Пропустить {no_count}",
    }
    return InlineKeyboardMarkup.from_row(
        [
            InlineKeyboardButton(
                label,
                callback_data=SOURCE_CANDIDATE_VOTE_PATTERN.format(
                    poll_id=poll_id, vote=vote.value
                ),
            )
            for vote, label in labels.items()
        ]
    )
