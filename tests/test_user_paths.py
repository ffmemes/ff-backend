"""What users do, through the real app, Postgres and Redis. Only Telegram's answers are fake."""

import asyncio
import io
import json
import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest_asyncio
from PIL import Image
from sqlalchemy import select
from telegram.request import BaseRequest

from src.broadcasts.service import send_broadcast
from src.config import settings
from src.database import engine, meme, meme_source, treasury_trx, user, user_meme_reaction
from src.flows.broadcasts import meme as broadcast_meme
from src.main import app, lifespan
from src.redis import get_meme_queue_key, redis_client
from src.tgbot import app as tgbot_app
from src.tgbot.bot import bot
from tests.factories import (
    cleanup_test_data,
    create_meme,
    create_meme_source,
    create_meme_stats,
    create_reaction,
    create_user,
    create_user_language,
)

READER, UPLOADER, REVIEWER, BLOCKED, AWAY = 71001, 71002, 71003, 71004, 71005
FIRST_MEME = 71100
MEME_TYPES = ("image", "video", "animation")
SEND_METHOD = {"image": "sendPhoto", "video": "sendVideo", "animation": "sendAnimation"}
SENT_MEDIA = {"sendPhoto": "photo", "sendVideo": "video", "sendAnimation": "animation"}


def _jpeg() -> bytes:
    picture = io.BytesIO()
    Image.effect_noise((320, 320), 90).convert("RGB").save(picture, "JPEG")
    return picture.getvalue()


def _media(kind: str, file_id: str) -> dict | list[dict]:
    file = {"file_id": file_id, "file_unique_id": file_id, "width": 320, "height": 320}
    return [file] if kind == "photo" else file | {"duration": 1}


class FakeTelegram(BaseRequest):
    """Answers like the Bot API and remembers every call and every message it has shown."""

    read_timeout = 1

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.shown: dict[tuple[str, int], dict] = {}

    async def initialize(self) -> None: ...

    async def shutdown(self) -> None: ...

    async def do_request(self, url, method, request_data=None, *args, **kwargs):
        if "/file/" in url:
            return 200, _jpeg()
        endpoint = url.rsplit("/", 1)[1]
        params = request_data.parameters if request_data else {}
        self.calls.append((endpoint, params))
        return 200, json.dumps({"ok": True, "result": self._result(endpoint, params)}).encode()

    def _result(self, endpoint: str, params: dict) -> dict | bool:
        if endpoint == "getMe":
            return {"id": 1, "is_bot": True, "first_name": "Bot", "username": "test_bot"}
        if endpoint == "getFile":
            return {"file_id": params["file_id"], "file_unique_id": "f", "file_path": "f.jpg"}
        if endpoint == "getChatMember":
            person = {"id": params["user_id"], "is_bot": False, "first_name": "Test"}
            return {"status": "member", "user": person}
        if endpoint.startswith("send"):
            return self._show(endpoint, params)
        if endpoint.startswith("editMessage"):
            return self._edit(params)
        return True

    def _show(self, endpoint: str, params: dict) -> dict:
        chat_id = int(params["chat_id"])
        message = {
            "message_id": 1000 + len(self.calls),
            "date": int(datetime.now(UTC).timestamp()),
            "chat": {"id": chat_id, "type": "private" if chat_id > 0 else "supergroup"},
            "caption": params.get("caption"),
            "reply_markup": params.get("reply_markup"),
        }
        if kind := SENT_MEDIA.get(endpoint):
            message[kind] = _media(kind, params.get(kind) or f"stored-{message['message_id']}")
        self.shown[str(chat_id), message["message_id"]] = message
        return message

    def _edit(self, params: dict) -> dict:
        message = self.shown[str(params["chat_id"]), params["message_id"]]
        message["reply_markup"] = params.get("reply_markup")
        if new := params.get("media"):
            for old in SENT_MEDIA.values():
                message.pop(old, None)
            message[new["type"]] = _media(new["type"], new["media"])
        return message

    def sent_to(self, chat_id: int | str) -> list[tuple[str, dict]]:
        to_chat = [call for call in self.calls if str(call[1].get("chat_id")) == str(chat_id)]
        return [call for call in to_chat if call[0].startswith("send")]

    def last_message(self, chat_id: int | str, text_of_button: str) -> tuple[dict, str]:
        """The newest message in the chat with such a button, and the data behind the button."""
        for (chat, _), message in reversed(self.shown.items()):
            rows = (message.get("reply_markup") or {}).get("inline_keyboard", [])
            for button in (button for row in rows for button in row):
                data = button.get("callback_data", "")
                if chat == str(chat_id) and text_of_button in data:
                    return message, data
        raise AssertionError(f"No button {text_of_button} in chat {chat_id}")


