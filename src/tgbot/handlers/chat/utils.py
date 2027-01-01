import asyncio
from contextlib import suppress

from telegram import Message
from telegram.error import BadRequest


async def _reply_and_delete(message: Message, text: str, sleep_sec: int = 5):
    """Both the reply and the message it answers are gone after `sleep_sec`."""
    try:
        msg = await message.reply_text(text)
    except BadRequest as e:
        if "message to be replied not found" not in e.message.lower():
            raise
        msg = await message.reply_text(text, do_quote=False)
    await asyncio.sleep(sleep_sec)
    await msg.delete()

    with suppress(BadRequest):
        await message.delete()
