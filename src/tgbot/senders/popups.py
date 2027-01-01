from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode

from src import localizer
from src.redis import UserInfo
from src.tgbot.bot import bot
from src.tgbot.constants import POPUP_BUTTON_CALLBACK_DATA_PATTERN
from src.tgbot.repo.popups import create_user_popup_log, user_popup_already_sent
from src.tgbot.schemas import Popup
from src.tgbot.senders.utils import get_random_emoji

POPUPS_BY_NMEMES_SENT = {
    100: "achievement.nmemes_sent_100",
    1000: "achievement.nmemes_sent_1000",
}


async def get_popup_to_send(user_id: int, user_info: UserInfo) -> Popup | None:
    popup_id = POPUPS_BY_NMEMES_SENT.get(user_info["nmemes_sent"])
    if popup_id is None or await user_popup_already_sent(user_id, popup_id):
        return None
    button = InlineKeyboardButton(
        get_random_emoji() * 3,
        callback_data=POPUP_BUTTON_CALLBACK_DATA_PATTERN.format(popup_id=popup_id),
    )
    return Popup(
        id=popup_id,
        text=localizer.t(popup_id, user_info["interface_lang"]),
        reply_markup=InlineKeyboardMarkup.from_button(button),
    )


async def send_popup(user_id: int, popup: Popup) -> None:
    await bot.send_message(
        chat_id=user_id,
        text=popup.text,
        parse_mode=ParseMode.HTML,
        reply_markup=popup.reply_markup,
    )
    await create_user_popup_log(user_id, popup.id)
