import logging
from typing import Any

from sqlalchemy import text

from src.database import fetch_all
from src.recommendations.utils import (
    disliked_source_demote_sql,
    exclude_meme_ids_sql_filter,
)

logger = logging.getLogger(__name__)

# Quality thresholds for the goat pool.
# Memes must have enough data and age to be considered "greatest of all time".
GOAT_MIN_REACTIONS = 10  # (nlikes + ndislikes) — enough statistical signal
GOAT_MIN_LR = 0.20  # lr_smoothed — minimum proven like rate
GOAT_MIN_AGE_DAYS = 3  # days since created_at — must have aged enough to accumulate reactions
TEXT_LIGHT_MAX_OCR_WORDS = 30
# Cold-start first-impression floors (raw LR, not bias-corrected lr_smoothed).
# 7d prod: cold_start_explore_guarded LR ~18% — raise the bar so phase-1 only
# serves memes the crowd already likes at a majority rate.
COLD_START_EXPLORE_MIN_EXPLICIT_REACTIONS = 25
COLD_START_EXPLORE_MIN_LR_SMOOTHED = 0.10
COLD_START_EXPLORE_MIN_RAW_LIKE_RATE = 0.50
COLD_START_GUARDRAIL_SOURCE_URLS = (
    "https://vk.com/dfzwe4",
    "https://vk.com/eternalclassic",
    "https://t.me/ukrmemesmineproblemes",
    "https://t.me/hindi_jokes_desi_memes",
)
COLD_START_EXPLORE_RECOMMENDED_BY = "cold_start_explore"
COLD_START_ADAPT_RECOMMENDED_BY = "cold_start_adapt"
COLD_START_EXPLORE_GUARDED_RECOMMENDED_BY = "cold_start_explore_guarded"
COLD_START_ADAPT_GUARDED_RECOMMENDED_BY = "cold_start_adapt_guarded"
COLD_START_RECOMMENDED_BY = frozenset(
    {
        COLD_START_EXPLORE_RECOMMENDED_BY,
        COLD_START_ADAPT_RECOMMENDED_BY,
        COLD_START_EXPLORE_GUARDED_RECOMMENDED_BY,
        COLD_START_ADAPT_GUARDED_RECOMMENDED_BY,
    }
)

# A moderator skip means "don't spend another moderator on this meme": the pool
# holds unseen memes and memes with at least as many likes as dislikes, until
# they have enough reactions for the regular engines.
LOW_SENT_POOL_MAX_REACTIONS = 10
# One channel can post dozens of new memes at once and fill the whole pool. A batch of 15
# has room for 4 memes of one source with SOURCE_GAP others between them.
LOW_SENT_MAX_PER_SOURCE = 4
LOW_SENT_POOL_STATS_SQL = f"""
            COALESCE(MS.nlikes, 0) + COALESCE(MS.ndislikes, 0) < {LOW_SENT_POOL_MAX_REACTIONS}
            AND COALESCE(MS.nlikes, 0) >= COALESCE(MS.ndislikes, 0)
"""
# meme_stats lags by up to ~15 min, so recent pool votes are read live. A meme
# that was just sent and is still waiting for its vote also sits out.
LOW_SENT_POOL_LIVE_VOTES_HOURS = 2
LOW_SENT_LIVE_REJECTED_SQL = f"""
            SELECT meme_id
            FROM user_meme_reaction
            WHERE recommended_by = 'low_sent_pool'
                AND sent_at > NOW() - INTERVAL '{LOW_SENT_POOL_LIVE_VOTES_HOURS} hours'
            GROUP BY meme_id
            HAVING COUNT(*) FILTER (WHERE reaction_id IS DISTINCT FROM 1)
                > COUNT(*) FILTER (WHERE reaction_id = 1)
"""

TEXT_LIGHT_OCR_FILTER_SQL = "AND MS.ocr_words <= :text_light_max_ocr_words"
SOURCE_JOIN_SQL = "INNER JOIN meme_source S ON S.id = MS.meme_source_id"
COLD_START_GUARDRAIL_SOURCE_FILTER_SQL = "AND NOT (S.url = ANY(:cold_start_guardrail_source_urls))"


