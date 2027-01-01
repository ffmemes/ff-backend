from html import escape

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from src.tgbot.handlers.treasury.constants import PAYOUTS
from src.tgbot.handlers.treasury.service import (
    LEADERBOARD_WINDOW_DAYS,
    get_leaderboard,
    get_token_supply,
    get_user_balance,
    get_user_place_in_leaderboard,
)
from src.tgbot.repo.languages import get_user_languages
from src.tgbot.repo.users import update_user
from src.tgbot.senders.utils import get_random_emoji
from src.tgbot.user_info import update_user_info_cache

KITCHEN_EXPLAINER_VIDEO_FILE_ID = (
    "BAACAgIAAx0CTdXwNgABARW4aeoMX17ZaFBOoDt9-IfuFv8nPTQAAgKcAALQHFBLjxk3pwABFxAXOwQ"
)

MEDALS = ("🏆", "🥈", "🥉")

KITCHEN_RU = """
<b>🍔 Кухня</b>

Как получить бургеры:

▪ загрузить мем в бота и пройти модерацию: {meme_uploader} 🍔
▪ если принятый мем попадет в наш канал: {meme_published} 🍔
▪ кто-то нажал ссылку под мемом, которым ты поделился: {meme_shared} 🍔 раз в день
▪ новый пользователь пришел по твоей ссылке под мемом: {user_inviter} 🍔
▪ если у нового пользователя Telegram Premium: {user_inviter_premium} 🍔

▪ топ-5 загруженных мемов недели:
    🥇: {uploader_top_weekly_1} 🍔
    🥈: {uploader_top_weekly_2} 🍔
    🥉: {uploader_top_weekly_3} 🍔
    4: {uploader_top_weekly_4} 🍔
    5: {uploader_top_weekly_5} 🍔

/leaderboard /balance /lang /chat /nickname
        """

KITCHEN_EN = """
<b>🍔 Kitchen</b>

How to get more burgers:

▪ upload a meme to the bot and pass moderation: {meme_uploader} 🍔
▪ if an approved meme reaches our channel: {meme_published} 🍔
▪ someone clicks the link under a meme you shared: {meme_shared} 🍔 once per day
▪ a new user joins through your meme link: {user_inviter} 🍔
▪ if that new user has Telegram Premium: {user_inviter_premium} 🍔

▪ top 5 uploaded memes of the week:
    🥇: {uploader_top_weekly_1} 🍔
    🥈: {uploader_top_weekly_2} 🍔
    🥉: {uploader_top_weekly_3} 🍔
    4: {uploader_top_weekly_4} 🍔
    5: {uploader_top_weekly_5} 🍔

/leaderboard /balance /lang /chat /nickname
        """


def _format_burgers(amount: int | None) -> str:
    return f"{int(amount or 0):,}".replace(",", " ")


def _public_name(nickname: str | None, fallback: str) -> str:
    nickname = (nickname or "").strip()
    return escape(nickname) if nickname else fallback


async def _user_has_russian_enabled(user_id: int) -> bool:
    languages = await get_user_languages(user_id)
    return any(language and language.startswith("ru") for language in languages)


async def handle_show_balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    balance = await get_user_balance(update.effective_user.id)

    await update.message.reply_text(
        f"""
<b>Your balance</b>: {balance} 🍔

Your rank: /leaderboard
Get more 🍔: /kitchen
        """,
        parse_mode=ParseMode.HTML,
    )


async def handle_show_kitchen(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    is_ru = await _user_has_russian_enabled(update.effective_user.id)
    await update.message.reply_video(
        video=KITCHEN_EXPLAINER_VIDEO_FILE_ID,
        caption=(KITCHEN_RU if is_ru else KITCHEN_EN).format(**PAYOUTS),
        parse_mode=ParseMode.HTML,
    )


async def handle_show_leaderbaord(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    emoji = get_random_emoji()
    is_ru = await _user_has_russian_enabled(update.effective_user.id)
    leaderboard = await get_leaderboard()

    days = LEADERBOARD_WINDOW_DAYS
    title = f"Лидерборд за последние {days} дней" if is_ru else f"Leaderboard (last {days} days)"
    text = f"{emoji} {title} {emoji}\n\n"
    for i, row in enumerate(leaderboard):
        icon = MEDALS[i] if i < len(MEDALS) else "🏅"
        nick = _public_name(row["nickname"], get_random_emoji() * 3)
        text += f"{icon} - {nick} - {_format_burgers(row['weekly_earned'])} 🍔\n"

    tokens = _format_burgers(await get_token_supply())
    text += f"\nВсего в обороте: {tokens} 🍔" if is_ru else f"\nTotal supply: {tokens} 🍔"

    own = await get_user_place_in_leaderboard(update.effective_user.id)
    if own and own["nickname"]:
        you = "Ты" if is_ru else "You"
        nick = _public_name(own["nickname"], "")
        earned = _format_burgers(own["weekly_earned"])
        text += f"""

{you}:
#{own["place"]} - {nick} - {earned} 🍔

/kitchen /uploads /chat
        """
    elif own and is_ru:
        text += "\nЧтобы увидеть свое место в лидерборде, задай /nickname ⬅️\n\n"
    elif own:
        text += "\nTo see your place in the leaderboard, set your /nickname ⬅️\n\n"

    await update.message.reply_text(text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def handle_change_nickname(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if not context.args:
        await update.message.reply_text(
            """
Set your nickname that we will show in /leaderboard and other public places.
IDEA: You can use your telegram channel username to get some views 😉😘😜

To update your public nickname, use the following command:

/nickname <new_nickname>
        """
        )
        return

    nickname = context.args[0].strip()
    if len(nickname) > 32:
        await update.message.reply_text("Nickname should be less than 32 characters 🤷‍♂️")
    elif "<" in nickname or ">" in nickname:
        await update.message.reply_text("Nickname should not contain: <, > 🤷‍♂️")
    else:
        await update_user(update.effective_user.id, nickname=nickname)
        await update.message.reply_text(
            f"""
Your public nickname is now: <b>{nickname}</b>.

/leaderboard /balance /lang /chat
        """,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        await update_user_info_cache(update.effective_user.id)
