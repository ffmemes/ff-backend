"""The posted-meme log and the pick of the next channel post."""

import heapq
import logging
import math
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import NotRequired, TypedDict

from pydantic import TypeAdapter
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
    fetch_one,
)
from src.storage.schemas import MemeData

logger = logging.getLogger(__name__)


async def log_meme_sent(
    meme_id: int,
    channel: Channel,
    telegram_message_id: int | None = None,
    caption_text: str | None = None,
    score_version: int = 1,
) -> None:
    """Keeps the first row of a repost, so source quality is measured on the original post."""
    await execute(
        insert(crossposting)
        .values(
            meme_id=meme_id,
            channel=channel.value,
            telegram_message_id=telegram_message_id,
            caption_text=caption_text,
            score_version=score_version,
        )
        .on_conflict_do_nothing()
    )


CATCH_UP_GAP_MINUTES = 60


async def posted_recently(channel: Channel) -> bool:
    """True if this channel just got a post: late scheduled runs must not pile up."""
    row = await fetch_one(
        text(
            """
            SELECT 1 FROM crossposting
            WHERE channel = :channel
              AND created_at > NOW() - make_interval(mins => :minutes)
              AND score_version IS DISTINCT FROM 0
            LIMIT 1
            """
        ),
        {"channel": channel.value, "minutes": CATCH_UP_GAP_MINUTES},
    )
    return row is not None


class Post(TypedDict):
    """A labeled post; the digest adds the decision that picked it."""

    meme_id: int
    posted_at: datetime
    telegram_message_id: int
    score_version: int
    f24: int
    policy: NotRequired[str | None]
    model_version: NotRequired[int | None]
    candidate_pool_size: NotRequired[int | None]


_LABELS_QUERY = """
    SELECT cp.meme_id, cp.created_at AS posted_at,
           cp.telegram_message_id, cp.score_version, s.forwards AS f24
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
    WHERE cp.channel = :channel
      AND cp.telegram_message_id IS NOT NULL
      AND cp.score_version NOT IN (0, 1)
      AND m.type = 'image'
      AND cp.created_at >= :since
"""


_POSTS = TypeAdapter(list[Post])


async def fetch_labels(channel: str, since: datetime) -> list[Post]:
    """Posts of ``channel`` since ``since`` with their forwards at about 24 h."""
    params = {"channel": channel, "since": since}
    return _POSTS.validate_python(await fetch_all(text(_LABELS_QUERY), params))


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
          AND cp.views IS NOT NULL
          AND cp.views > 0
          AND m.type = 'image'
        GROUP BY m.meme_source_id
        HAVING COUNT(*) >= 5
    ),
    src_median AS (
        SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY signal) AS m_signal
        FROM src_quality
    ),
    recent_src AS (
        SELECT DISTINCT m2.meme_source_id
        FROM crossposting cp2
        JOIN meme m2 ON m2.id = cp2.meme_id
        WHERE cp2.channel = :channel
          AND cp2.created_at > NOW() - INTERVAL '24 hours'
          AND cp2.telegram_message_id IS NOT NULL
    )
    SELECT
        M.id, M.meme_source_id, (M.caption IS NOT NULL) AS has_caption,
        MS.nlikes, MS.ndislikes, MS.raw_impr_rank,
        MS.age_days, MS.nmemes_sent, MS.invited_count,
        SQ.signal AS src_signal,
        (SELECT m_signal FROM src_median) AS median_signal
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

_POOL_ROWS = TypeAdapter(list[PoolRow])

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


async def _src_proven(rows: list[PoolRow]) -> dict[int, float]:
    """Source-post forwards percentile by meme id; empty on failure, which scores as 1.0."""
    try:
        found = await fetch_all(text(_SRC_PROVEN_QUERY), {"meme_ids": [r["id"] for r in rows]})
    except Exception:
        logger.warning("crosspost src_proven inputs failed", exc_info=True)
        return {}
    return {r["meme_id"]: round(float(r["pct"]), 4) for r in found}


_TECH_QUERY = """
    SELECT id FROM meme
    WHERE id = ANY(:meme_ids)
      AND concat_ws(' ', ocr_result->>'text', ocr_result->>'description') ~* :regex
"""


async def _tech_rows(rows: list[PoolRow]) -> list[PoolRow]:
    try:
        found = await fetch_all(
            text(_TECH_QUERY), {"meme_ids": [r["id"] for r in rows], "regex": TECH_REGEX}
        )
    except Exception:
        logger.warning("crosspost tech filter failed", exc_info=True)
        return []
    ids = {r["id"] for r in found}
    return [r for r in rows if r["id"] in ids]


class ShareClicks(TypedDict):
    meme_id: int
    pre_inbot_share_clicks: int
    pre_inbot_share_click_users: int


_SHARE_CLICKS = TypeAdapter(list[ShareClicks])

_SHARE_CLICKS_QUERY = """
    SELECT m.id AS meme_id,
           share_clicks.pre_inbot_share_clicks,
           share_clicks.pre_inbot_share_click_users
    FROM meme m
    CROSS JOIN LATERAL (
        SELECT
            COUNT(*) AS pre_inbot_share_clicks,
            COUNT(DISTINCT user_id) AS pre_inbot_share_click_users
        FROM user_deep_link_log udll
        CROSS JOIN LATERAL (
            SELECT substring(
                udll.deep_link FROM ('^[ms]_([1-9][0-9]{0,18})_' || m.id || '$')
            ) AS sharer_id
        ) share_link
        WHERE udll.created_at < NOW()
          AND CASE
              WHEN share_link.sharer_id IS NULL THEN false
              WHEN length(share_link.sharer_id) = 19
                AND share_link.sharer_id > '9223372036854775807' THEN false
              ELSE udll.user_id <> share_link.sharer_id::bigint
          END
    ) share_clicks
    WHERE m.id = ANY(:meme_ids)
"""


