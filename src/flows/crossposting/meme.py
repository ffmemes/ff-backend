import random
import re
from collections.abc import Callable
from dataclasses import dataclass
from html import escape

from prefect import flow, get_run_logger
from telegram.constants import ParseMode

from src.crossposting.constants import Channel
from src.crossposting.service import (
    get_next_meme_for_channel,
    log_meme_sent,
    posted_recently,
)
from src.flows.crossposting.stats_collector import snapshot_new_post
from src.flows.hooks import notify_telegram_on_failure
from src.storage.constants import MemeStatus
from src.storage.meme_status import set_meme_status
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
    "Улетишь в космос | Если засмеёшься — лайк | Кликнул быстро | Смело нажимай | "
    "Осилишь все мемы? | Запас мемов | Тест на смех | Не смейся, чел | Гарантия ор выше гор | "
    "Жиза или нет? | Смешно? Покажи другу"
)
OTHER_CTAS = (
    "Мемы тут | 100к мемов | Анлим мемес | Перешли папе | Не скучай | Время мемов | "
    "Отборные мемы | Нажми сюда | Покажи друзьям | Угар гарантирован | Смешно будет | "
    "Мемов завезли | Ещё смешнее | Кайфуй от мемов | Залетай сюда | Врывайся в мемы | "
    "Лютые мемы | Гигачад мемес | Жиза в мемах | Кринжанёшь | Зови друзей | Кек момент | "
    "Залипай сюда | Нереальные мемы | Кринж или рофл? | Батя заценит | Мемный поток | "
    "Пошло поехало | Слабак не нажмёт | Ты не готов | Это слишком смешно | Ты точно выдержишь? | "
    "Потрачено | Пробуй не зарофлить | Чел, ты это видел? | Это бан | Кринжанёшь жёстко | "
    "Мамкин мемолог | Батя будет в шоке | Ты за это подпишешься | Здесь решается судьба | "
    "Мемы не для слабых | Рискни открыть | Начать смотреть мемы | Смотри мемы | Еще мемы | "
    "Плюс настроение | Смех продлевает жизнь | Бери не стесняйся | Загружай мозг | Фулл рофл | "
    "Легенда мемов | Гига смех"
)
CTAS = TOP_CTAS.split(" | ") * 3 + OTHER_CTAS.split(" | ")
ATTRIBUTION_LINE = re.compile(
    r".*https?://(www\.)?(reddit\.com|redd\.it).*|\s*@\S+\s*|\s*[A-Za-z0-9_]{1,30}\s*"
)


def _clean_caption(caption: str) -> str:
    """Drop Reddit links, @handles and one-word subreddit names."""
    lines = caption.splitlines()
    return "\n".join(line for line in lines if not ATTRIBUTION_LINE.fullmatch(line)).strip()


def _ru_caption(_caption: str, link: str) -> str:
    return f'{random.choice(CTAS)}: <a href="{link}">@ffmemesbot</a>'


def _en_caption(caption: str, link: str) -> str:
    referral = f'{get_random_emoji()} <i><a href="{link}">Fast Food Memes</a></i>'
    return f"{escape(_clean_caption(caption), quote=False)}\n\n{referral}".lstrip()


@dataclass(frozen=True, slots=True)
class Target:
    channel: Channel
    chat_id: int
    link: str
    caption: Callable[[str, str], str]
    reward_text: str


EN = Target(
    Channel.TG_CHANNEL_EN,
    TELEGRAM_CHANNEL_EN_CHAT_ID,
    TELEGRAM_CHANNEL_EN_LINK,
    _en_caption,
    "\n/b: +<b>{payout}</b> 🍔 because we "
    '<a href="{link}">posted your meme in our channel</a>.\n                ',
)
RU = Target(
    Channel.TG_CHANNEL_RU,
    TELEGRAM_CHANNEL_RU_CHAT_ID,
    TELEGRAM_CHANNEL_RU_LINK,
    _ru_caption,
    "\n/b: +<b>{payout}</b> 🍔 за то, что мы "
    '<a href="{link}">запостили твой мем к себе в канал</a>.\n                ',
)


async def _post(target: Target) -> None:
    logger, channel = get_run_logger(), target.channel
    if await posted_recently(channel):
        logger.warning("%s: posted less than 1 h ago, skipping a late slot", channel.value)
        return
    pick = await get_next_meme_for_channel(channel.value)
    if pick is None:
        logger.warning("%s: no qualifying meme, skipping the slot", channel.value)
        return

    meme = pick.meme
    bot_link = f"https://t.me/ffmemesbot?start=sc_{meme.id}_{channel.value}"
    meme.caption = target.caption(meme.caption or "", bot_link)
    msg = await send_new_message_with_meme(bot, target.chat_id, meme)
    if msg is None:
        raise RuntimeError(f"{channel.value} refused meme {meme.id}")

    await log_meme_sent(meme.id, channel, msg.message_id, meme.caption, pick.score_version)
    await set_meme_status(meme.id, MemeStatus.PUBLISHED)
    await snapshot_new_post(channel.value, msg.message_id, meme.id)

    uploader_id = await get_meme_uploader_user_id(meme.id)
    if uploader_id and await pay_if_not_paid(uploader_id, TrxType.MEME_PUBLISHED, str(meme.id)):
        post_link = f"{target.link}/{msg.message_id}"
        await bot.send_message(
            uploader_id,
            target.reward_text.format(payout=PAYOUTS[TrxType.MEME_PUBLISHED], link=post_link),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )


@flow(
    retries=2, retry_delay_seconds=30, timeout_seconds=300, on_failure=[notify_telegram_on_failure]
)
async def post_meme_to_tgchannelen() -> None:
    await _post(EN)


@flow(
    retries=2, retry_delay_seconds=30, timeout_seconds=300, on_failure=[notify_telegram_on_failure]
)
async def post_meme_to_tgchannelru() -> None:
    await _post(RU)
