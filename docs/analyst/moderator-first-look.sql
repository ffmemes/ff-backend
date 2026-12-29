-- Moderator first-look rule readout (docs/product/decision-log.md, 2026-12-18).
-- Read-only: psql "$ANALYST_DATABASE_URL" -f docs/analyst/moderator-first-look.sql
-- Do not judge by the pooled like rates below: they move with who was active. Use
-- `python scripts/ff.py ab <date>` (same people before and after, with a placebo).

-- 1. Feed by segment and day: share of low_sent_pool and like rates.
SELECT r.sent_at::date AS day, u.segment, count(*) AS sends,
       round(avg((r.recommended_by = 'low_sent_pool')::int), 3) AS pool_share,
       round(avg((r.reaction_id = 1)::int), 3) AS like_rate
FROM user_meme_reaction r
JOIN v_metric_user u USING (user_id)
WHERE r.sent_at >= current_date - 14
    AND r.recommended_by NOT LIKE 'broadcast%'
    AND u.segment IN ('user', 'moderator')
GROUP BY 1, 2
ORDER BY 2, 1;

-- 2. Wasted moderator sends: pool sends after the meme's first pool vote was a skip.
WITH pool AS (
    SELECT meme_id, sent_at, reacted_at, reaction_id
    FROM user_meme_reaction
    WHERE recommended_by = 'low_sent_pool' AND sent_at >= current_date - 14
),
first_vote AS (
    SELECT DISTINCT ON (meme_id) meme_id, reaction_id, reacted_at
    FROM pool
    WHERE reaction_id IS NOT NULL
    ORDER BY meme_id, reacted_at
)
SELECT p.sent_at::date AS day, count(*) AS pool_sends,
       round(avg((f.reaction_id = 2 AND p.sent_at > f.reacted_at)::int), 3) AS wasted_share
FROM pool p
JOIN first_vote f USING (meme_id)
GROUP BY 1
ORDER BY 1;

-- 3. Supply by week of creation: memes with 2+ likes, and proven hits
-- (20+ reactions, at least half likes). Recent weeks are still maturing.
SELECT date_trunc('week', m.created_at)::date AS week, count(*) AS ok_memes,
       count(*) FILTER (WHERE s.nlikes >= 2) AS likes2,
       count(*) FILTER (
           WHERE s.nlikes + s.ndislikes >= 20 AND s.nlikes >= s.ndislikes
       ) AS hits
FROM meme m
JOIN meme_source ms ON ms.id = m.meme_source_id
LEFT JOIN meme_stats s ON s.meme_id = m.id
WHERE m.status = 'ok' AND ms.type <> 'user upload' AND m.created_at >= current_date - 56
GROUP BY 1
ORDER BY 1;
