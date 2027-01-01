import asyncio
from itertools import batched

from telegram import Bot, Message, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from src import redis
from src.recommendations.meme_queue import get_next_meme_for_user
from src.recommendations.service import filter_unseen_memes, get_user_reactions_for_meme_ids
from src.storage.schemas import MemeData
from src.tgbot.constants import Reaction
from src.tgbot.handlers.moderator.permissions import get_moderator_user_info
from src.tgbot.repo.meme_sources import get_meme_source_by_id
from src.tgbot.repo.memes import get_meme_by_id, get_meme_stats
from src.tgbot.senders.meme import (
    send_album_with_memes,
    send_meme_to_user,
    send_new_message_with_meme,
)
from src.tgbot.utils import sender_of

TELEGRAM_ALBUM_SIZE = 10


async def send_meme_info(bot: Bot, user_id: int, message: Message, meme_id: int) -> None:
    meme = await get_meme_by_id(meme_id)
    if meme is None:
        await message.reply_text(f"Meme #{meme_id} not found")
        return
    if meme["telegram_file_id"] is None:
        text = f"\nMeme #{meme_id} wasn't uploaded to telegram.\nStatus: {meme['status']}\n        "
        await message.reply_text(text)
        return

    source = await get_meme_source_by_id(meme["meme_source_id"]) or {}
    info = f"""
Meme #{meme_id}
- status: {meme["status"]}
- lang: {meme["language_code"]}
- published: {meme["published_at"]}
- source: #{meme["meme_source_id"]} / {source["language_code"]}
---- {source["url"]}
"""
    if meme["duplicate_of"]:
        info += f"- duplicate of: #{meme['duplicate_of']}\n"
    if meme["caption"]:
        info += f"- caption: {meme['caption']}"
    stats = await get_meme_stats(meme_id)
    if stats:
        info += f"""
Stats:
- likes: {stats["nlikes"]}
- dislikes: {stats["ndislikes"]}
- sent times: {stats["nmemes_sent"]}
- age days: {stats["age_days"]}
- rank in source: {stats["raw_impr_rank"]}/4
"""
    card = MemeData(**{**meme, "caption": info})
    await send_new_message_with_meme(bot, user_id, card, None)


async def _requested_meme_ids(user_id: int, message: Message, usage: str) -> list[int]:
    if await get_moderator_user_info(user_id) is None:
        return []
    try:
        meme_ids = [int(arg.replace(",", "")) for arg in (message.text or "").split()[1:]]
    except ValueError:
        meme_ids, usage = [], "Please specify a valid <code>meme_id</code> (a number!)"
    if not meme_ids:
        await message.reply_text(usage, parse_mode=ParseMode.HTML)
    return meme_ids


async def handle_get_meme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = sender_of(update)
    usage = "Please specify a <code>meme_id</code>"
    meme_ids = await _requested_meme_ids(user.id, message, usage)
    if len(meme_ids) <= 1:
        for meme_id in meme_ids:
            await send_meme_info(context.bot, user.id, message, meme_id)
        return

    found = await asyncio.gather(*map(get_meme_by_id, meme_ids))
    memes = [MemeData(**meme) for meme in found if meme and meme["telegram_file_id"] is not None]
    if not memes:
        await message.reply_text(
            "Not a single meme you've provided had been found. Check your meme ids."
        )
    for album in batched(memes, TELEGRAM_ALBUM_SIZE, strict=False):
        await send_album_with_memes(user.id, list(album))


async def handle_show_memes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/show: report which of the ids are already seen, then queue the unseen ones and send one."""
    message, user = sender_of(update)
    user_id = user.id
    usage = "USAGE: <code>/show meme_id1 meme_id2</code>"
    meme_ids = set(await _requested_meme_ids(user_id, message, usage))
    if not meme_ids:
        return

    unseen_memes = await filter_unseen_memes(user_id, list(meme_ids))
    report = "😷 Nothing to show: no unseen memes found"
    if unseen_memes:
        report = f"Added to queue: {len(unseen_memes)} / {len(meme_ids)} memes"
    seen_ids = list(meme_ids - {meme["id"] for meme in unseen_memes})
    if seen_ids:
        reactions = await get_user_reactions_for_meme_ids(user_id, seen_ids)
        given = [reaction["reaction_id"] for reaction in reactions]
        likes, dislikes = given.count(Reaction.LIKE), given.count(Reaction.DISLIKE)
        report += f"\nSeen: {len(seen_ids)} Likes: {likes}, dislikes: {dislikes}"
    await message.reply_text(report)

    if unseen_memes:
        queue_key = redis.get_meme_queue_key(user_id)
        await redis.add_memes_to_queue_by_key(queue_key, unseen_memes)
        meme = await get_next_meme_for_user(user_id)
        if meme:
            await send_meme_to_user(context.bot, user_id, meme)
