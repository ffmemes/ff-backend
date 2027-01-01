import pytest
from sqlalchemy import text
from tests.factories import create_user

from src.database import engine, treasury_trx, user
from src.flows.crossposting import weekly_report

TOTALS = {"minted": 5978, "spent": 23, "active_earners": 457, "total_supply": 533831}


def test_format_report_includes_public_nicknames() -> None:
    earners = [{"nickname": "Alice & Bob", "earned": 1107}, {"nickname": None, "earned": 1000}]
    report = weekly_report._format_report(TOTALS, earners)

    assert "Выпущено: <b>5 978</b> 🍔" in report
    assert "🥇 Alice &amp; Bob: +1 107 🍔" in report
    assert "🥈 без /nickname: +1 000 🍔" in report


@pytest.mark.asyncio
async def test_top_earners_come_with_their_nicknames() -> None:
    async with engine.begin() as conn:
        for user_id, amount in ((10001, 700), (10002, 900), (10003, -5)):
            await create_user(conn, id=user_id)
            named = user.update().where(user.c.id == user_id).values(nickname=f"boss_{user_id}")
            await conn.execute(named)
            await conn.execute(
                treasury_trx.insert().values(user_id=user_id, type="t", amount=amount)
            )
    try:
        earners = await weekly_report.fetch_all_as(
            text(weekly_report._TOP_EARNERS_QUERY), {}, row=weekly_report.Earner
        )
    finally:
        async with engine.begin() as conn:
            await conn.execute(user.delete().where(user.c.id.in_((10001, 10002, 10003))))
    assert earners == [
        {"nickname": "boss_10002", "earned": 900},
        {"nickname": "boss_10001", "earned": 700},
    ]
