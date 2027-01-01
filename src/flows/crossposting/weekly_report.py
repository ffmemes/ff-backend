"""Sunday post of the burger economy to the RU channel."""

from html import escape
from typing import TypedDict

from prefect import flow, get_run_logger
from pydantic import TypeAdapter
from sqlalchemy import text
from telegram.constants import ParseMode

from src.database import fetch_all, fetch_one
from src.flows.hooks import notify_telegram_on_failure
from src.tgbot.bot import bot
from src.tgbot.constants import TELEGRAM_CHANNEL_RU_CHAT_ID


class Earner(TypedDict):
    user_id: int
    nickname: str | None
    earned: int


class BurgerStats(TypedDict):
    minted: int
    spent: int
    active_earners: int
    total_supply: int
    top_earners: list[Earner]


_STATS = TypeAdapter(BurgerStats)


async def _get_weekly_burger_stats() -> BurgerStats:
    totals = await fetch_one(
        text(
            """
            WITH week AS (
                SELECT * FROM treasury_trx WHERE created_at > now() - interval '7 days'
            )
            SELECT
                (SELECT COALESCE(SUM(amount), 0) FROM week WHERE amount > 0) AS minted,
                (SELECT COALESCE(SUM(ABS(amount)), 0) FROM week WHERE amount < 0) AS spent,
                (SELECT COUNT(DISTINCT user_id) FROM week WHERE amount > 0) AS active_earners,
                (SELECT COALESCE(SUM(amount), 0) FROM treasury_trx) AS total_supply
        """
        )
    )
    top_earners = await fetch_all(
        text(
            """
            SELECT
                trx.user_id,
                u.nickname,
                SUM(trx.amount) as earned
            FROM treasury_trx trx
            LEFT JOIN "user" u
                ON u.id = trx.user_id
            WHERE trx.amount > 0
              AND trx.created_at > now() - interval '7 days'
            GROUP BY trx.user_id, u.nickname
            ORDER BY earned DESC, trx.user_id ASC
            LIMIT 5
        """
        )
    )
    return _STATS.validate_python({**(totals or {}), "top_earners": top_earners})


def _format_report(stats: BurgerStats) -> str:
    lines = [
        "🍔 <b>Бургерномика за неделю</b>",
        "",
        f"▪ Выпущено: <b>{stats['minted']:,}</b> 🍔".replace(",", " "),
        f"▪ Потрачено: <b>{stats['spent']:,}</b> 🍔".replace(",", " "),
        f"▪ Заработали бургеры: <b>{stats['active_earners']}</b> чел",
        f"▪ Всего в обороте: <b>{stats['total_supply']:,}</b> 🍔".replace(",", " "),
    ]

    if stats["top_earners"]:
        lines.append("")
        lines.append("Топ-5 бургермагнатов:")
        medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
        for i, earner in enumerate(stats["top_earners"]):
            earned = earner["earned"]
            nickname = (earner["nickname"] or "").strip()
            public_name = escape(nickname) if nickname else "без /nickname"
            lines.append(f"{medals[i]} {public_name}: +{earned:,} 🍔".replace(",", " "))

    lines.append("")
    lines.append(
        'Как заработать бургеры: <a href="https://t.me/ffmemesbot?start=kitchen">/kitchen</a>'
    )

    return "\n".join(lines)


@flow(
    retries=2,
    retry_delay_seconds=30,
    timeout_seconds=120,
    on_failure=[notify_telegram_on_failure],
)
async def post_weekly_burger_report() -> int:
    logger = get_run_logger()

    stats = await _get_weekly_burger_stats()
    logger.info("Weekly burger stats: minted=%s, spent=%s", stats["minted"], stats["spent"])

    msg = await bot.send_message(
        chat_id=TELEGRAM_CHANNEL_RU_CHAT_ID,
        text=_format_report(stats),
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )

    logger.info("Posted weekly burger report: msg_id=%s", msg.message_id)
    return msg.message_id
