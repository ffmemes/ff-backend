import asyncio
import logging
from collections.abc import Awaitable, Callable

from telegram.error import BadRequest, NetworkError

logger = logging.getLogger(__name__)


async def telegram_call_with_retry[T](
    call: Callable[[], Awaitable[T]], *, action: str, pauses: tuple[float, ...] = (0.3,)
) -> T:
    """Repeat one Bot API call after transport failures, with `pauses` seconds in between.
    PTB makes BadRequest a NetworkError, but a repeat gets the same answer.
    """
    attempts = len(pauses) + 1
    for attempt, pause in enumerate(pauses, 1):
        try:
            return await call()
        except BadRequest:
            raise
        except NetworkError as error:
            logger.warning(
                "Transient Telegram %s failure on attempt %s/%s: %s",
                action,
                attempt,
                attempts,
                error,
            )
        await asyncio.sleep(pause)
    try:
        return await call()
    except BadRequest:
        raise
    except NetworkError as error:
        logger.warning("Telegram %s failed after %s attempts: %s", action, attempts, error)
        raise
