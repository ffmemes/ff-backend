"""Telethon read of channel posts and source posts: views, forwards, reactions, subscribers.

Every caller shares one client at a time: the StringSession must never run twice at once.
"""

import asyncio
import json
import logging
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import TypedDict

from prefect import flow, get_run_logger
from pydantic import TypeAdapter
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from telethon import TelegramClient
from telethon.errors import (
    FloodWaitError,
    SessionExpiredError,
)
from telethon.sessions import StringSession
from telethon.tl.custom import Message
from telethon.tl.functions.channels import GetFullChannelRequest
from telethon.tl.types import InputPeerChannel

from src.config import settings
from src.database import (
    channel_daily_stats,
    crossposting_snapshots,
    execute,
    fetch_all,
)
from src.flows.hooks import notify_telegram_on_failure

logger = logging.getLogger(__name__)

CHANNELS = {
    "ffmemes": "ffmemes",
    "tgchannelru": "fastfoodmemes",
    "tgchannelen": "fast_food_memes",
}
CROSSPOST_CHANNEL_KEYS = frozenset({"tgchannelru", "tgchannelen"})

YOUNG_POST_MAX_AGE_HOURS = 48
FULL_SWEEP_MESSAGE_LIMIT = 200
FULL_SWEEP_MAX_AGE = timedelta(days=30)

SOURCE_STATS_MAX_CHANNELS = 120
SOURCE_STATS_BUDGET_SECONDS = 240
SOURCE_STATS_MAX_FLOOD_WAIT = 30
SOURCE_STATS_BACKFILL = 3000


class SourcePost(TypedDict):
    id: int
    post_id: int
    source_id: int
    url: str
    peer_id: int | None
    peer_hash: int | None
    old: int


_SOURCE_POSTS = TypeAdapter(list[SourcePost])


def _get_telethon_client() -> TelegramClient | None:
    required = [
        settings.TELEGRAM_API_ID,
        settings.TELEGRAM_API_HASH,
        settings.TELEGRAM_SESSION_STRING,
    ]
    if not all(required):
        return None
    return TelegramClient(
        StringSession(settings.TELEGRAM_SESSION_STRING),
        settings.TELEGRAM_API_ID,
        settings.TELEGRAM_API_HASH,
    )


async def _persist_crosspost_metrics(channel_key: str, meme_id: int, msg: Message) -> None:
    """Write one snapshot row and update the live columns on ``crossposting``."""
    views, forwards = msg.views or 0, msg.forwards or 0
    results = msg.reactions.results if msg.reactions else []
    reaction_count = sum(r.count for r in results)
    detail = {getattr(r.reaction, "emoticon", str(r.reaction)): r.count for r in results}
    comments = (msg.replies.replies or 0) if msg.replies else 0
    await execute(
        insert(crossposting_snapshots).values(
            channel=channel_key,
            meme_id=meme_id,
            telegram_message_id=msg.id,
            views=views,
            forwards=forwards,
            reactions=reaction_count,
            comments=comments,
            reactions_detail=detail or None,
            message_text=(msg.text or "")[:500],
        )
    )
    await execute(
        text(
            "UPDATE crossposting SET views = :views, forwards = :fwd, "
            "reactions = :react, comments = :comments, "
            "reactions_detail = :rdetail, stats_updated_at = NOW() "
            "WHERE channel = :ch AND telegram_message_id = :msg_id"
        ),
        {
            "views": views,
            "fwd": forwards,
            "react": reaction_count,
            "comments": comments,
            "rdetail": json.dumps(detail) if detail else None,
            "ch": channel_key,
            "msg_id": msg.id,
        },
    )


async def _with_telethon_client() -> TelegramClient | None:
    """A connected, authorized client, or None. The caller disconnects it."""
    log = get_run_logger()
    client = _get_telethon_client()
    if client is None:
        log.warning(
            "Telethon not configured — set TELEGRAM_API_ID, TELEGRAM_API_HASH, "
            "TELEGRAM_SESSION_STRING to enable channel stats collection"
        )
        return None
    await client.connect()
    if not await client.is_user_authorized():
        log.error(
            "Telethon session expired. Regenerate with: python scripts/generate_session_string.py"
        )
        await client.disconnect()
        return None
    return client


async def refresh_crosspost_message_stats(
    channel_key: str, telegram_message_id: int, meme_id: int
) -> None:
    """Snapshot one crosspost right after posting."""
    log = get_run_logger()
    username = CHANNELS[channel_key]
    client = await _with_telethon_client()
    if client is None:
        return
    try:
        entity = await client.get_entity(username)
        msg = await client.get_messages(entity, ids=telegram_message_id)
        if msg is None:
            log.warning(
                "No Telegram message id=%s on @%s (meme_id=%s)",
                telegram_message_id,
                username,
                meme_id,
            )
            return
        await _persist_crosspost_metrics(channel_key, meme_id, msg)
        log.info("Refreshed stats @%s msg=%s meme=%s", username, telegram_message_id, meme_id)
    finally:
        await client.disconnect()


