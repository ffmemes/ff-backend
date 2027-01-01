import asyncio
import json

import pytest

from src import redis


@pytest.mark.asyncio
async def test_add_memes_to_queue_by_key_ok(monkeypatch):
    monkeypatch.setattr(redis, "MEME_QUEUE_TTL", 1)
    user_id = 999
    queue_key = redis.get_meme_queue_key(user_id)

    memes = [
        {"id": 1, "recommended_by": "best_algo"},
        {"id": 2, "recommended_by": "best_algo"},
    ]

    await redis.add_memes_to_queue_by_key(queue_key, memes)

    stored = await redis.redis_client.lrange(queue_key, 0, -1)
    assert len(stored) == 2

    await asyncio.sleep(3)

    stored = await redis.redis_client.lrange(queue_key, 0, -1)
    assert len(stored) == 0


def test_dumps_handles_types_orjson_used_to():
    from datetime import datetime
    from enum import Enum
    from uuid import UUID

    class Kind(Enum):
        A = "a"

    out = redis._dumps({"at": datetime(2026, 1, 2, 3, 4, 5), "k": Kind.A, "u": UUID(int=1), "n": 1})
    assert json.loads(out) == {
        "at": "2026-01-02T03:04:05",
        "k": "a",
        "u": "00000000-0000-0000-0000-000000000001",
        "n": 1,
    }
