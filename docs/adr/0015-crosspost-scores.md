# ADR-0015: only the scores that pick a channel post exist

Status: accepted, 2026-12-31. Code: `src/crossposting/`.

## Decision

`v4q` / `v4qf` (RU) and `v2` / `v2t` (EN) are the only scores. A challenger is added when
its experiment starts. Shadow scores (v4, v5, v5c, v5f, v2q), the ridge model's inputs, pool
samples, epsilon exploration and top-N are removed: their experiments are closed, and the
pick has been rank 1 of one score since 2026-12-11.

The decision log keeps `policy`, `propensity` (1 for rank 1, else 0), `policy_rank`, the live
score's factors and `pre_inbot_share_click*`. Rows before this date carry more keys; the
closed readouts in `docs/analyst/` read those rows only.

## Things the code cannot say

- `v2` sets the impression penalty to 0, not 0.8 / 0.5: the old SQL bound the value into a
  `CASE` that Postgres typed as integer, so production always sent 0. `v2` also gives a source
  without history 0.5. `v4q` uses the intended values (quirk-fix A/B, shipped 2026-11-27).
- `v2t` matches `TECH_REGEX` on OCR text and description. No bare "code", "software",
  "computer" or "gpt" (they catch other memes); "AI-generated" only says how a picture was made.
- `v4qf` scores the formula's best 1000 memes that have a source read: the top 200 are all
  user uploads without a source post. `src_proven_pct` is the source post's forwards percentile
  within its source, posts within 45 days, comparing reads of the same age
  (`docs/analyst/crossposting-src-fwd-killscreen.sql`).
- The pool is about 130k rows, so the pool query returns scoring columns only.
- `log_meme_sent` ignores a repost: rewriting the row would move the original post out of the
  source-quality window. Reward albums are stored with `score_version` 0 and are neither
  ranked slots nor labels.
