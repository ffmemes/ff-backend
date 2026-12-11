---
id: crosspost_source_proven_duel_v1
status: running
hypothesis: Memes whose source post out-forwarded its own source's norm get >= +0.15 more ln(1+f24) in our RU channel than the formula's pick
primary_metric: mean ln(1+f24) per RU post, arm B minus arm A; arms alternate by slot within each day (first arm by date parity)
guardrails: mean raw f24 not lower; views per post; forwards per view
unit: channel_post
variants: A = v4q (formula, top picks are user uploads); B = v4qf: the formula's top-1000 memes that have a source read, ranked by v4q x (0.5 + src_proven_pct)^2
started: 2026-12-11
check_on: 2027-01-08
decided:
result: unknown
learning:
code: AB_ARMS / v4qf / SRC_PROVEN_DEPTH in src/crossposting/scoring.py; _attach_src_proven, _duel_arm in src/crossposting/service.py; SOURCE_STATS_BACKFILL in src/flows/crossposting/stats_collector.py; duel line in the channel digest
readout: channel digest duel line; docs/analyst/crossposting-src-fwd-killscreen.sql (step 0)
---

# Experiment: source-proven pool, and the duel protocol for channel picks

## Why
The ridge loop found nothing it could prove in two weeks
([postmortem](2026-11-27-crosspost-ridge-loop.md)). The one large signal on file is the
source post's forward rate: offline Spearman +0.52 RU / +0.28 EN against our crosspost zf
(2026-10-31, 4,723 source posts). It never reached a decision, because the collector read
only source posts aged 20–48h while picks are ~2 years old (3.6% coverage).

## Step 0: kill-screen (PASSED 2026-12-11)
- **Collection.** From 2026-12-11, Collect Channel Stats also reads lifetime forwards of
  old source posts behind crossposted memes first, then pool memes with ≥ 20 bot likes, at
  3,000 per run. The backlog was ~52k posts, so it takes about 4–5 days.
- **Metric.** [`crossposting-src-fwd-killscreen.sql`](../docs/analyst/crossposting-src-fwd-killscreen.sql):
  Spearman of the source forwards percentile (within source, ±45 days) with our post's zf,
  on posts since June.
- **Gate.** RU ρ ≥ 0.20 on ≥ 150 covered posts: build arm B. ρ < 0.10: kill and close
  this file. In between: also check the Nov–Dec subset and the EN number, then decide.
- **Caveats.**
  - The October ρ came from a selected subsample, mostly fresh memes.
  - Lifetime reads mix with 20–48h reads only for posts from the last ~45 days.
  - The v5f shadow's `src_fwd_pct` window now includes lifetime reads. That shadow is
    closed, so nothing live reads it.

## Arm B (live from 2026-12-11)
- **Pool.** The formula's top-1000 RU memes (`SRC_PROVEN_DEPTH`) that have a source read, about 450 Telegram memes. The formula's top-200 are all user uploads with no source post, so a rerank of A's top would change nothing.
- **Score.** v4q × (0.5 + `src_proven_pct`)², where `src_proven_pct` is the kill-screen percentile.
- **Fallback.** With no covered meme, the decision posts the formula's pick and logs it as the formula (score_version 9). It does not count for B.
- **Reading.** This is a policy duel (uploads vs source-proven Telegram memes): report the source mix per arm. Shadow picks logged on B decisions rank B's pool, not A's.
- **Readout.** From `AB_SINCE` = 2026-12-13, after the backfill covers the pool.

## Duel protocol (replaces the 2026-11-30 "no control arm, 5-post live check" method)
1. **One RU duel at a time.**
   - Champion vs challenger through `AB_ARMS`; arms alternate by slot within each day
     (first arm by date parity), so both get the same days and slots; `score_version`
     marks the arm.
   - EN follows RU winners. Its median f24 of 1 cannot decide anything.
2. **Entry gate.**
   - A challenger must change the pool, the volume or the format, with a written
     mechanism for ≥ +0.15 log.
   - Feature tweaks to a re-ranker do not qualify.
   - Offline posted-only walk-forward is only a kill-screen (univariate ρ ≥ 0.2), never an
     activation gate.
3. **Horizon.**
   - 100 labeled posts per arm, about 6 weeks at 5 posts a day.
   - One interim look at 50 per arm: stop only if |z| ≥ 2.8.
4. **Decision at 100 per arm** (SE of the difference ≈ 0.054):
   - ship if Δ ≥ +0.09 and mean raw f24 is not lower;
   - otherwise kill;
   - no extensions.
   - Power is ~86% at a true +0.15.
5. **No live changes between readouts.**
   - The lab agent runs twice a week: health, arm balance, the kill-screen or next
     challenger.
   - The daily digest carries the per-arm numbers.
6. **Stop rule.** Three killed challengers in a row: stop selection work and move to
   growth levers (H3–H6).

## Hypotheses registered (2026-12-11)
- **H1 (this file).** The source-proven pool lifts RU ln(1+f24) by ≥ +0.15.
- **H2.** 8 posts a day instead of 5 lifts total RU forwards per day by ≥ +25% without
  losing subscribers. Run as 2-week switchback blocks, not day-hash; it needs new slots.
  After H1, because of the recent push-spam complaints in the bot.
- **H3.** A caption naming the channel raises subscribers per forward. It needs a
  per-post attribution proxy first.
- **H4.** An editor arm (an LLM picks blind from the top-100) beats the champion by
  ≥ +0.15 log. Run only as a full duel.
- **H5.** The December drop in forwards per view comes from exhausting already-seen
  classics (median age of picked RU memes went from days in May–Jul to ~2 years). Test
  as a freshness-capped, source-proven arm.
- **H6.** A weekly best-of album gets more forwards than single posts.

## Log
- 2026-12-11 evening: kill-screen passed after the first backfill runs: RU Spearman 0.396 on 286 covered posts (0.385 on 43 since Nov), EN 0.215 on 279.
  Dry run on the live pool: the formula's top-200 RU candidates are all user uploads (no source post), so "rerank the top-200" would change nothing.
  Arm B is therefore the source-proven pool: the formula's top-1000 (3000 measured 14 s for the percentile query) memes with a source read, ranked by v4q × (0.5 + pct)^2; until the backfill covers it, B falls back to the formula.
  The duel is read from 2026-12-12 (AB_SINCE); arms alternate by the channel's post count today, first arm by date parity. This is a policy duel: report the source mix per arm.
- 2026-12-11: ridge loop killed. RU back on v4q rank 1. Source backfill shipped. Kill-screen at
  ship time: RU 6 covered posts, EN 62 (ρ +0.16).
