"""Every query that picks memes for the feed. Each takes `user_id`, `limit`, `exclude_meme_ids`."""

from collections.abc import Sequence

from sqlalchemy import text

from src.database import fetch_all_as
from src.redis import QueuedMeme

COLD_START_GUARDRAIL_SOURCE_URLS = (
    "https://vk.com/dfzwe4",
    "https://vk.com/eternalclassic",
    "https://t.me/ukrmemesmineproblemes",
    "https://t.me/hindi_jokes_desi_memes",
)
WITHOUT_WEAK_SOURCES_SQL = f"AND S.url NOT IN {COLD_START_GUARDRAIL_SOURCE_URLS}"

DEMOTE_MIN_REACTIONS = 5
DEMOTE_MULTIPLIER = 0.15
DISLIKED_SOURCE_DEMOTE_SQL = f"""
            CASE
                WHEN UMSS.ndislikes > UMSS.nlikes
                    AND UMSS.nlikes + UMSS.ndislikes >= {DEMOTE_MIN_REACTIONS}
                THEN {DEMOTE_MULTIPLIER}
                ELSE 1.0
            END"""
SOURCE_AFFINITY_SQL = f"""
            COALESCE((UMSS.nlikes + 1.) / (UMSS.nlikes + UMSS.ndislikes + 1.), 0.5)
            * {DISLIKED_SOURCE_DEMOTE_SQL}"""
SOURCE_JOIN_SQL = "INNER JOIN meme_source S ON S.id = MS.meme_source_id"

LOW_SENT_POOL_STATS_SQL = """
            COALESCE(MS.nlikes, 0) + COALESCE(MS.ndislikes, 0) < 10
            AND COALESCE(MS.nlikes, 0) >= COALESCE(MS.ndislikes, 0)"""
LOW_SENT_LIVE_REJECTED_SQL = """
            SELECT meme_id
            FROM user_meme_reaction
            WHERE recommended_by = 'low_sent_pool'
                AND sent_at > NOW() - INTERVAL '2 hours'
            GROUP BY meme_id
            HAVING COUNT(*) FILTER (WHERE reaction_id IS DISTINCT FROM 1)
                > COUNT(*) FILTER (WHERE reaction_id = 1)"""
LEAST_SEEN_FIRST_SQL = """
    (COALESCE(MS.nlikes, 0) + COALESCE(MS.ndislikes, 0)), COALESCE(MS.nmemes_sent, 0), M.id"""


def _unseen_memes_query(
    recommended_by: str, *, where: str, order_by: str, joins: str = "", ctes: str = ""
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
                    ON L.language_code = MS.language_code AND L.user_id = :user_id
                LEFT JOIN user_meme_source_stats UMSS
                    ON UMSS.meme_source_id = MS.meme_source_id AND UMSS.user_id = :user_id
                {joins}
                WHERE MS.status = 'ok'
                    AND NOT EXISTS (
                        SELECT 1 FROM user_meme_reaction R
                        WHERE R.user_id = :user_id AND R.meme_id = MS.meme_id
                    )
                    {where}
                    AND MS.meme_id != ALL(:exclude_meme_ids)
                ORDER BY {order_by}, MS.meme_id
                LIMIT :limit
            )) WITH ORDINALITY AS RANKED(meme_id, ranking)
        )
        SELECT M.id, M.type, M.telegram_file_id, M.caption, M.meme_source_id,
               '{recommended_by}' AS recommended_by, MS.nlikes
        FROM RANKED
        INNER JOIN meme M ON M.id = RANKED.meme_id AND M.status = 'ok'
        INNER JOIN meme_stats MS ON MS.meme_id = RANKED.meme_id
        ORDER BY RANKED.ranking
    """


def _lr_smoothed_query(recommended_by: str, extra: str = "") -> str:
    return _unseen_memes_query(
        recommended_by,
        where=f"AND MS.nlikes > 1 {extra}",
        order_by=f"""-1
            * {SOURCE_AFFINITY_SQL}
            * MS.lr_smoothed
            * CASE WHEN MS.lr_smoothed > 0 THEN MS.share_weight ELSE 1 END""",
    )


def _cold_start_explore_query(recommended_by: str, guard: str = "") -> str:
    like_rate = "(MS.nlikes::float / NULLIF(MS.nlikes + MS.ndislikes, 0))"
    return _unseen_memes_query(
        recommended_by,
        joins=SOURCE_JOIN_SQL,
        where=f"""
                    AND (MS.nlikes + MS.ndislikes) >= 25
                    AND MS.lr_smoothed >= 0.1
                    AND {like_rate} >= 0.5
                    AND MS.ocr_words <= 30
                    {guard}""",
        order_by=f"""MS.lr_smoothed DESC NULLS LAST, {like_rate} DESC,
                 (MS.nlikes + MS.ndislikes) DESC""",
    )


def _cold_start_adapt_query(recommended_by: str, guard: str = "") -> str:
    score = "-1 * GREATEST(COALESCE(RR.raw_weight, 0) + 0.5, 0.1) * MS.lr_smoothed"
    return _unseen_memes_query(
        recommended_by,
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
            LEFT JOIN recent_reactions RR ON RR.meme_source_id = MS.meme_source_id""",
        where=f"AND MS.nlikes > 1 AND MS.nmemes_sent >= 10 AND MS.ocr_words <= 30 {guard}",
        order_by=f"""(ROW_NUMBER() OVER (
                PARTITION BY MS.meme_source_id ORDER BY {score}, MS.meme_id
            ) - 1) / 2,
            {score}""",
    )


