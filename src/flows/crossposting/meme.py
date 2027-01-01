import random
import re
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from logging import Logger, LoggerAdapter

from prefect import flow, get_run_logger
from telegram.constants import ParseMode

from src.crossposting.constants import Channel
from src.crossposting.service import (
    get_next_meme_for_channel,
    log_meme_sent,
    log_ranker_decision,
    posted_recently,
)
from src.flows.crossposting.stats_collector import refresh_crosspost_message_stats
from src.flows.hooks import notify_telegram_on_failure
from src.storage.constants import MemeStatus
from src.storage.meme_status import set_meme_status
from src.storage.schemas import MemeData
from src.tgbot.bot import bot
from src.tgbot.constants import (
    TELEGRAM_CHANNEL_EN_CHAT_ID,
    TELEGRAM_CHANNEL_EN_LINK,
    TELEGRAM_CHANNEL_RU_CHAT_ID,
    TELEGRAM_CHANNEL_RU_LINK,
)
from src.tgbot.handlers.treasury.constants import PAYOUTS, TrxType
from src.tgbot.handlers.treasury.payments import pay_if_not_paid
from src.tgbot.handlers.upload.service import get_meme_uploader_user_id
from src.tgbot.senders.meme import send_new_message_with_meme
from src.tgbot.senders.utils import get_random_emoji

TOP_CTAS = (
    "Улетишь в космос",
    "Если засмеёшься — лайк",
    "Кликнул быстро",
    "Смело нажимай",
    "Осилишь все мемы?",
    "Запас мемов",
    "Тест на смех",
    "Не смейся, чел",
    "Гарантия ор выше гор",
    "Жиза или нет?",
    "Смешно? Покажи другу",
)
OTHER_CTAS = (
    "Мемы тут",
    "100к мемов",
    "Анлим мемес",
    "Перешли папе",
    "Не скучай",
    "Время мемов",
    "Отборные мемы",
    "Нажми сюда",
    "Покажи друзьям",
    "Угар гарантирован",
    "Смешно будет",
    "Мемов завезли",
    "Ещё смешнее",
    "Кайфуй от мемов",
    "Залетай сюда",
    "Врывайся в мемы",
    "Лютые мемы",
    "Гигачад мемес",
    "Жиза в мемах",
    "Кринжанёшь",
    "Зови друзей",
    "Кек момент",
    "Залипай сюда",
    "Нереальные мемы",
    "Кринж или рофл?",
    "Батя заценит",
    "Мемный поток",
    "Пошло поехало",
    "Слабак не нажмёт",
    "Ты не готов",
    "Это слишком смешно",
    "Ты точно выдержишь?",
    "Потрачено",
    "Пробуй не зарофлить",
    "Чел, ты это видел?",
    "Это бан",
    "Кринжанёшь жёстко",
    "Мамкин мемолог",
    "Батя будет в шоке",
    "Ты за это подпишешься",
    "Здесь решается судьба",
    "Мемы не для слабых",
    "Рискни открыть",
    "Начать смотреть мемы",
    "Смотри мемы",
    "Еще мемы",
    "Плюс настроение",
    "Смех продлевает жизнь",
    "Бери не стесняйся",
    "Загружай мозг",
    "Фулл рофл",
    "Легенда мемов",
    "Гига смех",
)
CTAS = [*TOP_CTAS] * 3 + [*OTHER_CTAS]


def _ref_link(meme: MemeData, channel: Channel) -> str:
    return f"https://t.me/ffmemesbot?start=sc_{meme.id}_{channel.value}"


def _ru_caption(meme: MemeData) -> str:
    ref_link = _ref_link(meme, Channel.TG_CHANNEL_RU)
    return f'{random.choice(CTAS)}: <a href="{ref_link}">@ffmemesbot</a>'