async def _persist_known(
    channel_key: str, messages: list[Message | None], meme_by_message: dict[int, int]
) -> int:
    saved = 0
    for msg in messages:
        if msg is not None and msg.id in meme_by_message:
            await _persist_crosspost_metrics(channel_key, meme_by_message[msg.id], msg)
            saved += 1
    return saved


async def _collect_post_stats(
    client: TelegramClient, channel_key: str, channel_username: str
) -> None:
    """Views, forwards and reactions of the channel's recent crossposts."""
    log = get_run_logger()
    entity = await client.get_entity(channel_username)
    messages = await client.get_messages(entity, limit=FULL_SWEEP_MESSAGE_LIMIT)
    cutoff = datetime.now(UTC) - FULL_SWEEP_MAX_AGE
    recent = [m for m in messages if m.date and m.date > cutoff]
    log.info("@%s: %s posts in last 30d", channel_username, len(recent))
    if not recent:
        return

    rows = await fetch_all(
        text(
            "SELECT meme_id, telegram_message_id FROM crossposting "
            "WHERE channel = :channel AND telegram_message_id IS NOT NULL"
        ),
        {"channel": channel_key},
    )
    known = {r["telegram_message_id"]: r["meme_id"] for r in rows}
    saved = await _persist_known(channel_key, recent, known)
    log.info("@%s: %s crosspost snapshots", channel_username, saved)


async def _collect_young_crosspost_stats(
    client: TelegramClient, channel_key: str, channel_username: str
) -> int:
    """Refresh only young crossposts: dense early samples."""
    log = get_run_logger()
    young = await fetch_all(
        text(
            """
            SELECT meme_id, telegram_message_id
            FROM crossposting
            WHERE channel = :channel
              AND telegram_message_id IS NOT NULL
              AND created_at > NOW() - make_interval(hours => :max_age_hours)
            ORDER BY created_at DESC
            """
        ),
        {"channel": channel_key, "max_age_hours": YOUNG_POST_MAX_AGE_HOURS},
    )
    if not young:
        log.info("@%s: no young crossposts to refresh", channel_username)
        return 0

    entity = await client.get_entity(channel_username)
    known = {r["telegram_message_id"]: r["meme_id"] for r in young}
    messages = await client.get_messages(entity, ids=list(known))
    saved = await _persist_known(channel_key, messages, known)
    log.info("@%s: refreshed %s/%s young crossposts", channel_username, saved, len(young))
    return saved


async def _collect_subscriber_count(
    client: TelegramClient, channel_key: str, channel_username: str
) -> None:
    log = get_run_logger()
    entity = await client.get_entity(channel_username)
    full = await client(GetFullChannelRequest(entity))
    count = full.full_chat.participants_count
    await execute(
        insert(channel_daily_stats)
        .values(channel=channel_key, date=datetime.now(UTC).date(), subscriber_count=count)
        .on_conflict_do_update(
            index_elements=["channel", "date"],
            set_={"subscriber_count": count},
        )
    )
    log.info("@%s: %s subscribers", channel_username, count)


