from random import choice

from telegram import InlineKeyboardMarkup, Message, Update
from telegram.constants import ParseMode

EMOJIS = (
    "👉 🤖 🤣 🌺 🛠️ 🐝 🐌 🦋 🦧 🦔 🍭 🍿 🎭 🎲 🏴‍☠️ 🃏 💠 🩵 🔖 🗞️ 🧾 🎐 🪒 🧫 ⚗️ 🪪 📟 🖲️ "
    "🛖 🗺️ 🚤 🦼 🪈 🩰 🏊🏻‍♂️ 🤺 🪂 🥋 🛼 🥍 🪀 🫗 🦪 🧆 🫒 🪺 🦩 🦒 🫎 🪿 🧤 🧖🏻‍♂️ 🧌 🦿 🍄"
)


def get_random_emoji() -> str:
    return choice(EMOJIS.split())


async def send_or_edit(
    prev_update: Update,
    text: str,
    reply_markup: InlineKeyboardMarkup,
) -> Message:
    if prev_update.callback_query is not None:
        return await prev_update.callback_query.message.edit_text(
            text=text,
            reply_markup=reply_markup,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    return await prev_update.effective_message.reply_text(
        text=text,
        reply_markup=reply_markup,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
