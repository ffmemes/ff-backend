from sqlalchemy import text

from src.database import execute


async def calculate_user_stats() -> None:
    """Batch recompute stats for recently active users (every 30 min).

    Only upserts users who reacted in the last day and whose reactions changed
    since their row was written: a send, a reaction or a dedup merge after
    user_stats.updated_at (minus a margin for transactions still committing).
    Everyone else already holds what a recompute would write.
    Normally the sole writer to user_stats, but Prefect retries can cause
    concurrent runs. execute() retries on DeadlockDetectedError automatically.
    """
    query = """
        WITH RECENT_USER_IDS AS (
            SELECT DISTINCT user_id
            FROM user_meme_reaction
            WHERE reacted_at > NOW() - INTERVAL '1 day'
        ),

        CHANGED_USER_IDS AS (
            SELECT R.user_id
            FROM RECENT_USER_IDS R
            LEFT JOIN user_stats US
                ON US.user_id = R.user_id
            WHERE US.user_id IS NULL
                OR EXISTS (
                    SELECT 1 FROM user_meme_reaction E
                    WHERE E.user_id = R.user_id
                        AND E.reacted_at > US.updated_at - INTERVAL '10 minutes'
                )
                OR EXISTS (
                    SELECT 1 FROM user_meme_reaction E
                    WHERE E.user_id = R.user_id
                        AND E.sent_at > US.updated_at - INTERVAL '10 minutes'
                )
                OR EXISTS (
                    SELECT 1 FROM user_meme_reaction_merged X
                    WHERE X.user_id = R.user_id
                        AND X.merged_at > US.updated_at - INTERVAL '10 minutes'
                )
        ),

        EVENTS AS (
            SELECT
                *,
                reacted_at - LAG(reacted_at)
                    OVER (PARTITION BY user_id ORDER BY reacted_at)
                AS lag,
                CASE WHEN
                    reacted_at - LAG(reacted_at)
                        OVER (PARTITION BY user_id ORDER BY reacted_at)
                    > INTERVAL '30 minutes'
                    OR LAG(reacted_at)
                        OVER (PARTITION BY user_id ORDER BY reacted_at)
                    IS NULL
                THEN 1 ELSE 0 END AS is_new_session
            FROM user_meme_reaction
            -- = ANY(ARRAY()) makes the planner scan these users' index ranges;
            -- IN (subquery) merge-joined against all 27M reactions.
            WHERE user_id = ANY(ARRAY(SELECT user_id FROM CHANGED_USER_IDS))
        ),

        SESSION_IDS AS (
            SELECT *,
                SUM(is_new_session) OVER (
                    PARTITION BY user_id ORDER BY reacted_at
                ) AS session_id
            FROM EVENTS
        ),

        SESSION_LENGTHS AS (
            SELECT
                user_id,
                session_id,
                COUNT(*) AS memes_in_session
            FROM SESSION_IDS
            GROUP BY user_id, session_id
            HAVING COUNT(*) >= 2
        )

        INSERT INTO user_stats (
            user_id,
            nlikes,
            ndislikes,
            nmemes_sent,
            nsessions,
            active_days_count,
            time_spent_sec,
            first_reaction_at,
            last_reaction_at,
            median_session_length,
            updated_at
        )
        SELECT
            E.user_id
            , COUNT(*) FILTER (WHERE reaction_id = 1) nlikes
            , COUNT(*) FILTER (WHERE reaction_id = 2) ndislikes
            , COUNT(*) nmemes_sent
            , COUNT(*) FILTER (WHERE lag > INTERVAL '30 minutes') + 1 nsessions
            , COUNT(DISTINCT DATE(reacted_at)) AS active_days_count
            , COALESCE(EXTRACT(EPOCH FROM SUM(lag) FILTER (WHERE lag < INTERVAL '2 minutes'))::INT, 0) time_spent_sec
            , MIN(reacted_at) first_reaction_at
            , MAX(reacted_at) last_reaction_at
            , COALESCE(SL.median_session_length, 0) median_session_length
            , NOW() AS updated_at
        FROM EVENTS E
        LEFT JOIN (
            SELECT
                user_id,
                (percentile_cont(0.5) WITHIN GROUP (ORDER BY memes_in_session))::INT
                    AS median_session_length
            FROM SESSION_LENGTHS
            GROUP BY user_id
        ) SL ON SL.user_id = E.user_id
        GROUP BY E.user_id, SL.median_session_length
        HAVING MAX(reacted_at) > NOW() - INTERVAL '1 day'
        ORDER BY E.user_id
        ON CONFLICT (user_id) DO
        UPDATE SET
            nlikes = EXCLUDED.nlikes,
            ndislikes = EXCLUDED.ndislikes,
            nsessions = EXCLUDED.nsessions,
            nmemes_sent = EXCLUDED.nmemes_sent,
            active_days_count = EXCLUDED.active_days_count,
            time_spent_sec = EXCLUDED.time_spent_sec,
            first_reaction_at = EXCLUDED.first_reaction_at,
            last_reaction_at = EXCLUDED.last_reaction_at,
            median_session_length = EXCLUDED.median_session_length,
            updated_at = EXCLUDED.updated_at
    """  # noqa: E501
    await execute(text(query))


async def calculate_inviter_stats():
    insert_query = """
        WITH INVITED_USERS_STATS AS (
            SELECT
                inviter_id, COUNT(*) invited_users
            FROM "user"
            WHERE inviter_id IS NOT NULL
            GROUP BY 1
        )

        UPDATE user_stats
        SET invited_users = INVITED_USERS_STATS.invited_users
        FROM INVITED_USERS_STATS
        WHERE
            user_stats.user_id = INVITED_USERS_STATS.inviter_id
    """
    await execute(text(insert_query))
