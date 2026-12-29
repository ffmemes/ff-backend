-- Before/after readout for full-history lr_smoothed (docs/product/decision-log.md, 2026-12-21).
-- Read-only: psql "$ANALYST_DATABASE_URL" -f docs/analyst/lr-smoothed-full-history.sql
-- Before: the 14 days to the deploy. After: 2026-12-22 to 2027-01-04 (first full hour of the
-- new scores is 2026-12-21 evening; the cutover day is left out).
-- Like rates are likes / explicit reactions (unanswered sends are not counted).
-- Do not judge by the pooled like rates below: they move with who was active. Use
-- `python scripts/ff.py ab <date>` (same people before and after, with a placebo).

WITH period(name, starts, ends) AS (
    VALUES ('before', TIMESTAMP '2026-12-07 16:00', TIMESTAMP '2026-12-21 16:00'),
           ('after', TIMESTAMP '2026-12-22 00:00', TIMESTAMP '2027-01-05 00:00')
),

-- 1. Regular-user feed: send share and like rate per engine.
feed AS (
    SELECT p.name, r.recommended_by, r.reaction_id
    FROM user_meme_reaction r
    JOIN v_metric_user u USING (user_id)
    JOIN period p ON r.sent_at >= p.starts AND r.sent_at < p.ends
    WHERE u.segment = 'user'
        AND r.recommended_by NOT LIKE 'broadcast%'
        AND r.recommended_by IS DISTINCT FROM 'friend_challenge'
)
SELECT * FROM (
    SELECT name, COALESCE(recommended_by, 'ALL') AS engine, count(*) AS sends,
           round(count(*) * 2.0 / sum(count(*)) OVER (PARTITION BY name), 3) AS share,
           round(avg((reaction_id = 1)::int), 3) AS like_rate
    FROM feed
    GROUP BY GROUPING SETS ((name), (name, recommended_by))
) x
WHERE sends >= 50
ORDER BY name DESC, sends DESC;

-- 2. New regular users: first-day depth and return after day one.
WITH period(name, starts, ends) AS (
    VALUES ('before', TIMESTAMP '2026-12-07 16:00', TIMESTAMP '2026-12-14 16:00'),
           ('after', TIMESTAMP '2026-12-22 00:00', TIMESTAMP '2026-12-29 00:00')
),
cohort AS (
    SELECT p.name, u.user_id, u.signup_at
    FROM v_metric_user u
    JOIN period p ON u.signup_at >= p.starts AND u.signup_at < p.ends
    WHERE u.segment = 'user'
),
per_user AS (
    SELECT c.name, c.user_id,
           count(r.*) FILTER (WHERE r.sent_at < c.signup_at + INTERVAL '1 day'
                              AND r.reaction_id IS NOT NULL) AS day0_reactions,
           count(r.*) FILTER (WHERE r.sent_at < c.signup_at + INTERVAL '1 day'
                              AND r.reaction_id = 1) AS day0_likes,
           bool_or(r.reacted_at >= c.signup_at + INTERVAL '1 day'
                   AND r.reacted_at < c.signup_at + INTERVAL '7 days') AS returned_d1_d7
    FROM cohort c
    LEFT JOIN user_meme_reaction r ON r.user_id = c.user_id
        AND r.recommended_by IS DISTINCT FROM 'friend_challenge'
    GROUP BY 1, 2
)
SELECT name, count(*) AS new_users,
       round(avg((day0_reactions >= 10)::int), 3) AS reached_10_day0,
       round(sum(day0_likes) * 1.0 / NULLIF(sum(day0_reactions), 0), 3) AS day0_like_rate,
       round(avg(COALESCE(returned_d1_d7, FALSE)::int), 3) AS returned_d1_d7
FROM per_user
GROUP BY 1
ORDER BY 1 DESC;
