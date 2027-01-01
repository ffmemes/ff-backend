"""Sunday post of the burger economy to the RU channel."""

from html import escape
from typing import TypedDict

from prefect import flow
from sqlalchemy import text
from telegram.constants import ParseMode

from src.database import fetch_all_as
from src.flows.hooks import notify_telegram_on_failure
from src.tgbot.bot import bot
from src.tgbot.constants import TELEGRAM_CHANNEL_RU_CHAT_ID

_TOTALS_QUERY = """
    WITH week AS (
        SELECT * FROM treasury_trx WHERE created_at > now() - interval '7 days'
    )
    SELECT
        (SELECT COALESCE(SUM(amount), 0) FROM week WHERE amount > 0) AS minted,
        (SELECT COALESCE(SUM(ABS(amount)), 0) FROM week WHERE amount < 0) AS spent,
        (SELECT COUNT(DISTINCT user_id) FROM week WHERE amount > 0) AS active_earners,
        (SELECT COALESCE(SUM(amount), 0) FROM treasury_trx) AS total_supply
"""
_TOP_EARNERS_QUERY = """
    SELECT u.nickname, SUM(trx.amount) AS earned
    FROM treasury_trx trx
    JOIN "user" u ON u.id = trx.user_id
    WHERE trx.amount > 0
      AND trx.created_at > now() - interval '7 days'
    GROUP BY u.id
    ORDER BY earned DESC, u.id
    LIMIT 5
"""


class Totals(TypedDict):
    minted: int
    spent: int
    active_earners: int
    total_supply: int


class Earner(TypedDict):
    nickname: str | None
    earned: int


def _spaced(amount: int) -> str:
    return f"{amount:,}".replace(",", " ")


def _format_report(totals: Totals, earners: list[Earner]) -> str:
    lines = [
        "🍔 <b>Бургерномика за неделю</b>",
        "",
        f"▪ Выпущено: <b>{_spaced(totals['minted'])}</b> 🍔",
        f"▪ Потрачено: <b>{_spaced(totals['spent'])}</b> 🍔",
        f"▪ Заработали бургеры: <b>{totals['active_earners']}</b> чел",
        f"▪ Всего в обороте: <b>{_spaced(totals['total_supply'])}</b> 🍔",
    ]
    if earners:
        lines += ["", "Топ-5 бургермагнатов:"]
    for medal, earner in zip(("🥇", "🥈", "🥉", "4️⃣", "5️⃣"), earners, strict=False):
        nickname = escape((earner["nickname"] or "").strip()) or "без /nickname"
        lines.append(f"{medal} {nickname}: +{earner['earned']:,} 🍔".replace(",", " "))
    lines += [
        "",
        'Как заработать бургеры: <a href="https://t.me/ffmemesbot?start=kitchen">/kitchen</a>',
    ]
    return "\n".join(lines)


@flow(
    retries=2, retry_delay_seconds=30, timeout_seconds=120, on_failure=[notify_telegram_on_failure]
)
async def post_weekly_burger_report() -> int:
    [totals] = await fetch_all_as(text(_TOTALS_QUERY), {}, row=Totals)
    earners = await fetch_all_as(text(_TOP_EARNERS_QUERY), {}, row=Earner)
    message = await bot.send_message(
        chat_id=TELEGRAM_CHANNEL_RU_CHAT_ID,
        text=_format_report(totals, earners),
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
    return message.message_id
