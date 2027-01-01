import asyncio
from typing import TypedDict

from sqlalchemy import Subquery, exists, func, select, text

from src.database import execute, fetch_all_as, fetch_one_as, treasury_trx, user
from src.tgbot.handlers.treasury.constants import TrxType

LEADERBOARD_WINDOW_DAYS = 7


class Earner(TypedDict):
    nickname: str | None
    weekly_earned: int


class Place(Earner):
    place: int


async def update_user_balance(user_id: int, amount: int) -> None:
    await execute(user.update().where(user.c.id == user_id).values(balance=amount))


async def get_user_balance(user_id: int) -> int:
    """The sum of the ledger; `user.balance` is a copy refreshed in the background."""
    ledger = select(func.sum(treasury_trx.c.amount)).where(treasury_trx.c.user_id == user_id)
    user_balance = (await execute(ledger)).scalar()
    if user_balance:
        asyncio.create_task(update_user_balance(user_id, user_balance))
    return user_balance or 0


def _ranked_earners() -> Subquery:
    window_start = func.now() - text(f"INTERVAL '{LEADERBOARD_WINDOW_DAYS} days'")
    earned = func.sum(treasury_trx.c.amount)
    place = func.row_number().over(order_by=(earned.desc(), user.c.id))
    return (
        select(user.c.id, user.c.nickname, earned.label("weekly_earned"), place.label("place"))
        .join(treasury_trx, treasury_trx.c.user_id == user.c.id)
        .where(treasury_trx.c.created_at >= window_start, treasury_trx.c.amount > 0)
        .group_by(user.c.id)
        .subquery()
    )


async def get_leaderboard() -> list[Earner]:
    ranked = _ranked_earners()
    return await fetch_all_as(select(ranked).order_by(ranked.c.place).limit(10), {}, row=Earner)


async def get_user_place_in_leaderboard(user_id: int) -> Place | None:
    ranked = _ranked_earners()
    return await fetch_one_as(select(ranked).where(ranked.c.id == user_id), {}, row=Place)


async def get_token_supply() -> int:
    return int((await execute(select(func.sum(treasury_trx.c.amount)))).scalar() or 0)


async def create_treasury_trx(
    user_id: int, trx_type: TrxType, amount: int, external_id: str
) -> None:
    trx = {"user_id": user_id, "type": trx_type, "amount": amount, "external_id": external_id}
    await execute(treasury_trx.insert().values(trx))


async def check_if_treasury_trx_exists(user_id: int, trx_type: TrxType, external_id: str) -> bool:
    paid = exists(treasury_trx).where(
        treasury_trx.c.user_id == user_id,
        treasury_trx.c.type == trx_type,
        treasury_trx.c.external_id == external_id,
    )
    return bool((await execute(paid.select())).scalar())
