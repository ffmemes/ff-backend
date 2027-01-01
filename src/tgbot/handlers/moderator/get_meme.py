import asyncio

from telegram import Bot, Message, Update
from telegram.constants import ParseMode
from telegram.ext import (
    ContextTypes,
)

from src import redis
from src.recommendations.meme_queue import get_next_meme_for_user
from src.recommendations.service import (
    filter_unseen_memes,
    get_user_reactions_for_meme_ids,
)
from src.storage.schemas import MemeData
from src.tgbot.constants import Reaction, UserType
from src.tgbot.repo.meme_sources import get_meme_source_by_id
from src.tgbot.repo.memes import get_meme_by_id, get_meme_stats
from src.tgbot.senders.meme import (
    send_album_with_memes,
    send_meme_to_user,
    send_new_message_with_meme,
)
from src.tgbot.user_info import get_user_info

TELEGRAM_ALBUM_SIZE = 10


async def send_meme_info(bot: Bot, user_id: int, message: Message, meme_id: int) -> None:
    meme_data = await get_meme_by_id(meme_id)
    if meme_data is None:
        await message.reply_text(f"Meme #{meme_id} not found")
        return

    if meme_data["telegram_file_id"] is None:
        await message.reply_text(
            f"""
Meme #{meme_id} wasn't uploaded to telegram.
Status: {meme_data["status"]}
        """
        )
        return

    meme_source = await get_meme_source_by_id(meme_data["meme_source_id"]) or {}

    info = f"""
Meme #{meme_id}
- status: {meme_data["status"]}
- lang: {meme_data["language_code"]}
- published: {meme_data["published_at"]}
- source: #{meme_data["meme_source_id"]} / {meme_source["language_code"]}
---- {meme_source["url"]}
"""

    if meme_data["duplicate_of"]:
        info += f"""- duplicate of: #{meme_data["duplicate_of"]}\n"""

    if meme_data["caption"]:
        info += f"""- caption: {meme_data["caption"]}"""

    meme_stats = await get_meme_stats(meme_id)
    if meme_stats:
        info += f"""
Stats:
- likes: {meme_stats["nlikes"]}
- dislikes: {meme_stats["ndislikes"]}
- sent times: {meme_stats["nmemes_sent"]}
- age days: {meme_stats["age_days"]}
- rank in source: {meme_stats["raw_impr_rank"]}/4
"""

    meme_data["caption"] = info
    await send_new_message_with_meme(bot, user_id, MemeData(**meme_data), None)


async def _requested_meme_ids(user_id: int, message: Message, usage: str) -> list[int] | None:
    user = await get_user_info(user_id)
    if not UserType(user["type"]).is_moderator:
        return None

    args = (message.text or "").split()[1:]
    if not args:
        await message.reply_text(usage, parse_mode=ParseMode.HTML)
        return None

    try:
        return [int(arg.replace(",", "").strip()) for arg in args]
    except ValueError:
        await message.reply_text(
            "Please specify a valid <code>meme_id</code> (a number!)",
            parse_mode=ParseMode.HTML,
        )
        return None


async def handle_get_meme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = update.message, update.effective_user
    if message is None or user is None:
        return
    usage = "Please specify a <code>meme_id</code>"
    meme_ids = await _requested_meme_ids(user.id, message, usage)
    if meme_ids is None:
        return
    if len(meme_ids) == 1:
        await send_meme_info(context.bot, user.id, message, meme_ids[0])
        return

    found = await asyncio.gather(*[get_meme_by_id(meme_id) for meme_id in meme_ids])
    memes = [MemeData(**meme) for meme in found if meme and meme["telegram_file_id"] is not None]
    if not memes:
        await message.reply_text(
            "Not a single meme you've provided had been found. Check your meme ids."
        )
        return

    for i in range(0, len(memes), TELEGRAM_ALBUM_SIZE):
        await send_album_with_memes(user.id, memes[i : i + TELEGRAM_ALBUM_SIZE])


async def handle_show_memes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/show: report which of the ids are already seen, then queue the unseen ones and send one."""
    message, user = update.message, update.effective_user
    if message is None or user is None:
        return
    user_id = user.id
    usage = "USAGE: <code>/show meme_id1 meme_id2</code>"
    requested = await _requested_meme_ids(user_id, message, usage)
    if requested is None:
        return
    meme_ids = list(set(requested))

    unseen_memes = await filter_unseen_memes(user_id, meme_ids)
    if unseen_memes:
        report = f"""Added to queue: {len(unseen_memes)} / {len(meme_ids)} memes"""
    else:
        report = "😷 Nothing to show: no unseen memes found"

    seen_meme_ids = list(set(meme_ids) - {meme["id"] for meme in unseen_memes})
    if seen_meme_ids:
        reactions = await get_user_reactions_for_meme_ids(user_id, seen_meme_ids)
        nlikes = sum(1 for r in reactions if r["reaction_id"] == Reaction.LIKE)
        ndislikes = sum(1 for r in reactions if r["reaction_id"] == Reaction.DISLIKE)
        report += f"\nSeen: {len(seen_meme_ids)} Likes: {nlikes}, dislikes: {ndislikes}"

    await message.reply_text(report)

    if unseen_memes:
        queue_key = redis.get_meme_queue_key(user_id)
        await redis.add_memes_to_queue_by_key(queue_key, unseen_memes)
        meme = await get_next_meme_for_user(user_id)
        if meme:
            await send_meme_to_user(context.bot, user_id, meme)
