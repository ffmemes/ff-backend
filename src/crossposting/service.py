"""The posted-meme log and the pick of the next channel post."""

import heapq
import logging
import math
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TypedDict

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from src.crossposting.constants import Channel
from src.crossposting.scoring import (
    AB_ARMS,
    CHANNEL_PARAMS,
    LIVE,
    SCORE_VERSION,
    SRC_PROVEN_BASE,
    SRC_PROVEN_DEPTH,
    TECH_REGEX,
    PoolRow,
    Score,
    factors,
    score,
)
from src.database import (
    crossposting,
    crossposting_decision_log,
    execute,
    fetch_all,
    fetch_all_as,
    fetch_one,
)
from src.storage.schemas import MemeData

logger = logging.getLogger(__name__)


async def log_meme_sent(
    meme_id: int, channel: Channel, telegram_message_id: int, caption: str | None, version: int
) -> None:
    """Keeps the first row of a repost, so source quality is measured on the original post."""
    await execute(
        insert(crossposting)
        .values(
            meme_id=meme_id,
            channel=channel.value,
            telegram_message_id=telegram_message_id,
            caption_text=caption,
            score_version=version,
        )
        .on_conflict_do_nothing()
    )


async def posted_recently(channel: Channel) -> bool:
    """True if this channel just got a post: late scheduled runs must not pile up."""
    query = """
        SELECT 1 FROM crossposting
        WHERE channel = :channel
          AND created_at > NOW() - INTERVAL '60 minutes'
          AND score_version IS DISTINCT FROM 0
        LIMIT 1
    """
    return await fetch_one(text(query), {"channel": channel.value}) is not None


class Post(TypedDict):
    """A post with its forwards at about 24 h and the decision (up to 1 h before) that picked it."""

    meme_id: int
    posted_at: datetime
    telegram_message_id: int
    score_version: int
    f24: int
    policy: str | None
    model_version: int | None
    candidate_pool_size: int | None


_LABELS_QUERY = """
    SELECT cp.meme_id, cp.created_at AS posted_at, cp.telegram_message_id, cp.score_version,
           s.forwards AS f24, d.policy, d.model_version, d.candidate_pool_size
    FROM crossposting cp
    JOIN meme m ON m.id = cp.meme_id
    JOIN LATERAL (
        SELECT s.forwards
        FROM crossposting_snapshots s
        WHERE s.channel = cp.channel
          AND s.telegram_message_id = cp.telegram_message_id
          AND s.snapshot_at BETWEEN cp.created_at + INTERVAL '21 hours'
                                AND cp.created_at + INTERVAL '27 hours'
          AND s.views > 0
          AND s.forwards IS NOT NULL
        ORDER BY ABS(EXTRACT(EPOCH FROM s.snapshot_at - cp.created_at) - 86400)
        LIMIT 1
    ) s ON true
    LEFT JOIN LATERAL (
        SELECT dl.decided_at, dl.policy, dl.model_version, dl.candidate_pool_size
        FROM crossposting_decision_log dl
        WHERE dl.channel = cp.channel
          AND dl.decided_at >= :since
          AND dl.picked_meme_id = cp.meme_id
          AND dl.candidates @> jsonb_build_array(jsonb_build_object('meme_id', cp.meme_id))
        ORDER BY dl.decided_at DESC
        LIMIT 1
    ) d ON cp.created_at BETWEEN d.decided_at AND d.decided_at + INTERVAL '1 hour'
    WHERE cp.channel = :channel
      AND cp.telegram_message_id IS NOT NULL
      AND cp.score_version NOT IN (0, 1)
      AND m.type = 'image'
      AND cp.created_at >= :since
    ORDER BY cp.created_at
"""


async def fetch_labels(channel: str, since: datetime) -> list[Post]:
    return await fetch_all_as(text(_LABELS_QUERY), {"channel": channel, "since": since}, row=Post)


