import logging

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from src.database import chat_meme_reaction, execute, fetch_all
from src.tgbot.buttons import select_random_inline_keyboard_button_style

logger = logging.getLogger(__name__)

CHAT_MEME_REACTION_CALLBACK_PATTERN = r"^cmr:\d+:[12]$"


def build_meme_reaction_keyboard(
    meme_id: int, likes: int = 0, dislikes: int = 0
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup.from_row(
        [
            InlineKeyboardButton(
                f"{emoji} {count}" if count > 0 else emoji,
                callback_data=f"cmr:{meme_id}:{reaction}",
                style=select_random_inline_keyboard_button_style(),
            )
            for reaction, emoji, count in ((1, "👍", likes), (2, "👎", dislikes))
        ]
    )


async def handle_chat_meme_reaction(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """One vote per user and chat; tapping the other button changes it."""
    query = update.callback_query
    if not query or not query.data:
        return
    _, meme_id_text, reaction_text = query.data.split(":")
    meme_id, reaction = int(meme_id_text), int(reaction_text)
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id

    await execute(
        insert(chat_meme_reaction)
        .values(
            chat_id=chat_id,
            meme_id=meme_id,
            user_id=user_id,
            reaction=reaction,
        )
        .on_conflict_do_update(constraint="uq_chat_meme_reaction", set_={"reaction": reaction})
    )
    rows = await fetch_all(
        text(
            """
            SELECT reaction, count(*) AS cnt
            FROM chat_meme_reaction
            WHERE chat_id = :chat_id AND meme_id = :meme_id
            GROUP BY reaction
        """
        ),
        {"chat_id": chat_id, "meme_id": meme_id},
    )
    counts = {row["reaction"]: row["cnt"] for row in rows}

    keyboard = build_meme_reaction_keyboard(meme_id, counts.get(1, 0), counts.get(2, 0))
    try:
        await query.edit_message_reply_markup(reply_markup=keyboard)
    except BadRequest:
        pass

    await query.answer()
