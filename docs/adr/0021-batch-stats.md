# ADR-0021: Batch stats

Status: Accepted

Code: `src/stats/`, scheduled by `src/flows/stats/`.

- **Counts and scores are separate jobs.** `lr_smoothed` and `engagement_score` need every
  reaction of every user who rated the meme, which is nearly the whole table, so only the
  hourly heavy flow computes them. The 15-minute flow recomputes counts for memes sent or
  reacted to in the lookback window, plus originals that absorbed a duplicate in it.
- **lr_smoothed**: like = +1, anything else = -1, minus the user's running average, averaged
  per meme. **engagement_score**: like +1.0, dislike after more than 3 s -1.0, faster -0.5,
  skip (sent, no reaction, user went on) -0.3, with the same correction.
- **`friend_challenge` rows are excluded**: those answers are game picks, not feed impressions.
- **raw_impr_rank** ranks by the source post's reaction rate, not views: on 3,622 memes from
  97 sources (2026-10-31) the views quartile predicted our like rate at Spearman +0.02, the
  reaction-rate percentile at +0.22 [0.18, 0.27] (top vs bottom quintile like rate 0.44 vs
  0.35). Rows without reactions (VK, old TG rows, reactions disabled) get their own quartiles
  by views, so old memes are not pushed below every newly rated one.
- **share_weight**: forward rate of the source post, 0.8 (lowest fifth) to 1.2 (highest),
  1 when unknown, times `1 + ln(1 + people who pressed Share or came through the share link)`.
- **Ranking column copies**: a meme updated while its first `meme_stats` row is being inserted
  keeps the old values in the copy; `refresh_meme_stats_ranking_columns` rewrites only such rows.
- **Query shapes that matter**: `user_stats` filters with `user_id = ANY(ARRAY(...))`, because
  `IN (subquery)` merge-joined against all 27M reactions; `meme_source_stats` counts per meme
  first, because grouping reactions by source needed a disk sort. A 10-minute margin covers
  transactions still committing.
