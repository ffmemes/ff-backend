"""Python imports this by name at start. The image then runs as in production, without Telegram."""

from telegram import Bot, User


async def _get_me(bot: Bot, **_options: object) -> User:
    bot._bot_user = User(id=1, first_name="Smoke", is_bot=True, username="smoke_bot")
    return bot._bot_user


Bot.get_me = _get_me