def _unseen_memes_query(
    *,
    where: str,
    order_by: str,
    exclude_meme_ids: list[int],
    joins: str = "",
    ctes: str = "",
) -> str:
    """`where`, `order_by` and `joins` may use MS (meme_stats) and UMSS (user_meme_source_stats)."""
    return f"""
        WITH {ctes}
        RANKED AS (
            SELECT *
            FROM unnest(ARRAY(
                SELECT MS.meme_id
                FROM meme_stats MS
                INNER JOIN user_language L
                    ON L.language_code = MS.language_code
                    AND L.user_id = :user_id

                LEFT JOIN user_meme_source_stats UMSS
                    ON UMSS.meme_source_id = MS.meme_source_id
                    AND UMSS.user_id = :user_id
                {joins}

                WHERE MS.status = 'ok'
                    AND NOT EXISTS (
                        SELECT 1
                        FROM user_meme_reaction R
                        WHERE R.user_id = :user_id
                            AND R.meme_id = MS.meme_id
                    )
                    {where}
                    {exclude_meme_ids_sql_filter(exclude_meme_ids, "MS.meme_id")}
                ORDER BY {order_by}, MS.meme_id
                LIMIT :limit
            )) WITH ORDINALITY AS RANKED(meme_id, ranking)
        )

        SELECT
            M.id
            , M.type, M.telegram_file_id, M.caption, M.meme_source_id
            , :recommended_by AS recommended_by
            , MS.nlikes

        FROM RANKED
        INNER JOIN meme M
            ON M.id = RANKED.meme_id
            AND M.status = 'ok'
        INNER JOIN meme_stats MS
            ON MS.meme_id = RANKED.meme_id
        ORDER BY RANKED.ranking
    """


def _build_params(
    user_id: int,
    limit: int,
    exclude_meme_ids: list[int],
    **extra,
) -> dict[str, Any]:
    """Build the standard params dict for candidate queries."""
    params: dict[str, Any] = {"user_id": user_id, "limit": limit, **extra}
    if exclude_meme_ids:
        params["exclude_meme_ids"] = exclude_meme_ids
    return params


def _cold_start_recommended_by(engine: str, candidate_guardrails_enabled: bool) -> str:
    if engine == COLD_START_EXPLORE_RECOMMENDED_BY and candidate_guardrails_enabled:
        return COLD_START_EXPLORE_GUARDED_RECOMMENDED_BY
    if engine == COLD_START_ADAPT_RECOMMENDED_BY and candidate_guardrails_enabled:
        return COLD_START_ADAPT_GUARDED_RECOMMENDED_BY
    return engine


def _cold_start_guardrail_source_filter(candidate_guardrails_enabled: bool) -> str:
    return COLD_START_GUARDRAIL_SOURCE_FILTER_SQL if candidate_guardrails_enabled else ""


def _cold_start_params(
    user_id: int,
    limit: int,
    exclude_meme_ids: list[int],
    *,
    engine: str,
    candidate_guardrails_enabled: bool,
) -> dict[str, Any]:
    params = _build_params(
        user_id,
        limit,
        exclude_meme_ids,
        recommended_by=_cold_start_recommended_by(engine, candidate_guardrails_enabled),
        text_light_max_ocr_words=TEXT_LIGHT_MAX_OCR_WORDS,
    )
    if candidate_guardrails_enabled:
        params["cold_start_guardrail_source_urls"] = list(COLD_START_GUARDRAIL_SOURCE_URLS)
    return params