def low_sent_pool() -> str:
    query = f"""
        WITH live_rejected AS MATERIALIZED ({LOW_SENT_LIVE_REJECTED_SQL})
        SELECT id, type, telegram_file_id, caption, meme_source_id, recommended_by, nlikes
        FROM (
            SELECT M.id, M.type, M.telegram_file_id, M.caption, M.meme_source_id,
                   'low_sent_pool' AS recommended_by, COALESCE(MS.nlikes, 0) AS nlikes,
                   ROW_NUMBER() OVER (ORDER BY {LEAST_SEEN_FIRST_SQL}) AS pool_rank,
                   ROW_NUMBER() OVER (
                       PARTITION BY M.meme_source_id ORDER BY {LEAST_SEEN_FIRST_SQL}
                   ) AS source_rank
            FROM meme M
            LEFT JOIN meme_stats MS ON MS.meme_id = M.id
            LEFT JOIN user_meme_reaction R ON R.user_id = :user_id AND R.meme_id = M.id
            INNER JOIN user_language L ON L.user_id = :user_id AND L.language_code = M.language_code
            WHERE M.status = 'ok'
                AND R.meme_id IS NULL
                AND {LOW_SENT_POOL_STATS_SQL}
                AND NOT EXISTS (SELECT 1 FROM live_rejected LR WHERE LR.meme_id = M.id)
                AND M.id != ALL(:exclude_meme_ids)
        ) pool
        WHERE source_rank <= 4
        ORDER BY pool_rank
        LIMIT :limit
    """
    return query.strip()