class Person:
    def __init__(self, telegram: FakeTelegram, client: httpx.AsyncClient, user_id: int) -> None:
        self.telegram, self.client, self.id = telegram, client, user_id
        self.profile = {"id": user_id, "is_bot": False, "first_name": "T", "language_code": "ru"}

    async def _update(self, **update: dict) -> None:
        update_id = len(self.telegram.calls) + 1
        response = await self.client.post("/tgbot/webhook", json={"update_id": update_id, **update})
        assert response.status_code == 200
        await asyncio.gather(*(asyncio.all_tasks() - {asyncio.current_task()}))

    async def send(self, **content: object) -> None:
        chat = {"id": self.id, "type": "private", "first_name": "T"}
        now = int(datetime.now(UTC).timestamp())
        message = {"message_id": 1, "date": now, "chat": chat, "from": self.profile, **content}
        await self._update(message=message)

    async def start(self, deep_link: str = "") -> None:
        command = {"type": "bot_command", "offset": 0, "length": 6}
        await self.send(text=f"/start {deep_link}".strip(), entities=[command])

    async def tap(self, button: str, chat_id: int | str | None = None) -> None:
        message, data = self.telegram.last_message(chat_id or self.id, button)
        query = {"id": "1", "from": self.profile, "chat_instance": "1", "data": data}
        await self._update(callback_query=query | {"message": message})


@pytest_asyncio.fixture
async def conn():
    async with engine.connect() as connection:
        await cleanup_test_data(connection)
        yield connection
        await connection.rollback()
        uploads = select(meme_source.c.id).where(meme_source.c.added_by == UPLOADER)
        await connection.execute(meme.delete().where(meme.c.meme_source_id.in_(uploads)))
        await connection.execute(meme_source.delete().where(meme_source.c.added_by == UPLOADER))
        await cleanup_test_data(connection)
    await redis_client.flushdb()


@pytest_asyncio.fixture
async def telegram(monkeypatch, conn):
    fake, sleep = FakeTelegram(), asyncio.sleep
    for client in (tgbot_app.application.bot, bot):
        monkeypatch.setattr(client, "_request", (fake, fake))
    monkeypatch.setattr(tgbot_app.application.bot, "_rate_limiter", None)
    monkeypatch.setattr(asyncio, "sleep", lambda _seconds: sleep(0))
    monkeypatch.setattr(broadcast_meme, "get_run_logger", logging.getLogger)
    await redis_client.flushdb()
    async with lifespan(app):
        yield fake


@pytest_asyncio.fixture
async def person(telegram):
    headers = {"X-Telegram-Bot-Api-Secret-Token": settings.TELEGRAM_BOT_WEBHOOK_SECRET}
    transport = httpx.ASGITransport(app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers=headers
    ) as client:
        yield lambda user_id: Person(telegram, client, user_id)


async def _add_memes(conn, count: int) -> dict[str, str]:
    """Returns the type of each meme by its file."""
    types = {}
    for meme_id in range(FIRST_MEME, FIRST_MEME + count):
        meme_type = MEME_TYPES[meme_id % len(MEME_TYPES)]
        await create_meme_source(conn, meme_id)
        await create_meme(
            conn, meme_id, meme_id, type=meme_type, telegram_file_id=f"file-{meme_id}"
        )
        await create_meme_stats(conn, meme_id, nlikes=60, ndislikes=20, nmemes_sent=100)
        types[f"file-{meme_id}"] = meme_type
    await conn.commit()
    return types


async def _reactions(conn, user_id: int) -> dict[int, int | None]:
    columns = select(user_meme_reaction.c.meme_id, user_meme_reaction.c.reaction_id)
    query = columns.where(user_meme_reaction.c.user_id == user_id)
    rows = (await conn.execute(query)).all()
    await conn.rollback()
    return dict(rows)


def _shown_memes(telegram: FakeTelegram, chat_id: int, types: dict[str, str]) -> list[str]:
    """Files in the order the reader saw them; fails if a file went out as another media type."""
    files = []
    for endpoint, params in telegram.calls:
        if str(params.get("chat_id")) != str(chat_id):
            continue
        if kind := SENT_MEDIA.get(endpoint):
            assert SEND_METHOD[types[params[kind]]] == endpoint
            files.append(params[kind])
        elif endpoint == "editMessageMedia":
            media = params["media"]
            shown_as = "image" if media["type"] == "photo" else media["type"]
            assert types[media["media"]] == shown_as
            files.append(media["media"])
    return files


async def test_reader_gets_a_new_meme_after_every_tap(conn, telegram, person):
    types = await _add_memes(conn, 12)
    reader = person(READER)

    await reader.start()
    taps = [1, 2, 1, 1, 2, 1, 2, 1]
    for reaction_id in taps:
        assert await redis_client.llen(get_meme_queue_key(READER)) > 0
        await reader.tap(f":{reaction_id}")

    files = _shown_memes(telegram, READER, types)
    assert len(files) == len(set(files)) == len(taps) + 1
    assert {types[file] for file in files} == set(MEME_TYPES)
    reactions = await _reactions(conn, READER)
    assert [reactions[int(file.removeprefix("file-"))] for file in files] == [*taps, None]


