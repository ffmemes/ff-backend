import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TypedDict

from prefect import flow, get_run_logger
from sqlalchemy import text
from telegram import InputMediaPhoto, InputMediaVideo

from src.crossposting.constants import Channel
from src.crossposting.service import log_meme_sent
from src.database import fetch_all_as
from src.flows.hooks import notify_telegram_on_failure
from src.storage.constants import MemeStatus, MemeType
from src.storage.meme_status import set_meme_status
from src.tgbot.bot import bot
from src.tgbot.constants import (
    TELEGRAM_CHANNEL_EN_CHAT_ID,
    TELEGRAM_CHANNEL_EN_LINK,
    TELEGRAM_CHANNEL_RU_CHAT_ID,
    TELEGRAM_CHANNEL_RU_LINK,
)
from src.tgbot.handlers.treasury.constants import TrxType
from src.tgbot.handlers.treasury.payments import pay_if_not_paid_with_alert
from src.tgbot.logs import log

REWARD_ALBUM_SCORE_VERSION = 0
REWARD_TRX_TYPES = (
    TrxType.UPLOADER_TOP_WEEKLY_1,
    TrxType.UPLOADER_TOP_WEEKLY_2,
    TrxType.UPLOADER_TOP_WEEKLY_3,
    TrxType.UPLOADER_TOP_WEEKLY_4,
    TrxType.UPLOADER_TOP_WEEKLY_5,
)


@dataclass(frozen=True, slots=True)
class Contest:
    channel: Channel
    language_code: str
    chat_id: int
    link: str
    channel_text: str
    user_text: str


RU = Contest(
    channel=Channel.TG_CHANNEL_RU,
    language_code="ru",
    chat_id=TELEGRAM_CHANNEL_RU_CHAT_ID,
    link=TELEGRAM_CHANNEL_RU_LINK,
    channel_text="""
🏆 <code>ТОП-5 загруженных мемов недели</code>

🥇 - {0}
🥈 - {1}
🥉 - {2}
🏅 - {3}
🏅 - {4}

📥 Загружено мемов: <b>{uploaded}</b>
👤 Пользователями: <b>{users}</b>
👁️ Просмотры: <b>{views}</b>
👍 Доля лайков: <b>{like_percent}%</b>

Перешли топ мем в бота → <a href="https://t.me/ffmemesbot?start=kitchen">выиграй до 500 🍔</a>
    """,
    user_text="""
Стата по загруженным тобой мемам:
📥 Загружено мемов: {uploaded}
👁️ Просмотры: {views}
👍 Доля лайков: {like_percent}%

Смотри топ-5 мемов недели в нашем канале: {message_link}
        """,
)
EN = Contest(
    channel=Channel.TG_CHANNEL_EN,
    language_code="en",
    chat_id=TELEGRAM_CHANNEL_EN_CHAT_ID,
    link=TELEGRAM_CHANNEL_EN_LINK,
    channel_text="""
🏆 <code>Best uploaded memes of a week</code>

🥇 - {0}
🥈 - {1}
🥉 - {2}
🏅 - {3}
🏅 - {4}

📥 uploaded memes: <b>{uploaded}</b>
👤 by users: <b>{users}</b>
👁️ views: <b>{views}</b>
👍 like %: <b>{like_percent}%</b>

Forward top meme to our bot → <a href="https://t.me/ffmemesbot?start=kitchen">win up to 500 🍔</a>
    """,
    user_text="""
Your stats for uploaded memes:
📥 Uploaded memes: {uploaded}
👁️ Views: {views}
👍 Like %: {like_percent}%

Check out top-5 uploaded memes of the week in our channel: {message_link}
        """,
)


class UploadedMeme(TypedDict):
    meme_id: int
    status: str
    type: str
    telegram_file_id: str
    author_id: int
    nickname: str | None
    nmemes_sent: int
    nlikes: int
    ndislikes: int


