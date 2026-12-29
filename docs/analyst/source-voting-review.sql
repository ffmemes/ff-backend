-- Source voting review: participation per poll and how voted-in sources perform.
-- Run read-only against $ANALYST_DATABASE_URL. Baseline (2026-12-16) is in
-- experiments/2026-12-16-source-voting-weekly.md.
-- Do not judge by the pooled like rates below: they move with who was active. Use
-- `python scripts/ff.py ab <date>` (same people before and after, with a placebo).

-- 1. Polls per month: outcome, votes, yes votes.
SELECT date_trunc('month', p.opened_at)::date AS month,
       count(*) AS polls,
       count(*) FILTER (WHERE p.status = 'passed') AS passed,
       count(*) FILTER (WHERE p.status = 'rejected') AS rejected,
       count(*) FILTER (WHERE p.status = 'expired_no_quorum') AS no_quorum,
       round(avg(v.n), 1) AS avg_votes,
       round(avg(v.yes), 1) AS avg_yes
FROM meme_source_candidate_poll p
LEFT JOIN LATERAL (
    SELECT count(*) AS n, count(*) FILTER (WHERE vote = 1) AS yes
    FROM meme_source_candidate_vote
    WHERE poll_id = p.id
) v ON true
WHERE p.opened_at IS NOT NULL
GROUP BY 1
ORDER BY 1;

-- 2. Last 30 days of feed reactions, by when the source was voted in.
WITH voted AS (
    SELECT coalesce(result_meme_source_id, prepared_meme_source_id) AS sid, opened_at
    FROM meme_source_candidate_poll
    WHERE status = 'passed'
),
r AS (
    SELECT m.meme_source_id AS sid, umr.reaction_id, umr.recommended_by
    FROM user_meme_reaction umr
    JOIN meme m ON m.id = umr.meme_id
    WHERE umr.sent_at > now() - interval '30 days'
      AND umr.reacted_at IS NOT NULL
      AND umr.recommended_by NOT LIKE 'broadcast%'
)
SELECT CASE WHEN v.sid IS NULL THEN 'other'
            ELSE 'voted ' || to_char(date_trunc('quarter', v.opened_at), 'YYYY-"Q"Q') END AS grp,
       count(*) AS reactions,
       round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS pct_feed,
       round(avg((reaction_id = 1)::int), 3) AS like_rate,
       round(avg((reaction_id = 1)::int) FILTER (WHERE recommended_by <> 'low_sent_pool'), 3)
           AS like_rate_outside_low_sent
FROM r
LEFT JOIN voted v ON v.sid = r.sid
GROUP BY 1
ORDER BY 1;