async def test_reader_never_sees_a_queued_meme_twice(conn, telegram, person):
    types = await _add_memes(conn, 6)
    reader = person(READER)
    await reader.start()
    [first] = _shown_memes(telegram, READER, types)
    queue = get_meme_queue_key(READER)
    seen = {
        "id": int(first.removeprefix("file-")),
        "type": types[first],
        "telegram_file_id": first,
        "caption": None,
        "recommended_by": "test",
    }
    await redis_client.lpush(queue, json.dumps(seen))
    await redis_client.rpush(queue, json.dumps(seen))

    await reader.tap(":1")

    assert _shown_memes(telegram, READER, types).count(first) == 1


async def test_share_link_opens_the_shared_meme(conn, telegram, person):
    types = await _add_memes(conn, 12)
    shared = FIRST_MEME + 7
    await person(UPLOADER).start()

    await person(READER).start(f"s_{UPLOADER}_{shared}")

    assert _shown_memes(telegram, READER, types) == [f"file-{shared}"]
    inviter = await conn.scalar(select(user.c.inviter_id).where(user.c.id == READER))
    assert inviter == UPLOADER


async def test_webhook_refuses_a_wrong_secret(telegram, person):
    reader = person(READER)
    response = await reader.client.post(
        "/tgbot/webhook",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
    )
    assert response.status_code == 403


async def test_upload_is_reviewed_published_and_paid(conn, telegram, person):
    await _add_memes(conn, 12)
    uploader, reviewer = person(UPLOADER), person(REVIEWER)
    await reviewer.start()
    await uploader.start()
    for _ in range(10):
        await uploader.tap(":1")
    review_chat = settings.UPLOADED_MEMES_REVIEW_CHAT_ID

    await uploader.send(photo=_media("photo", "from-uploader"))
    await uploader.tap(":rules:accepted")
    await uploader.tap(":lang:ru")

    [(endpoint, params)] = [
        call for call in telegram.sent_to(review_chat) if "review" in json.dumps(call[1])
    ]
    assert endpoint == "sendPhoto"
    uploaded = await conn.execute(select(meme).where(meme.c.telegram_file_id == params["photo"]))
    uploaded = uploaded.mappings().one()
    await conn.rollback()
    assert uploaded["status"] == "waiting_review"

    await reviewer.tap(":review:approve", chat_id=review_chat)

    status = await conn.scalar(select(meme.c.status).where(meme.c.id == uploaded["id"]))
    paid = select(treasury_trx.c.user_id, treasury_trx.c.type, treasury_trx.c.amount)
    payouts = await conn.execute(paid.where(treasury_trx.c.external_id == str(uploaded["id"])))
    assert status == "ok"
    assert sorted(payouts.all()) == [
        (UPLOADER, "meme_uploader", 5),
        (REVIEWER, "meme_upload_reviewer", 1),
    ]


async def _add_reader(conn, user_id: int, active_ago: timedelta, *, blocked: bool = False) -> None:
    then = datetime.now(UTC).replace(tzinfo=None) - active_ago
    await create_user(conn, user_id)
    await create_user_language(conn, user_id)
    changes = {"last_active_at": then, "blocked_bot_at": then if blocked else None}
    await conn.execute(user.update().where(user.c.id == user_id).values(changes))
    await create_reaction(conn, user_id, FIRST_MEME, 1, sent_at=then, reacted_at=then)
    await conn.commit()


async def test_push_reaches_only_people_who_just_left_and_only_once(conn, telegram, monkeypatch):
    monkeypatch.setattr(settings, "BROADCAST_CADENCE_HOLDOUT_ENABLED", False)
    monkeypatch.setattr(broadcast_meme, "PUSH_CAP_HOLDOUT_PCT", 0)
    types = await _add_memes(conn, 12)
    await _add_reader(conn, READER, timedelta(minutes=20))
    await _add_reader(conn, BLOCKED, timedelta(minutes=20), blocked=True)
    await _add_reader(conn, AWAY, timedelta(hours=10))

    for _ in range(2):
        await broadcast_meme.broadcast_next_meme_to_active_15m_ago.fn()

    assert len(_shown_memes(telegram, READER, types)) == 1
    assert telegram.sent_to(BLOCKED) == telegram.sent_to(AWAY) == []


async def test_text_broadcast_is_not_repeated(telegram):
    readers = [{"user_id": READER, "language_code": "ru"}, {"user_id": AWAY, "language_code": "en"}]
    for _ in range(2):
        await send_broadcast("news", readers, {"ru": "Привет", "en": "Hi"}, lambda code: code)

    assert [params["text"] for _, params in telegram.sent_to(READER)] == ["Привет"]
    assert [params["text"] for _, params in telegram.sent_to(AWAY)] == ["Hi"]
