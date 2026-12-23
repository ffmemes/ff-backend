# C. The 24 hours after a visit: what brings a person back tomorrow (2026-12-23)

Segment `user`. Days are Moscow days. Intervals are 95%, clustered by user.
Each claim is marked **causal** (randomised holdout), **description** (no control) or **natural experiment**.
Window: user-days 10-26 to 12-22 (5,596 user-days, next-day return 56.8%; the brief has 5,513, the difference is mostly the comeback group, 337 vs 309).

## Short answer

- **There is no 10x in pushes.** The generous ceiling is about **+30 DAU on today's 97 (1.3x)**. A realistic gain is +0 to +10.
- Most non-returners were **not** forgotten: 76% got a push on the next day and did not come.
- The 24h push clearly raises next-day return (**causal**). Whether it adds active days per week or only moves them: **cannot tell**.
- The 1w push is the only step that clearly adds an active day. Its drop-or-keep date is 12-25.
- The 15m push shows no effect on next-day return or active days (**causal**).
- Night pushes, the after-the-tap session and the push picker show no big problem.

## 1. What did non-returners get? (description)

2,420 user-days (602 people) had no tap on the next day. Messages between the last tap and the end of the next day:

| what arrived | signup | new 1-6 | comeback | rare | mid | power | all |
|---|---|---|---|---|---|---|---|
| 15m + 24h | 26 | 13 | 172 | 217 | 581 | 374 | 1,383 (57%) |
| 15m only | 22 | 11 | 48 | 64 | 157 | 186 | 488 (20%) |
| 24h only | 5 | 10 | 33 | 58 | 158 | 136 | 400 (17%) |
| nothing at all | 14 | 0 | 14 | 20 | 29 | 53 | 130 (5%) |
| other mixes | 0 | 0 | 1 | 2 | 7 | 9 | 19 (1%) |

Two or more pushes **on the next day itself**: 3 user-days. So there is no pile-up.

**Nothing on the next day: 572 user-days = 23.6% [19.8-27.8].**

| why | user-days | share | what it is |
|---|---|---|---|
| in the 24h holdout | 394 | 69% | randomised, on purpose |
| 24h push fell after midnight (day +2) | 87 | 15% | last tap late in the evening, hourly job adds up to 60 min |
| due, not sent | 56 | 10% | failed or skipped, cause not found (35 people) |
| blocked before the push was due | 35 | 6% | 22 of them signup day |
| push cap | 0 | 0% | |

Delivery reliability (all eligible moments, holdout, cap and blocked removed): 15m missed 1.6% [1.1-2.3] of 9,528, 24h 2.6% [1.7-3.8] of 2,606, 48h 3.5% of 1,675, 1w 3.7% of 511. Misses are a bit higher for people with over 20k taps (1w: 10%). The HQ picker takes 0.7-0.8 s, so it is not a timeout from a slow query.

Messages that are not memes (popups, rewards, reports) are not in this count.

## 2. The chat after a visit

- A 15m push is sent as a new message. 73% are tapped within 24h, **22.7% are never tapped** and stay as the last unread message (n=9,238).
- No push sets `disable_notification` (the only use in `src/` is `src/storage/source_voting.py:808`, and `src/tgbot/bot.py:9` sets no defaults). So by Telegram rules each push is one more unread, with sound, unless the person muted the chat. Mute state is not visible to us.
- **Does the unopened 15m push hurt the 24h push? Cannot tell.** Among 24h recipients, those in the 15m arm tapped the 24h push less (42.7% vs 54.5% within 24h, -11.8 [-19,-3]). This is **not causal**: the 15m push removes the eager people from the 24h group before the 24h push is sent. The 24h effect on next-day return exists with the 15m push (+14.6 [+9,+21]) and without it (+17.9 [-3,+46], only 10 holdout users).

### Night pushes (0-8h Moscow)

2,597 of 16,289 pushes (15.9%) since 10-31.

| description | night | day |
|---|---|---|
| tapped within 15 min | 7.0% | 12.0% |
| tapped within 24h | 53.6% | 53.5% |
| active next Moscow day | 50.5% | 49.8% |
| real block within 24h | 6 of 2,597 (0.2%) | 55 of 13,692 (0.4%) |

