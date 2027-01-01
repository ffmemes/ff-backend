from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import ClassVar, Unpack

from sqlalchemy import text

from src.database import fetch_all_as
from src.feed_turn.planner import EngineOptions
from src.redis import QueuedMeme

COLD_START_GUARDRAIL_SOURCE_URLS = (
    "https://vk.com/dfzwe4",
    "https://vk.com/eternalclassic",
    "https://t.me/ukrmemesmineproblemes",
    "https://t.me/hindi_jokes_desi_memes",
)
COLD_START_RECOMMENDED_BY = frozenset(
    {
        "cold_start_explore",
        "cold_start_adapt",
        "cold_start_explore_guarded",
        "cold_start_adapt_guarded",
    }
)

DEMOTE_MIN_REACTIONS = 5
DEMOTE_MULTIPLIER = 0.15
DISLIKED_SOURCE_DEMOTE_SQL = f"""
            CASE
                WHEN UMSS.ndislikes IS NOT NULL
                    AND UMSS.ndislikes > UMSS.nlikes
                    AND (UMSS.nlikes + UMSS.ndislikes) >= {DEMOTE_MIN_REACTIONS}
                THEN {DEMOTE_MULTIPLIER}
                ELSE 1.0
            END
"""
SOURCE_AFFINITY_SQL = f"""
            COALESCE((UMSS.nlikes + 1.) / (UMSS.nlikes + UMSS.ndislikes + 1.), 0.5)
            * {DISLIKED_SOURCE_DEMOTE_SQL}"""
SOURCE_JOIN_SQL = "INNER JOIN meme_source S ON S.id = MS.meme_source_id"
ADAPT_SCORE_SQL = "-1 * GREATEST(COALESCE(RR.raw_weight, 0) + 0.5, 0.1) * MS.lr_smoothed"

LOW_SENT_POOL_MAX_REACTIONS = 10
LOW_SENT_MAX_PER_SOURCE = 4
LOW_SENT_POOL_LIVE_VOTES_HOURS = 2
LOW_SENT_POOL_STATS_SQL = f"""
            COALESCE(MS.nlikes, 0) + COALESCE(MS.ndislikes, 0) < {LOW_SENT_POOL_MAX_REACTIONS}
            AND COALESCE(MS.nlikes, 0) >= COALESCE(MS.ndislikes, 0)
"""
LOW_SENT_LIVE_REJECTED_SQL = f"""
            SELECT meme_id
            FROM user_meme_reaction
            WHERE recommended_by = 'low_sent_pool'
                AND sent_at > NOW() - INTERVAL '{LOW_SENT_POOL_LIVE_VOTES_HOURS} hours'
            GROUP BY meme_id
            HAVING COUNT(*) FILTER (WHERE reaction_id IS DISTINCT FROM 1)
                > COUNT(*) FILTER (WHERE reaction_id = 1)
"""
LEAST_SEEN_FIRST_SQL = """
    (COALESCE(MS.nlikes, 0) + COALESCE(MS.ndislikes, 0)), COALESCE(MS.nmemes_sent, 0), M.id"""


def _unseen_memes_query(*, where: str, order_by: str, joins: str, ctes: str) -> str:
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
                    AND MS.nmemes_sent >= :min_sends
                    AND MS.meme_id != ALL(:exclude_meme_ids)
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


