import asyncio
from unittest.mock import patch

from redis.exceptions import ConnectionError as RedisConnectionError

from src.tgbot import app

PAYLOAD = {
    "update_id": 1,
    "message": {
        "message_id": 1,
        "date": 0,
        "chat": {"id": 12345, "type": "private"},
        "from": {"id": 12345, "is_bot": False, "first_name": "Test"},
        "text": "hi",
    },
}


async def _most_updates_at_once() -> tuple[int, int]:
    active = most = done = 0

    async def process_update(_update):
        nonlocal active, most, done
        active += 1
        most = max(most, active)
        await asyncio.sleep(0.01)
        active -= 1
        done += 1

    with patch.object(app.Application, "process_update", side_effect=process_update):
        await asyncio.gather(app.process_event(PAYLOAD), app.process_event(PAYLOAD))
    return most, done


async def test_updates_of_one_user_run_one_at_a_time():
    assert await _most_updates_at_once() == (1, 2)


async def test_updates_run_without_the_lock_if_redis_is_down():
    with patch.object(app.redis.redis_client, "set", side_effect=RedisConnectionError):
        assert (await _most_updates_at_once())[1] == 2
