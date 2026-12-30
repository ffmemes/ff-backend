import json
import logging
from datetime import date, time
from enum import Enum
from uuid import UUID

from redis.exceptions import ResponseError

from redis import asyncio as aioredis
from src.config import settings
from src.constants import Environment

logger = logging.getLogger(__name__)


def _json_default(o):
    # matches what orjson serialized natively before (orjson dropped: unpatched RCE, 2026-12)
    if isinstance(o, (date, time)):
        return o.isoformat()
    if isinstance(o, Enum):
        return o.value
    if isinstance(o, UUID):
        return str(o)
    raise TypeError(f"{type(o).__name__} is not JSON serializable")


def _dumps(obj) -> str:
    return json.dumps(obj, default=_json_default)


_pool_kwargs: dict = dict(
    max_connections=settings.REDIS_MAX_CONNECTIONS,
    decode_responses=True,
)
if settings.ENVIRONMENT != Environment.TESTING:
    _pool_kwargs.update(
        health_check_interval=settings.REDIS_HEALTH_CHECK_INTERVAL,
        socket_keepalive=True,
    )

pool = aioredis.ConnectionPool.from_url(str(settings.REDIS_URL), **_pool_kwargs)
redis_client = aioredis.Redis(connection_pool=pool)


async def delete_by_key(key: str) -> None:
    return await redis_client.delete(key)


def get_meme_queue_key(user_id: int) -> str:
    return f"meme_queue:{user_id}"


async def _delete_if_wrong_type(key: str) -> None:
    """Delete a key if it exists with wrong type (SET->LIST migration)."""
    try:
        await redis_client.delete(key)
    except Exception:
        pass


async def get_all_memes_in_queue_by_key(key: str) -> list[dict]:
    try:
        memes = await redis_client.lrange(key, 0, -1)
    except ResponseError:
        await _delete_if_wrong_type(key)
        return []
    return [json.loads(meme) for meme in memes]


async def pop_meme_from_queue_by_key(key: str) -> dict | None:
    try:
        meme = await redis_client.lpop(key)
    except ResponseError:
        await _delete_if_wrong_type(key)
        return None
    return json.loads(meme) if meme else None


async def clear_meme_queue_by_key(key: str) -> None:
    await redis_client.delete(key)


async def get_meme_queue_length_by_key(key: str) -> int:
    try:
        return await redis_client.llen(key)
    except ResponseError:
        await _delete_if_wrong_type(key)
        return 0


# Long enough for a user who comes back the next day: an empty queue means a wait of about 1 s.
# A queued meme is checked again (status, already seen) when it is taken.
MEME_QUEUE_TTL = 48 * 60 * 60


async def add_memes_to_queue_by_key(
    key: str, memes: list[dict], expire: int = MEME_QUEUE_TTL, *, replace: bool = False
) -> None:
    jsoned_memes = [_dumps(meme) for meme in memes]
    try:
        await _push_to_queue(key, jsoned_memes, expire, replace)
    except ResponseError:
        await _delete_if_wrong_type(key)
        await _push_to_queue(key, jsoned_memes, expire, replace)


async def _push_to_queue(key: str, jsoned_memes: list[str], expire: int, replace: bool) -> None:
    async with redis_client.pipeline(transaction=True) as pipe:
        if replace:
            await pipe.delete(key)
        await pipe.rpush(key, *jsoned_memes)
        await pipe.expire(key, expire)
        await pipe.execute(raise_on_error=True)


async def get_meme_queue_age_by_key(key: str) -> int:
    """Seconds since the last batch was added; 0 for an empty queue."""
    ttl = await redis_client.ttl(key)
    return MEME_QUEUE_TTL - ttl if ttl > 0 else 0


def get_user_info_key(user_id: int) -> str:
    return f"user_info:{user_id}"


async def get_user_info_by_key(key: str) -> dict | None:
    user_info = await redis_client.get(key)
    return json.loads(user_info) if user_info else None


async def set_user_info_by_key(key: str, user_info: dict) -> None:
    await redis_client.set(key, _dumps(user_info), ex=60 * 60 * 1)  # 1h cache