@dataclass(frozen=True, slots=True)
class Engine:
    recommended_by: str
    where: str
    order_by: str
    joins: str = ""
    ctes: str = ""
    params: dict[str, float] = field(default_factory=dict)

    async def __call__(
        self,
        user_id: int,
        limit: int = 10,
        exclude_meme_ids: Sequence[int] = (),
        *,
        min_sends: int = 0,
        candidate_guardrails_enabled: bool = False,
    ) -> list[QueuedMeme]:
        params: dict[str, object] = {
            **self.params,
            "user_id": user_id,
            "limit": limit,
            "exclude_meme_ids": list(exclude_meme_ids),
            "min_sends": min_sends,
            "recommended_by": self.recommended_by,
        }
        where = self.where
        if candidate_guardrails_enabled:
            where += " AND NOT (S.url = ANY(:cold_start_guardrail_source_urls))"
            params["recommended_by"] = f"{self.recommended_by}_guarded"
            params["cold_start_guardrail_source_urls"] = list(COLD_START_GUARDRAIL_SOURCE_URLS)
        query = _unseen_memes_query(
            where=where, order_by=self.order_by, joins=self.joins, ctes=self.ctes
        )
        return await fetch_all_as(text(query), params, row=QueuedMeme)


best_uploaded_memes = Engine(
    "best_uploaded_memes",
    joins=SOURCE_JOIN_SQL,
    where="AND S.type = 'user upload'",
    order_by=f"""-1
            * {SOURCE_AFFINITY_SQL}
            * (MS.nlikes + 1.) / (MS.nlikes + MS.ndislikes + 1.)
            * MS.share_weight
            NULLS LAST""",
)
like_spread_and_recent_memes = Engine(
    "like_spread_and_recent",
    where="AND MS.nlikes > MS.ndislikes AND MS.raw_impr_rank = 0",
    order_by=f"""-1
            * (MS.nlikes - MS.ndislikes) / (MS.nmemes_sent + 1.)
            * MS.share_weight
            * {DISLIKED_SOURCE_DEMOTE_SQL}""",
)
LR_SMOOTHED_ORDER_SQL = f"""-1
            * {SOURCE_AFFINITY_SQL}
            * MS.lr_smoothed
            * CASE WHEN MS.lr_smoothed > 0 THEN MS.share_weight ELSE 1 END"""
get_lr_smoothed = Engine("lr_smoothed", where="AND MS.nlikes > 1", order_by=LR_SMOOTHED_ORDER_SQL)
get_text_light_lr_smoothed = Engine(
    "text_light_lr_smoothed",
    where="AND MS.nlikes > 1 AND MS.ocr_words <= 30",
    order_by=LR_SMOOTHED_ORDER_SQL,
)
get_es_ranked = Engine(
    "es_ranked",
    where="AND MS.engagement_score > 0",
    order_by=f"""-1
            * {SOURCE_AFFINITY_SQL}
            * MS.engagement_score
            * MS.share_weight""",
)
goat = Engine(
    "goat",
    joins="""
                INNER JOIN meme_source_stats MSS
                    ON MSS.meme_source_id = MS.meme_source_id
                INNER JOIN meme G
                    ON G.id = MS.meme_id""",
    where="""
                    AND UMSS.user_id IS NOT NULL
                    AND (MS.nlikes + MS.ndislikes) >= 10
                    AND MS.lr_smoothed >= 0.2
                    AND G.created_at <= NOW() - INTERVAL '3 days'""",
    order_by=f"""-1.0
            * (MS.nlikes - MS.ndislikes)::float / (MS.nmemes_sent + 1)
            * MS.lr_smoothed
            * (MS.nlikes + MS.ndislikes)::float / (MS.nmemes_sent + 1)
            * CASE WHEN MS.sec_to_react BETWEEN 2 AND 10 THEN 1 ELSE 0.6 END
            * MS.share_weight
            * CASE WHEN MS.raw_impr_rank < 1 THEN 1 ELSE 0.8 END
            * (MSS.nlikes + MSS.ndislikes)::float / (MSS.nmemes_sent_events + 1.)
            * (UMSS.nlikes + 1.)::float / (UMSS.nlikes + UMSS.ndislikes + 1.)
            * {DISLIKED_SOURCE_DEMOTE_SQL}""",
)
cold_start_explore = Engine(
    "cold_start_explore",
    joins=SOURCE_JOIN_SQL,
    where="""
                    AND (MS.nlikes + MS.ndislikes) >= :cold_start_explore_min_reactions
                    AND MS.lr_smoothed >= 0.1
                    AND (MS.nlikes::float / NULLIF(MS.nlikes + MS.ndislikes, 0))
                        >= :cold_start_explore_min_raw_like_rate
                    AND MS.ocr_words <= 30""",
    order_by="""MS.lr_smoothed DESC NULLS LAST,
                 (MS.nlikes::float / NULLIF(MS.nlikes + MS.ndislikes, 0)) DESC,
                 (MS.nlikes + MS.ndislikes) DESC""",
    params={
        "cold_start_explore_min_reactions": 25,
        "cold_start_explore_min_raw_like_rate": 0.50,
    },
)
cold_start_adapt = Engine(
    "cold_start_adapt",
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
    where="AND MS.nlikes > 1 AND MS.nmemes_sent >= 10 AND MS.ocr_words <= 30",
    order_by=f"""(ROW_NUMBER() OVER (
                PARTITION BY MS.meme_source_id
                ORDER BY {ADAPT_SCORE_SQL}, MS.meme_id
            ) - 1) / 2,
            {ADAPT_SCORE_SQL}""",
)


