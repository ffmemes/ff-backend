# H. Blocks, pushes and user lifecycle (2026-12-23)

Segment `user` only (23,568 users). "Return" = at least one meme tap. Intervals are 95%.
**Causal** = randomised holdout. Everything else is **description** and does not prove cause.

## Short answer

| Question | Answer |
|---|---|
| Do frequent pushes (15 min, 24 h) cause blocks? | Cannot tell; no sign of it |
| Do late pushes to lapsed users cause blocks? | Yes: monthly reminder +2.6 pp, steps 1w/2w/4w +2.4 pp (within 28 days) |
| Do pushes bring people back? | 15m/24h: sooner, not more (no change at 7 or 28 days). 1w and monthly: yes |
| Is a 30% better push pattern possible? | Not for the bot as a whole. Yes for one small group (former heavy users) |
| Where are the blocks? | At first contact: 26% of signups block within 1 hour, before any push |

## 1. How blocks are recorded

| Source of `blocked_bot_at` | How to recognise it | Meaning |
|---|---|---|
| `my_chat_member` update (`handlers/block.py`) | whole seconds (Telegram date) | real moment of the block |
| `Forbidden` on our send (`senders/meme.py`, `broadcasts/service.py`) | has microseconds | only the moment we found out |
| Old `type='blocked_bot'`, no date | `blocked_bot_at` is null | date unknown |

Real timing exists for about 95% of blocks since May 2026. `/start` and unblock clear the field, so these are "still blocked" counts.
All causal block numbers use real events only, so pushed and holdout users are observed equally.

## 2. Blocks (description)

| Month | Real-time blocks | Found at send |
|---|---|---|
| 2026-05 | 139 | 7 |
| 2026-06 | 133 | 3 |
| 2026-07 | 106 | 5 |
| 2026-08 | 124 | 3 |
| 2026-09 | 324 | 1,562 (the 09-07 blast to dormant users) |
| 2026-10 | 125 | 3 |
| 2026-11 | 104 | 5 |
| 2026-12 (23 days) | 79 | 2 |

December 2025 to mid-April 2026: blocks have no date (about 1,970 legacy rows).

Signups of the last 12 months that are blocked today: **48.1% [46.0-50.2], n=2,149**.

| Signups since May 2026 (n=913, 28 days old) | Blocked |
|---|---|
| within 1 hour | 26.3% [23.5-29.2] |
| within 24 hours | 30.1% |
| within 7 days | 35.7% |
| within 28 days | 38.8% |

| Cohort (signups since 2025-12) | Blocked |
|---|---|
| never tapped | 52.7% [49-56] (455/863) |
| 1-5 taps | 60.6% (266/439) |
| 6-29 | 48.6% (202/416) |
| 30-499 | 27.7% (97/350) |
| 500+ | 16.0% [10-26] (13/81) |
| language en / ru / other | 35% / 46% / **70% [66-74]** (297/424) |
| channel: share / tg channel / organic / vc.ru / inline | 45% / 46% / 51% / 63% / 75% (small n for the last two) |

Anatomy of real blocks:

| | Since May (n=1,134) | Since 10-30 (n=192) |
|---|---|---|
| within 1 h of signup | 22% | 18% |
| never tapped | 34% | 28% |
| in a session (tap in last 30 min) | 14% | 12% |
| within 1 h after a push | n/a (no push label) | 15% [10-20] |
| within 24 h after a push | n/a | 27% [21-34] |
| last meme before block was a push | n/a | 73% |

The 73% is expected: for an idle user the last message is always a push.
Since May about a third of blockers had been silent more than 180 days.

## 3. Causal effect of pushes (intention to treat)

Each step is randomised on its own; a holdout user still gets the other steps. Pre-period activity is roughly balanced; in 1w the holdout was *more* active before (median 56 vs 29 taps), which works against the push.

| Step | n push / hold | Return 24 h | Return 7 d | Return 28 d (n smaller) | Block 28 d |
|---|---|---|---|---|---|
| 15m | 479 / 89 | **+11.9 [+1, +21]** | +0.9 [-10, +13] | -0.8 [-11, +12] (325/64) | -1.0 [-9, +3] |
| 24h | 457 / 97 | **+19.4 [+11, +26]** | +4.8 [-6, +16] | +1.1 [-10, +15] (325/58) | -3.3 [-12, +1] |
| 1w | 375 / 113 | **+11.4 [+5, +16]** | **+11.5 [+2, +19]** (28.0 vs 16.5%) | +7.9 [-5, +20] (52.6 vs 44.7) | +2.8 [-2, +6] (7/249 vs 0/76) |
| 2w (removed) | 295 / 59 | **+10.2** | **+11.9 [+1, +19]** | +0.8 [-15, +15] | +2.6 [-5, +6] |
| 4w (removed) | 270 / 62 | **+11.1** | **+10.6 [+1, +17]** | +11.1 [-6, +23] | +1.2 [-9, +4] |
| monthly (off) | 972 / 937 | **+4.8 [+3, +6]** | **+6.2 [+5, +8]** | **+6.6 [+4, +9]** (9.4 vs 2.8%) | **+2.6 [+1.5, +4.0]** |

