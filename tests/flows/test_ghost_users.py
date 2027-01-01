from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, insert
from tests.factories import create_user

from src.database import engine, user, user_tg
from src.flows.monitors import ghost_users


@pytest.mark.asyncio
async def test_alerts_on_ghosts_but_not_on_exempt_deep_links(monkeypatch):
    links = {
        19801: None,
        19802: "tapps_x",
        19803: sorted(ghost_users.BLOCKED_ACQUISITION_CHANNELS)[0],
    }
    created = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=10)
    async with engine.connect() as conn:
        for user_id, link in links.items():
            await create_user(conn, id=user_id)
            await conn.execute(user.update().where(user.c.id == user_id).values(created_at=created))
            await conn.execute(insert(user_tg).values(id=user_id, first_name="g", deep_link=link))
        await conn.commit()
    alert = AsyncMock()
    monkeypatch.setattr(ghost_users, "log", alert)
    try:
        await ghost_users.monitor_ghost_users.fn()
    finally:
        async with engine.connect() as conn:
            await conn.execute(delete(user).where(user.c.id.in_(links)))
            await conn.commit()
    assert "sample: #19801" in alert.await_args.args[0]
    assert "#19802" not in alert.await_args.args[0]
    assert "#19803" not in alert.await_args.args[0]
