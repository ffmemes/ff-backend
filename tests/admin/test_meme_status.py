"""POST /admin/memes/{id}/status: one meme out of the feed and back."""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from src.admin.router import router
from src.database import engine, meme
from tests.factories import TEST_ID_START, cleanup_test_data, create_meme, create_meme_source

MEME_ID = TEST_ID_START + 7001
TOKEN = "test-admin-token-not-real"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.mark.asyncio
async def test_change_meme_status(monkeypatch):
    monkeypatch.setattr("src.admin.auth.settings.ADMIN_API_TOKEN", TOKEN)
    app = FastAPI()
    app.include_router(router)

    async with engine.connect() as conn:
        await create_meme_source(conn, id=TEST_ID_START + 7000)
        await create_meme(conn, id=MEME_ID, meme_source_id=TEST_ID_START + 7000, status="ok")
        await conn.commit()
        try:
            async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:

                async def post(status, headers=AUTH, meme_id=MEME_ID):
                    r = await client.post(
                        f"/admin/memes/{meme_id}/status",
                        json={"status": status, "reason": "a logo"},
                        headers=headers,
                    )
                    return r.status_code

                assert await post("rejected", headers={}) == 401
                assert await post("published") == 422
                assert await post("ad") == 422  # would count against the source
                assert await post("ok") == 409  # already on
                assert await post("rejected") == 200
                assert await post("rejected") == 409  # already off
                assert await conn.scalar(select(meme.c.status).where(meme.c.id == MEME_ID)) == (
                    "rejected"
                )
                assert await post("ok") == 200
                for other in ("rejected", "duplicate"):  # by a moderator, by dedup
                    await conn.execute(
                        meme.update().where(meme.c.id == MEME_ID).values(status=other)
                    )
                    await conn.commit()
                    assert await post("ok") == 409
                assert await post("rejected", meme_id=TEST_ID_START + 7999) == 409  # no such meme
        finally:
            await cleanup_test_data(conn)
