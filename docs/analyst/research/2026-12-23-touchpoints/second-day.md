# D. The second day of a newcomer

2026-12-23. Segment `user`. Production data, read-only. "Tap" = like or next. Days are Moscow calendar days; day 0 = signup day. Intervals are 95%. Each claim is marked **causal** (randomised), **natural experiment** or **description**.

## Verdict

**ISSUES**, but small. There is no 10x lever on the second day.

- "16.5% on day 0 against 47% on days 1-6" is not a drop to repair. 47% is measured on people who had already come back. The same people, followed one step at a time, give 49.5% on day 2 after day 1. The sorting happens once, at day 1.
- Pushes already reach the good newcomers, on time.
- A second try for people who never tapped gave nothing in the natural experiment we have.
- One defect: half of first pushes are picked without the person's likes (section 4). Fixing it will not move NDR in a way we can measure.

## 1. Survival (description)

Signups 2025-01 to now: 4,948. Tapped on day 0: 2,739. Another 181 first tapped on a later day and are left out. Active on day k = any tap that Moscow day.

| group | n | day 1 | day 2 | day 3 | day 7 | day 14 | day 28 | any of days 1-7 | never again* | blocked today |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 2,739 | 22.7 | 19.5 | 14.3 | 10.0 | 6.4 | 5.2 | 36.8 | 54.8 | 49 |
| 1-4 taps day 0 | 832 | 10.8 | 10.2 | 5.3 | 4.8 | 2.5 | 2.2 | 20.8 | 72.3 | 57 |
| 5-9 | 577 | 14.2 | 16.3 | 8.3 | 6.1 | 3.8 | 3.7 | 27.8 | 63.6 | 52 |
| 10-19 | 573 | 23.6 | 19.4 | 14.7 | 11.0 | 4.6 | 6.0 | 38.5 | 51.9 | 49 |
| 20-49 | 437 | 32.7 | 26.6 | 20.9 | 14.3 | 10.0 | 6.1 | 51.3 | 38.5 | 42 |
| 50+ | 320 | 53.4 | 40.0 | 38.8 | 23.0 | 19.9 | 13.2 | 71.6 | 21.5 | 32 |
| ru app | 1,713 | 26.6 | 22.3 | 17.0 | 12.2 | 7.5 | 5.9 | 41.8 | 50.0 | 46 |
| en | 666 | 19.7 | 18.8 | 11.9 | 8.2 | 5.4 | 5.5 | 35.3 | 54.2 | 46 |
| uz | 183 | 2.2 | 1.1 | 0.0 | 0.0 | 0.0 | 0.6 | 3.4 | 95.0 | 78 |
| friend's link | 282 | 29.8 | 25.6 | 19.6 | 16.4 | 8.2 | 7.2 | 49.1 | 42.2 | 48 |
| channel | 171 | 27.5 | 26.3 | 15.8 | 10.0 | 11.2 | 6.0 | 42.3 | 48.8 | 42 |
| organic | 2,059 | 21.8 | 18.5 | 13.8 | 9.4 | 6.1 | 5.0 | 35.6 | 55.8 | 49 |

\* never tapped on any later day, among those with 28+ days of follow-up.

Since 2026-08-09 (n=246): day 1 19.6 [15-25], day 7 9.8, day 28 3.4. Since 10-31 (n=69): day 1 15.9 [9-26].

The step chain (same data):

| condition | next day |
|---|---|
| tapped on day 0 | 22.7% [21.2-24.3] (620/2727) |
| and tapped on day 1 | 49.5% [45.6-53.4] (307/620) on day 2 |
| and on days 1 and 2 | 52.4% [46.9-58.0] (161/307) on day 3 |
| any user-day on days 1-6 | 48.5% (1169/2410) |

### Where is the largest loss of people who liked it?

Signups 2025-11-25 to 2026-11-24, per month:

