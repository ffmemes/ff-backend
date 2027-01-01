"""Reply with short meme stats when a moderator forwards a bot meme to the mod chat."""

from sqlalchemy import text
from telegram import Message

from src.database import fetch_one
from src.tgbot.constants import TELEGRAM_MODERATOR_CHAT_ID
from src.tgbot.sharing import find_linked_meme_id

SHORT_VIEWS_FROM = 10_000
_STATS_QUERY = text(
    """
    SELECT
        reactions.*,
        COALESCE(ms.sec_to_react, 0) AS sec_to_react,
        COALESCE(source.url || '/' || mrt.post_id, mrv.url, source.url) AS source_url,
        (
            SELECT count(*) FROM user_deep_link_log
            WHERE deep_link LIKE :mid_pattern OR deep_link LIKE :legacy_mid_pattern
        ) AS clicks
    FROM meme m
    CROSS JOIN LATERAL (
        SELECT
            COUNT(*)                                AS views,
            COUNT(*) FILTER (WHERE reaction_id = 1) AS nlikes,
            COUNT(*) FILTER (WHERE reaction_id = 2) AS ndislikes
        FROM user_meme_reaction
        WHERE meme_id = m.id
    ) reactions
    JOIN meme_source source         ON source.id = m.meme_source_id
    LEFT JOIN meme_stats ms         ON ms.meme_id = m.id
    LEFT JOIN meme_raw_telegram mrt ON source.type = 'telegram' AND mrt.id = m.raw_meme_id
    LEFT JOIN meme_raw_vk mrv       ON source.type = 'vk' AND mrv.id = m.raw_meme_id
    WHERE m.id = :mid
    """
)


async def handle_mod_chat_meme_forward(msg: Message) -> bool:
    """True means the forward was a meme: the caller stops handling the message."""
    if msg.chat.id != TELEGRAM_MODERATOR_CHAT_ID or msg.forward_origin is None:
        return False
    meme_id = find_linked_meme_id(msg)
    reply = await _build_stat_reply(meme_id) if meme_id else None
    if reply is None:
        return False
    await msg.reply_text(reply, disable_web_page_preview=True)
    return True


async def _build_stat_reply(meme_id: int) -> str | None:
    patterns = {"mid_pattern": rf"m\_%\_{meme_id}", "legacy_mid_pattern": rf"s\_%\_{meme_id}"}
    row = await fetch_one(_STATS_QUERY, {"mid": meme_id, **patterns})
    if not row:
        return None
    views, sec, clicks = row["views"], row["sec_to_react"], row["clicks"]
    shown_views = f"{views / 1000:.1f}k" if views >= SHORT_VIEWS_FROM else views
    reply = f"👁 {shown_views} · 👍 {row['nlikes']} · 👎 {row['ndislikes']}"
    if 0 < sec < 99999:
        reply += f" · ⏱ {sec:.1f}s"
    if clicks:
        reply += f"\n🔗 {clicks} click{'s' if clicks != 1 else ''}"
    return f"{reply}\nsrc: {row['source_url']}" if row["source_url"] else reply
