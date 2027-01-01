# ADR-0016: how channel and source post stats are read

Status: accepted, 2026-12-31. Code: `src/flows/crossposting/stats_collector.py`.

- One Telethon session at a time: the 6h sweep reads source posts with its own client.
- A source post is read once at 20-48h (forward rate then tracks the final one, Spearman
  about 0.9). Older posts behind posted or liked memes are backfilled with the run's spare
  time (source-proven duel). A deleted post gets `stats_fetched_at` with NULL forwards.
- `views` stays the parser's value: `raw_impr_rank` ranks reactions per view within a source,
  and a later denominator would sink fresh memes.
- Old posts never age out of the query, so a failing source marks them read instead of
  retrying every run. A stale cached peer is dropped and resolved on the next run.
- The date filter has no index (sequential scan four times a day). Add a partial index on
  `(date) WHERE stats_fetched_at IS NULL` if the query shows up as slow.
