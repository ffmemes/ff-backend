import json
from datetime import date, time
from enum import Enum
from typing import NotRequired, TypedDict
from uuid import UUID

from redis import asyncio as aioredis
from src.config import settings

MEME_QUEUE_TTL = 48 * 60 * 60

pool = aioredis.ConnectionPool.from_url(
    str(settings.REDIS_URL),
    max_connections=settings.REDIS_MAX_CONNECTIONS,
    decode_responses=True,
    health_check_interval=0 if settings.ENVIRONMENT.is_testing else 30,
    socket_keepalive=not settings.ENVIRONMENT.is_testing,
)
redis_client = aioredis.Redis(connection_pool=pool)


class QueuedMeme(TypedDict):
    id: int
    type: str
    telegram_file_id: str
    caption: str | None
    recommended_by: str
    meme_source_id: NotRequired[int | None]
    nlikes: NotRequired[int]


class UserInfo(TypedDict):
    id: NotRequired[int]
    type: str
    nmemes_sent: int
    nsessions: int
    account_age_days: int
    cold_start_account_too_old: bool
    memes_watched_today: int
    interface_lang: str | None


def _json_default(value: object) -> object:
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, UUID):
        return str(value)
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


def _dumps(value: object) -> str:
    return json.dumps(value, default=_json_default)


def get_meme_queue_key(user_id: int) -> str:
    return f"meme_queue:{user_id}"


async def get_all_memes_in_queue_by_key(key: str) -> list[QueuedMeme]:
    memes = await redis_client.lrange(key, 0, -1)
    return [json.loads(meme) for meme in memes]


async def pop_meme_from_queue_by_key(key: str) -> QueuedMeme | None:
    meme = await redis_client.lpop(key)
    return json.loads(meme) if meme else None


async def clear_meme_queue_by_key(key: str) -> None:
    await redis_client.delete(key)


async def add_memes_to_queue_by_key(
    key: str, memes: list[QueuedMeme], *, replace: bool = False
) -> None:
    jsoned_memes = [_dumps(meme) for meme in memes]
    async with redis_client.pipeline(transaction=True) as pipe:
        if replace:
            pipe.delete(key)
        pipe.rpush(key, *jsoned_memes)
        pipe.expire(key, MEME_QUEUE_TTL)
        await pipe.execute()


async def get_meme_queue_length_and_age_by_key(key: str) -> tuple[int, int]:
    """Age: seconds since the last batch was added, 0 for an empty queue."""
    async with redis_client.pipeline(transaction=False) as pipe:
        pipe.llen(key)
        pipe.ttl(key)
        length, ttl = await pipe.execute()
    return length, MEME_QUEUE_TTL - ttl if ttl > 0 else 0


def get_user_info_key(user_id: int) -> str:
    return f"user_info:{user_id}"


async def get_user_info_by_key(key: str) -> UserInfo | None:
    user_info = await redis_client.get(key)
    return json.loads(user_info) if user_info else None


async def set_user_info_by_key(key: str, user_info: UserInfo) -> None:
    await redis_client.set(key, _dumps(user_info), ex=60 * 60)
