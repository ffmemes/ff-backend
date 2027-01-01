"""Telethon read of channel posts and source posts: views, forwards, reactions, subscribers.

Every caller shares one client at a time: the StringSession must never run twice at once.
"""

import asyncio
import json
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from functools import partial
from itertools import batched
from typing import TypedDict

from prefect import flow, get_run_logger
from sqlalchemy import func, null, text
from sqlalchemy.dialects.postgresql import insert
from telethon import TelegramClient
from telethon.errors import FloodWaitError, SessionExpiredError
from telethon.sessions import StringSession
from telethon.tl.custom import Message
from telethon.tl.functions.channels import GetFullChannelRequest
from telethon.tl.types import InputPeerChannel

from src.config import settings
from src.database import (
    channel_daily_stats,
    crossposting,
    crossposting_snapshots,
    execute,
    fetch_all,
    fetch_all_as,
)
from src.flows.hooks import notify_telegram_on_failure

CHANNELS = {
    "ffmemes": "ffmemes",
    "tgchannelru": "fastfoodmemes",
    "tgchannelen": "fast_food_memes",
}
FULL_SWEEP_HOURS = 30 * 24
YOUNG_POST_HOURS = 48

SOURCE_STATS_MAX_CHANNELS = 120
SOURCE_STATS_BUDGET_SECONDS = 240
SOURCE_STATS_MAX_FLOOD_WAIT = 30
SOURCE_STATS_BACKFILL = 3000

type Step = Callable[[TelegramClient], Awaitable[None]]


async def _connect() -> TelegramClient | None:
    session, api_id = settings.TELEGRAM_SESSION_STRING, settings.TELEGRAM_API_ID
    if not (session and api_id and settings.TELEGRAM_API_HASH):
        get_run_logger().warning("No Telethon settings (TELEGRAM_API_ID and others), no stats")
        return None
    client = TelegramClient(StringSession(session), api_id, settings.TELEGRAM_API_HASH)
    await client.connect()
    if await client.is_user_authorized():
        return client
    get_run_logger().error("Telethon session expired: run scripts/generate_session_string.py")
    await client.disconnect()
    return None


async def _run(steps: Sequence[Step]) -> None:
    """One failed step does not stop the rest."""
    logger = get_run_logger()
    client = await _connect()
    if client is None:
        return
    try:
        for step in steps:
            try:
                await step(client)
            except Exception:
                logger.exception("Channel stats failed: %s", step)
    finally:
        await client.disconnect()


async def _save_metrics(channel: str, meme_id: int, msg: Message) -> None:
    results = msg.reactions.results if msg.reactions else []
    detail = {getattr(r.reaction, "emoticon", str(r.reaction)): r.count for r in results}
    metrics = {
        "views": msg.views or 0,
        "forwards": msg.forwards or 0,
        "reactions": sum(r.count for r in results),
        "comments": (msg.replies.replies or 0) if msg.replies else 0,
    }
    await execute(
        insert(crossposting_snapshots).values(
            channel=channel,
            meme_id=meme_id,
            telegram_message_id=msg.id,
            reactions_detail=detail or None,
            message_text=(msg.text or "")[:500],
            **metrics,
        )
    )
    await execute(
        crossposting.update()
        .where(crossposting.c.channel == channel, crossposting.c.telegram_message_id == msg.id)
        .values(reactions_detail=detail or null(), stats_updated_at=func.now(), **metrics)
    )


async def _snapshot_posts(
    channel: str, meme_by_message: dict[int, int], client: TelegramClient
) -> None:
    for msg in await client.get_messages(CHANNELS[channel], ids=list(meme_by_message)):
        if msg is not None:
            await _save_metrics(channel, meme_by_message[msg.id], msg)


async def _snapshot_recent_posts(channel: str, hours: int, client: TelegramClient) -> None:
    query = """
        SELECT meme_id, telegram_message_id
        FROM crossposting
        WHERE channel = :channel
          AND telegram_message_id IS NOT NULL
          AND created_at > NOW() - make_interval(hours => :hours)
        ORDER BY created_at DESC
    """
    rows = await fetch_all(text(query), {"channel": channel, "hours": hours})
    if rows:
        known = {r["telegram_message_id"]: r["meme_id"] for r in rows}
        await _snapshot_posts(channel, known, client)


async def _sweep_channel(channel: str, client: TelegramClient) -> None:
    await _snapshot_recent_posts(channel, FULL_SWEEP_HOURS, client)
    full = await client(GetFullChannelRequest(CHANNELS[channel]))
    count = full.full_chat.participants_count
    await execute(
        insert(channel_daily_stats)
        .values(channel=channel, date=datetime.now(UTC).date(), subscriber_count=count)
        .on_conflict_do_update(index_elements=["channel", "date"], set_={"subscriber_count": count})
    )


class SourcePost(TypedDict):
    id: int
    post_id: int
    source_id: int
    url: str
    peer_id: int | None
    peer_hash: int | None
    old: int


