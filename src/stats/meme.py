import logging
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from src.database import execute, fetch_all

logger = logging.getLogger(__name__)

LOW_SENT_POOL_SKIP_RATE_ALERT_THRESHOLD = 0.5
LOW_SENT_POOL_SKIP_RATE_ALERT_MIN_SENDS = 10
LOW_SENT_POOL_SKIP_RATE_ALERT_LOOKBACK_DAYS = 7
LOW_SENT_POOL_SKIP_RATE_ALERT_LIMIT = 20


async def calculate_meme_reactions_and_engagement(
    min_user_reactions: int = 10,
    min_meme_reactions: int = 3,
    lookback_hours: int = 3,
    meme_ids: list[int] | None = None,
    include_user_history: bool = False,
) -> None:
    await _execute_meme_reactions_and_engagement(
        execute,
        min_user_reactions=min_user_reactions,
        min_meme_reactions=min_meme_reactions,
        lookback_hours=lookback_hours,
        meme_ids=meme_ids,
        include_user_history=include_user_history,
    )


async def calculate_meme_reactions_and_engagement_on_connection(
    conn: AsyncConnection,
    *,
    min_user_reactions: int = 10,
    min_meme_reactions: int = 3,
    lookback_hours: int = 3,
    meme_ids: list[int] | None = None,
    include_user_history: bool = False,
) -> None:
    await _execute_meme_reactions_and_engagement(
        conn.execute,
        min_user_reactions=min_user_reactions,
        min_meme_reactions=min_meme_reactions,
        lookback_hours=lookback_hours,
        meme_ids=meme_ids,
        include_user_history=include_user_history,
    )


