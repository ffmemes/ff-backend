-- Kill-screen for the source-proven pool (experiments/2026-12-11-crosspost-source-proven-duel.md).
-- Does the forwards percentile of a meme's source post (within its source, posts ±45 days)
-- rank our channel posts of the same meme? Spearman vs zf = ln(1+f24) minus the channel's
-- MSK-week mean (all labeled posts). Source reads come from the Collect Channel Stats backfill
-- (lifetime forwards for old posts, a 20–48h read for fresh ones).
-- Gate: RU spearman >= 0.20 on n >= 150 covered posts -> build arm B; < 0.10 -> kill.
WITH lab AS (
    SELECT cp.channel, cp.meme_id, cp.created_at,
           ln(1 + s.forwards) AS lf
    FROM crossposting cp
    JOIN meme m ON m.id = cp.meme_id
    JOIN LATERAL (
        SELECT s.forwards FROM crossposting_snapshots s
        WHERE s.channel = cp.channel AND s.telegram_message_id = cp.telegram_message_id
          AND s.snapshot_at BETWEEN cp.created_at + INTERVAL '21 hours'
                                AND cp.created_at + INTERVAL '27 hours'
          AND s.views > 0 AND s.forwards IS NOT NULL
        ORDER BY ABS(EXTRACT(EPOCH FROM s.snapshot_at - cp.created_at) - 86400)
        LIMIT 1
    ) s ON true
    WHERE cp.channel IN ('tgchannelru', 'tgchannelen')
      AND cp.telegram_message_id IS NOT NULL
      AND cp.score_version NOT IN (0, 1)
      AND m.type = 'image'
      AND cp.created_at >= '2026-06-01'
),
z AS (
    SELECT *, lf - AVG(lf) OVER (
        PARTITION BY channel, date_trunc('week', created_at + INTERVAL '3 hours')
    ) AS zf
    FROM lab
),
covered AS (
    SELECT z.channel, z.created_at, z.zf, v.pct
    FROM z
    JOIN meme m ON m.id = z.meme_id
    JOIN meme_raw_telegram r ON r.id = m.raw_meme_id AND r.meme_source_id = m.meme_source_id
    JOIN LATERAL (
        SELECT (COUNT(*) FILTER (WHERE o.forwards < r.forwards)
                + 0.5 * COUNT(*) FILTER (WHERE o.forwards = r.forwards))::float / COUNT(*) AS pct
        FROM meme_raw_telegram o
        WHERE o.meme_source_id = r.meme_source_id
          AND o.forwards IS NOT NULL
          AND o.date BETWEEN r.date - INTERVAL '45 days' AND r.date + INTERVAL '45 days'
        HAVING COUNT(*) >= 10
    ) v ON true
    WHERE r.forwards IS NOT NULL
),
ranked AS (
    SELECT channel, created_at >= '2026-11-01' AS recent,
           RANK() OVER (PARTITION BY channel ORDER BY pct) AS rp,
           RANK() OVER (PARTITION BY channel ORDER BY zf) AS rz
    FROM covered
)
SELECT channel,
       (SELECT COUNT(*) FROM z WHERE z.channel = ranked.channel) AS labeled_posts,
       COUNT(*) AS covered_posts,
       ROUND(CORR(rp, rz)::numeric, 3) AS spearman,
       ROUND((CORR(rp, rz) FILTER (WHERE recent))::numeric, 3) AS spearman_since_nov,
       COUNT(*) FILTER (WHERE recent) AS covered_since_nov
FROM ranked
GROUP BY channel
ORDER BY channel;