async def _fetch_by(
    query: str, user_id: int, limit: int, exclude_meme_ids: Sequence[int]
) -> list[QueuedMeme]:
    params = {"user_id": user_id, "limit": limit, "exclude_meme_ids": list(exclude_meme_ids)}
    return await fetch_all_as(text(query), params, row=QueuedMeme)


async def get_recently_liked(
    user_id: int, limit: int = 10, exclude_meme_ids: Sequence[int] = ()
) -> list[QueuedMeme]:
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
            AND M.id != ALL(:exclude_meme_ids)
        ORDER BY
            {DISLIKED_SOURCE_DEMOTE_SQL} DESC
            , CASE WHEN MS.share_weight BETWEEN 1 AND 1.2 THEN 1
                ELSE COALESCE(MS.share_weight, 1) END DESC
            , M.id DESC
        LIMIT :limit
    """
    return await _fetch_by(query, user_id, limit, exclude_meme_ids)


async def low_sent_pool(
    user_id: int, limit: int = 10, exclude_meme_ids: Sequence[int] = ()
) -> list[QueuedMeme]:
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
            ROW_NUMBER() OVER (ORDER BY {LEAST_SEEN_FIRST_SQL}) AS pool_rank,
            ROW_NUMBER() OVER (
                PARTITION BY M.meme_source_id ORDER BY {LEAST_SEEN_FIRST_SQL}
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
            AND M.id != ALL(:exclude_meme_ids)
        ) pool
        WHERE source_rank <= {LOW_SENT_MAX_PER_SOURCE}
        ORDER BY pool_rank
        LIMIT :limit
    """
    return await _fetch_by(query, user_id, limit, exclude_meme_ids)


async def last_resort(
    user_id: int, limit: int = 10, exclude_meme_ids: Sequence[int] = ()
) -> list[QueuedMeme]:
    query = """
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
            AND M.id != ALL(:exclude_meme_ids)
        ORDER BY M.id DESC
        LIMIT :limit
    """
    return await _fetch_by(query, user_id, limit, exclude_meme_ids)


type PlainEngine = Callable[[int, int, Sequence[int]], Awaitable[list[QueuedMeme]]]


class CandidatesRetriever:
    """The feed's one seam: SQL engines in production, prepared memes in tests."""

    engine_map: ClassVar[dict[str, Engine | PlainEngine]] = {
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
        exclude_mem_ids: Sequence[int] = (),
        **kwargs: Unpack[EngineOptions],
    ) -> list[QueuedMeme]:
        fetch = self.engine_map[engine]
        if isinstance(fetch, Engine):
            return await fetch(user_id, limit, exclude_mem_ids, **kwargs)
        return await fetch(user_id, limit, exclude_mem_ids)
