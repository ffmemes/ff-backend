# C. How the feed treats sources, and how to stop repeats

Date 2026-12-23. Read-only on repo and prod. Code read at `production` 1a0e2154.
Real data: 28 days (2026-11-25 to 12-23), segment `user`, 212,241 sends, 203,807 feed sends, 472 users with feed sends.
Engine data: the real engine SELECTs from repo code, run for 41 sampled users (3 under 30 sends, 8 with 30-99, 10 each 100-999 / 1k-5k / 5k+).

## Short answer

- Nothing in the code limits repeats of a source. Each engine sorts by a per-meme score, several engines return one source over and over, and `blend()` only removes duplicate meme ids. The queue is a plain FIFO.
- Repeats are real but small on average: 5.7% of feed sends repeat the previous source. 1 in 5 has the same source within the last 5.
- The harm to like rate is about 1 pp on the repeated meme, and there is no measurable harm to continuation. **This is a UX and pit fix, not a metric win.** Expected effect on overall like rate is about +0.1 pp, which we cannot detect.
- Smallest fix: one pure function that spaces the batch (no same source in the previous 3), plus a 1-line per-source cap in `cold_start_adapt`. In simulation: repeats 13.0% to 0.0%, average engine rank of the served meme 1.91 to 1.91.
- Separate bug found: `goat` offers already-seen memes to heavy users, and they are thrown away at pop. goat is 0.2% of feed sends despite a 0.1 blend weight.

## 1. Tap to next meme

1. Tap -> `handlers/reaction.py` stores the reaction -> `senders/next_message.py:next_message`.
2. `meme_queue.get_next_meme_for_user` does `LPOP meme_queue:{user}` and one SQL check (meme still `ok`, never sent to this user). A failing item is dropped and the next one popped.
3. The meme is sent, a `user_meme_reaction` row is inserted, then `check_queue` runs as a background task.
4. `check_queue`: per-user lock; if queue length <= 8, generate 5 memes (under 30 sends) or 15, and `RPUSH` them. TTL 1 h.
5. `generate_recommendations` excludes only the ids already queued. `planner.py` picks: under 6 sends `cold_start_explore`; 6-15 `cold_start_adapt`; 16-29 a 0.4/0.3/0.3 blend; 30+ a weighted blend with `lr_smoothed` forced at position 0. Moderators get 75% `low_sent_pool`.

Weights (30-99 / 100+): lr_smoothed .3/.35, recently_liked .2/.3, best_uploaded .1/.3, like_spread .2/.25, goat .1/.1, es_ranked .1/.1.

Source matters in exactly these places:

| Place | Effect |
|---|---|
| affinity `(l+1)/(l+d+1)`, unseen = 0.5 | multiplies score in best_uploaded, lr_smoothed, text_light, es_ranked, goat, broadcast HQ pick |
| demote x0.15 (dislikes > likes and n >= 5) | all of the above plus like_spread; sort key in recently_liked |
| `cold_start_adapt` raw_weight | +1 per like, -0.5 per anything else over the last 15 sends, by source |
| goat `meme_source_stats` factor | source-wide share of sends that got a reaction |
| `blend()`, queue, pop | **nothing** |

One paragraph per engine:

**best_uploaded_memes.** Only `user upload` sources (each uploader is one source). Score = affinity x demote x raw like rate `(l+1)/(l+d+1)`. Raw like rate is very similar inside one uploader, so one uploader fills the list.