_POOL_QUERY = """
    WITH src_quality AS (
        SELECT
            m.meme_source_id,
            AVG(cp.forwards * SQRT(GREATEST(cp.views, 1) / 100.0)) AS signal
        FROM crossposting cp
        JOIN meme m ON m.id = cp.meme_id
        WHERE cp.channel = :channel
          AND cp.created_at > NOW() - INTERVAL '30 days'
          AND cp.created_at < NOW() - INTERVAL '48 hours'
          AND cp.views > 0
          AND m.type = 'image'
        GROUP BY m.meme_source_id
        HAVING COUNT(*) >= 5
    ),
    recent_src AS (
        SELECT m.meme_source_id
        FROM crossposting cp
        JOIN meme m ON m.id = cp.meme_id
        WHERE cp.channel = :channel
          AND cp.created_at > NOW() - INTERVAL '24 hours'
          AND cp.telegram_message_id IS NOT NULL
    )
    SELECT
        M.id AS meme_id, M.meme_source_id AS source_id, (M.caption IS NOT NULL) AS caption_present,
        MS.nlikes, MS.ndislikes, MS.raw_impr_rank, MS.age_days, MS.nmemes_sent, MS.invited_count,
        SQ.signal::float8 AS src_signal,
        (SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY signal) FROM src_quality)
            AS median_signal
    FROM meme M
    INNER JOIN meme_stats MS ON MS.meme_id = M.id
    LEFT JOIN crossposting CP ON CP.meme_id = M.id AND CP.channel = :channel
    LEFT JOIN src_quality SQ ON SQ.meme_source_id = M.meme_source_id
    WHERE CP.meme_id IS NULL
      AND M.status = 'ok'
      AND M.language_code = :language_code
      AND M.type = 'image'
      AND MS.nlikes >= 5
      AND M.meme_source_id NOT IN (SELECT meme_source_id FROM recent_src)
"""

_SRC_PROVEN_QUERY = """
    SELECT m.id AS meme_id, v.pct
    FROM meme m
    JOIN meme_raw_telegram r ON r.id = m.raw_meme_id AND r.meme_source_id = m.meme_source_id
    JOIN LATERAL (
        SELECT (COUNT(*) FILTER (WHERE o.forwards < r.forwards)
                + 0.5 * COUNT(*) FILTER (WHERE o.forwards = r.forwards))::float / COUNT(*) AS pct
        FROM meme_raw_telegram o
        WHERE o.meme_source_id = r.meme_source_id
          AND o.forwards IS NOT NULL
          AND o.date BETWEEN r.date - INTERVAL '45 days' AND r.date + INTERVAL '45 days'
          AND (o.stats_fetched_at - o.date > INTERVAL '3 days')
              = (r.stats_fetched_at - r.date > INTERVAL '3 days')
        HAVING COUNT(*) >= 10
    ) v ON true
    WHERE m.id = ANY(:meme_ids) AND r.forwards IS NOT NULL
"""

_TECH_QUERY = """
    SELECT id AS meme_id FROM meme
    WHERE id = ANY(:meme_ids)
      AND concat_ws(' ', ocr_result->>'text', ocr_result->>'description') ~* :regex
"""

_SHARE_CLICKS_QUERY = """
    SELECT m.id AS meme_id,
           COUNT(*) AS pre_inbot_share_clicks,
           COUNT(DISTINCT l.user_id) AS pre_inbot_share_click_users
    FROM meme m
    JOIN user_deep_link_log l ON split_part(l.deep_link, '_', 3) = m.id::text
    WHERE m.id = ANY(:meme_ids)
      AND l.created_at < NOW()
      AND l.deep_link ~ '^[ms]_[1-9][0-9]{0,15}_[0-9]+$'
      AND split_part(l.deep_link, '_', 2) <> l.user_id::text
    GROUP BY m.id
"""


async def _about(
    query: str, rows: list[PoolRow], **params: str
) -> dict[int, dict[str, int | float]]:
    """Facts by meme id. Empty on failure: no fact here may block a post."""
    try:
        found = await fetch_all(text(query), {"meme_ids": [r["meme_id"] for r in rows], **params})
    except Exception:
        logger.warning("crosspost inputs failed", exc_info=True)
        return {}
    return {r.pop("meme_id"): r for r in found}


async def _src_proven(rows: list[PoolRow]) -> dict[int, float]:
    found = await _about(_SRC_PROVEN_QUERY, rows)
    return {meme_id: round(r["pct"], 4) for meme_id, r in found.items()}


