import asyncio
import logging
import random

from telegram import Bot, Update
from telegram.error import BadRequest

from src.recommendations.meme_queue import check_queue
from src.storage.schemas import MemeData
from src.tgbot.repo.languages import get_user_languages
from src.tgbot.repo.memes import get_shareable_meme_by_id
from src.tgbot.senders.meme import send_meme_to_user
from src.tgbot.senders.next_message import next_message

logger = logging.getLogger(__name__)

# Memes that subscribers of our channels forwarded more than usual, checked by eye: clear at a
# glance, no swearing, no politics. The feed never shows them, because a crossposted meme gets
# the status `published`.
FIRST_MEMES = {
    "ru": (
        *(9674425, 9789788, 9963554, 9665990, 9885769, 10014521),
        *(9948722, 9670541, 1195026, 7227390, 9791314, 10137385),
    ),
    "en": (
        *(693384, 9740049, 5755898, 7800890, 9292940, 7828949),
        *(7993954, 9694932, 10091534, 10211752, 10260210, 10046284),
    ),
}


async def send_first_meme(update: Update, bot: Bot) -> None:
    """The first thing a newcomer sees is a meme, with no text before it."""
    user_id = update.effective_user.id
    for language in await get_user_languages(user_id):
        if language not in FIRST_MEMES:
            continue
        meme = await get_shareable_meme_by_id(random.choice(FIRST_MEMES[language]))
        if not meme:
            break
        try:
            await send_meme_to_user(bot, user_id, MemeData(**meme), recommended_by="first_meme")
        except BadRequest:
            logger.exception("First meme %s was refused, sending one from the feed", meme["id"])
            break
        asyncio.create_task(check_queue(user_id))
        return

    await next_message(bot, user_id, prev_update=update)
