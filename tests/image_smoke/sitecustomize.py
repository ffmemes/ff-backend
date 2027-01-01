"""Python imports this by name at start. The image then runs as in production, without Telegram."""

from telegram import Bot


async def _get_me(_bot: Bot, **_options: object) -> None: ...


Bot.get_me = _get_me