**Causal**, 24h push against holdout: next-day return +13.5 [+1,+29] when due at night, +16.7 [+11,+22] by day. Nothing to fix here. Moscow night is not every user's night.

## 3. Randomised arms: new day or moved day? (causal)

First assignment per user, adjusted for active days in the 28 days before. "Next day" for 1w, 2w, 4w means the day the push lands.

| step | people push/hold | next day, pp | active days in next 7 | active days per week, whole window |
|---|---|---|---|---|
| 15m | 473/86 | +0.3 [-9,+10] | -0.09 [-0.44,+0.25] | -0.06 [-0.31,+0.18] |
| 24h | 452/95 | **+18.0 [+13,+23]** | +0.28 [-0.02,+0.57] | -0.02 [-0.22,+0.18] |
| 1w | 372/112 | **+13.6 [+10,+17]** | **+0.37 [+0.14,+0.59]** | **+0.22 [+0.03,+0.41]** |
| 2w (removed) | 293/59 | +8.5 [+3,+13] | +0.29 [+0.09,+0.48] | +0.06 [-0.12,+0.22] |
| 4w (removed) | 269/61 | +9.0 [+6,+13] | +0.24 [+0.08,+0.39] | +0.09 [-0.09,+0.24] |

### By group (next day in pp / active days in next 7)

| group | 15m | 24h | 1w |
|---|---|---|---|
| rare | too few | +29 [+16,+43] / +0.54 [-0.31,+1.29] | +14 [+6,+21] / +0.40 [+0.14,+0.68] |
| mid | +1 [-24,+26] / -0.20 [-1.3,+0.8] | +17 [-6,+33] / +0.15 [-1.0,+1.4] | +20 [+11,+29] / +0.33 [-0.3,+0.9] |
| power | -2 [-28,+28] / -0.44 [-1.4,+0.6] | +29 [+5,+50] / +0.24 [-0.7,+1.2] | +20 [+4,+37] / +0.85 [-0.4,+2.0] |
| comeback | +4 [-9,+16] / +0.13 [-0.25,+0.50] | +13 [+9,+18] / +0.24 [-0.09,+0.55] | +7 [+3,+11] / +0.16 [+0.05,+0.28] |
| new | -19 [-52,+11] / -0.6 [-1.9,+0.6] | +8 [+1,+18] / +0.23 [-0.7,+1.0] | +7 [-4,+19] / +0.22 [-0.2,+0.7] |

The group cells are small. One exploratory hit: 15m for rare users, on repeated moments, +0.70 [+0.24,+1.15] active days in 7 (30 holdout users, one cut of about 50). Do not act on it.

### The 24h step in detail

| test | result |
|---|---|
| every eligibility moment of both arms (3,127 moments, 565 users): next day | +14.6 [+9,+21], adjusted |
| same, active days in next 7 (windows overlap) | +0.42 [+0.07,+0.81] |
| extra active days per moment, day +1 (equal weight per user) | **+0.115 [+0.086,+0.145]** |
| days +2 to +3 | +0.03 [-0.05,+0.11] |
| days +4 to +7 | -0.02 [-0.15,+0.11] |
| days +8 to +14 | -0.10 [-0.33,+0.11] |
| days +1 to +14 | +0.03 [-0.37,+0.42] |
| all user-days 10-31 on, next-day return by 24h arm | +5.4 pp [-2,+13] |
| per user, 460 users active before 10-31, active days per week (base 1.26) | +0.12 [-0.14,+0.37] |

Reading: 62% of user-days reach a 24h push that lands on the next day. So the step is probably worth 5-10 pp of next-day return. In days 2-7 there is no visible give-back. But the 14-day total and the per-week number cannot separate "+10% active days" from "zero". **Verdict: cannot tell; not proven to be only a shift.**

More weeks of holdout will not settle it: the arm is fixed per person, only about 80 people are in holdout, and the difference between people is the noise.

The 15m push: it gets tapped, but it does not move the next day or the week. It moves visits earlier.

Push cap (43 uncapped people, 19 with outcomes at first assignment): active days/week -0.4 [-1.5,+0.7]. Power users' next-day return looks lower with the cap (-30 [-52,-1], 9 uncapped people). Too small; read it on 01-07 as planned.

## 4. After the tap (description)

Pushes tapped within 15 minutes since 11-09: 1,510 (217 people).