async def _execute_meme_reactions_and_engagement(
    execute_query: Callable[[Any, dict[str, Any]], Awaitable[Any]],
    *,
    min_user_reactions: int,
    min_meme_reactions: int,
    lookback_hours: int,
    meme_ids: list[int] | None,
    include_user_history: bool,
) -> None:
    """Combined lr_smoothed + engagement_score + basic counts — incremental mode.

    Only recomputes stats for memes that received reactions in the last
    `lookback_hours` hours, plus originals that absorbed a duplicate within
    that window (`meme.duplicate_of` set and `meme.updated_at` recent), so
    reactions moved by deduplication are folded in without an inline full
    recompute. Memes with no recent activity keep their existing meme_stats
    rows unchanged unless explicitly included in `meme_ids`.
    When `include_user_history` is true, user baselines are built from all
    reactions by users who touched the target memes. This scans the full
    history of every affected user and is reserved for the explicit
    `refresh_original_stats` tool; the scheduled flow never sets it.

    lr_smoothed algorithm:
        1. like_symmetrical: reaction_id=1 → +1, else → -1
        2. user_like_rate = running avg(like_symmetrical) per user
        3. like_smoothed = like_symmetrical - user_like_rate
        4. lr_smoothed = avg(like_smoothed) per meme

    engagement_score algorithm:
        Like → +1.0, Slow dislike (>3s) → -1.0, Fast dislike (≤3s) → -0.5,
        Skip (sent, no reaction, user continued) → -0.3
        Same running-average user-bias correction as lr_smoothed.

    Both metrics are computed from one pass over user_meme_reaction.
    """

    if meme_ids:
        recent_meme_ids_cte = "SELECT NULL::integer AS meme_id WHERE FALSE"
    else:
        recent_meme_ids_cte = """
            SELECT meme_id
            FROM user_meme_reaction
            WHERE sent_at > NOW() - :lookback_hours * INTERVAL '1 hour'

            UNION

            SELECT meme_id
            FROM user_meme_reaction
            WHERE reacted_at > NOW() - :lookback_hours * INTERVAL '1 hour'

            UNION

            SELECT M.duplicate_of AS meme_id
            FROM meme M
            WHERE M.duplicate_of IS NOT NULL
              AND M.updated_at > NOW() - :lookback_hours * INTERVAL '1 hour'
        """

    if include_user_history:
        affected_users_cte = """
        AFFECTED_USERS AS (
            SELECT DISTINCT R.user_id
            FROM user_meme_reaction R
            INNER JOIN TARGET_MEME_IDS T
                ON T.meme_id = R.meme_id
        ),
        """
        base_reactions_from = """
            FROM user_meme_reaction R
            INNER JOIN AFFECTED_USERS AU
                ON AU.user_id = R.user_id
            INNER JOIN meme
                ON R.meme_id = meme.id
        """
    else:
        affected_users_cte = ""
        base_reactions_from = """
            FROM user_meme_reaction R
            INNER JOIN TARGET_MEME_IDS T
                ON T.meme_id = R.meme_id
            INNER JOIN meme
                ON R.meme_id = meme.id
        """

    query = f"""
        INSERT INTO meme_stats (
            meme_id, nlikes, ndislikes, nmemes_sent,
            age_days, sec_to_react, updated_at,
            lr_smoothed, engagement_score
        )

        WITH RECENT_MEME_IDS AS (
            {recent_meme_ids_cte}
        ),

        FORCED_MEME_IDS AS (
            SELECT M.id AS meme_id
            FROM meme M
            WHERE :has_forced_meme_ids
              AND M.id = ANY(:meme_ids)
        ),

        TARGET_MEME_IDS AS (
            SELECT meme_id FROM RECENT_MEME_IDS
            UNION
            SELECT meme_id FROM FORCED_MEME_IDS
        ),
        {affected_users_cte}

        BASE_REACTIONS AS (
            SELECT
                R.user_id, R.meme_id, R.reaction_id,
                R.sent_at, R.reacted_at,
                CASE WHEN R.reaction_id = 1 THEN 1
                     WHEN R.reaction_id IS NOT NULL THEN -1
                END AS like_sym,
                EXTRACT(EPOCH FROM R.reacted_at - R.sent_at) AS sec_to_react,
                MAX(CASE WHEN R.reaction_id IS NOT NULL THEN R.sent_at END)
                    OVER (PARTITION BY R.user_id) AS user_last_reaction_sent_at
            {base_reactions_from}
            -- Friend-challenge answers are game picks, not feed impressions.
            WHERE R.recommended_by IS DISTINCT FROM 'friend_challenge'
        ),

        WITH_USER_AVGS AS (
            SELECT *,
                -- lr_smoothed: running avg of like_sym per user
                AVG(like_sym) OVER (
                    PARTITION BY user_id ORDER BY sent_at
                ) AS lr_avg,
                COUNT(like_sym) OVER (
                    PARTITION BY user_id ORDER BY sent_at
                ) AS n_user_lr_reactions,
                -- engagement: value assignment
                CASE
                    WHEN reaction_id = 1 THEN 1.0
                    WHEN reaction_id = 2
                        AND sec_to_react BETWEEN 0.5 AND 60
                        AND sec_to_react > 3 THEN -1.0
                    WHEN reaction_id = 2
                        AND sec_to_react BETWEEN 0.5 AND 60
                        AND sec_to_react <= 3 THEN -0.5
                    WHEN reaction_id = 2 THEN -1.0
                    WHEN reaction_id IS NULL
                        AND sent_at < user_last_reaction_sent_at THEN -0.3
                    ELSE NULL
                END AS engagement_value
            FROM BASE_REACTIONS
        ),

        SMOOTHED AS (
            SELECT
                user_id, meme_id,
                -- lr_smoothed per reaction
                CASE WHEN n_user_lr_reactions >= :min_user_reactions
                    THEN like_sym - lr_avg
                    ELSE NULL
                END AS lr_smoothed_val,
                -- engagement smoothed per reaction
                CASE WHEN engagement_value IS NOT NULL THEN
                    engagement_value - AVG(engagement_value) OVER (
                        PARTITION BY user_id ORDER BY sent_at
                    )
                    ELSE NULL
                END AS es_smoothed_val,
                n_user_lr_reactions
            FROM WITH_USER_AVGS
        ),

        MEME_SCORES AS (
            SELECT
                meme_id,
                AVG(lr_smoothed_val) AS lr_smoothed,
                AVG(es_smoothed_val) AS engagement_score,
                COUNT(lr_smoothed_val) AS n_lr_reactions,
                COUNT(es_smoothed_val) AS n_es_reactions
            FROM SMOOTHED
            WHERE meme_id IN (SELECT meme_id FROM TARGET_MEME_IDS)
            GROUP BY meme_id
        ),

        BASIC_COUNTS AS (
            SELECT
                M.id AS meme_id
                , COUNT(*) FILTER (WHERE E.reaction_id = 1) AS nlikes
                , COUNT(*) FILTER (WHERE E.reaction_id = 2) AS ndislikes
                , COUNT(E.*) AS nmemes_sent
                , MAX(EXTRACT('DAYS' FROM NOW() - M.published_at)) AS age_days
                , COALESCE(EXTRACT(
                    EPOCH FROM
                    percentile_cont(0.5)
                        WITHIN GROUP (ORDER BY E.reacted_at - E.sent_at)
                        FILTER (
                            WHERE E.reacted_at - E.sent_at
                            BETWEEN '0.5 second'
                            AND '1 minute'
                        )
                ), 99999) AS sec_to_react
                , NOW() AS updated_at
            FROM meme M
            INNER JOIN TARGET_MEME_IDS T
                ON T.meme_id = M.id
            LEFT JOIN user_meme_reaction E ON E.meme_id = M.id
                AND E.recommended_by IS DISTINCT FROM 'friend_challenge'
            GROUP BY 1
        )

        SELECT
            BC.meme_id, BC.nlikes, BC.ndislikes, BC.nmemes_sent,
            BC.age_days, BC.sec_to_react, BC.updated_at,
            COALESCE(
                CASE WHEN MS.n_lr_reactions >= :min_meme_reactions
                    THEN MS.lr_smoothed ELSE NULL END,
                0
            ) AS lr_smoothed,
            COALESCE(
                CASE WHEN MS.n_es_reactions >= :min_meme_reactions
                    THEN MS.engagement_score ELSE NULL END,
                0
            ) AS engagement_score
        FROM BASIC_COUNTS BC
        LEFT JOIN MEME_SCORES MS ON MS.meme_id = BC.meme_id
        ORDER BY BC.meme_id

        ON CONFLICT (meme_id) DO
        UPDATE SET
            nlikes = EXCLUDED.nlikes,
            ndislikes = EXCLUDED.ndislikes,
            nmemes_sent = EXCLUDED.nmemes_sent,
            age_days = EXCLUDED.age_days,
            sec_to_react = EXCLUDED.sec_to_react,
            updated_at = EXCLUDED.updated_at,
            lr_smoothed = EXCLUDED.lr_smoothed,
            engagement_score = EXCLUDED.engagement_score
    """
    forced_meme_ids = meme_ids or [0]
    await execute_query(
        text(query),
        {
            "min_user_reactions": min_user_reactions,
            "min_meme_reactions": min_meme_reactions,
            "lookback_hours": lookback_hours,
            "has_forced_meme_ids": bool(meme_ids),
            "meme_ids": forced_meme_ids,
            "include_user_history": include_user_history,
        },
    )


