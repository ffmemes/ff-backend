from sqlalchemy import text

from src.database import execute


async def calculate_meme_source_stats() -> None:
    # Count reactions per meme first: grouping 27M reaction rows straight by
    # source needed a disk sort for the COUNT(DISTINCT ...) columns.
    insert_query = """
        WITH MEME_REACTIONS AS (
            SELECT
                meme_id
                , COUNT(*) FILTER (WHERE reaction_id = 1) nlikes
                , COUNT(*) FILTER (WHERE reaction_id = 2) ndislikes
                , COUNT(*) nsent
            FROM user_meme_reaction
            WHERE recommended_by IS DISTINCT FROM 'friend_challenge'
            GROUP BY meme_id
        )

        INSERT INTO meme_source_stats (
            meme_source_id,
            nlikes,
            ndislikes,
            nmemes_sent_events,
            nmemes_parsed,
            nmemes_sent,
            latest_meme_age,
            updated_at
        )
        SELECT
            M.meme_source_id
            , COALESCE(SUM(R.nlikes), 0) nlikes
            , COALESCE(SUM(R.ndislikes), 0) ndislikes
            , COALESCE(SUM(R.nsent), 0) nmemes_sent_events
            , COUNT(*) nmemes_parsed
            , COUNT(R.meme_id) nmemes_sent
            , MIN(EXTRACT('DAYS' FROM NOW() - M.published_at)) latest_meme_age
            , NOW() AS updated_at
        FROM meme M
        LEFT JOIN MEME_REACTIONS R
            ON R.meme_id = M.id
        GROUP BY 1
        ORDER BY 1

        ON CONFLICT (meme_source_id) DO
        UPDATE SET
            nlikes = EXCLUDED.nlikes,
            ndislikes = EXCLUDED.ndislikes,
            nmemes_sent_events = EXCLUDED.nmemes_sent_events,
            nmemes_parsed = EXCLUDED.nmemes_parsed,
            nmemes_sent = EXCLUDED.nmemes_sent,
            latest_meme_age = EXCLUDED.latest_meme_age,
            updated_at = EXCLUDED.updated_at
        WHERE (
            meme_source_stats.nlikes,
            meme_source_stats.ndislikes,
            meme_source_stats.nmemes_sent_events,
            meme_source_stats.nmemes_parsed,
            meme_source_stats.nmemes_sent,
            meme_source_stats.latest_meme_age
        ) IS DISTINCT FROM (
            EXCLUDED.nlikes,
            EXCLUDED.ndislikes,
            EXCLUDED.nmemes_sent_events,
            EXCLUDED.nmemes_parsed,
            EXCLUDED.nmemes_sent,
            EXCLUDED.latest_meme_age
        )
    """
    await execute(text(insert_query))
