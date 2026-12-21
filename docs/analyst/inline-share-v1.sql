-- Readout: inline_share_v1 (inline meme send vs t.me/share/url link). Read-only, one SELECT.
-- Experiment note: experiments/2026-12-10-inline-share.md
-- Arm is a pure function of the pair: inline when (sharer + meme) % 2 = 0, URL otherwise.
-- Click prefix doubles as a check: s_ = inline-sent meme, m_ = URL share.
-- Primary: distinct (sharer, meme) pairs with >= 1 non-self click, meme sent to the
-- sharer after launch, sharer not in segment 'excluded'. Frozen rule: N = 30 pairs,
-- ship if inline >= 20 (and invites not lower), kill if <= 14, 15-19 -> extend to N = 60.
-- Set STARTED_AT to the launch time (INLINE_SHARE_ENABLED=true) before running.

WITH P AS (
    SELECT TIMESTAMP '2026-12-22 00:00:00' AS started_at
),

CLICKS AS (
    SELECT
        L.user_id AS clicker_id,
        L.created_at,
        split_part(L.deep_link, '_', 1) AS prefix,
        split_part(L.deep_link, '_', 2)::bigint AS sharer_id,
        split_part(L.deep_link, '_', 3)::bigint AS meme_id
    FROM user_deep_link_log L, P
    WHERE L.created_at >= P.started_at
      AND L.deep_link ~ '^[ms]_[0-9]+_[0-9]+$'
),

PAIRS AS (
    SELECT
        C.sharer_id,
        C.meme_id,
        CASE WHEN (C.sharer_id + C.meme_id) % 2 = 0 THEN 'inline' ELSE 'url' END AS arm,
        COUNT(*) AS clicks,
        COUNT(DISTINCT C.clicker_id) AS clickers,
        COUNT(DISTINCT C.clicker_id) FILTER (
            WHERE U.inviter_id = C.sharer_id AND U.created_at >= C.created_at - INTERVAL '5 minutes'
        ) AS new_user_invites,
        BOOL_OR(C.prefix = 's') AS any_inline_prefix
    FROM CLICKS C
    JOIN "user" U ON U.id = C.clicker_id
    JOIN v_metric_user M ON M.user_id = C.sharer_id AND M.segment <> 'excluded'
    WHERE C.clicker_id <> C.sharer_id
      AND EXISTS (
          SELECT 1 FROM user_meme_reaction R, P
          WHERE R.user_id = C.sharer_id AND R.meme_id = C.meme_id AND R.sent_at >= P.started_at
      )
    GROUP BY 1, 2, 3
),

SENT AS (
    -- inline arm funnel (diagnostic): pick_ = chat chosen (with chat type), sent_ = meme sent
    SELECT
        COUNT(*) FILTER (WHERE L.deep_link LIKE 'sent\_%') AS sent_events,
        COUNT(DISTINCT L.user_id) FILTER (WHERE L.deep_link LIKE 'sent\_%') AS senders,
        COUNT(*) FILTER (WHERE L.deep_link LIKE 'pick\_%') AS pick_events,
        COUNT(*) FILTER (WHERE L.deep_link ~ '^pick_.*_(group|supergroup)$') AS picks_to_groups
    FROM user_deep_link_log L, P
    WHERE L.created_at >= P.started_at AND L.deep_link ~ '^(sent|pick)_[0-9]+_[0-9]+'
),

BROKEN AS (
    -- guardrail: memes disabled as broken per day, 28 days before launch vs after
    SELECT
        ROUND(COUNT(*) FILTER (WHERE M.updated_at < P.started_at) / 28.0, 2) AS broken_per_day_before,
        ROUND(
            COUNT(*) FILTER (WHERE M.updated_at >= P.started_at)
            / GREATEST(EXTRACT(EPOCH FROM NOW() - P.started_at) / 86400.0, 1), 2
        ) AS broken_per_day_after
    FROM meme M, P
    WHERE M.status = 'broken_content_link'
      AND M.updated_at >= P.started_at - INTERVAL '28 days'
    GROUP BY P.started_at
)

SELECT
    A.arm,
    COUNT(*) AS pairs_with_nonself_click,
    SUM(A.clicks) AS clicks,
    SUM(A.clickers) AS clickers,
    SUM(A.new_user_invites) AS new_user_invites,
    COUNT(*) FILTER (WHERE A.any_inline_prefix <> (A.arm = 'inline')) AS prefix_arm_mismatch,
    (SELECT sent_events FROM SENT) AS sent_events_total,
    (SELECT senders FROM SENT) AS senders_total,
    (SELECT pick_events FROM SENT) AS pick_events_total,
    (SELECT picks_to_groups FROM SENT) AS picks_to_groups_total,
    (SELECT broken_per_day_before FROM BROKEN) AS broken_per_day_before,
    (SELECT broken_per_day_after FROM BROKEN) AS broken_per_day_after
FROM PAIRS A
GROUP BY A.arm
ORDER BY A.arm;