async def get_low_sent_pool_skip_rate_alerts(
    skip_rate_threshold: float = LOW_SENT_POOL_SKIP_RATE_ALERT_THRESHOLD,
    min_sends: int = LOW_SENT_POOL_SKIP_RATE_ALERT_MIN_SENDS,
    lookback_days: int = LOW_SENT_POOL_SKIP_RATE_ALERT_LOOKBACK_DAYS,
    limit: int = LOW_SENT_POOL_SKIP_RATE_ALERT_LIMIT,
) -> list[dict]:
    """Return low_sent_pool memes whose explicit down/skip rate is above threshold.

    This is a shadow guardrail only. It reads historical delivery/reaction rows
    and intentionally does not update meme status or recommendation eligibility.
    """

    query = """
        WITH LOW_SENT_REACTIONS AS (
            SELECT
                R.meme_id,
                COUNT(*) AS sends,
                COUNT(*) FILTER (WHERE R.reaction_id = 1) AS likes,
                COUNT(*) FILTER (WHERE R.reaction_id = 2) AS skips,
                COUNT(*) FILTER (WHERE R.reaction_id IS NOT NULL) AS explicit_reactions,
                MIN(R.sent_at) AS first_sent_at,
                MAX(R.sent_at) AS last_sent_at
            FROM user_meme_reaction R
            WHERE R.recommended_by = 'low_sent_pool'
                AND R.sent_at >= NOW() - (:lookback_days * INTERVAL '1 day')
            GROUP BY R.meme_id
        )
        SELECT
            M.id AS meme_id,
            M.status AS meme_status,
            M.meme_source_id,
            M.published_at,
            MS.type AS source_type,
            MS.status AS source_status,
            CASE
                WHEN MS.type = 'telegram' AND MRT.post_id IS NOT NULL
                    THEN MS.url || '/' || MRT.post_id
                WHEN MS.type = 'vk' AND MRV.url IS NOT NULL
                    THEN MRV.url
                ELSE MS.url
            END AS source_url,
            LSR.sends,
            LSR.likes,
            LSR.skips,
            LSR.explicit_reactions,
            LSR.first_sent_at,
            LSR.last_sent_at,
            EXTRACT(EPOCH FROM (NOW() - M.published_at)) / 86400.0 AS published_age_days,
            (LSR.likes::float / NULLIF(LSR.explicit_reactions, 0)) AS like_rate,
            (LSR.skips::float / NULLIF(LSR.explicit_reactions, 0)) AS skip_rate,
            (
                M.status IN ('rejected', 'snoozed')
                OR MS.status = 'snoozed'
            ) AS already_rejected_or_snoozed
        FROM LOW_SENT_REACTIONS LSR
        INNER JOIN meme M
            ON M.id = LSR.meme_id
        INNER JOIN meme_source MS
            ON MS.id = M.meme_source_id
        LEFT JOIN meme_raw_telegram MRT
            ON MS.type = 'telegram' AND MRT.id = M.raw_meme_id
        LEFT JOIN meme_raw_vk MRV
            ON MS.type = 'vk' AND MRV.id = M.raw_meme_id
        WHERE LSR.sends >= :min_sends
            AND LSR.explicit_reactions > 0
            AND (LSR.skips::float / NULLIF(LSR.explicit_reactions, 0)) > :skip_rate_threshold
        ORDER BY
            already_rejected_or_snoozed ASC,
            skip_rate DESC,
            sends DESC,
            meme_id ASC
        LIMIT :limit
    """
    return await fetch_all(
        text(query),
        {
            "skip_rate_threshold": skip_rate_threshold,
            "min_sends": min_sends,
            "lookback_days": lookback_days,
            "limit": limit,
        },
    )


