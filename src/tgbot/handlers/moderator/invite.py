import logging
import random

from telegram import (
    Bot,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
)
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from src.redis import UserInfo
from src.tgbot.constants import TELEGRAM_MODERATOR_CHAT_ID, UserType
from src.tgbot.repo.languages import get_user_languages
from src.tgbot.repo.users import add_user_tg_chat_membership, update_user
from src.tgbot.senders.next_message import next_message
from src.tgbot.user_info import update_user_info_cache

INVITE_VARIANTS = (
    {
        "message": (
            "🥳 Ты посмотрел {nmemes_sent_formatted} мемов! Нам очень нужна помощь модераторов "
            "в русской ленте Fast Food & Memes. Нажми кнопку ниже, чтобы получить "
            "одноразовую ссылку и присоединиться к нашему модераторскому чату."
        ),
        "button": "Хочу модерировать 🇷🇺",
    },
    {
        "message": (
            "Ты — легенда, посмотревший {nmemes_sent_formatted} мемов! 🏆 "
            "Нужна твоя помощь в модерации русского раздела Fast Food & Memes. "
            "Жми «Войти» — и добро пожаловать в команду!"
        ),
        "button": "Войти в чат",
    },
    {
        "message": (
            "Система зафиксировала: {nmemes_sent_formatted} мемов на твоём счету. 📊 "
            "Такой эксперт нужен нам в модераторах русской ленты Fast Food & Memes! "
            "Нажми на кнопку, получи секретную ссылку и залетай в нашу команду."
        ),
        "button": "Получить ссылку",
    },
    {
        "message": (
            "Ваша активность ({nmemes_sent_formatted} просмотренных мемов) говорит о вашей высокой квалификации. "
            "Приглашаем вас помочь с модерацией русскоязычной ленты сообщества Fast Food & Memes. "
            "Для присоединения к чату модераторов нажмите на кнопку ниже."
        ),
        "button": "Присоединиться к команде",
    },
    {
        "message": (
            "Эй, мы видели, сколько мемов ты прошёл — целых {nmemes_sent_formatted}! "
            "Решишься помочь с порядком в русской ленте Fast Food & Memes? "
            "Жми на кнопку, кину одноразовый инвайт в наш модераторский чат."
        ),
        "button": "Помочь",
    },
)
MODERATOR_INVITE_CALLBACK_DATA = "moderator_invite:join"
INVITE_EVERY_NMEMES = 500


async def maybe_send_moderator_invite(bot: Bot, user_id: int, user_info: UserInfo) -> None:
    nmemes_sent = int(user_info.get("nmemes_sent") or 0)
    if nmemes_sent == 0 or nmemes_sent % INVITE_EVERY_NMEMES != 0:
        return
    if user_info.get("type") in (UserType.MODERATOR, UserType.ADMIN):
        return
    if "ru" not in await get_user_languages(user_id):
        return

    variant = random.choice(INVITE_VARIANTS)
    button = InlineKeyboardButton(
        text=variant["button"], callback_data=MODERATOR_INVITE_CALLBACK_DATA
    )
    await bot.send_message(
        chat_id=user_id,
        text=variant["message"].format(
            nmemes_sent=nmemes_sent,
            nmemes_sent_formatted=f"{nmemes_sent:,}".replace(",", " "),
        ),
        reply_markup=InlineKeyboardMarkup([[button]]),
        disable_web_page_preview=True,
    )
    logging.info(
        "Sent moderator invitation to user_id=%s for milestone=%s",
        user_id,
        nmemes_sent,
    )


async def handle_moderator_invite_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    if query is None or query.data != MODERATOR_INVITE_CALLBACK_DATA:
        return

    user_id = query.from_user.id

    try:
        invite_link = await context.bot.create_chat_invite_link(
            chat_id=TELEGRAM_MODERATOR_CHAT_ID,
            creates_join_request=False,
            member_limit=1,
        )
    except TelegramError:
        logging.exception("Failed to generate moderator invite link for user_id=%s", user_id)
        await query.answer(text="Не получилось выдать ссылку, попробуй позже", show_alert=True)
        return

    if isinstance(query.message, Message) and query.message.reply_markup is not None:
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except BadRequest as exc:
            if "Message is not modified" not in exc.message:
                raise

    await context.bot.send_message(
        chat_id=user_id,
        text=(
            "Добро пожаловать в модераторскую команду! "
            f"Вот твоя одноразовая ссылка: {invite_link.invite_link}"
        ),
        disable_web_page_preview=True,
    )

    await add_user_tg_chat_membership(user_id, TELEGRAM_MODERATOR_CHAT_ID)
    await update_user(user_id, type=UserType.MODERATOR.value)
    await update_user_info_cache(user_id)

    logging.info("Promoted user_id=%s to moderator", user_id)

    await query.answer()
    await next_message(context.bot, user_id, prev_update=update)