_SOURCE_POSTS_QUERY = """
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
               cp.posted::int
        FROM meme m
        JOIN meme_stats ms ON ms.meme_id = m.id
        JOIN meme_raw_telegram r ON r.id = m.raw_meme_id AND r.meme_source_id = m.meme_source_id
        JOIN meme_source s ON s.id = r.meme_source_id
        CROSS JOIN LATERAL (
            SELECT EXISTS (SELECT 1 FROM crossposting cp WHERE cp.meme_id = m.id) AS posted
        ) cp
        WHERE s.type = 'telegram'
          AND r.stats_fetched_at IS NULL
          AND r.date < NOW() - INTERVAL '48 hours'
          AND m.type = 'image'
          AND ((m.status = 'ok' AND ms.nlikes >= 20) OR cp.posted)
        ORDER BY cp.posted DESC, ms.nlikes DESC
        LIMIT :backfill
    )
    ORDER BY old, prio DESC, source_id, post_id
"""


async def _source_peer(client: TelegramClient, source: SourcePost) -> InputPeerChannel:
    """Cached in ``meme_source.data.tg_peer``, see docs/adr/0016."""
    if source["peer_id"]:
        return InputPeerChannel(source["peer_id"], source["peer_hash"])
    peer = await client.get_input_entity(source["url"].rstrip("/").split("/")[-1])
    if isinstance(peer, InputPeerChannel):
        query = """
            UPDATE meme_source SET data = COALESCE(data, '{}'::jsonb)
                || jsonb_build_object('tg_peer', CAST(:peer AS jsonb))
            WHERE id = :id
        """
        cached = json.dumps({"id": peer.channel_id, "hash": peer.access_hash})
        await execute(text(query), {"peer": cached, "id": source["source_id"]})
    return peer


async def _read_source(client: TelegramClient, posts: list[SourcePost]) -> None:
    peer = await _source_peer(client, posts[0])
    query = """
        UPDATE meme_raw_telegram r SET forwards = v.fwd, stats_fetched_at = NOW()
        FROM unnest(CAST(:ids AS int[]), CAST(:fwds AS int[])) AS v(id, fwd)
        WHERE r.id = v.id
    """
    for chunk in batched(posts, 100, strict=False):
        messages = await client.get_messages(peer, ids=[p["post_id"] for p in chunk])
        fwds = [None if m is None else m.forwards or 0 for m in messages]
        await execute(text(query), {"ids": [p["id"] for p in chunk], "fwds": fwds})


async def _give_up_on_source(posts: list[SourcePost]) -> None:
    """Old posts are not retried, a cached peer is resolved again next time."""
    await execute(
        text("UPDATE meme_raw_telegram SET stats_fetched_at = NOW() WHERE id = ANY(:ids)"),
        {"ids": [p["id"] for p in posts if p["old"]]},
    )
    await execute(
        text("UPDATE meme_source SET data = data - 'tg_peer' WHERE id = :id AND data ? 'tg_peer'"),
        {"id": posts[0]["source_id"]},
    )


async def _collect_source_post_stats(client: TelegramClient) -> None:
    """Read source posts aged 20-48h, then older posts behind posted or liked memes."""
    by_source: dict[int, list[SourcePost]] = defaultdict(list)
    params: dict[str, object] = {"backfill": SOURCE_STATS_BACKFILL}
    for post in await fetch_all_as(text(_SOURCE_POSTS_QUERY), params, row=SourcePost):
        by_source[post["source_id"]].append(post)

    logger = get_run_logger()
    deadline = time.monotonic() + SOURCE_STATS_BUDGET_SECONDS
    for posts in list(by_source.values())[:SOURCE_STATS_MAX_CHANNELS]:
        if time.monotonic() > deadline:
            break
        pause = 1
        try:
            await _read_source(client, posts)
        except FloodWaitError as error:
            logger.warning("Source stats: flood wait %s s", error.seconds)
            if error.seconds > SOURCE_STATS_MAX_FLOOD_WAIT:
                break
            pause += error.seconds + 1
        except SessionExpiredError:
            raise
        except Exception:
            logger.exception("No stats of source %s", posts[0]["url"])
            await _give_up_on_source(posts)
        await asyncio.sleep(pause)


async def snapshot_new_post(channel: str, telegram_message_id: int, meme_id: int) -> None:
    """The first snapshot right after the post; a failure must not fail the posting flow."""
    logger = get_run_logger()
    try:
        await _run([partial(_snapshot_posts, channel, {telegram_message_id: meme_id})])
    except Exception:
        logger.exception("No first snapshot of meme %s in %s", meme_id, channel)


@flow(
    retries=1, retry_delay_seconds=60, timeout_seconds=600, on_failure=[notify_telegram_on_failure]
)
async def collect_channel_stats() -> None:
    """Full sweep: post stats and subscriber counts of all channels, then source posts."""
    sweeps = [partial(_sweep_channel, channel) for channel in CHANNELS]
    await _run([*sweeps, _collect_source_post_stats])


@flow(
    name="Collect Young Channel Stats",
    retries=1,
    retry_delay_seconds=30,
    timeout_seconds=180,
    on_failure=[notify_telegram_on_failure],
)
async def collect_young_channel_stats() -> None:
    """Hourly refresh of crossposts younger than 48h, between the 6h full sweeps."""
    channels = [channel for channel in CHANNELS if channel != "ffmemes"]
    await _run([partial(_snapshot_recent_posts, c, YOUNG_POST_HOURS) for c in channels])