| day-0 depth | tapped | no day 1 | never again |
|---|---|---|---|
| 1-4 | 30.9 | 28.4 | 24.0 |
| 5-9 | 24.0 | 20.8 | 16.5 |
| 10-19 | 20.3 | 16.4 | 11.2 |
| 20-49 | 14.3 | 9.0 | 4.7 |
| 50+ | 10.5 | 4.8 | 2.0 |
| **20+ and like share >= 30%** | 12.1 | **6.4** | **2.8** (34 of 145; 53% of them blocked) |
| 20+ and like share >= 50% | 8.3 | 4.3 | 1.8 |

So the group "clearly liked it and never came back" is **about 3 people a month**. Half of the 20+ people who skipped day 1 came back later anyway (52%). The bulk of the loss is people with under 10 taps (about 40 a month never again).

## 2. What reached the good newcomers afterwards (description)

Signups since 08-09, 20+ taps on day 0: 73 people; 43 did not tap on day 1 (23 never again), 30 did.

Pushes to the 43, after their last day-0 tap:

| push | people | median hours after the last tap | tapped within 24 h of the push* |
|---|---|---|---|
| 15m | 36 | 0.4 | 0% |
| 24h | 34 | 24.4 | 12% |
| 48h | 31 | 48.5 | 19% |
| 1w | 24 | 168 | 25% |

\* Biased down: a person who tapped the 15m push the same day has a later "last tap", so that tap is not counted here.

- 33 of 43 got two or more pushes in the first 48 h, 5 got one, 5 got none (4 of them blocked within 2 minutes of the last tap, 1 from 09-11 unexplained). Since 10-31 pushes go out as designed: of the due steps, 43/53 (15m), 27/35 (24h), 27/27 (48h) were sent; all the missing ones are holdout except 2 (15m).
- 10 of 43 blocked the bot. 6 of them within 1 hour of their last tap, 2 in 1-24 h, 2 after 7 days. The last thing sent before the block: a feed meme (4), a push (6).

How people came back (first tap on a later day, 20+ on day 0):

| way back | day-1 returners (n=30) | returned after day 1 (n=19) |
|---|---|---|
| push, tapped within 15 min | 3 | 4 |
| push, tapped later | 20 | 14 |
| old feed meme left in the chat | 4 | 1 |
| fresh feed meme, own visit (/start) | 3 | 0 |

Under the strict rule (15 minutes) only 3 of 30 day-1 returns are clearly push-driven. The "later" ones cannot be split by description; section 5 has the randomised view.

## 3. People who got a meme and never tapped

| signups since 10-31 (154, 21.6 a week) | n |
|---|---|
| tapped within 24 h | 70 |
| silent at 24 h | 80 |
| of them blocked within 24 h | 21 |
| **silent and not blocked** | **59 (8.3 a week)**: en 28, ru 16, uz 10, other 5 |

**Natural experiment.** Before 10-30 the cadence pushes did not require a reaction, so never-tappers got them. After 10-30 they did not.

| silent at 24 h, not blocked | signups 08-09..10-27 (got pushes) | signups 10-31..12-13 (no push) |
|---|---|---|
| n | 56 | 52 |
| got a push around 24 h | 40 | 0 |
| any tap in hours 24-192 | 1.8% [0.3-9.4] (1) | 1.9% [0.3-10.1] (1) |
| block (real event) in hours 24-192 | 17.9% [10.0-29.8] (10) | 7.7% [3.0-18.2] (4) |

Return: -0.1 pp [-8.5, +7.7]. Blocks: +10 pp [-3, +23]. And the old group got not one try but several (15m, 24h, 48h, 1w: 167 pushes, 4 tapped). The one person it woke was not active on days 8-28.

Other evidence, same direction:

| source | never tapped | result |
|---|---|---|
| 09-07 blast to people idle 30+ days | n=2,882 | tap in 24 h 0.4% [0.2-0.7], days 7-35 0.3%, block 7 d 1.8% |
| same blast, had tapped before | n=6,784 | tap in 24 h 2.9%, block 7 d 2.1% |
| `first_meme_nudge` A/B (text at delivery) | n about 1,500 per arm | d1-7 return 5.0% vs 5.0% (causal) |

`dormant_push_exploration` and `monthly_reminder` exclude never-tappers, so they say nothing here.

