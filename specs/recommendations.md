# Recommendation System

## Architecture

```
User reacts -> handle_reaction() -> update_user_meme_reaction()
    -> next_message() -> pop from Redis queue
    -> if queue low (<= 8) -> generate_recommendations(limit=15)
       new users (< 30 sent): queue <= 3, limit=5
    -> select engines by user maturity -> asyncio.gather()
    -> blend() -> space_by_source() -> push to Redis LIST (TTL 1h)
    -> one row in recommendation_batch
```

Key files:
- [`src/recommendations/candidates.py`](../src/recommendations/candidates.py) — SQL engines + CandidatesRetriever
- [`src/recommendations/blender.py`](../src/recommendations/blender.py) — weighted random sampling
- [`src/recommendations/pipeline.py`](../src/recommendations/pipeline.py) — batch selection pipeline + diagnostics
- [`src/recommendations/meme_queue.py`](../src/recommendations/meme_queue.py) — Redis queue adapter and refill lock
- [`src/recommendations/service.py`](../src/recommendations/service.py) — reaction persistence, reaction_exists check

## Engines (current, as of `candidates.py` engine_map)

| Engine | What it does |
|--------|-------------|
| `best_uploaded_memes` | Top user-uploaded memes by like rate |
| `lr_smoothed` | Global smoothed like rate ranking |
| `text_light_lr_smoothed` | Same as `lr_smoothed`, but excludes OCR text above 30 words |
| `like_spread_and_recent_memes` | High like rate + recent + reach diversity |
| `recently_liked` | Memes from sources the user recently liked |
| `goat` | All-time best memes by like rate (see [TODOS.md](../TODOS.md) for per-user recency filter) |
| `es_ranked` | Ranked by engagement_score (time-weighted, accounts for skips). See `experiment-2026-03-16-es-ranked` (archived) |
| `cold_start_explore` | Broad exploration for new users (<30 memes) |
| `cold_start_adapt` | Adapts to early reactions. See `experiment-2026-03-20-adaptive-cold-start` (archived) |

Removed engines: `fast_dopamine`, `classic`, `multiply_all_scores`, `selected_sources_240513`, `less_seen_meme_and_source`, `low_sent_pool` (for non-moderators). See `experiment-2026-03-14` (archived).

## User Maturity Stages

| Stage | Trigger | Engines | Source |
|-------|---------|---------|--------|
| Cold start | nmemes_sent < 30 | 3-phase adaptive with text-light guards: explore/adapt/fallback avoid OCR text above 30 words | [`pipeline.py`](../src/recommendations/pipeline.py) |
| Growing | 30-100 | `lr_smoothed`-led blend (see `src/feed_turn/planner.py`) | [`pipeline.py`](../src/recommendations/pipeline.py) |
| Mature | 100+ | `MATURE_BLEND_WEIGHTS` blend (`src/feed_turn/planner.py`) | [`pipeline.py`](../src/recommendations/pipeline.py) |
| Moderator/Admin | user_type check | Up to 75% `low_sent_pool`: unseen memes, then memes with likes >= dislikes, under 10 reactions. One skip on an unseen meme removes it. At most 4 memes of one source among the candidates. The rest is the regular feed (by maturity) | [`pipeline.py`](../src/recommendations/pipeline.py) |

`fixed_pos={0: "lr_smoothed"}` asks for `lr_smoothed` in the first position in blended mode.

## Source spacing

A source comes back only after `SOURCE_GAP = 3` memes from other sources. `space_by_source()` in [`blender.py`](../src/recommendations/blender.py) applies this to every batch, moderators included, and counts the memes already waiting in the queue. The pipeline fetches three times more candidates than it needs, so a repeat is replaced by the next best meme. If only recent sources are left, the one shown longest ago goes first and the batch keeps its length. Every engine query must return `meme_source_id`; a row without it is never held back.

`cold_start_adapt` also ranks the best two memes of every source before the third of any source. Its source weight has no upper limit, so one liked source used to fill the whole list.

## Batch log

`recommendation_batch` has one row per refill or retention push: `stage` (maturity stage, `low_sent`, or `push_15m` / `push_24h` / `push_48h`), `queue_len` before the refill, and `items` = `[[meme_id, engine, nlikes], ...]` in queue order. Join to `user_meme_reaction` on user and meme: a missing row there means the meme was queued and never sent. Weekly pushes are in `push_content_opportunity`. A failed write is logged and never blocks the feed.

## Diagnostics Refactor

`RecommendationBatchDiagnostics` is the measurement seam for recommendation generation. Every batch emits compact diagnostics through structured logs and Sentry spans. Successful batches may include sampled full diagnostics; failures and engine errors always include full diagnostics for debugging.

Realtime performance data is not stored in Postgres. Queue payloads stay backwards-compatible, with diagnostics carried out-of-band from Redis queue entries. A future Grafana/Prometheus adapter can attach at the diagnostics seam without changing recommendation behavior.

## Known Bugs

### 1. SQL Injection (HIGH)
All engines use f-string interpolation: `f"... user_id = {user_id} ..."`. Must parameterize. See [issues.md](issues.md).

### 2. Dead code: generate_cold_start_recommendations()
`meme_queue.py` — function exists but is never called. `generate_recommendations()` has its own cold-start path.

### 3. Post-pop dedup is wasteful (LOW)
`next_message.py` pops meme from queue, then checks DB if user already reacted. Up to 10 DB queries per meme delivery. Should filter at enqueue time.

Resolved bugs (kept for history): random_seed=42 (fixed: per-user seed), Redis SET loses order (fixed: uses LIST now), queue threshold too low (fixed: threshold=8, batch=15).

## Personalization Quality

Current signals:
- `user_language` (language match filter)
- `user_meme_source_stats` (per-user source affinity = user-source like rate)
- `meme_stats.lr_smoothed` (global smoothed like rate)

Gaps:
- No fine-grained meme-level personalization (topic, humor style)
- No exploration budget (all engines optimize exploitation)
- No collaborative filtering (users who liked X also liked Y)

## Related Specs
- `experiment-2026-03-14` (archived) — removed bad engines, queue threshold fix
- `experiment-2026-03-16-es-ranked` (archived) — engagement_score engine
- `experiment-2026-03-20-adaptive-cold-start` (archived) — 3-phase cold start
- [channel-growth-optimization.md](channel-growth-optimization.md) — crossposting scoring (separate from bot recommendations)