async def _share_clicks(rows: list[PoolRow]) -> dict[int, ShareClicks]:
    """Logged only, so a failure must not block posting."""
    try:
        found = await fetch_all(text(_SHARE_CLICKS_QUERY), {"meme_ids": [r["id"] for r in rows]})
    except Exception:
        logger.warning("crosspost share click inputs failed", exc_info=True)
        return {}
    return {r["meme_id"]: r for r in _SHARE_CLICKS.validate_python(found)}


DUEL_FALLBACK_POLICY = "duel_fallback_v1"
POLICY = "score_topN_v1"
LOG_TOP_N = 20


async def _duel_arm(channel: str) -> Score:
    """Alternate the duel arms over the channel's ranked posts today (MSK)."""
    arms = AB_ARMS[channel]
    try:
        row = await fetch_one(
            text(
                "SELECT COUNT(*) AS n FROM crossposting WHERE channel = :channel"
                " AND score_version NOT IN (0, 1)"
                " AND created_at >= date_trunc('day', NOW() AT TIME ZONE 'Europe/Moscow')"
                " AT TIME ZONE 'Europe/Moscow' AT TIME ZONE 'UTC'"
            ),
            {"channel": channel},
        )
    except Exception:
        logger.warning("crosspost duel arm count failed", exc_info=True)
        return random.choice(arms)
    today = (datetime.now(UTC) + timedelta(hours=3)).date()
    return arms[(today.toordinal() + int(row["n"] if row else 0)) % len(arms)]


@dataclass(frozen=True, slots=True)
class Pick:
    meme: MemeData
    channel: str
    score_version: int
    median_signal: float | None
    pool_size: int
    candidates: list[dict[str, object]]
    policy: str


def _round(x: float | None, nd: int) -> float | None:
    return None if x is None else round(x, nd)


def _log_candidate(
    row: PoolRow,
    rank: int,
    parts: dict[str, float],
    src_proven_pct: float | None,
    clicks: ShareClicks | None,
) -> dict[str, object]:
    return {
        "meme_id": row["id"],
        "source_id": row["meme_source_id"],
        "rank": rank,
        "policy_rank": rank,
        "propensity": 1.0 if rank == 1 else 0.0,
        "nlikes": row["nlikes"],
        "ndislikes": row["ndislikes"],
        "raw_impr_rank": row["raw_impr_rank"],
        "age_days": row["age_days"],
        "nmemes_sent": row["nmemes_sent"],
        "invited_count": row["invited_count"],
        "caption_present": row["has_caption"],
        "src_signal": _round(row["src_signal"], 4),
        "src_proven_pct": src_proven_pct,
        "pre_inbot_share_clicks": clicks["pre_inbot_share_clicks"] if clicks else 0,
        "pre_inbot_share_click_users": clicks["pre_inbot_share_click_users"] if clicks else 0,
        "final_score": round(math.prod(parts.values()), 6),
        **{name: round(value, 4) for name, value in parts.items()},
    }


async def get_next_meme_for_channel(channel: str) -> Pick | None:
    params = {"channel": channel, "language_code": CHANNEL_PARAMS[channel].language_code}
    rows = _POOL_ROWS.validate_python(await fetch_all(text(_POOL_QUERY), params))
    if not rows:
        return None

    arm = await _duel_arm(channel) if channel in AB_ARMS else LIVE[channel]
    pool, formula = rows, arm
    proven: dict[int, float] = {}

    def best(n: int, among: list[PoolRow], name: Score) -> list[PoolRow]:
        return heapq.nsmallest(
            n, among, key=lambda r: (-score(r, channel, name, proven.get(r["id"])), r["id"])
        )

    match arm:
        case "v4qf":
            deep = best(SRC_PROVEN_DEPTH, rows, SRC_PROVEN_BASE)
            proven = await _src_proven(deep)
            pool, formula = [r for r in deep if r["id"] in proven], SRC_PROVEN_BASE
        case "v2t":
            pool, formula = await _tech_rows(rows), "v2"
        case "v2" | "v4q":
            pass
    reads_wanted = arm != "v4qf"
    policy = POLICY
    if not pool:
        arm, pool, policy = formula, rows, DUEL_FALLBACK_POLICY

    top = best(LOG_TOP_N, pool, arm)
    if reads_wanted:
        proven = await _src_proven(top)
    clicks = await _share_clicks(top)
    picked = await fetch_one(
        text("SELECT id, type, telegram_file_id, caption FROM meme WHERE id = :id"),
        {"id": top[0]["id"]},
    )
    return Pick(
        meme=MemeData.model_validate(picked),
        channel=channel,
        score_version=SCORE_VERSION[arm],
        median_signal=_round(top[0]["median_signal"], 4),
        pool_size=len(pool),
        candidates=[
            _log_candidate(
                row,
                rank,
                factors(row, channel, arm, proven.get(row["id"])),
                proven.get(row["id"]),
                clicks.get(row["id"]),
            )
            for rank, row in enumerate(top, start=1)
        ],
        policy=policy,
    )


async def log_ranker_decision(pick: Pick) -> None:
    await execute(
        insert(crossposting_decision_log).values(
            channel=pick.channel,
            picked_meme_id=pick.meme.id,
            score_version=pick.score_version,
            median_signal=pick.median_signal,
            candidate_pool_size=pick.pool_size,
            candidates=pick.candidates,
            policy=pick.policy,
            top_n=1,
            explore_eps=0.0,
        )
    )