**Expected gain of one second try: about 0 people a week.** The optimistic edge of the interval is 8.3 x 7.7% = 0.6 tappers a week, with no sign that they stay.

## 4. The first push a newcomer gets

Signups since 10-31 (current rules), n=61 first pushes.

| | value |
|---|---|
| when | median 0.48 h after signup, about 25 minutes after the last tap (the 15m step) |
| taps before it | median 8 |
| tapped within 1 h / 24 h | 11% / 23% |
| 2nd / 3rd / 4th+ push, tapped within 24 h | 26% / 18% / 41% (the last are the engaged) |
| established users, next push after a tapped one | 56% [51-61] (H report) |
| meme from a source the person liked | 31% (27% for people with 5-20 taps) |

**Defect: the pick often cannot see the first session.**

- `src/recommendations/broadcast_pick.py:212-214` takes taste from `user_meme_source_stats`.
- `scripts/serve_flows.py:87-94` rebuilds that table once an hour, at minute 40. No other job writes it for new taps.
- The 15m push leaves 15-30 minutes after the session. So for **30 of 61** (49% [37-61]) first pushes since 10-31 the table had none of the person's taps. Every source then scores 0.5, and the person gets the same global pick as anyone else.
- About 4 people a week.

| first HQ push, signups since 08-09 (description) | stats had not seen the session (n=34) | stats had it (n=98) |
|---|---|---|
| from a liked source (of those with a like) | 19% [8-40] | 66% [55-76] |
| tapped within 24 h | 29% [17-46] | 18% [12-27] |

The tap rate does not favour the informed pick (small, confounded). Across all newcomer pushes, a meme from a liked source got 50% likes against 23% and was tapped 48% against 41% (description; liked-source pushes go to deeper users). So fix it because the code does not do what it says, not for retention.

**The first feed after a tapped push starts well.** n=21 since 10-31: median 9 feed taps, 90% tap at least one, like share 39% against 35% in the first 10 memes of the first session.

## 5. Randomised arms, people under 7 days old (causal, very small)

`holdout.pkl`, cadence holdout. Push minus holdout.

| step | outcome | push | holdout | difference |
|---|---|---|---|---|
| 15m | tap in 24 h | 19% (11/57) | 20% (2/10) | -1 [-33, +18] |
| 15m | own (non-push) tap in 24 h | 5% | 20% | -15 [-46, +2] |
| 24h | tap in 24 h | 21% (9/42) | 0% (0/12) | +21 [-5, +36] |
| 15m+24h | tap in 24 h | 20% (20/99) | 9% (2/22) | +11 [-9, +22] |
| 15m+24h | any tap in 7 d | 33% (27/81) | 40% (8/20) | -7 [-30, +14] |
| 15m+24h | any tap in 28 d | 45% (20/44) | 46% (6/13) | -1 [-29, +26] |
| 15m+24h | block in 7 d | 23.5% (19/81) | 5% (1/20) | **+18.5 [-2, +30]** |

Nothing is clear. It fits the all-user result (15m and 24h bring people sooner, not more often). The one thing to watch is blocks of newcomers.

## 6. The public channel

**What `last_seen_at` is.** It is not a join date and not a current status. A row is written when the bot checks membership and finds the person (`src/tgbot/utils.py:71-80`): upload, admin forward, and before 10-30 the channel popup, wrapped and a sync job. No row does not mean "not subscribed". 131 of 1,225 newcomers since 2025-12 have any row.

The one usable check: newcomers who pressed the channel popup were all checked 30 seconds later (description, self-selected).

| pressed the popup | n | day-0 taps (median) | day 1 | any of days 1-7 | days 14-28 |
|---|---|---|---|---|---|
| found in the channel | 19 | 10 | 21% [9-43] | 53% [32-73] | 21% |
| no row | 160 | 15 | 36% [29-44] | 55% [47-63] | 31% |
| row from a later time | 49 | 47 | 71% [58-82] | 88% | 59% |

No sign that subscribers return more. The third row is the trap: rows written later go to active people, so "members return more" from this table would be a mark of a fan, not a cause.