**lr_smoothed / text_light_lr_smoothed.** Memes with `nlikes > 1`. Score = affinity x demote x `lr_smoothed` (like rate minus each rater's average). text_light adds an OCR word limit and is the cold-start fallback.

**es_ranked.** Same, with `engagement_score > 0`, so no sign problem.

**like_spread_and_recent_memes.** `raw_impr_rank = 0` and likes > dislikes; score = (likes - dislikes)/sends x demote. No affinity.

**recently_liked.** Memes with 2+ likes among the last 10,000 likes by anyone. Order: demoted sources last, then newest meme id. No affinity, no quality score.

**goat.** Proven pool (10+ reactions, lr_smoothed >= 0.2, 3+ days old). Score multiplies spread, lr_smoothed, source stats, affinity, demote. `INNER JOIN user_meme_source_stats`, so never a new source. It excludes only memes sent in the last **30 days**.

**cold_start_explore.** Ordered by `lr_smoothed` only. No source terms.

**cold_start_adapt.** Score = `GREATEST(raw_weight + 0.5, 0.1) x lr_smoothed`. Ten likes of one source give weight 10.5 against 0.5 for an unseen source (21x). Result: one-source batches.

## 2. Suspicions

### Top 15 per engine (mean over 41 users; cold-start engines: 11 users)

| Engine | distinct sources | share of top source | users with one source >= 50% | top-15 from "1-2 likes, 0 skips" sources | from demoted sources | already seen |
|---|---|---|---|---|---|---|
| best_uploaded | 4.1 | **70%** | 27/40 | 6% | 17% | 0 |
| goat | 4.7 | **60%** | 29/40 | 12% | 25% | **32%** |
| like_spread | 5.2 | 55% | 21/40 | 5% | 24% | 0 |
| cold_start_adapt | 6.0 | 54% | 5/11 | 16% | 3% | 0 |
| lr_smoothed | 6.5 | 45% | 16/41 | **31%** | 2% | 0 |
| es_ranked | 7.6 | 40% | 9/41 | **33%** | 2% | 0 |
| text_light | 7.1 | 39% | 3/11 | **42%** | 0 | 0 |
| recently_liked | 10.7 | 19% | 1/41 | 2% | 6% | 0 |

**(d) confirmed.** The top 15 often come from very few sources. In the worst case all 15 are one source.

### (a) Tiny samples get affinity 1.0 - confirmed, size of harm moderate

Maths: 1 like 0 skips = 2/2 = 1.0. 9 likes 1 skip = 0.91. Unseen = 0.5. 0 likes 1 skip = 0.5, the same as unseen. A symmetric prior would be `(l+1)/(l+d+2)`: unseen 0.5, 1/0 = 0.67.
0/0 rows: **none** exist (0 of 592,321), so that part is false. "1-2 likes, 0 skips" rows: 136,394 of 592,321 (23%).

Like rate by the user's history with that source at send time (all-time history, feed sends):

| History | share of sends | like rate |
|---|---|---|
| never seen | 2.4% | 33% |
| 1-2 likes, 0 skips | 1.1% | 71% |
| 3+ likes, 0 skips | 10.1% | 98% |
| mixed, n <= 4 | 4.6% | 18% |
| n > 4, mostly skips | **46.1%** | 11% |
| n > 4, 50-70% likes | 10.2% | 52% |
| n > 4, 70%+ likes | 25.5% | 88% |

The raw 71% vs 33% is mostly **which user** it is. Within the same user and engine, "1-2 likes, 0 skips" is not better than unseen: **-2.4 pp [-5.0, +0.2]**, 223 users. Yet affinity ranks it at twice the weight (1.0 vs 0.5).

Side finding for the audit: 46% of feed sends come from sources the user has mostly skipped. The x0.15 demote does not stop them.

### (b) Negative lr_smoothed flips the penalty - true in maths, not active today

63% of `ok` memes with 2+ likes have `lr_smoothed < 0`. With lr = -0.1, a demoted source (affinity 0.2 x 0.15) scores -0.003 and sorts **above** an unseen source (-0.05). But negatives sort after all positives, and every sampled user still has at least 14,598 unseen memes with positive lr. No negative-lr meme was in any top 15 of lr_smoothed or cold_start. Fix is cheap if someone touches the line (`lr_smoothed > 0` filter or additive penalty), but it is not the cause of anything now.

### (c) best_uploaded ranks memes with 2 auto-likes first - true in code, not happening

Uploader and reviewer auto-likes are real (`upload/moderation.py`), and 2 likes 0 skips would score 1.0. In prod now: 7,977 `ok` uploads, **0** unrated, **0** with 1-3 likes and no skips; median reactions in the top 15 is 339. Fresh uploads collect skips quickly. No action.

### (e) Batch boundaries

Batches are appended to a FIFO and only ids are excluded, so a new batch can start with the source the queue ends with. Real data has no batch id, so this **cannot be measured**. In simulation about 6% of back-to-back repeats cross a batch boundary. The rest are inside one batch.

### Extra: goat wastes slots

goat excludes memes sent in the last 30 days; pop rejects anything ever sent. For 5k+ users 81% of goat's top 15 is already seen (0.36 for 1k-5k), for 7 of 41 users more than 90%. goat is 477 of 203,807 feed sends (0.2%); es_ranked, with the same weight, is 19,561. goat's like rate is 49% (n=477), about the same as the others (43-48%).

## 3. Repeats in real data

| Window | share of feed sends with the same source |
|---|---|
| previous meme (same session) | 5.7% |
| last 3 | 14.0% |
| last 5 | 19.8% |
| last 10 | 29.5% |

| Lifetime sends | feed sends | users | prev | last 5 |
|---|---|---|---|---|
| <30 | 754 | 99 | 11.5% | 22.8% |
| 30-99 | 877 | 47 | 7.0% | 26.0% |
| 100-999 | 6,766 | 98 | 7.7% | 26.6% |
| 1k-5k | 21,626 | 86 | 7.6% | 25.3% |
| 5k+ | 173,784 | 184 | 5.4% | 18.8% |

By engine (share repeating the previous source): best_uploaded 10.8%, recently_liked 5.9%, lr_smoothed 5.3%, like_spread 4.3%, es_ranked 3.1%. cold_start_adapt 53% (123 sends, 12 users).

Pairs: 76% of repeats are two memes from the **same engine** (32% of all adjacent pairs are). lr+lr 27%, best_uploaded+best_uploaded 21%, recently_liked+recently_liked 20%.

Pits (windows of 15 feed sends): 10% have one source 5+ times, 0.9% have 8+, 0.1% have 12+. 201 of 306 users had at least one 5+ window, 33 had an 8+ window.

### Does a repeat hurt? (difference in pp, user-clustered 95% interval)

Outcomes: like = like among tapped; tap = tapped within 30 min; next = also tapped the following meme.

| Compare | Control | like | tap | next |
|---|---|---|---|---|
| prev same vs not | user x engine | -1.3 [-2.8, +0.2] | +0.1 [-0.3, +0.5] | +0.3 [-0.3, +0.7] |
| prev same vs not | user x engine x source | **-0.8 [-1.5, -0.2]** | 0.0 [-0.4, +0.4] | +0.2 [-0.3, +0.6] |
| 3rd+ in a row vs 1st | user x engine | -3.3 [-6.6, +0.5] | +0.5 [-1.0, +2.1] | +0.2 [-1.7, +2.4] |

n = 11,324 repeats, 303 users.

### What gap?

Difference against "previous same-source meme is more than 30 back", within user x engine x source:

| distance | like pp | tap pp |
|---|---|---|
| 1 | **-1.5 [-2.5, -0.6]** | +0.1 [-0.4, +0.5] |
| 2 | **-1.3 [-2.4, -0.4]** | +0.3 [-0.3, +1.0] |
| 3 | -0.2 [-1.2, +0.8] | +0.4 [-0.2, +1.2] |
| 4-5 | **-1.1 [-1.9, -0.3]** | +0.4 [-0.1, +1.0] |
| 6-10 | -0.5 [-1.1, +0.1] | +0.3 [-0.1, +0.7] |
| 11-30 | **-0.9 [-1.4, -0.4]** | +0.2 [0.0, +0.5] |

There is no clean dose-response. **The data do not tell us what gap to enforce.** Continuation is flat at every distance. These are also not randomised, and with 18 cells some "significant" ones can be chance. Gap 3 is a product choice: it is the smallest value that prevents pits (max 4 of 15). Gap 1 would still allow A-B-A-B (8 of 15).

## 4. Other sameness

| Form | How often | Effect |
|---|---|---|
| near-duplicate image (dHash distance <= 4, among previous 20) | 0.06% of sends, but hashes exist for only 35% of memes, so likely about 0.2% | like **-12.9 pp [-20.5, -4.4]**, n=121, 54 users |
| near-duplicate text (OCR word overlap >= 0.7) | 6 cases in 28 days | none to measure |
| same type as previous | 80% (90% of memes are images) | image after image +0.1 [-0.7, +1.1] |
| video after video | n=2,398 | +0.3 [-1.5, +2.1] |

No rule needed for type. Duplicates hurt clearly but are rare; the existing phash work (`phash_shadow_v1`) is the right place.

## 5. Design

### Two options

- **Option 1, inside `blend()`**: when the sampled engine is picked, take its first item whose source is not recent.
- **Option 2, post-pass**: ask `blend()` for 3x the batch, then greedily pick 15 with the gap. **Chosen.**

Rejected without simulation: reordering at pop (needs extra Redis round trips on the hot path).

Why 2: less rank lost (at gap 3, mean rank 2.07 vs 2.68), engine mix closer to today's, one function that also covers primary engines, fallbacks and moderators. `blend()` and its tests stay as they are.

### Sketch (no edits made)

```python
# src/recommendations/blender.py
def space_by_source(candidates, tail_sources, limit, gap=3):
    pool, recent, out = list(candidates), list(tail_sources)[-gap:], []
    while pool and len(out) < limit:
        i = next((i for i, c in enumerate(pool)
                  if c.get("meme_source_id") is None or c["meme_source_id"] not in recent), None)
        if i is None:  # only recent sources left: take the one used longest ago, never return less
            last = {s: k for k, s in enumerate(recent)}
            i = min(range(len(pool)), key=lambda j: last[pool[j]["meme_source_id"]])
        c = pool.pop(i)
        out.append(c)
        recent = (recent + [c.get("meme_source_id")])[-gap:]
    return out
```

Wiring:

1. Add `meme_source_id` to the SELECT list in `_unseen_memes_query`, `goat`, `recently_liked`, `_low_sent_query`, `_last_resort_query`. It goes into the Redis payload; `MemeData` ignores extra keys.
2. `generate_recommendations` already reads the whole queue: pass `queue_tail_sources=tuple(m.get("meme_source_id") for m in memes_in_queue[-3:])` into `RecommendationBatchRequest`. No extra round trip.
3. `pipeline.py`: the blend branch calls `blend_func(..., limit * 3, ...)`; `run()` applies `space_by_source(selected, tail, request.limit)` once to whatever came back.
4. `cold_start_adapt` needs a cap in SQL, because its pool can be one source for 90 rows:
   `ORDER BY (ROW_NUMBER() OVER (PARTITION BY MS.meme_source_id ORDER BY <score>, MS.meme_id) - 1) / 2, <score>`
   (at most 2 per source per round). Tested read-only on 11 users: distinct sources in the top 20 went from 1-16 to 12-16, the top source from up to 20 to 2.

Old queued payloads have no source id; `None` never blocks. When the queue is empty (1 h TTL or first batch) there is no tail, so one repeat at the start is possible.

Latency: the tap path does not change. Generation is a background task: `blend` of 45 items costs microseconds; the adapt cap adds 40-80 ms of query time (53-137 ms to 62-209 ms, only users with 6-29 sends).

Trade-off: the adapt cap gives new users less of the source they just liked. We cannot predict its effect on retention (123 adapt sends in 28 days).

### Simulation

90 taps per user, refill at <= 8, the repo's `blend()`, 10 seeds, engine order frozen (no new reactions). `post3` = option 2 with gap 3; `cap+` adds the adapt cap. Users weigh equally, so the baseline (13%) is higher than the send-weighted real 5.7% (real per-user mean 7.0%, median 5.5%).

| Policy | same as previous | same in last 3 | windows with 5+ of 15 | memes from the top source per 15 (mean) | mean engine rank (0 = best) |
|---|---|---|---|---|---|
| today | 13.0% | 27.2% | 34.6% | 4.3 | 1.91 |
| gate gap 3 (option 1) | 2.4% | 5.3% | 4.9% | 3.3 | 2.68 |
| post gap 1 | 2.5% | 28.0% | 32.2% | 4.2 | 2.01 |
| post gap 3 | 2.4% | 6.7% | 5.8% | 3.6 | 2.07 |
| post gap 5 | 2.4% | 4.6% | 4.9% | 3.1 | 2.26 |
| cap + post gap 2 | 0.0% | 24.6% | 22.0% | 3.5 | 1.89 |
| **cap + post gap 3** | **0.0%** | **2.2%** | **0.9%** | **3.1** | **1.91** |

Worst single user: today 83% repeats; post gap 3 without the cap still 82% (a new user with a one-source adapt pool); with the cap 0%. So **both parts are needed**.

Caveat: the cold-start part rests on 3 sampled cold users, and the rank for adapt is measured in the new order, so its rank cost is not measured.

### Tests to write

- `space_by_source`: no same source within 3; queue tail is honoured; single source still returns `limit` items; with two sources it alternates; `None` source never blocks; order kept when nothing conflicts.
- Pipeline: batch is spaced against `queue_tail_sources`, length equals `limit`, fallback path too.
- DB contract: every engine returns `meme_source_id`; `cold_start_adapt` with 15 likes of one source returns at most 2 of it among the first 5 when other sources exist.
- `test_goat_sql.py` asserts the 30-day window; update it if goat is fixed.

### goat fix (separate, small)

Drop the `sent_at` window in goat's `NOT EXISTS`. Note this **changes the mix**: goat would go from 0.2% to up to about 7% of mature feed. Its like rate is in line with other engines, so low risk, but ship it separately from the spacing rule so each can be read.

## 6. What to start storing

Do not add columns to `user_meme_reaction`. Add one append-only table written once per batch from the background task:

```
recommendation_batch(batch_id uuid pk, user_id bigint, created_at timestamp,
                     stage text, queue_len_before smallint,
                     items jsonb)  -- [[meme_id, engine, engine_rank, source_id], ...] in queue order
```

- `batch_id` and counts already exist in `RecommendationBatchDiagnostics`; queue position = array index (+ queue_len_before); engine rank = index in the engine list before blending.
- Candidate source mix: `{engine: [distinct_sources, top_source_count]}` in one more jsonb column.
- Pushes: one row with `stage = 'push_15m' | 'push_24h' | 'push_48h' | 'push_1w'`. The step is **not stored today** (all are `broadcast_reengagement*`).
- Join to outcomes on `(user_id, meme_id)`, the reaction table's primary key.
- Cost: about 7,000 feed sends a day is roughly 500-700 rows and about 1 MB a day. No writes on the tap path. Delete after 90 days.

## What I could not check

- Batch position and within/across split in real data (not stored).
- Whether spacing changes retention. Not measurable at this scale.
- The simulation ignores new reactions between refills and pop-time discards other than already-seen.
- Tiny-sample comparison uses history as recorded; users who like everything dominate the "0 skips" buckets.
- Production latency of the changed queries under load (timed once each through the tunnel with `EXPLAIN ANALYZE`).

## Files

In `sql/`: `C-10-users.sql`, `C-20-engines.py` (-> `C-cands.json`), `C-21-analyse.py`, `C-30.sql` (send dump), `C-32-repeats.py`, `C-33-history.py`, `C-40-meta.py`, `C-41-sameness.py`, `C-50.sql`, `C-51.sql`, `C-61-adapt.py`, `C-62-adapt-dump.py`, `C-63-sim-final.py` (final simulation; `C-60-sim.py` is the first version).