async def calculate_meme_raw_impressions_stats() -> None:
    """raw_impr_rank: within-(source, meme type) quartile, 0 = best.

    Ranked by source reaction rate (reactions / views), not views: on 3,622 memes
    from 97 sources (2026-10-31) the views quartile predicted our like rate at
    Spearman +0.02, the reaction-rate percentile at +0.22 [0.18, 0.27]
    (top vs bottom quintile like rate 0.44 vs 0.35). Rows without reactions
    (VK, old TG rows, reactions disabled) get their own quartiles by views, so
    old memes are not pushed below every newly rated one.
    """
    insert_query = """
        WITH MEME_RAW_IMPRESSIONS AS (
            SELECT
                M.id AS meme_id,
                COUNT(*) OVER (PARTITION BY M.meme_source_id, M.type, MRT.reactions IS NULL),
                ROW_NUMBER() OVER (
                    PARTITION BY M.meme_source_id, M.type, MRT.reactions IS NULL
                    ORDER BY
                        MRT.reactions::float / NULLIF(MRT.views, 0) DESC NULLS LAST,
                        COALESCE(MRT.views, MRV.views) DESC
                ) impr_rank
            FROM meme M
            LEFT JOIN meme_source MS
                ON MS.id = M.meme_source_id
            LEFT JOIN meme_raw_telegram MRT
                ON MRT.id = M.raw_meme_id AND MS.type = 'telegram'
            LEFT JOIN meme_raw_vk MRV
                ON MRV.id = M.raw_meme_id AND MS.type = 'vk'
            WHERE M.status = 'ok'
        )

        INSERT INTO meme_stats (
            meme_id,
            raw_impr_rank
        )
        SELECT
            meme_id,
            FLOOR(4.0 * (impr_rank - 1) / count) AS raw_impr_rank
        FROM MEME_RAW_IMPRESSIONS
        ON CONFLICT (meme_id) DO
        UPDATE SET
            raw_impr_rank = EXCLUDED.raw_impr_rank
        WHERE meme_stats.raw_impr_rank IS DISTINCT FROM EXCLUDED.raw_impr_rank;
    """
    await execute(text(insert_query))