All numbers are percentage points. Pooled, clustered by user:

| Pool | Return 7 d | Return 28 d | Active day 7-14 | Block 28 d |
|---|---|---|---|---|
| 15m+24h (543 users) | +2.9 [-5, +11] | +0.1 [-8, +9] | +1.1 [-7, +9] | -2.1 [-7, +2] |
| 1w+2w+4w (585 users) | **+11.3 [+6, +16]** | +6.5 [-2, +15] | +2.6 [-3, +8] | **+2.4 [+1.0, +4.0]** |

Organic and push returns:
- 15m **replaces** organic returns: organic within 7 days 14% vs 32% (-18 [-29, -8]).
- 24h does not (13% vs 14%).
- Push cap (12 days, only 19 holdout users): capped users return on their own more (org 7 d 67% vs 20%), total return cannot be told (-9 [-20, +15]); no blocks in either arm.
- The 12-10 readout said 15m doubles reactions (medians). On means I see no difference at 7 or 28 days (very wide intervals). Treat "doubles" as unproven.

By lifecycle stage at first assignment (small cells):

| Stage | Result |
|---|---|
| new (<7 d) | holdout 10-12 users: cannot tell |
| regular (8+ active days of 28) | no return effect at 7-28 d; 0 blocks in 28 d in 115 pushed |
| fading (1 active day of 28) | 24 h return +7 to +21; 7 d effect cannot be told |
| 1w, 3+ active days before (post-hoc) | 7 d +17.7 [+3, +31]; 28 d +16.5 [+1, +33]; block +3.3 [-5, +8] |
| 1w, 1-2 active days (post-hoc) | 7 d +11 [+1, +17]; 28 d +5 [-14, +20] |

## 4. Lifecycle

Chance of at least one tap in the next 28 days (20 snapshots from June 2025, description, pushes were running):

| Days since last tap | Return | Users | 1 active day ever | 30+ active days ever |
|---|---|---|---|---|
| 1 | 92.5% | 898 | 46% | 97% |
| 2-3 | 78.7% | 1,092 | 26% | 91% |
| 4-7 | 57.2% | 1,299 | 12% | 78% |
| 8-14 | 40.0% | 1,612 | 7% | 60% |
| 15-28 | 28.4% | 2,259 | 6% | 47% |
| **29-56** | **11.7%** (big step down) | 3,796 | 1.4% | 23% |
| 57-90 | 7.0% | 3,848 | 1.5% | 14% |
| 91-180 | 4.4% | 4,316 | 0.7% | 9% |
| 181-365 | 2.1% | 6,424 | 0.5% | 5% |
| >365 | **0.7%** | 8,177 | 0.3% | 2.3% |

Since 09-13 (after the blast) the curve is the same. Never tapped: 1.5% in weeks 2-4, 0.3% or less after 28 days.

### Proposed boundaries

| State | Rule | Return in 28 d | Users today |
|---|---|---|---|
| new | signed up in last 7 days | 24% [20-27] | 10 |
| active | tap in last 28 days | 59% [57-61] | 388 |
| dormant | last tap 29-365 days ago, except the silent rule | 6.2% [5.9-6.5] | 1,375 |
| churned: blocked | blocked | ~0 | 13,083 |
| churned: never tapped | no tap, signup >28 days | 0.1% | 3,416 |
| churned: silent | last tap >365 days, or >180 days and under 30 taps ever | 0.7% [0.7-0.8] | 5,296 |

Note: the silent rule rests on behaviour with almost no pushes to these people. A push can wake some 181-365 day users (monthly: 5.2% vs 1.8%) at 3.8% blocks.

Median monthly flows (11 months, September 2026 excluded):

| From → to | Users |
|---|---|
| active → dormant | 210 |
| dormant → churned silent | 134 |
| dormant → active | 77 |
| signup → blocked | 51 |
| signup → active | 50 |
| active → blocked | 36 |
| churned silent → active | 26 |

Existing code has no such states (`UserType` is a role, `v_*` views have no lifecycle). Cheapest form: a view over `"user"` + `user_stats` (`sql/H-7-view.sql`, checked read-only, matches the table above within a few users). No new column, no scan of the big table. It uses `last_reaction_at` and `nlikes+ndislikes`, which the stats job already keeps.

## 5. Ignored pushes and hour (description)

| Pushes ignored since last tap | Tap on the next push within 24 h | Real block within 24 h of it | Pushes |
|---|---|---|---|
| 0 | 56.2% [51-61] | 0.5% | 41,892 |
| 1 | 38.7% | 0.4% | 8,459 |
| 2 | 24.7% | 0.5% | 4,526 |
| 3 | 16.3% | 0.3% | 1,899 |
| 4 | 10.0% | 0.7% [0.3-1.2] | 1,149 |
| 5+ | 7.5% [6-9] | 0.6% | 1,285 |

Ignoring makes the next tap less likely. It does not clearly make a block more likely.
Block risk per push goes with how long the person has been away: 0.2% (15m, 24h), 0.3% (1w), 0.7% (2-4w), 1.5% (29+ days).

