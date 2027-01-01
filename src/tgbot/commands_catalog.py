"""The Telegram menu stays tiny, the rest is in /help: docs/product/surface-and-commands.md."""

import logging

from telegram import Bot, BotCommand

logger = logging.getLogger(__name__)

MENU_COMMANDS_BY_LANG = {
    "ru": (("last", "Предыдущий мем"), ("help", "Что умеет бот")),
    "en": (("last", "Show previous meme"), ("help", "What this bot can do")),
    "uk": (("last", "Попередній мем"), ("help", "Що вміє бот")),
}


def menu_bot_commands(language_code: str | None = None) -> list[BotCommand]:
    pairs = MENU_COMMANDS_BY_LANG.get(language_code or "", MENU_COMMANDS_BY_LANG["en"])
    return [BotCommand(command=name, description=desc) for name, desc in pairs]


async def sync_bot_commands(bot: Bot) -> None:
    try:
        await bot.set_my_commands(menu_bot_commands())
        for lang in MENU_COMMANDS_BY_LANG:
            await bot.set_my_commands(menu_bot_commands(lang), language_code=lang)
    except Exception:
        logger.exception("Failed to sync Telegram bot commands menu")
