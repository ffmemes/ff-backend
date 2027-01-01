import asyncio
import logging
from collections.abc import Awaitable, Callable

from telegram.error import BadRequest, NetworkError

logger = logging.getLogger(__name__)


async def telegram_call_with_retry[T](call: Callable[[], Awaitable[T]], *, action: str) -> T:
    """Repeat one Bot API call once after a transport failure.
    PTB makes BadRequest a NetworkError, but a repeat gets the same answer.
    """
    try:
        return await call()
    except BadRequest:
        raise
    except NetworkError as error:
        logger.warning("Transient Telegram %s failure on attempt 1/2: %s", action, error)
    await asyncio.sleep(0.3)
    try:
        return await call()
    except BadRequest:
        raise
    except NetworkError as error:
        logger.warning("Telegram %s failed after 2 attempts: %s", action, error)
        raise
