import hashlib
import math
import random
from collections.abc import Sequence

from sqlalchemy import RowMapping, text

from src.database import engine, fetch_one
from src.recommendations.candidates import (
    DEMOTE_MIN_REACTIONS,
    DEMOTE_MULTIPLIER,
    SOURCE_AFFINITY_SQL,
)
from src.recommendations.meme_queue import check_queue, get_next_meme_for_user
from src.storage.schemas import MemeData

BROADCAST_RECOMMENDED_BY = "broadcast_reengagement"
BROADCAST_HQ_RECOMMENDED_BY = "broadcast_reengagement_hq"
BROADCAST_EXPLORE_RECOMMENDED_BY = "broadcast_reengagement_explore"
LABELS = {"hq": BROADCAST_HQ_RECOMMENDED_BY, "explore": BROADCAST_EXPLORE_RECOMMENDED_BY}

HQ_SCORE_SQL = f"""-1
            * {SOURCE_AFFINITY_SQL}
            * (MS.nlikes + 1.) / (MS.nlikes + MS.ndislikes + 1.)
            * COALESCE(MS.lr_smoothed, 0.0)"""


def _high_quality_query() -> str:
    return f"""
        SELECT
            M.id
            , M.type
            , M.telegram_file_id
            , M.caption
            , COALESCE(MS.nlikes, 0) AS nlikes
            , {HQ_SCORE_SQL} AS hq_score
            , M.language_code, M.meme_source_id, MS.ndislikes, MS.lr_smoothed
            , UMSS.nlikes AS source_nlikes, UMSS.ndislikes AS source_ndislikes
            , statement_timestamp() AS observed_at
            , MS.updated_at AS meme_stats_updated_at
            , UMSS.updated_at AS source_stats_updated_at
        FROM meme M
        INNER JOIN meme_stats MS
            ON MS.meme_id = M.id
        INNER JOIN user_language L
            ON L.language_code = M.language_code
            AND L.user_id = :user_id
        LEFT JOIN user_meme_reaction R
            ON R.meme_id = M.id
            AND R.user_id = :user_id
        LEFT JOIN user_meme_source_stats UMSS
            ON UMSS.meme_source_id = M.meme_source_id
            AND UMSS.user_id = :user_id
        WHERE 1=1
            AND M.status = 'ok'
            AND M.telegram_file_id IS NOT NULL
            AND R.meme_id IS NULL
            AND (MS.nlikes + MS.ndislikes) >= 15
            AND (MS.nlikes::float / NULLIF(MS.nlikes + MS.ndislikes, 0))
                >= 0.45
        ORDER BY hq_score NULLS LAST, M.id
        LIMIT 3
    """


async def pick_reengagement_meme(user_id: int) -> tuple[MemeData | None, str]:
    """The best unseen meme and its `recommended_by`; without one, the next meme of the feed."""
    row = await fetch_one(text(_high_quality_query()), {"user_id": user_id})
    if row:
        label = BROADCAST_HQ_RECOMMENDED_BY
        return MemeData.model_validate({**row, "recommended_by": label}), label
    await check_queue(user_id)
    return await get_next_meme_for_user(user_id), BROADCAST_RECOMMENDED_BY


async def pick_exploration_meme(
    user_id: int, variant: str, opportunity_id: str
) -> tuple[MemeData | None, str, dict[str, object]]:
    """Pick once for a durably reserved push; the draw repeats for the same opportunity.

    Probabilities are given the recorded pool. That of the queue fallback is unknown, so None.
    """
    if variant not in LABELS or not opportunity_id:
        raise ValueError("variant must be hq or explore, opportunity_id must not be empty")

    rows = await _fetch_exploration_candidates(user_id)
    metadata: dict[str, object] = {
        "policy_version": "push_hq_top3_v1",
        "candidate_ids": [row["id"] for row in rows],
        "candidate_scores": [_finite_score(row["hq_score"]) for row in rows],
        "candidate_features": [_candidate_snapshot(row) for row in rows],
        "feature_version": "materialized_hq_totals_v1",
        "source_demote": {
            "enabled": True,
            "min_reactions": DEMOTE_MIN_REACTIONS,
            "multiplier": DEMOTE_MULTIPLIER,
        },
        "arm_probability": 0.5,
        "fallback_reason": None if rows else "hq_empty",
    }
    if not rows:
        unknown = ("chosen_index", "selection_probability", "joint_probability")
        metadata |= dict.fromkeys((*unknown, "mixture_probability"))
        await check_queue(user_id)
        return await get_next_meme_for_user(user_id), BROADCAST_RECOMMENDED_BY, metadata

    chosen_index, probability = 0, 1.0
    if variant == "explore":
        seed = hashlib.sha256(f"push_hq_top3_v1:item:{user_id}:{opportunity_id}".encode()).digest()
        chosen_index = random.Random(seed).randrange(len(rows))
        probability = 1.0 / len(rows)
    metadata |= {
        "language_code": rows[chosen_index].get("language_code"),
        "chosen_index": chosen_index,
        "selection_probability": probability,
        "joint_probability": 0.5 * probability,
        "mixture_probability": (0.5 if chosen_index == 0 else 0.0) + 0.5 / len(rows),
    }
    label = LABELS[variant]
    meme = MemeData.model_validate({**rows[chosen_index], "recommended_by": label})
    return meme, label, metadata


def _finite_score(value: float | None) -> float | None:
    if value is not None and not math.isfinite(value):
        raise ValueError("nonfinite HQ feature")
    return None if value is None else float(value)


def _candidate_snapshot(row: RowMapping) -> dict[str, object]:
    """The totals this query saw and when they were computed."""
    plain = ("id", "meme_source_id", "language_code", "type", "nlikes", "ndislikes")
    watermarks = ("observed_at", "meme_stats_updated_at", "source_stats_updated_at")
    return {
        **{field: row.get(field) for field in (*plain, "source_nlikes", "source_ndislikes")},
        "lr_smoothed": _finite_score(row.get("lr_smoothed")),
        **{field: row[field].isoformat() if row.get(field) else None for field in watermarks},
    }


async def _fetch_exploration_candidates(user_id: int) -> Sequence[RowMapping]:
    async with engine.begin() as connection:
        await connection.execute(text("SET LOCAL statement_timeout = '4s'"))
        result = await connection.execute(text(_high_quality_query()), {"user_id": user_id})
        return result.mappings().all()