async def reconcile_meme_stats_ranking_columns() -> None:
    """Repair meme_stats copies of meme columns that the sync triggers missed.

    A meme updated while its first meme_stats row is being inserted by another
    transaction keeps the pre-update values in the copy; this rewrites only such rows.
    """
    await execute(
        text(
            """
            UPDATE meme_stats MS
            SET language_code = M.language_code,
                meme_source_id = M.meme_source_id,
                status = M.status,
                ocr_words = meme_ocr_word_count(M.ocr_result)
            FROM meme M
            WHERE M.id = MS.meme_id
                AND (MS.language_code, MS.meme_source_id, MS.status, MS.ocr_words)
                    IS DISTINCT FROM
                    (M.language_code, M.meme_source_id, M.status,
                     meme_ocr_word_count(M.ocr_result))
            """
        )
    )


async def calculate_meme_invited_count():
    # ruff: noqa: W605
    # Counts non-self bot starts from in-bot share links (m_{user_id}_{meme_id})
    insert_query = """
        WITH PARSED_SHARE_CLICKS AS (
            SELECT
                CAST(SPLIT_PART(deep_link, '_', 2) AS BIGINT) AS sharer_user_id,
                CAST(SPLIT_PART(deep_link, '_', 3) AS INTEGER) AS meme_id,
                user_id AS clicked_user_id
            FROM user_deep_link_log
            WHERE
                deep_link IS NOT NULL
                AND deep_link LIKE ANY (ARRAY['m\\_%\\_%', 's\\_%\\_%'])
                AND deep_link ~ '^[ms]_[0-9]+_[0-9]+$'
        ),
        AFFECTED_MEMES AS (
            SELECT M.id AS meme_id
            FROM meme M
            INNER JOIN (
                SELECT DISTINCT meme_id
                FROM PARSED_SHARE_CLICKS

                UNION

                SELECT meme_id
                FROM meme_stats
                WHERE invited_count > 0
            ) AFFECTED_MEME_IDS
                ON AFFECTED_MEME_IDS.meme_id = M.id
        ),
        NON_SELF_SHARE_CLICKS AS (
            SELECT
                meme_id,
                clicked_user_id
            FROM PARSED_SHARE_CLICKS
            WHERE clicked_user_id <> sharer_user_id
        )

        INSERT INTO meme_stats (
            meme_id,
            invited_count
        )
        SELECT
            AFFECTED_MEMES.meme_id,
            COUNT(DISTINCT NON_SELF_SHARE_CLICKS.clicked_user_id) AS invited_count
        FROM AFFECTED_MEMES
        LEFT JOIN NON_SELF_SHARE_CLICKS
            ON NON_SELF_SHARE_CLICKS.meme_id = AFFECTED_MEMES.meme_id
        GROUP BY AFFECTED_MEMES.meme_id
        ON CONFLICT (meme_id) DO
        UPDATE SET
            invited_count = EXCLUDED.invited_count
    """
    await execute(text(insert_query))


async def calculate_channel_invited_count():
    """Count bot starts from channel crosspost links (sc_{meme_id}_{channel}).

    Different deep link format from in-bot shares:
    - Bot shares: m_{user_id}_{meme_id} -> invited_count
    - Channel posts: sc_{meme_id}_{channel} -> channel_invited_count
    """
    # The actual bot_starts metric is computed on-demand via SQL queries in
    # analysis (T6). This function validates the deep link parsing works
    # correctly by logging per-channel counts.
    count_query = """
        SELECT
            SPLIT_PART(deep_link, '_', 3) AS channel,
            COUNT(DISTINCT user_id) AS bot_starts,
            COUNT(*) AS total_clicks
        FROM user_deep_link_log
        WHERE deep_link IS NOT NULL
          AND deep_link LIKE 'sc\\_%\\_%'
        GROUP BY channel
    """
    rows = await fetch_all(text(count_query))
    if rows:
        for row in rows:
            logger.info(
                "Channel %s: %d bot starts (%d total clicks)",
                row["channel"],
                row["bot_starts"],
                row["total_clicks"],
            )
    return rows