async def _collect_source_post_stats(client: TelegramClient) -> int:
    """Read source posts aged 20-48h, then older posts behind posted or liked memes.

    Peers are cached in ``meme_source.data.tg_peer``, see docs/adr/0016.
    """
    log = get_run_logger()
    rows = await fetch_all(
        text(
            """
            SELECT r.id, r.post_id, s.id AS source_id, s.url,
                   (s.data->'tg_peer'->>'id')::bigint AS peer_id,
                   (s.data->'tg_peer'->>'hash')::bigint AS peer_hash, 0 AS old, 0 AS prio
            FROM meme_raw_telegram r
            JOIN meme_source s ON s.id = r.meme_source_id
            WHERE s.type = 'telegram'
              AND r.stats_fetched_at IS NULL
              AND r.date BETWEEN NOW() - INTERVAL '48 hours' AND NOW() - INTERVAL '20 hours'
            UNION ALL
            (
                SELECT r.id, r.post_id, s.id, s.url,
                       (s.data->'tg_peer'->>'id')::bigint, (s.data->'tg_peer'->>'hash')::bigint, 1,
                       EXISTS (SELECT 1 FROM crossposting cp WHERE cp.meme_id = m.id)::int
                FROM meme m
                JOIN meme_stats ms ON ms.meme_id = m.id
                JOIN meme_raw_telegram r
                    ON r.id = m.raw_meme_id AND r.meme_source_id = m.meme_source_id
                JOIN meme_source s ON s.id = r.meme_source_id
                WHERE s.type = 'telegram'
                  AND r.stats_fetched_at IS NULL
                  AND r.date < NOW() - INTERVAL '48 hours'
                  AND m.type = 'image'
                  AND (
                      (m.status = 'ok' AND ms.nlikes >= 20)
                      OR EXISTS (SELECT 1 FROM crossposting cp WHERE cp.meme_id = m.id)
                  )
                ORDER BY EXISTS (SELECT 1 FROM crossposting cp WHERE cp.meme_id = m.id) DESC,
                         ms.nlikes DESC
                LIMIT :backfill
            )
            ORDER BY old, prio DESC, source_id, post_id
            """
        ),
        {"backfill": SOURCE_STATS_BACKFILL},
    )
    by_source: dict[int, list[SourcePost]] = defaultdict(list)
    for r in _SOURCE_POSTS.validate_python(rows):
        by_source[r["source_id"]].append(r)

    deadline = time.monotonic() + SOURCE_STATS_BUDGET_SECONDS
    fetched = 0
    for source_id, posts in list(by_source.items())[:SOURCE_STATS_MAX_CHANNELS]:
        if time.monotonic() > deadline:
            log.info("Source stats: time budget spent, rest next run")
            break
        src = posts[0]
        username = src["url"].rstrip("/").split("/")[-1]
        try:
            if src["peer_id"]:
                entity = InputPeerChannel(src["peer_id"], src["peer_hash"])
            else:
                entity = await client.get_input_entity(username)
                if isinstance(entity, InputPeerChannel):
                    peer = {"id": entity.channel_id, "hash": entity.access_hash}
                    await execute(
                        text(
                            "UPDATE meme_source SET data = COALESCE(data, '{}'::jsonb) "
                            "|| jsonb_build_object('tg_peer', CAST(:peer AS jsonb)) WHERE id = :id"
                        ),
                        {"peer": json.dumps(peer), "id": source_id},
                    )
            for i in range(0, len(posts), 100):
                chunk = posts[i : i + 100]
                msgs = await client.get_messages(entity, ids=[p["post_id"] for p in chunk])
                fwds = [None if m is None else m.forwards or 0 for m in msgs]
                await execute(
                    text(
                        "UPDATE meme_raw_telegram r SET "
                        "forwards = v.fwd, stats_fetched_at = NOW() "
                        "FROM unnest(CAST(:ids AS int[]), CAST(:fwds AS int[])) AS v(id, fwd) "
                        "WHERE r.id = v.id"
                    ),
                    {"ids": [p["id"] for p in chunk], "fwds": fwds},
                )
                fetched += len(chunk)
        except FloodWaitError as e:
            log.warning("Source stats flood wait %ss at @%s", e.seconds, username)
            if e.seconds > SOURCE_STATS_MAX_FLOOD_WAIT:
                break
            await asyncio.sleep(e.seconds + 1)
        except SessionExpiredError:
            raise
        except Exception as e:
            log.warning("Source stats failed @%s: %s", username, e)
            old_ids = [p["id"] for p in posts if p["old"]]
            if old_ids:
                await execute(
                    text(
                        "UPDATE meme_raw_telegram SET stats_fetched_at = NOW() WHERE id = ANY(:ids)"
                    ),
                    {"ids": old_ids},
                )
            if src["peer_id"]:
                await execute(
                    text("UPDATE meme_source SET data = data - 'tg_peer' WHERE id = :id"),
                    {"id": source_id},
                )
        await asyncio.sleep(1)

    log.info("Source stats: %s posts from %s channels", fetched, len(by_source))
    return fetched


@flow(
    retries=1,
    retry_delay_seconds=60,
    timeout_seconds=600,
    on_failure=[notify_telegram_on_failure],
)
async def collect_channel_stats():
    """Full sweep: post stats + subscriber counts for all channels."""
    log = get_run_logger()

    client = await _with_telethon_client()
    if client is None:
        return

    try:
        for channel_key, channel_username in CHANNELS.items():
            try:
                await _collect_post_stats(client, channel_key, channel_username)
                await _collect_subscriber_count(client, channel_key, channel_username)
            except FloodWaitError as e:
                log.warning("Telethon flood wait: %ss — skipping @%s", e.seconds, channel_username)
            except SessionExpiredError:
                log.exception("Telethon session expired mid-collection")
                return
            except Exception:
                log.exception("Error collecting stats for @%s", channel_username)

        try:
            await _collect_source_post_stats(client)
        except Exception:
            log.exception("Source post stats failed")
    finally:
        await client.disconnect()

    log.info("Channel stats collection complete")


@flow(
    name="Collect Young Channel Stats",
    retries=1,
    retry_delay_seconds=30,
    timeout_seconds=180,
    on_failure=[notify_telegram_on_failure],
)
async def collect_young_channel_stats():
    """Hourly refresh of crossposts younger than 48h, between the 6h full sweeps."""
    log = get_run_logger()
    client = await _with_telethon_client()
    if client is None:
        return

    total = 0
    try:
        for channel_key in CROSSPOST_CHANNEL_KEYS:
            username = CHANNELS[channel_key]
            try:
                total += await _collect_young_crosspost_stats(client, channel_key, username)
            except FloodWaitError as e:
                log.warning("Telethon flood wait: %ss — skipping @%s", e.seconds, username)
            except SessionExpiredError:
                log.error("Telethon session expired mid young-post collection")
                return
            except Exception:
                log.exception("Young-post stats error @%s", username)
    finally:
        await client.disconnect()

    log.info("Young channel stats complete: %s messages refreshed", total)