async def _duel_arm(channel: str) -> Score:
    """Alternate the duel arms over the channel's ranked posts today (MSK)."""
    arms = AB_ARMS[channel]
    query = """
        SELECT COUNT(*) AS n FROM crossposting
        WHERE channel = :channel
          AND score_version NOT IN (0, 1)
          AND created_at >= date_trunc('day', NOW() AT TIME ZONE 'Europe/Moscow')
              AT TIME ZONE 'Europe/Moscow' AT TIME ZONE 'UTC'
    """
    try:
        row = await fetch_one(text(query), {"channel": channel})
    except Exception:
        logger.warning("crosspost duel arm count failed", exc_info=True)
        return random.choice(arms)
    today = (datetime.now(UTC) + timedelta(hours=3)).date()
    return arms[(today.toordinal() + (row["n"] if row else 0)) % len(arms)]


DUEL_FALLBACK_POLICY = "duel_fallback_v1"
POLICY = "score_topN_v1"
LOG_TOP_N = 20


@dataclass(frozen=True, slots=True)
class Pick:
    meme: MemeData
    score_version: int
    policy: str
    candidates: list[dict[str, object]]


def _round(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def _scores(parts: dict[str, float]) -> dict[str, float]:
    rounded = {name: round(value, 4) for name, value in parts.items()}
    return {"final_score": round(math.prod(parts.values()), 6), **rounded}


async def get_next_meme_for_channel(channel: str) -> Pick | None:
    """The next post, with the decision written to the log: docs/adr/0015."""
    params: dict[str, object] = {
        "channel": channel,
        "language_code": CHANNEL_PARAMS[channel].language_code,
    }
    rows = await fetch_all_as(text(_POOL_QUERY), params, row=PoolRow)
    if not rows:
        return None

    proven: dict[int, float] = {}

    def best(n: int, among: list[PoolRow], name: Score) -> list[PoolRow]:
        def order(r: PoolRow) -> tuple[float, int]:
            return -score(r, channel, name, proven.get(r["meme_id"])), r["meme_id"]

        return heapq.nsmallest(n, among, key=order)

    arm = await _duel_arm(channel) if channel in AB_ARMS else LIVE[channel]
    pool, formula, policy = rows, arm, POLICY
    if arm == "v4qf":
        formula = SRC_PROVEN_BASE
        deep = best(SRC_PROVEN_DEPTH, rows, formula)
        proven = await _src_proven(deep)
        pool = [r for r in deep if r["meme_id"] in proven]
    elif arm == "v2t":
        formula = "v2"
        tech = await _about(_TECH_QUERY, rows, regex=TECH_REGEX)
        pool = [r for r in rows if r["meme_id"] in tech]
    if not pool:
        pool, arm, policy = rows, formula, DUEL_FALLBACK_POLICY

    top = best(LOG_TOP_N, pool, arm)
    proven = proven or await _src_proven(top)
    clicks = await _about(_SHARE_CLICKS_QUERY, top)
    candidates: list[dict[str, object]] = [
        {
            **{key: value for key, value in row.items() if key != "median_signal"},
            "src_signal": _round(row["src_signal"]),
            "rank": rank,
            "policy_rank": rank,
            "propensity": 1.0 if rank == 1 else 0.0,
            "src_proven_pct": proven.get(row["meme_id"]),
            "pre_inbot_share_clicks": 0,
            "pre_inbot_share_click_users": 0,
            **clicks.get(row["meme_id"], {}),
            **_scores(factors(row, channel, arm, proven.get(row["meme_id"]))),
        }
        for rank, row in enumerate(top, start=1)
    ]
    query = text("SELECT id, type, telegram_file_id, caption FROM meme WHERE id = :id")
    meme = MemeData.model_validate(await fetch_one(query, {"id": top[0]["meme_id"]}))
    try:
        await execute(
            insert(crossposting_decision_log).values(
                channel=channel,
                picked_meme_id=meme.id,
                score_version=SCORE_VERSION[arm],
                median_signal=_round(top[0]["median_signal"]),
                candidate_pool_size=len(pool),
                candidates=candidates,
                policy=policy,
                top_n=1,
                explore_eps=0.0,
            )
        )
    except Exception:
        logger.exception("The decision for meme %s is not logged", meme.id)
    return Pick(meme, SCORE_VERSION[arm], policy, candidates)
