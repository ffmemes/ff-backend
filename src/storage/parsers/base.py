import asyncio
import logging

import httpx

logger = logging.getLogger(__name__)
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

RETRIES = 3


class PageError(Exception):
    pass


async def get_page(url: str, params: dict[str, str | int] | None = None) -> httpx.Response:
    """GET, repeated after 1, 2 and 4 seconds when the network fails."""
    headers = {"User-Agent": USER_AGENT}
    async with httpx.AsyncClient(follow_redirects=True, headers=headers) as client:
        attempt = 0
        while True:
            try:
                response = await client.get(url, params=params)
            except httpx.RequestError as error:
                if attempt == RETRIES:
                    raise
                logger.info("Page is not loaded, trying again: %r", error)
            else:
                if response.status_code != httpx.codes.OK:
                    raise PageError(f"Got status code {response.status_code}")
                return response
            await asyncio.sleep(2**attempt)
            attempt += 1
