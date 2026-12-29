-- Readout: experiments/2026-12-31-crosspost-en-tech-duel.md
-- Per arm: labeled posts, mean ln(1+f24), f24, forwards at 7 days, views and reactions/views
-- at 24h. Fallback slots are excluded. f7d is NULL until a post is 7 days old.
SELECT CASE cp.score_version WHEN 2 THEN 'A v2' ELSE 'B v2t' END AS arm,
       count(*) AS n,
       round(avg(ln(1 + d1.forwards))::numeric, 3) AS ln_f24,
       round(stddev_samp(ln(1 + d1.forwards))::numeric, 3) AS sd,
       round(avg(d1.forwards), 2) AS f24,
       count(d7.forwards) AS n_7d,
       round(avg(d7.forwards), 2) AS f7d,
       round(avg(d1.views)) AS views24,
       round(100.0 * sum(d1.reactions) / nullif(sum(d1.views), 0), 2) AS reactions_per_100_views
FROM crossposting cp
JOIN meme m ON m.id = cp.meme_id AND m.type = 'image'
JOIN LATERAL (
    SELECT forwards, views, reactions FROM crossposting_snapshots s
    WHERE s.channel = cp.channel AND s.telegram_message_id = cp.telegram_message_id
      AND s.snapshot_at BETWEEN cp.created_at + INTERVAL '21 hours'
                            AND cp.created_at + INTERVAL '27 hours'
      AND s.views > 0 AND s.forwards IS NOT NULL
    ORDER BY abs(extract(epoch FROM s.snapshot_at - cp.created_at) - 86400)
    LIMIT 1
) d1 ON true
LEFT JOIN LATERAL (
    SELECT forwards FROM crossposting_snapshots s
    WHERE s.channel = cp.channel AND s.telegram_message_id = cp.telegram_message_id
      AND s.snapshot_at BETWEEN cp.created_at + INTERVAL '6 days'
                            AND cp.created_at + INTERVAL '8 days'
    ORDER BY abs(extract(epoch FROM s.snapshot_at - cp.created_at) - 604800)
    LIMIT 1
) d7 ON true
WHERE cp.channel = 'tgchannelen'
  AND cp.created_at >= TIMESTAMP '2026-12-31'
  AND cp.score_version IN (2, 12)
  AND NOT EXISTS (
      SELECT 1 FROM crossposting_decision_log dl
      WHERE dl.channel = cp.channel AND dl.picked_meme_id = cp.meme_id
        AND dl.policy = 'duel_fallback_v1'
        AND dl.decided_at BETWEEN cp.created_at - INTERVAL '1 hour' AND cp.created_at
  )
GROUP BY 1
ORDER BY 1;