| push | sessions | taps, median | stop at the pushed meme |
|---|---|---|---|
| 15m | 1,234 | 12 | 11.3% [9-14] |
| 24h | 165 | 7 | 21.8% [15-30] |
| 48h | 63 | 5 | 27.0% [17-38] |
| 1w | 19 | 8 | 31.6% [11-53] |
| all | 1,510 | 11 | 13.8% [11-17] |

Dead pushes are not a special problem: 1-tap visits are 15.8% [12-20] when the visit starts from a push and 12.4% [11-14] in other visits of the same people.

| depends on | dead share | same person compared |
|---|---|---|
| pushed meme video vs picture (56 videos) | 14.3 vs 13.7 | +3.9 [-5,+14] |
| pushed meme liked vs skipped | 15.8 vs 10.7 | +7.3 [-0.6,+16] for liked |
| source never seen / liked before / only skipped | 22 / 13 / 12 | cannot tell |
| same source as the previous push (48h) | 20 vs 13 | +3.9 [-5,+14] |
| **first feed meme after it is a video** vs picture (152 vs 1,345) | **20.4 vs 12.8** | **+9.7 [+0.1,+20]** |

The video hint fits the known "video gets fewer likes", but it is one of about ten cuts and touches about 2 visits a week. Not worth a change on its own.

### HQ picker for short history (description)

| taps before the push | HQ pushes | people | opened in 24h | liked if opened | same people's feed like rate |
|---|---|---|---|---|---|
| under 30 | 527 | 329 | 4.7% | 36% [15-58] | 29% |
| 30-299 | 958 | 398 | 15.7% | 57% | 51% |
| 300-2,999 | 1,984 | 335 | 34.2% | 64% | 56% |
| 3,000+ | 9,161 | 298 | 68.5% | 56% | 49% |

The picker is no worse than the feed for newcomers. Their problem is that 95% do not open it.

## 5. The gaps: nothing between 48h and 7 days, nothing after 1w

Weekly entries (entries 10-05 to 12-22) and return with no push in the window:

| state | entries per week | returns | rare | mid | power | comeback |
|---|---|---|---|---|---|---|
| silent 3 days, returns on days 4-6 | 143 (735 people in 11 weeks) | 23.2% [20-26] | 12.6 | 30.1 | 57.1 | 5.1 |
| silent 7 days, returns on days 9-28 (after the 1w push) | 94 | 33.9% [30-37] | 34.9 | 47.8 | 53.6 | 19.6 |
| silent 14 days, returns on days 15-28 | 72 | 19.9% [17-23] | 18.0 | 37.3 | - | 11.7 |

Daily return by day since the last active day: day 3 21.5% (48h push), days 4-6 9.3 / 9.6 / 5.9%, day 7 **15.0%** (1w push), day 8 7.0%.

What the other steps teach:
- A push in a gap gives about +8 to +14 pp on its landing day, little after that (1w: most of the +0.37 days in 7 is the landing day and the days after it add +0.1 to +0.2).
- 2w and 4w gave the same kind of one-off visit. Their week-long gain did not show per week (+0.06, +0.09, cannot tell). Blocks (this morning, report H): 1w +2.8 [-2,+6], 2w +2.6 [-5,+6], 4w +1.2 [-9,+4].
- No 3-6 day step ever existed (checked pushes since 2026-08), so there is no natural experiment. The effect of a day-4 push is a guess until tested.

## 6. Ceiling

DAU 96.5 (10-26 to 12-22). Where DAU comes from: 57% were active yesterday, 17% two days ago, 11% 3-6 days ago, 11% longer ago, 2% new.

"Best plausible" = extra active days per moment **on top of today**, set at or above the best randomised value we have seen for that kind of slot.

| slot | moments/week | best extra per moment | extra active days/week | basis |
|---|---|---|---|---|
| 15m | 1,659 (overlap within a day) | +5 pp next-day return, over all user-days | 34 | upper end of -0.7 [-6,+5] |
| 24h | 411 | +0.13 (from 0.115 to 0.25) | 53 | 1 in 4 silent people brought in |
| 48h | 226 | +0.10 | 23 | no holdout, guess |
| day 4 (new) | 119 | +0.12 | 14 | like 1w on its landing day |
| 1w | 89 | +0.16 (from 0.29 to 0.45) | 14 | upper part of [0.07-0.51] |
| monthly, dormant 1,375 people | 15 visits | - | 15 | +4.8 pp, report H |
| total | | | **153 per week = +22 DAU** | 153 / 7 |
| with follow-on days (x1.7 on 24h, 48h, day 4) | | | 216 per week = **+31 DAU** | |