Hour. A 24 h push sent 6-12 h away from the usual hour is opened slower (1 h: 11.7% vs 19.6%) but equally often within 24 h (47% vs 45%). At 48h and 1w the 24 h rate is also flat. In the monthly reminder ITT the effect looked larger when 13:00 MSK was close to the habit (28 d: +9.8 [+4, +16] vs +0.9 [-7, +9]), but the intervals overlap: cannot tell.

## 6. Push policies

| Stage | Policy | Effect on return | Effect on blocks | Verdict |
|---|---|---|---|---|
| new | no push before first tap (today) | baseline | no push involved in first-hour blocks | keep |
| new | one push at 24 h to never-tapped, not blocked | unknown (about 5 such users a week, base 1.5-5%) | unknown | cannot be tested |
| active 0-7 d | keep 15m/24h/48h with cap (today) | baseline | baseline | keep |
| active 0-7 d | drop 15m and 24h | 7 d -2.9 [-11, +5]; 24 h return clearly lower | +2.1 [-2, +7] pooled (no gain) | no |
| active 0-7 d | send at usual hour | 24 h open rate flat across distance: about 0 | unknown | no |
| active 7 d | keep 1w (today) | 7 d +11.5 [+2, +19] | +2.8 [-2, +6] | keep |
| active 7 d | drop 1w | loses the above | -2.8 [-6, +2], about 5 blocks a month | no |
| dormant | nothing (today) | 0 | 0 | baseline |
| dormant | monthly to **all** 29-365 d | 28 d +6.6 [+4, +9] | +2.6 [+1.5, +4.0] | rejected on 12-11 |
| dormant | monthly to **300+ taps** only (post-hoc) | 28 d 16.1 vs 5.6%: **+10.5 [+6, +16]**; active day 7-14 +3.7 [+0.3, +7] | +1.3 [-0.2, +3.3] | best candidate |
| churned | nothing | 0 | 0 | keep; no more blasts |

09-07 blast, users silent over a year (no holdout): 2% tapped within 24 h, 2.2-2.5% were blocked within 7 days (includes old blocks found at send).

## 7. Is 30% reachable?

- **Return, whole bot: no.** The frequent pushes have no 7 or 28 day effect to enlarge. Hour and frequency changes have nothing measurable behind them.
- **Blocks, whole bot: no.** Today's pushes explain roughly 5 blocks a month out of about 100 (1w: about 42 new people a week × 2.8 pp; interval from 0 to about 10). 15m/24h add at most a few more. Even no pushes at all would not surely give -30%.
- **One group: yes.** Former heavy users in the monthly reminder: +190% relative to holdout. It is small and mostly a one-time visit: 323 eligible today at 29-180 days, 582 at 29-365. Expect about 60 returns per send to all 582 [33-90], about 8 blocks [0-19], and about 20 still active in week two [2-40]. Repeat sends will likely give less (not measured).
- **Power.** With 150 per arm only about 15-16 pp can be seen (a 30% change on a 50% base). With 290 per arm and a 6% base, about 7 pp: the reminder test is readable after 28 days. Signups (21 a week): cutting first-hour blocks from 26% to 18% needs about 420 per arm, about 40 weeks.

## 8. Actions, ranked

1. **Monthly reminder v2 for former heavy users.** Policy: `nlikes+ndislikes > 300`, last tap 29-365 days, one HQ meme on the 1st, 50% holdout, new experiment id. Change: one condition in `get_monthly_reminder_user_ids`, new id, flag on. Keep rule: 28 d return +5 pp or more and blocks under 2%. Read 28 days after the first send. It reopens a killed experiment on a post-hoc group: Dan's decision.
2. **Keep the 1w push; decide it on the trade, not the old "<1% blocks" rule** (due 12-25). Per 100 pushed: about 11 more back within 7 days, about 3 more blocks (uncertain).
3. **Stop tuning 15m/24h/48h, hour and streaks.** No new test can see the effect. Keep the cap until its 01-07 readout. Send nothing to churned.
4. **To cut blocks, work on the first hour, not pushes.** Track "blocked within 1 h of signup" (26%; other languages 70% blocked overall). Ship clear improvements on judgement; an A/B test takes most of a year.

Also cheap: add `v_user_lifecycle` so reports split by state.

## Not checked

- 48h has no holdout. New users' holdout cells are too small.
- Messages that are not memes (text broadcasts, rewards, reports) are not logged per user, so they could precede some blocks.
- Deleted Telegram accounts may send no event.
- Effect of a second and later monthly send.
- Block dates before April 2026.

Files: `sql/H-common.py`, `H-pull.py`, `H-1-blocks.py`, `H-1b-days.py`, `H-2-holdout.py`, `H-3-pooled.py`, `H-4-lifecycle.py`, `H-5-push.py`, `H-6-extra.py`, `H-7-view.sql`, `H-8.py`; `H-charts.json`; `data_H/` (has user ids, do not copy). Run order: pull, 2, 1, 1b, 3, 4, 5, 6, 8.