async def best_uploaded_memes(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
):
    query = _unseen_memes_query(
        joins=SOURCE_JOIN_SQL,
        where="AND S.type = 'user upload'",
        order_by=f"""-1
            * COALESCE((UMSS.nlikes + 1.) / (UMSS.nlikes + UMSS.ndislikes + 1.), 0.5)
            * {disliked_source_demote_sql()}
            * (MS.nlikes + 1.) / (MS.nlikes + MS.ndislikes + 1.)
            * MS.share_weight
            NULLS LAST""",
        exclude_meme_ids=exclude_meme_ids,
    )
    params = _build_params(user_id, limit, exclude_meme_ids, recommended_by="best_uploaded_memes")
    return await fetch_all(text(query), params)


async def like_spread_and_recent_memes(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
):
    query = _unseen_memes_query(
        where="""
                AND MS.nlikes > MS.ndislikes
                AND MS.raw_impr_rank = 0""",
        order_by=f"""-1
            * (MS.nlikes - MS.ndislikes) / (MS.nmemes_sent + 1.)
            * MS.share_weight
            * {disliked_source_demote_sql()}""",
        exclude_meme_ids=exclude_meme_ids,
    )
    params = _build_params(
        user_id, limit, exclude_meme_ids, recommended_by="like_spread_and_recent"
    )
    return await fetch_all(text(query), params)


async def _get_lr_smoothed_candidates(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
    min_sends: int = 0,
    recommended_by: str = "lr_smoothed",
    text_light: bool = False,
):
    """
    Uses the following score to rank memes

    score = Like Rate Smoothed * User-Source Like Rate * Share Weight

    Args:
        min_sends: minimum nmemes_sent to filter for statistical confidence.
            Use min_sends=10 for cold start to ensure battle-tested memes.
    """

    min_sends_filter = "AND MS.nmemes_sent >= :min_sends" if min_sends > 0 else ""
    text_light_filter = TEXT_LIGHT_OCR_FILTER_SQL if text_light else ""

    query = _unseen_memes_query(
        where=f"""
                AND MS.nlikes > 1
                {min_sends_filter}
                {text_light_filter}""",
        order_by=f"""-1
            * COALESCE((UMSS.nlikes + 1.) / (UMSS.nlikes + UMSS.ndislikes + 1.), 0.5)
            * {disliked_source_demote_sql()}
            * MS.lr_smoothed
            * CASE WHEN MS.lr_smoothed > 0 THEN MS.share_weight ELSE 1 END""",
        exclude_meme_ids=exclude_meme_ids,
    )
    params = _build_params(user_id, limit, exclude_meme_ids, recommended_by=recommended_by)
    if min_sends > 0:
        params["min_sends"] = int(min_sends)
    if text_light:
        params["text_light_max_ocr_words"] = TEXT_LIGHT_MAX_OCR_WORDS
    return await fetch_all(text(query), params)


async def get_lr_smoothed(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
    min_sends: int = 0,
):
    return await _get_lr_smoothed_candidates(
        user_id,
        limit,
        exclude_meme_ids,
        min_sends=min_sends,
        recommended_by="lr_smoothed",
        text_light=False,
    )


async def get_text_light_lr_smoothed(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
    min_sends: int = 0,
):
    return await _get_lr_smoothed_candidates(
        user_id,
        limit,
        exclude_meme_ids,
        min_sends=min_sends,
        recommended_by="text_light_lr_smoothed",
        text_light=True,
    )


async def get_es_ranked(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
):
    """Ranks memes by engagement_score * user-source affinity.

    Same structure as lr_smoothed but uses engagement_score which
    accounts for reaction timing (fast skip = -0.5, slow dislike = -1.0)
    and skip detection (-0.3).
    """

    query = _unseen_memes_query(
        where="AND MS.engagement_score > 0",
        order_by=f"""-1
            * COALESCE((UMSS.nlikes + 1.) / (UMSS.nlikes + UMSS.ndislikes + 1.), 0.5)
            * {disliked_source_demote_sql()}
            * MS.engagement_score
            * MS.share_weight""",
        exclude_meme_ids=exclude_meme_ids,
    )
    params = _build_params(user_id, limit, exclude_meme_ids, recommended_by="es_ranked")
    return await fetch_all(text(query), params)