**Ceiling: about +30 DAU (97 to about 128, 1.3x).** This assumes every slot improves a lot, nothing moves a visit, and no extra blocks.

Why 10x (965 DAU) is impossible: only **385** not-blocked people tapped in the last 28 days. All of them every single day is 4x. 2,354 tapped in the last year, but the dormant ones return at about 6% a month.

## Found in the code

`experiments/2026-10-30-broadcast-cadence-holdout.md` says on 12-11 "15m, 24h: kept; holdout ended in effect". The code still withholds both: `src/flows/broadcasts/meme.py:23` (`CADENCE_HOLDOUT_PCT`) and `:68-70`, with `BROADCAST_CADENCE_HOLDOUT_ENABLED=True` (`src/config.py:73`). Since 12-12 no 15m or 24h push went to a holdout user. **83 of 242** eligible people had at least one withheld: 41 on 15m (205 moments a week), 45 on 24h (54 a week). The wording is open to two readings, so ask Dan which he meant.

## Proposals

### 1. Keep the 1w push (decision due 12-25) and drop its 20% holdout
- Who: 89 spells of 7 silent days a week, about 71 pushed today.
- Stake: 89 x 0.29 active days = 26 a week = **+3.7 DAU [0.9-6.5]** against no 1w push; dropping the holdout adds about +0.7 of that. Next-day return: 0 (it lands after a silent week).
- Risk: blocks +2.8 pp [-2,+6] of pushed people in 28 days, about 1 extra block a week. The frozen rule says drop at 1% or more, so this is Dan's trade-off.
- The per-week estimate on all pre-active users is weaker (+0.07 [-0.10,+0.24]).
- Change: remove `"1w"` from the dict. Do not turn the flag off: it also stops the other holdouts and enrolment in the content test.

### 2. End the 15m and 24h holdout
- Who: 83 people, 54 24h moments and 205 15m moments a week.
- 24h: 54 x 0.115 = 6 more next-day returns a week, on about 676 user-days = **+0.9 pp next-day return [0 to +1.2]**, **+0.9 DAU at most** (if not a shift). 15m: about 0.
- Risk: we lose the control group (it cannot settle the shift question anyway). Under 1 block a week.
- Measure: cannot be seen at our traffic. Decide on the evidence above.

### 3. Test one push on day 4 of silence, 50/50 by user
- Who: 143 entries a week (mid 52, rare 33, comeback 27, power 20).
- Expected: next-day return **0** (it follows silent days). DAU: 143 x 0.12 [0 to 0.2] = 17 active days a week = **+2.5 DAU [0 to +4]** at full rollout.
- Risk: blocks about 0.3% per push (up to 1 a week), more unread messages, and some visits only moved from day 7.
- Measure: active days on days 4-10 after entry, clustered by user. About 350 people per arm gives 9 pp on a 23% base: **about 10 weeks**. It is a new message, so it needs Dan's approval.

Not proposed: changing push hour, night rules, the HQ picker or the 15m push. No evidence of a gain.

## Not checked

- Cause of the 56 missed 24h pushes (worker logs not read).
- Effect of 48h: no holdout.
- Mute state, notification delivery, local time of users.
- Non-meme messages and their effect on the chat.
- Block effect by arm in this run (taken from report H).
- Per-arm balance on things other than prior activity.

## Scripts

All in `sql/`: `C-common.py`, `C-0-check.py`, `C-1-gotwhat.py` (Q1), `C-2-delivery.py`, `C-3-hqtime.py`, `C-4-itt.py` (Q3), `C-5-shift.py`, `C-6-ndr-all.py`, `C-7-chat-night.py` (Q2), `C-8-meta.py`, `C-9-gap.py` (Q5), `C-10-history.py`, `C-11-after-tap.py` (Q4), `C-12-ceiling.py` (Q6), `C-13-holdout-live.py`. Outputs `C-*.txt`. Run `C-1` before `C-2`; `C-8` before `C-11`. `data/C-*.pkl` hold user ids.
