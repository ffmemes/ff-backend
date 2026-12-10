-- Readout: push_cap_v1 (capped vs uncapped holdout). Read-only, one SELECT.
-- Experiment note: experiments/2026-12-10-push-cap.md
-- Triggered ITT: users are assigned the first time the cap would skip them.
-- Primary: organic (non-broadcast) reactions/user/week, mean and median.

WITH A AS (
    SELECT EA.variant, EA.user_id, EA.assigned_at, U.blocked_bot_at,
        GREATEST(EXTRACT(EPOCH FROM NOW() - EA.assigned_at) / 604800.0, 1 / 7.0) AS weeks
    FROM experiment_assignment EA
    JOIN "user" U ON U.id = EA.user_id
    JOIN v_metric_user M ON M.user_id = EA.user_id AND M.segment <> 'excluded'
    WHERE EA.experiment_id = 'push_cap_v1'
),

PER_USER AS (
    SELECT A.*, R.organic, R.pushes, R.reacted_last_7d, R.active_d7_14
    FROM A
    CROSS JOIN LATERAL (
        SELECT
            COUNT(*) FILTER (WHERE UMR.recommended_by NOT LIKE 'broadcast%'
                AND UMR.reacted_at > A.assigned_at) AS organic,
            COUNT(*) FILTER (WHERE UMR.recommended_by LIKE 'broadcast%') AS pushes,
            BOOL_OR(UMR.reacted_at > NOW() - INTERVAL '7 days') AS reacted_last_7d,
            BOOL_OR(UMR.reacted_at > A.assigned_at + INTERVAL '7 days'
                AND UMR.reacted_at <= A.assigned_at + INTERVAL '14 days') AS active_d7_14
        FROM user_meme_reaction UMR
        WHERE UMR.user_id = A.user_id
          AND UMR.sent_at > A.assigned_at
    ) R
)

SELECT
    variant,
    COUNT(*) AS users,
    ROUND(AVG(organic / weeks)::numeric, 1) AS organic_per_week_mean,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY organic / weeks))::numeric, 1)
        AS organic_per_week_median,
    ROUND(AVG(pushes / weeks)::numeric, 1) AS pushes_per_week,
    ROUND(100.0 * AVG(COALESCE(reacted_last_7d, FALSE)::int), 1) AS weekly_reactor_pct,
    ROUND(100.0 * AVG(COALESCE(active_d7_14, FALSE)::int)
        FILTER (WHERE assigned_at <= NOW() - INTERVAL '14 days'), 1) AS active_d7_14_pct,
    ROUND(100.0 * AVG(COALESCE(blocked_bot_at > assigned_at, FALSE)::int), 2) AS blocked_pct
FROM PER_USER
GROUP BY variant
ORDER BY variant
