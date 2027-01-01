---
id: broadcast_cadence_holdout_v1
status: running
track: T8
hypothesis: The 15m push mostly re-times sessions heavy users would start anyway; later steps (24h, 1w, 2w, 4w) bring back lapsing users
primary_metric: reactions/user/week (15m, 24h); active d7-14 (1w, 2w, 4w)
guardrails: blocks <1%, weekly-reactor % not lower in holdout, >=150 users/arm
unit: user
variants: push:85,holdout:15 (15m, 24h); push:80,holdout:20 (1w, 2w, 4w)
started: 2026-10-30
check_on: 2027-01-18
decided: 
result: unknown
learning: 
code: BROADCAST_CADENCE_HOLDOUT_ENABLED, broadcast_cadence_holdout_v1_<step>
readout: docs/analyst/broadcast-holdout-v1.sql
---

# Experiment: Broadcast cadence holdout + monthly reminder

Created: 2026-10-30  
Status: active  
Owner: engineer / analyst  
Deployed: pending (holdout starts on deploy; monthly reminder waits for `MONTHLY_REMINDER_ENABLED=true`)  
**Check 1: 2026-11-20** (15m / 24h)  
**Check 2: 2026-12-11** (1w / 2w / 4w, monthly reminder)  
SQL: [`docs/analyst/broadcast-holdout-v1.sql`](../docs/analyst/broadcast-holdout-v1.sql)  
Background: [broadcast_channel_viral_pick](2026-09-07-broadcast-channel-viral-pick.md) (H3c, cadence doctrine). Monthly reminder has its own record: [monthly_reminder_v1](2026-10-30-monthly-reminder.md)

## Why

Readout 2026-10-30 (prod, sends Aug 15 → Oct 28): every cadence step is
net-positive on returns vs blocks, but no step was ever held out. 15m is 61% of
push volume and goes to about 1.1k heavy users, so its causal value is unknown.
The founder's monthly reminder for idle users who reacted before was never
deployed. Evidence from the 2026-09-07 blast suggests a first run brings about
+110 returns in 24h, with about 95 still active a month later and about 20 blocks.

## Changes shipped with this note

1. **Targeting:** cadence steps also require a real reaction no earlier than
   `step window + 60 min` ago. `last_active_at` moves without reactions, so
   users with no reaction in 40+ days kept getting pushes (85 blocks/1k).
2. **Pick:** `BROADCAST_CHANNEL_VIRAL_PICK_ENABLED` defaults to false, so HQ is
   the push meme (H3c disable rule: viral like rate is 5–20 pp lower and
   reactions are equal or worse).
3. **Cadence holdout** `broadcast_cadence_holdout_v1_<step>`: users are split by
   `sha256(experiment_id:user_id) % 100 < pct`. A holdout user is selected but
   gets no push. The holdout is 15% for 15m and 24h and 20% for 1w, 2w and 4w.
   48h has no holdout. Each step is randomized independently. The first
   selection is logged in `experiment_assignment`. Kill switch:
   `BROADCAST_CADENCE_HOLDOUT_ENABLED`.
4. **Monthly reminder** `monthly_reminder_v1`: the
   `broadcast_monthly_reminder` flow runs on the 1st of the month at 13:00 MSK.
   It targets users with `user_stats.last_reaction_at` 29–365 days ago who are
   not blocked. Each user gets one HQ meme via `send_meme_broadcast`, with
   `broadcast_id = monthly-reminder-YYYY-MM`. The holdout is 50%
   (`MONTHLY_REMINDER_HOLDOUT_PCT`) and stays on until readout, so the 30-day
   window stays clean. Audience on 2026-10-30: 1,859 users, so about 930 are
   pushed.

## Hypotheses

- **H-15m:** the 15m push mostly re-times sessions heavy users would start
  anyway. In that case the holdout keeps ≥97% of treated reactions/user/week.
- **H-24h, 1w, 2w, 4w:** later steps bring back users who would otherwise lapse
  (treated > holdout on weekly-reactor % and active d7–14).
- **H-monthly:** one monthly HQ meme raises 30d activity of idle users who
  reacted before by ≥3 pp at <2% blocks.

## Decision rules

- **Cut 15m** if, after 3 weeks (2026-11-20), holdout reactions/user/week is at
  least treated − 3%. Apply the same test to 24h, but cut only if
  weekly-reactor % is also not lower in the holdout.
- **1w / 2w / 4w** (2026-12-11): keep a step if treated − holdout active d7–14
  is > 0 and blocks are < 1%. Otherwise drop it.
