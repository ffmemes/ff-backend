-- Readout: pushes to people with 100+ taps who went quiet. Read-only, one SELECT.
--   monthly_meme_heavy_users_v1              30-day window, 50% held out
--   broadcast_cadence_holdout_v1_2w_100taps  14-day window, 20% held out
-- Rules: experiments/2026-12-23-monthly-meme-heavy-users.md and
--        experiments/2026-12-24-push-2w-heavy-users.md
--
-- Intent to treat from the first assignment, segment 'user', closed windows only.
-- active_days = Moscow days with at least one tap inside the window. The like that is
-- written for the author of an approved upload is not a tap.
-- blocked = Telegram told us at that moment (whole-second timestamp). A block that a send
-- only discovers has microseconds; the holdout has no sends, so those rows would count
-- against the push.
-- *_diff is treated minus holdout, *_ci the half-width of its 95% interval.
-- days_per_block = extra active days per extra block; empty when blocks did not grow.

WITH EXPERIMENT (experiment_id, days) AS (
    VALUES
        ('monthly_meme_heavy_users_v1', 30),
        ('broadcast_cadence_holdout_v1_2w_100taps', 14)
),

PER_USER AS (
    SELECT
        E.experiment_id,
        EA.variant,
        R.active_days::numeric AS active_days,
        (R.active_days > 0)::int::numeric AS tapped,
        COALESCE(
            U.blocked_bot_at = date_trunc('second', U.blocked_bot_at)
            AND U.blocked_bot_at > EA.assigned_at
            AND U.blocked_bot_at <= EA.assigned_at + E.days * INTERVAL '1 day', FALSE
        )::int::numeric AS blocked
    FROM EXPERIMENT E
    JOIN experiment_assignment EA ON EA.experiment_id = E.experiment_id
    JOIN v_metric_user M ON M.user_id = EA.user_id AND M.segment = 'user'
    JOIN "user" U ON U.id = EA.user_id
    CROSS JOIN LATERAL (
        SELECT COUNT(DISTINCT (UMR.reacted_at + INTERVAL '3 hours')::date) AS active_days
        FROM user_meme_reaction UMR
        WHERE UMR.user_id = EA.user_id
          AND UMR.recommended_by IS DISTINCT FROM 'uploaded_meme'
          AND UMR.reacted_at > EA.assigned_at
          AND UMR.reacted_at <= EA.assigned_at + E.days * INTERVAL '1 day'
    ) R
    WHERE EA.assigned_at <= NOW() - E.days * INTERVAL '1 day'
),

ARM AS (
    SELECT
        experiment_id,
        variant,
        COUNT(*) AS n,
        AVG(active_days) AS active_days,
        VAR_SAMP(active_days) / COUNT(*) AS active_days_v,
        AVG(tapped) AS tapped,
        VAR_SAMP(tapped) / COUNT(*) AS tapped_v,
        AVG(blocked) AS blocked,
        VAR_SAMP(blocked) / COUNT(*) AS blocked_v
    FROM PER_USER
    GROUP BY experiment_id, variant
)

SELECT
    T.experiment_id,
    T.n AS treated,
    H.n AS holdout,
    ROUND(H.active_days, 2) AS active_days_holdout,
    ROUND(T.active_days - H.active_days, 2) AS active_days_diff,
    ROUND(1.96 * SQRT(T.active_days_v + H.active_days_v), 2) AS active_days_ci,
    ROUND(100 * H.tapped, 1) AS tapped_pct_holdout,
    ROUND(100 * (T.tapped - H.tapped), 1) AS tapped_pp_diff,
    ROUND(196 * SQRT(T.tapped_v + H.tapped_v), 1) AS tapped_pp_ci,
    ROUND(100 * H.blocked, 1) AS blocked_pct_holdout,
    ROUND(100 * (T.blocked - H.blocked), 1) AS blocked_pp_diff,
    ROUND(196 * SQRT(T.blocked_v + H.blocked_v), 1) AS blocked_pp_ci,
    CASE WHEN T.blocked > H.blocked
        THEN ROUND((T.active_days - H.active_days) / (T.blocked - H.blocked), 1)
    END AS days_per_block
FROM ARM T
JOIN ARM H ON H.experiment_id = T.experiment_id AND H.variant = 'holdout'
WHERE T.variant = 'treatment'
ORDER BY T.experiment_id;