def _clean_caption(caption: str) -> str:
    """Drop Reddit links, @handles and one-word subreddit names."""
    lines = caption.splitlines()
    cleaned = []
    for line in lines:
        stripped = line.strip()
        if re.search(r"https?://(www\.)?(reddit\.com|redd\.it)", stripped):
            continue
        if re.match(r"^@\S+$", stripped):
            continue
        if re.match(r"^[A-Za-z0-9_]{1,30}$", stripped):
            continue
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def _en_caption(meme: MemeData) -> str:
    ref_link = _ref_link(meme, Channel.TG_CHANNEL_EN)
    referral = f'{get_random_emoji()} <i><a href="{ref_link}">Fast Food Memes</a></i>'
    caption = escape(_clean_caption(meme.caption or ""), quote=False)
    return caption + "\n\n" + referral if caption else referral


async def _safe_refresh_crosspost_stats(
    channel: Channel, meme_id: int, telegram_message_id: int, logger: Logger | LoggerAdapter[Logger]
) -> None:
    """The first snapshot right after the post; a failure must not fail the flow."""
    try:
        await refresh_crosspost_message_stats(channel.value, telegram_message_id, meme_id)
    except Exception as e:
        logger.warning(
            "Post-hook stats refresh failed channel=%s meme=%s msg=%s: %s",
            channel.value,
            meme_id,
            telegram_message_id,
            e,
            exc_info=True,
        )


@dataclass(frozen=True, slots=True)
class Target:
    channel: Channel
    name: str
    chat_id: int
    link: str
    caption: Callable[[MemeData], str]
    reward_text: str


EN = Target(
    channel=Channel.TG_CHANNEL_EN,
    name="TG Channel EN",
    chat_id=TELEGRAM_CHANNEL_EN_CHAT_ID,
    link=TELEGRAM_CHANNEL_EN_LINK,
    caption=_en_caption,
    reward_text=(
        "\n/b: +<b>{payout}</b> 🍔 because we "
        '<a href="{link}">posted your meme in our channel</a>.\n                '
    ),
)
RU = Target(
    channel=Channel.TG_CHANNEL_RU,
    name="TG Channel RU",
    chat_id=TELEGRAM_CHANNEL_RU_CHAT_ID,
    link=TELEGRAM_CHANNEL_RU_LINK,
    caption=_ru_caption,
    reward_text=(
        "\n/b: +<b>{payout}</b> 🍔 за то, что мы "
        '<a href="{link}">запостили твой мем к себе в канал</a>.\n                '
    ),
)


async def _post(target: Target) -> None:
    logger = get_run_logger()

    if await posted_recently(target.channel):
        logger.warning("%s posted <1h ago, skipping catch-up slot", target.name)
        return

    pick = await get_next_meme_for_channel(target.channel.value)
    if pick is None:
        logger.warning("No qualifying meme for %s, skipping slot", target.name)
        return
    meme = pick.meme
    logger.info("Next meme for %s: %s", target.name, meme.id)

    try:
        await log_ranker_decision(pick)
    except Exception:
        logger.exception("log_ranker_decision failed for %s", meme.id)

    meme.caption = target.caption(meme)
    msg = await send_new_message_with_meme(bot, target.chat_id, meme, reply_markup=None)
    if msg is None:
        raise RuntimeError(f"{target.name} refused meme {meme.id}")

    await log_meme_sent(
        meme.id,
        target.channel,
        telegram_message_id=msg.message_id,
        caption_text=meme.caption,
        score_version=pick.score_version,
    )
    await set_meme_status(meme.id, MemeStatus.PUBLISHED)
    await _safe_refresh_crosspost_stats(target.channel, meme.id, msg.message_id, logger)

    uploader_user_id = await get_meme_uploader_user_id(meme.id)
    if uploader_user_id:
        balance = await pay_if_not_paid(uploader_user_id, TrxType.MEME_PUBLISHED, str(meme.id))
        if balance:
            await bot.send_message(
                uploader_user_id,
                target.reward_text.format(
                    payout=PAYOUTS[TrxType.MEME_PUBLISHED],
                    link=f"{target.link}/{msg.message_id}",
                ),
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )


@flow(
    retries=2,
    retry_delay_seconds=30,
    timeout_seconds=300,
    on_failure=[notify_telegram_on_failure],
)
async def post_meme_to_tgchannelen():
    await _post(EN)


@flow(
    retries=2,
    retry_delay_seconds=30,
    timeout_seconds=300,
    on_failure=[notify_telegram_on_failure],
)
async def post_meme_to_tgchannelru():
    await _post(RU)