- **Monthly reminder** (2026-12-11, after the first run's 30d window closes):
  keep it if `react_30d_pct` treated − holdout is ≥ +3 pp and
  `blocked_30d_pct` treated is < 2%. Then set `MONTHLY_REMINDER_HOLDOUT_PCT = 0` in `src/flows/broadcasts/meme.py`.
  Otherwise set `MONTHLY_REMINDER_ENABLED=false`.
- If samples are too small (< 150 users per arm), extend 2 weeks rather than
  decide.

## Notes

- The readout is intent-to-treat by first assignment. Holdout users still
  receive the other steps, which is shared background for both arms.
- Holdout skips are not stored as `user_meme_reaction` rows. Use the
  assignment table for denominators.

## November 22 review

On November 20 the 15-minute and 24-hour holdouts had 85 and 80 people. Apply the registered two-week extension to December 4. At the November 22 check the counts were 87 and 80, so a feasibility decision is needed if the minimum of 150 is still out of reach. The late-step checkpoint remains December 11. The one-week content mixture changed November 21 at 21:31 UTC. [November 22 evidence](../docs/analyst/readouts/2026-11-22-experiment-check.md).

## December 10 readout (15m / 24h; prod, ITT since 2026-10-30)

| step | arm | n | organic reactions/wk median (mean) | pre-30d reactions median | weekly reactor | active d7-14 | blocked |
|---|---|---|---|---|---|---|---|
| 15m | holdout | 111 | 10.6 (96) | 50 | 50.5% | 54.4% | 3.6% |
| 15m | push | 618 | 22.6 (171) | 54 | 48.2% | 55.3% | 3.9% |
| 24h | holdout | 114 | 12.9 (134) | 47 | 50.9% | 56.0% | 3.5% |
| 24h | push | 604 | 17.3 (155) | 73 | 47.8% | 56.8% | 2.5% |

The holdouts are still below 150 users, but the 15m gap is large: treatment
reactions are about 2x holdout, and the pre-period is balanced. That rejects
H-15m, so the 15m step stays. The 24h result points the same way, but the
pre-period is imbalanced (47 vs 73), so it carries little weight. Retention
(weekly reactor, d7-14) is flat for both steps. The 15m step adds volume, not
retention.

Side effect: the 15m step chains, because every reacted push re-arms it. This
reached up to 20 pushes/day and drew a community complaint. Fixed by the cap in
[push_cap_v1](2026-12-10-push-cap.md).

Late steps, preliminary for the 2026-12-11 check: 1w active d7-14 is 36.7% push
vs 30.6% holdout, with blocks of 2.26% vs 0. For 2w it is 15.7% vs 15.6% (blocks
2.14%), and for 4w 11.8% vs 14.9% (blocks 1.26%). Under the frozen rule
(blocks < 1%) all three steps would be dropped.

## December 11 decision

- **15m, 24h:** kept; holdout ended in effect. The 15m push is now capped by
  [push_cap_v1](2026-12-10-push-cap.md).
- **2w, 4w:** removed (flows and schedules deleted). There is no retention
  upside: active d7-14 is +0.1 pp for 2w and -3.1 pp for 4w. Blocks are 2.1%
  and 1.3%, against a 1% bar.
- **1w:** extended to 2026-12-25. Per the frozen rule, a holdout below 150
  (here 127) means extending rather than deciding. The step shows +6.1 pp
  active d7-14 but 2.3% blocks, and it hosts dormant_push_exploration_v1. On
  2026-12-25, drop it unless blocks fall below 1%, or decide it explicitly on
  the trade-off.

## December 23 decision

- **1w: kept, by the owner, on the trade-off.** The push adds +0.27 active days in 7 days [0.03, 0.51]
  and +3.6 pp blocks in 28 days [1.6, 6.0] (350 / 109 people). The block bar of 1% is missed; the
  owner accepts the price. Evidence:
  [touchpoints research](../docs/analyst/research/2026-12-23-touchpoints/README.md).
- **2w: back for people with 100+ taps only**, as [a new test](2026-12-24-push-2w-heavy-users.md).
- **The holdouts stay in the code for now.** Removing the 15m and 24h ones would add people to
  push_cap_v1 (readout 2027-01-07), removing the 1w one would change who enters
  dormant_push_exploration_v1 (enrollment ends 2027-01-17). On 2027-01-18 delete `15m`,
  `24h` and `1w` from `CADENCE_HOLDOUT_PCT` and close this record. Leave
  `BROADCAST_CADENCE_HOLDOUT_ENABLED` on: it also holds the 2w control group. Every
  step has a decision, nothing else is left to learn here.