async def goat(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
):
    query = _unseen_memes_query(
        joins="""
                INNER JOIN meme_source_stats MSS
                    ON MSS.meme_source_id = MS.meme_source_id
                INNER JOIN meme G
                    ON G.id = MS.meme_id""",
        where=f"""
                AND UMSS.user_id IS NOT NULL
                AND (MS.nlikes + MS.ndislikes) >= {GOAT_MIN_REACTIONS}
                AND MS.lr_smoothed >= {GOAT_MIN_LR}
                AND G.created_at <= NOW() - INTERVAL '{GOAT_MIN_AGE_DAYS} days'""",
        order_by=f"""-1.0
            * (MS.nlikes - MS.ndislikes)::float / (MS.nmemes_sent + 1)
            * MS.lr_smoothed
            * (MS.nlikes + MS.ndislikes)::float / (MS.nmemes_sent + 1)
            * CASE WHEN MS.sec_to_react BETWEEN 2 AND 10 THEN 1 ELSE 0.6 END
            * MS.share_weight
            * CASE WHEN MS.raw_impr_rank < 1 THEN 1 ELSE 0.8 END
            * (MSS.nlikes + MSS.ndislikes)::float / (MSS.nmemes_sent_events + 1.)
            * (UMSS.nlikes + 1.)::float / (UMSS.nlikes + UMSS.ndislikes + 1.)
            * {disliked_source_demote_sql()}""",
        exclude_meme_ids=exclude_meme_ids,
    )
    params = _build_params(user_id, limit, exclude_meme_ids, recommended_by="goat")
    return await fetch_all(text(query), params)


async def get_recently_liked(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
):
    query = f"""
        WITH EVENTS AS (
            SELECT *
            FROM user_meme_reaction UMR
            WHERE reaction_id = 1
            ORDER BY sent_at DESC
            LIMIT 10000
        )
        , CANDIDATES AS (
            SELECT meme_id AS id
            FROM EVENTS
            GROUP BY meme_id
            HAVING COUNT(*) > 1
            ORDER BY COUNT(*) DESC
        )

        SELECT
            M.id
            , M.type, M.telegram_file_id, M.caption, M.meme_source_id
            , 'recently_liked' AS recommended_by
            , COALESCE(MS.nlikes, 0) AS nlikes

        FROM CANDIDATES C
        INNER JOIN meme M
            ON M.id = C.id
        LEFT JOIN meme_stats MS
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
            AND R.meme_id IS NULL
            {exclude_meme_ids_sql_filter(exclude_meme_ids)}
        -- Prefer non-disliked sources first (demote mult 1.0 before 0.15)
        ORDER BY
            {disliked_source_demote_sql()} DESC
            -- shared memes first, rarely forwarded ones last, the rest from the newest
            , CASE WHEN MS.share_weight BETWEEN 1 AND 1.2 THEN 1
                ELSE COALESCE(MS.share_weight, 1) END DESC
            , M.id DESC
        LIMIT :limit
    """
    return await fetch_all(text(query), _build_params(user_id, limit, exclude_meme_ids))