async def get_weekly_uploaded_memes(language_code: str) -> list[UploadedMeme]:
    query = """
        SELECT M.id AS meme_id, M.status, M.type, M.telegram_file_id,
               S.added_by AS author_id, U.nickname,
               MS.nmemes_sent, MS.nlikes, MS.ndislikes
        FROM meme M
        JOIN meme_source S ON M.meme_source_id = S.id
        JOIN meme_stats MS ON M.id = MS.meme_id
        JOIN "user" U ON U.id = S.added_by
        WHERE S.type = 'user upload'
          AND M.status IN ('ok', 'published')
          AND M.created_at >= NOW() - INTERVAL '7 days'
          AND M.language_code = :language_code
          AND MS.nmemes_sent >= 10
        ORDER BY M.id
    """
    return await fetch_all_as(text(query), {"language_code": language_code}, row=UploadedMeme)


def _input_media(meme: UploadedMeme) -> InputMediaPhoto | InputMediaVideo:
    album_type = InputMediaPhoto if meme["type"] == MemeType.IMAGE else InputMediaVideo
    return album_type(media=meme["telegram_file_id"])


def _like_percent(*memes: UploadedMeme) -> float:
    likes = sum(m["nlikes"] for m in memes)
    total = likes + sum(m["ndislikes"] for m in memes)
    return likes * 100.0 / total if total else 0


async def _reward(contest: Contest) -> None:
    logger = get_run_logger()
    memes = await get_weekly_uploaded_memes(contest.language_code)
    logger.info("Weekly contest in %s: %d memes", contest.channel, len(memes))
    if len(memes) < len(REWARD_TRX_TYPES):
        await log(f"Not enough memes to reward users: only {len(memes)}")
        return

    today = datetime.now(UTC).astimezone().strftime("%Y-%m-%d")
    top_memes = sorted(memes, key=_like_percent, reverse=True)[: len(REWARD_TRX_TYPES)]
    for trx_type, meme in zip(REWARD_TRX_TYPES, top_memes, strict=True):
        await pay_if_not_paid_with_alert(bot, meme["author_id"], trx_type, external_id=today)
        if meme["status"] != MemeStatus.PUBLISHED:
            await set_meme_status(meme["meme_id"], MemeStatus.PUBLISHED)

    channel_text = contest.channel_text.format(
        *(m["nickname"] or "???" for m in top_memes),
        uploaded=len(memes),
        users=len({m["author_id"] for m in memes}),
        views=sum(m["nmemes_sent"] for m in memes),
        like_percent=round(_like_percent(*memes)),
    )
    messages = await bot.send_media_group(
        contest.chat_id,
        [_input_media(m) for m in top_memes],
        caption=channel_text,
        parse_mode="HTML",
    )

    for meme, message in zip(top_memes, messages, strict=False):
        caption = channel_text if message is messages[0] else None
        try:
            await log_meme_sent(
                meme["meme_id"], contest.channel, message.id, caption, REWARD_ALBUM_SCORE_VERSION
            )
        except Exception:
            logger.exception("Failed to log meme_sent for %s", meme["meme_id"])

    for author_id in {m["author_id"] for m in top_memes}:
        theirs = [m for m in memes if m["author_id"] == author_id]
        user_text = contest.user_text.format(
            uploaded=len(theirs),
            views=sum(m["nmemes_sent"] for m in theirs),
            like_percent=round(_like_percent(*theirs)),
            message_link=f"{contest.link}/{messages[0].id}",
        )
        try:
            await bot.send_message(author_id, user_text)
        except Exception:
            logger.exception("Failed to send message to %s", author_id)
        await asyncio.sleep(2)


@flow(
    name="Reward RU users for weekly top uploaded memes",
    retries=1,
    retry_delay_seconds=60,
    timeout_seconds=300,
    on_failure=[notify_telegram_on_failure],
)
async def reward_ru_users_for_weekly_top_uploaded_memes():
    await _reward(RU)


@flow(
    name="Reward EN users for weekly top uploaded memes",
    retries=1,
    retry_delay_seconds=60,
    timeout_seconds=300,
    on_failure=[notify_telegram_on_failure],
)
async def reward_en_users_for_weekly_top_uploaded_memes():
    await _reward(EN)