RECENTLY_LIKED_QUERY = """
    WITH EVENTS AS (
        SELECT meme_id
        FROM user_meme_reaction
        WHERE reaction_id = 1
        ORDER BY sent_at DESC
        LIMIT 10000
    ), CANDIDATES AS (
        SELECT meme_id AS id FROM EVENTS GROUP BY meme_id HAVING COUNT(*) > 1
    )
    SELECT M.id, M.type, M.telegram_file_id, M.caption, M.meme_source_id,
           'recently_liked' AS recommended_by, COALESCE(MS.nlikes, 0) AS nlikes
    FROM CANDIDATES C
    INNER JOIN meme M ON M.id = C.id
    LEFT JOIN meme_stats MS ON MS.meme_id = M.id
    INNER JOIN user_language L ON L.language_code = M.language_code AND L.user_id = :user_id
    LEFT JOIN user_meme_reaction R ON R.meme_id = M.id AND R.user_id = :user_id
    LEFT JOIN user_meme_source_stats UMSS
        ON UMSS.meme_source_id = M.meme_source_id AND UMSS.user_id = :user_id
    WHERE M.status = 'ok'
        AND R.meme_id IS NULL
        AND M.id != ALL(:exclude_meme_ids)
    ORDER BY COALESCE(
            UMSS.ndislikes > UMSS.nlikes AND UMSS.nlikes + UMSS.ndislikes >= 5, FALSE
        ),
        CASE WHEN MS.share_weight BETWEEN 1 AND 1.2 THEN 1
            ELSE COALESCE(MS.share_weight, 1) END DESC,
        M.id DESC
    LIMIT :limit
"""
LAST_RESORT_QUERY = """
    SELECT M.id, M.type, M.telegram_file_id, M.caption, M.meme_source_id,
           'last_resort' AS recommended_by, COALESCE(MS.nlikes, 0) AS nlikes
    FROM meme M
    LEFT JOIN meme_stats MS ON MS.meme_id = M.id
    LEFT JOIN user_meme_reaction R ON R.user_id = :user_id AND R.meme_id = M.id
    INNER JOIN user_language L ON L.user_id = :user_id AND L.language_code = M.language_code
    WHERE M.status = 'ok'
        AND R.meme_id IS NULL
        AND M.id != ALL(:exclude_meme_ids)
    ORDER BY M.id DESC
    LIMIT :limit
"""

ENGINES: dict[str, str] = {
    "best_uploaded_memes": _unseen_memes_query(
        "best_uploaded_memes",
        joins=SOURCE_JOIN_SQL,
        where="AND S.type = 'user upload'",
        order_by=f"""-1
            * {SOURCE_AFFINITY_SQL}
            * (MS.nlikes + 1.) / (MS.nlikes + MS.ndislikes + 1.)
            * MS.share_weight
            NULLS LAST""",
    ),
    "lr_smoothed": _lr_smoothed_query("lr_smoothed"),
    "text_light_lr_smoothed": _lr_smoothed_query(
        "text_light_lr_smoothed", "AND MS.ocr_words <= 30"
    ),
    "text_light_lr_smoothed_sent_10": _lr_smoothed_query(
        "text_light_lr_smoothed", "AND MS.ocr_words <= 30 AND MS.nmemes_sent >= 10"
    ),
    "like_spread_and_recent_memes": _unseen_memes_query(
        "like_spread_and_recent",
        where="AND MS.nlikes > MS.ndislikes AND MS.raw_impr_rank = 0",
        order_by=f"""-1
            * (MS.nlikes - MS.ndislikes) / (MS.nmemes_sent + 1.)
            * MS.share_weight
            * {DISLIKED_SOURCE_DEMOTE_SQL}""",
    ),
    "recently_liked": RECENTLY_LIKED_QUERY,
    "goat": _unseen_memes_query(
        "goat",
        joins="""
                INNER JOIN meme_source_stats MSS ON MSS.meme_source_id = MS.meme_source_id
                INNER JOIN meme G ON G.id = MS.meme_id""",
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
    ),
    "es_ranked": _unseen_memes_query(
        "es_ranked",
        where="AND MS.engagement_score > 0",
        order_by=f"-1 * {SOURCE_AFFINITY_SQL} * MS.engagement_score * MS.share_weight",
    ),
    "cold_start_explore": _cold_start_explore_query("cold_start_explore"),
    "cold_start_explore_guarded": _cold_start_explore_query(
        "cold_start_explore_guarded", WITHOUT_WEAK_SOURCES_SQL
    ),
    "cold_start_adapt": _cold_start_adapt_query("cold_start_adapt"),
    "cold_start_adapt_guarded": _cold_start_adapt_query(
        "cold_start_adapt_guarded", WITHOUT_WEAK_SOURCES_SQL
    ),
    "low_sent_pool": low_sent_pool(),
    "last_resort": LAST_RESORT_QUERY,
}


async def fetch_candidates(
    engine: str, user_id: int, limit: int, exclude_meme_ids: Sequence[int] = ()
) -> list[QueuedMeme]:
    params = {"user_id": user_id, "limit": limit, "exclude_meme_ids": list(exclude_meme_ids)}
    return await fetch_all_as(text(ENGINES[engine]), params, row=QueuedMeme)