async def cold_start_explore(
    user_id: int,
    limit: int = 5,
    exclude_meme_ids: list[int] = [],
    candidate_guardrails_enabled: bool = False,
):
    """Phase 1 cold start: quality-first selection for new user first impression.

    Serves memes with proven social proof (>=20 explicit reactions) and
    positive user-bias-corrected like rate. New users need the bot's best
    content first — maximising per-meme quality gives the best chance of a
    good first impression before Phase 2 adapts to their taste via real
    reactions.

    lr_smoothed is user-bias-corrected and centered around 0 (not a raw
    like rate). A value of 0.10 means the meme is liked ~10pp above what
    each user's personal average would predict — a strong positive signal.
    The previous threshold of 0.40 was far too high and left the pool empty
    because even universally-liked memes rarely exceed ~0.20 after bias
    correction.

    Used for memes 1-5 (first impression).
    """

    query = _unseen_memes_query(
        joins=SOURCE_JOIN_SQL,
        where=f"""
                AND (MS.nlikes + MS.ndislikes) >= :cold_start_explore_min_reactions
                AND MS.lr_smoothed >= :cold_start_explore_min_lr_smoothed
                AND (MS.nlikes::float / NULLIF(MS.nlikes + MS.ndislikes, 0))
                    >= :cold_start_explore_min_raw_like_rate
                {TEXT_LIGHT_OCR_FILTER_SQL}
                {_cold_start_guardrail_source_filter(candidate_guardrails_enabled)}""",
        order_by="""MS.lr_smoothed DESC NULLS LAST,
                 (MS.nlikes::float / NULLIF(MS.nlikes + MS.ndislikes, 0)) DESC,
                 (MS.nlikes + MS.ndislikes) DESC""",
        exclude_meme_ids=exclude_meme_ids,
    )
    params = _cold_start_params(
        user_id,
        limit,
        exclude_meme_ids,
        engine=COLD_START_EXPLORE_RECOMMENDED_BY,
        candidate_guardrails_enabled=candidate_guardrails_enabled,
    )
    params.update(
        {
            "cold_start_explore_min_reactions": COLD_START_EXPLORE_MIN_EXPLICIT_REACTIONS,
            "cold_start_explore_min_lr_smoothed": COLD_START_EXPLORE_MIN_LR_SMOOTHED,
            "cold_start_explore_min_raw_like_rate": COLD_START_EXPLORE_MIN_RAW_LIKE_RATE,
        }
    )
    return await fetch_all(text(query), params)


async def cold_start_adapt(
    user_id: int,
    limit: int = 15,
    exclude_meme_ids: list[int] = [],
    candidate_guardrails_enabled: bool = False,
):
    """Phase 2 cold start: adapt to user's reactions in real-time.

    Reads raw user_meme_reaction (bypasses 15-min stats delay) to calculate
    per-source weights. Liked source gets boosted, disliked gets penalized
    (floor weight 0.1 — never zero). Memes ranked by lr_smoothed * source_weight.

    30% exploration: sources with no reactions get neutral weight (0.5).

    Used for memes 6-15 (early personalization).
    """

    score = "-1 * GREATEST(COALESCE(RR.raw_weight, 0) + 0.5, 0.1) * MS.lr_smoothed"
    query = _unseen_memes_query(
        ctes="""recent_reactions AS (
            SELECT
                M.meme_source_id,
                SUM(CASE WHEN UMR.reaction_id = 1 THEN 1.0 ELSE -0.5 END) AS raw_weight
            FROM (
                SELECT meme_id, reaction_id
                FROM user_meme_reaction
                WHERE user_id = :user_id
                ORDER BY sent_at DESC
                LIMIT 15
            ) UMR
            INNER JOIN meme M ON M.id = UMR.meme_id
            GROUP BY M.meme_source_id
        ),""",
        joins=f"""{SOURCE_JOIN_SQL}
            LEFT JOIN recent_reactions RR
                ON RR.meme_source_id = MS.meme_source_id""",
        where=f"""
                AND MS.nlikes > 1
                AND MS.nmemes_sent >= 10
                {TEXT_LIGHT_OCR_FILTER_SQL}
                {_cold_start_guardrail_source_filter(candidate_guardrails_enabled)}""",
        # Best two memes of every source first, then the next two, and so on: the weight
        # has no cap, so one liked source used to fill the whole list.
        order_by=f"""(ROW_NUMBER() OVER (
                PARTITION BY MS.meme_source_id
                ORDER BY {score}, MS.meme_id
            ) - 1) / 2,
            {score}""",
        exclude_meme_ids=exclude_meme_ids,
    )
    return await fetch_all(
        text(query),
        _cold_start_params(
            user_id,
            limit,
            exclude_meme_ids,
            engine=COLD_START_ADAPT_RECOMMENDED_BY,
            candidate_guardrails_enabled=candidate_guardrails_enabled,
        ),
    )