As a way back, channel post links are small: 49 of 2,163 newcomer return visits on days 1-28 (2%); 7 of 151 returns after 28+ days of silence since 10-01 (5%).

**Where could an offer live?** I see no case for adding one now. If Dan wants it anyway, the only harmless place measured so far is the popup at meme 100 (0.7% leave, 92% press the button). It reaches committed people only, so it would not touch the second day.

## 7. What a better second day is worth

About 21 signups a week, about 11 tap on day 0. Base day-1 return 16.5%.

Active days after day 0 (description, signups since 2025-01):

| horizon | returned on day 1 | did not | difference | same depth and like share |
|---|---|---|---|---|
| 28 d | 6.7 | 0.8 | 5.9 | 5.5 |
| 90 d | 11.5 | 1.4 | 10.1 | 9.2 |
| 180 d | 15.4 | 2.0 | 13.3 | 11.9 |
| 365 d | 22.1 | 3.1 | 19.0 | 17.1 |

DAU gain in steady state = extra returners per week x extra active days per person / 7.

| scenario | extra day-1 returners a week | DAU floor (only that one visit: x 1 / 7) | DAU ceiling 28 d / 180 d / 365 d |
|---|---|---|---|
| x2 (33%) | 11 x 0.165 = 1.8 | +0.3 | +1.4 / +3.1 / +4.4 |
| x3 (50%) | 3.6 | +0.5 | +2.8 / +6.2 / +8.9 |
| 47% | 3.4 | +0.5 | +2.6 / +5.7 / +8.2 |

- The ceiling assumes a person pushed into day 1 then behaves like one who came by themselves. The randomised pushes say the opposite: more taps in 24 h, no change at 7 or 28 days. So expect the floor side.
- The ceiling also uses 2025 cohorts, which kept better than today's.
- On a DAU of about 100: **+0.3 to +4 for a doubled second day**.
- NDR: signup days are 79 of 5,513 user-days (1.4%). Doubling adds about 79 x 0.165 / 5,513 = **+0.2 pp** at most.
- To even detect a doubling in an A/B needs about 105 per arm: **about 20 weeks**.

## Proposals

| # | change | who | expected NDR / DAU | risk | measure |
|---|---|---|---|---|---|
| 1 | Before an HQ pick for a user with little history, rebuild their source stats (reuse `refresh_user_meme_source_stats_on_connection`, `src/stats/user_meme_source.py:9`) | about 4 first pushes a week | NDR 0. DAU: even +8 pp push taps = 4 x 0.08 = 0.3 taps a week = +0.05 | low; one more query per push | share of blind first pushes 49% -> 0 within 2 weeks. The return effect cannot be measured |
| 2 | At the 12-25 cadence readout, keep a 15m holdout for people under 7 days, 50/50 | about 13 tappers a week | NDR and DAU about 0. If the block hint is real (24% vs 10% in 7 d), removing the step saves about 13 x 0.14 = 1.8 blocks a week | half of newcomers get no 15m push; its 24 h return may drop | blocks in 7 d, about 112 per arm, about 20 weeks |

Not proposed: a second try for never-tappers, a channel offer, more or better-timed pushes for newcomers.

## What I could not check

- Whether newcomers are subscribed to the channel today or ever. It needs a `getChatMember` call; I made none.
- Organic against push returns before 2026-08-09 (no push labels).
- The effect of today's first-minute release on day 1 (no data yet).
- Whether people saw a push (no delivery or read signal); whether en/uz silent accounts are bots.
- The natural experiment in section 3 compares two periods, not random arms; meme picks differed.
- I did not query GBrain and had no independent review.

## Scripts

`sql/D-common.py` (loader), `D-1-survival.py`, `D-2-pull.py` (read-only pull to `data/D-newsends.pkl`, has user ids), `D-3-after.py`, `D-4-nopush.py`, `D-5-firstpush.py`, `D-6-statslag.py`, `D-7-nevertap.py`, `D-8-blast.py`, `D-9-holdout.py`, `D-10-channel.py`, `D-11-value.py`, `D-12-cond.py`.