async def low_sent_pool(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
):
    """New memes that need votes, for moderators only."""
    reactions = "(COALESCE(MS.nlikes, 0) + COALESCE(MS.ndislikes, 0))"
    least_seen_first = f"{reactions}, COALESCE(MS.nmemes_sent, 0), M.id"
    query = f"""
        WITH live_rejected AS MATERIALIZED (
            {LOW_SENT_LIVE_REJECTED_SQL}
        )
        SELECT id, type, telegram_file_id, caption, meme_source_id, recommended_by, nlikes
        FROM (
        SELECT
            M.id,
            M.type,
            M.telegram_file_id,
            M.caption,
            M.meme_source_id,
            'low_sent_pool' AS recommended_by,
            COALESCE(MS.nlikes, 0) AS nlikes,
            ROW_NUMBER() OVER (ORDER BY {least_seen_first}) AS pool_rank,
            ROW_NUMBER() OVER (
                PARTITION BY M.meme_source_id ORDER BY {least_seen_first}
            ) AS source_rank
        FROM meme M
        LEFT JOIN meme_stats MS
            ON MS.meme_id = M.id
        LEFT JOIN user_meme_reaction R
            ON R.user_id = :user_id
            AND R.meme_id = M.id
        INNER JOIN user_language UL
            ON UL.user_id = :user_id
            AND UL.language_code = M.language_code
        WHERE 1=1
            AND M.status = 'ok'
            AND R.meme_id IS NULL
            AND {LOW_SENT_POOL_STATS_SQL}
            AND NOT EXISTS (SELECT 1 FROM live_rejected LR WHERE LR.meme_id = M.id)
            {exclude_meme_ids_sql_filter(exclude_meme_ids)}
        ) pool
        WHERE source_rank <= {LOW_SENT_MAX_PER_SOURCE}
        ORDER BY pool_rank
        LIMIT :limit
    """
    return await fetch_all(text(query), _build_params(user_id, limit, exclude_meme_ids))


async def last_resort(
    user_id: int,
    limit: int = 10,
    exclude_meme_ids: list[int] = [],
):
    """Newest unseen memes, when a moderator has nothing else left."""
    query = f"""
        SELECT
            M.id,
            M.type,
            M.telegram_file_id,
            M.caption,
            M.meme_source_id,
            'last_resort' AS recommended_by,
            COALESCE(MS.nlikes, 0) AS nlikes
        FROM meme M
        LEFT JOIN meme_stats MS
            ON MS.meme_id = M.id
        LEFT JOIN user_meme_reaction R
            ON R.user_id = :user_id
            AND R.meme_id = M.id
        INNER JOIN user_language UL
            ON UL.user_id = :user_id
            AND UL.language_code = M.language_code
        WHERE M.status = 'ok'
            AND R.meme_id IS NULL
            {exclude_meme_ids_sql_filter(exclude_meme_ids)}
        ORDER BY M.id DESC
        LIMIT :limit
    """
    return await fetch_all(text(query), _build_params(user_id, limit, exclude_meme_ids))


class CandidatesRetriever:
    """The feed's one seam: SQL engines in production, prepared memes in tests."""

    engine_map = {
        "best_uploaded_memes": best_uploaded_memes,
        "lr_smoothed": get_lr_smoothed,
        "text_light_lr_smoothed": get_text_light_lr_smoothed,
        "like_spread_and_recent_memes": like_spread_and_recent_memes,
        "recently_liked": get_recently_liked,
        "goat": goat,
        "es_ranked": get_es_ranked,
        "cold_start_explore": cold_start_explore,
        "cold_start_adapt": cold_start_adapt,
        "low_sent_pool": low_sent_pool,
        "last_resort": last_resort,
    }

    async def get_candidates(
        self,
        engine: str,
        user_id: int,
        limit: int = 10,
        exclude_mem_ids: list[int] = [],
        **kwargs,
    ) -> list[dict[str, Any]]:
        if engine not in self.engine_map:
            raise ValueError(f"engine {engine} is not supported")

        return await self.engine_map[engine](user_id, limit, exclude_mem_ids, **kwargs)
