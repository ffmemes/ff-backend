# H. The arithmetic of 10x (2026-12-23)

**Verdict: PASS.** A 10x in daily users is not reachable through retention. The biggest retention lever is day-to-day return of power users. The honest 3-month range for touchpoint work is **85 to 105 DAU**, against about 84 if nothing changes and 97 today. I found no product defect.

Segment `user` only. Moscow days. A "tap" day is a day with at least one like or next. Data: `ep-*.pkl`, 2024-02-18 to 2026-12-22. Intervals are 95%, clustered by user. Claims are **description** or **model** unless marked. The model says what DAU would do *if* a rate changed. It does not say that we can change it.

My panel reproduces the brief's table exactly (same user-days, users, NDR).

## 1. History

| | Peak (Apr 2024) | Plateau (Jan-Mar 2025) | Aug-Oct 2025 | Last 12 weeks |
|---|---|---|---|---|
| DAU | 418 | 256 | 175 | 102 |
| New people with a first tap, per day | about 94 (April) | 7.2 | 4.0 | 1.8 |
| Comebacks after 30+ days, per day | 8.9 | 8.6 | 5.9 | 4.8 |
| NDR | 29% | 62% | 63% | 58% |
| Power user taps again next day | 71% | 78% | 79% | 74% |
| Skipping user (last tap 1-6 days ago) taps that day | 13.5% | 15.8% | 16.1% | 15.4% |

- Highest single day: 1,034 (2024-04-01). Highest 7-day mean: 552. Highest month: 418.
- With moderators included, DAU is 494 at the peak and 174 now. The shape is the same.

### DAU by group, average per day

| group | Jan-Mar 2025 | Dec 2026 | change |
|---|---|---|---|
| power (14+ of 28 days) | about 138 | 50 | -88 |
| mid (4-13) | about 69 | 29 | -40 |
| rare (1-3) | about 25 | 11 | -14 |
| back after 28+ days | about 10 | 6 | -4 |
| new and signup day | about 14 | 2 | -12 |

The full monthly series is in `H-charts.json`.

### Why DAU fell (Shapley split over the model in section 2)

| factor | from launch (418) | from Jan-Mar 2025 (256) | from Aug-Oct 2025 (175) |
|---|---|---|---|
| stock of people carried in (mix) | 28% | 45% | 41% |
| inflow of new people | 122% | 23% | 20% |
| comebacks after 30+ days | 7% | 16% | 10% |
| all retention rates together | -57% (retention got better) | **16%** | **29%** |
| of which power users | -6% | 2% | 6% |

So: **mostly fewer people entering, then the slow drain of the old stock, then somewhat worse retention.** "Stock" is itself the result of past inflow (the 2024 launch).

NDR only, mix against rate inside each group: from Jan-Mar 2025, NDR 62.4 to 57.7 = mix -1.1 pp, inside groups -3.5 pp (power -2.1).

### Retention at the same age (users by month of first tap)

| first tap | n | day 1 | week 4 | week 13 | active days in first 28 |
|---|---|---|---|---|---|
| 2024-04..05 (launch) | 5,478 | 11% | 12.0% | 5.7% | 2.5 |
| 2024-06..12 | 3,584 | 20% | 9.3% | 3.9% | 2.8 |
| 2025-01..06 | 1,077 | 24% | 12.5% | 5.0% | 3.4 |
| 2025-07..12 | 700 | 23% | 12.0% | 4.4% | 3.2 |
| 2026-01..06 | 887 | 20% | 9.9% | 2.8% | 2.7 |
| 2026-07..12 | 376 | 19% [15-23] | 8.2% [5-11] | 1.9% [0-4] | 2.4 [2.1-2.7] |

NDR at the same account age also fell from 2025 H2 to 2026 H2: days 7-27 55.0 to 45.7%, age 365+ 65.8 to 60.6%. **Newcomers and old users both retain somewhat worse than a year ago.**

### Monthly table

NDR by group in the last six columns. Before 2026-08 push taps have no label, so none of this separates push from organic.

| month | DAU | WAU | signups | tapped on signup day | comebacks 28d+ | taps per user-day | NDR | signup day | new d1-6 | back 28d+ | rare | mid | power |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2024-02 | 85 | 245 | 2024 | 32 | 0 | 85 | 55 | 41 | 50 | 37 | 61 | 86 | - |
| 2024-03 | 234 | 684 | 3044 | 1166 | 16 | 74 | 45 | 18 | 27 | 20 | 32 | 56 | 80 |
| 2024-04 | 418 | 1568 | 4284 | 2829 | 107 | 52 | 29 | 11 | 23 | 8 | 12 | 29 | 71 |
| 2024-05 | 417 | 1488 | 3765 | 2193 | 397 | 53 | 31 | 12 | 22 | 8 | 11 | 28 | 72 |
| 2024-06 | 401 | 1252 | 1214 | 799 | 497 | 49 | 46 | 21 | 38 | 17 | 27 | 44 | 74 |
| 2024-07 | 317 | 861 | 883 | 598 | 357 | 58 | 52 | 24 | 46 | 16 | 32 | 46 | 73 |
| 2024-08 | 310 | 790 | 822 | 499 | 345 | 65 | 56 | 21 | 40 | 19 | 30 | 48 | 76 |
| 2024-09 | 264 | 670 | 641 | 341 | 290 | 52 | 56 | 15 | 36 | 20 | 31 | 48 | 75 |
| 2024-10 | 238 | 603 | 628 | 305 | 284 | 48 | 55 | 18 | 38 | 23 | 30 | 43 | 74 |
| 2024-11 | 248 | 618 | 614 | 310 | 348 | 66 | 55 | 15 | 47 | 24 | 32 | 47 | 76 |
| 2024-12 | 258 | 623 | 699 | 367 | 276 | 72 | 58 | 24 | 51 | 25 | 32 | 49 | 76 |
| 2025-01 | 252 | 571 | 371 | 223 | 286 | 78 | 61 | 21 | 50 | 20 | 34 | 51 | 77 |
| 2025-02 | 263 | 584 | 341 | 195 | 353 | 83 | 62 | 30 | 55 | 25 | 37 | 50 | 79 |
| 2025-03 | 252 | 550 | 288 | 173 | 211 | 83 | 63 | 25 | 49 | 22 | 31 | 49 | 80 |
| 2025-04 | 211 | 476 | 234 | 114 | 219 | 47 | 61 | 28 | 56 | 19 | 29 | 46 | 75 |
| 2025-05 | 185 | 411 | 194 | 88 | 230 | 42 | 62 | 16 | 58 | 23 | 34 | 47 | 78 |
| 2025-06 | 178 | 398 | 346 | 171 | 174 | 69 | 61 | 25 | 43 | 19 | 32 | 50 | 77 |
| 2025-07 | 187 | 414 | 222 | 102 | 326 | 82 | 62 | 22 | 47 | 23 | 36 | 50 | 79 |
| 2025-08 | 184 | 400 | 180 | 89 | 200 | 80 | 63 | 26 | 50 | 19 | 29 | 49 | 78 |
| 2025-09 | 176 | 388 | 265 | 151 | 185 | 86 | 63 | 26 | 49 | 18 | 32 | 48 | 79 |
| 2025-10 | 167 | 362 | 187 | 98 | 200 | 88 | 64 | 24 | 42 | 23 | 33 | 49 | 81 |
| 2025-11 | 163 | 355 | 172 | 111 | 155 | 82 | 62 | 29 | 44 | 31 | 27 | 46 | 78 |
| 2025-12 | 149 | 322 | 163 | 87 | 165 | 75 | 62 | 16 | 52 | 24 | 30 | 48 | 77 |
| 2026-01 | 168 | 364 | 196 | 93 | 272 | 82 | 61 | 24 | 52 | 26 | 36 | 50 | 78 |
| 2026-02 | 156 | 350 | 215 | 116 | 141 | 66 | 61 | 21 | 46 | 24 | 29 | 45 | 76 |
| 2026-03 | 138 | 329 | 292 | 196 | 177 | 71 | 58 | 21 | 38 | 18 | 30 | 48 | 76 |
| 2026-04 | 170 | 469 | 302 | 188 | 424 | 60 | 54 | 25 | 42 | 24 | 33 | 48 | 77 |
| 2026-05 | 132 | 348 | 163 | 99 | 151 | 70 | 56 | 16 | 27 | 23 | 34 | 46 | 75 |
| 2026-06 | 117 | 283 | 196 | 118 | 147 | 82 | 59 | 15 | 51 | 24 | 32 | 48 | 78 |
| 2026-07 | 101 | 241 | 109 | 66 | 122 | 82 | 61 | 21 | 38 | 25 | 36 | 47 | 80 |
| 2026-08 | 101 | 219 | 121 | 66 | 93 | 80 | 64 | 17 | 41 | 24 | 32 | 53 | 80 |
| 2026-09 | 117 | 323 | 120 | 63 | 421 | 68 | 53 | 22 | 52 | 16 | 26 | 52 | 76 |
| 2026-10 | 112 | 264 | 115 | 62 | 143 | 71 | 59 | 24 | 53 | 24 | 32 | 49 | 76 |
| 2026-11 | 94 | 230 | 103 | 42 | 154 | 76 | 56 | 12 | 33 | 15 | 30 | 47 | 73 |
| 2026-12 | 98 | 233 | 54 | 29 | 131 | 72 | 57 | - | - | 20 | 31 | 46 | 75 |

(NDR "-": fewer than 30 user-days.)

### One-off campaigns (natural experiment, no control)

| campaign | DAU 28 days before | days 0-6 | days 7-27 | days 28-55 |
|---|---|---|---|---|
| Wrapped, 2026-04-01 | 137 | 220 | 155 | 137 |
| Message to dormant users, 2026-09-07 (many blocks) | 100 | 135 | 113 | 114 |

A campaign gives a spike that is mostly gone in a month.

## 2. The model

Duolingo daily states: new, current (tapped today and in the previous 6 days), reactivated (first tap after 7-29 days), resurrected (first after 30+), at-risk weekly, at-risk monthly, dormant. I split "current" and "at-risk weekly" into **power** (14+ of last 28 days) and the rest, because their rates differ by 30 points. Two inflows: new people and comebacks, per day.

### Daily rates, last 12 weeks

| from state | chance to tap the next day | user-days per week | people in 12 weeks |
|---|---|---|---|
| power, tapped today | 74.1% [70.7-76.9] | 374 | 141 |
| regular current | 45.3% [42.8-47.8] | 233 | 401 |
| power, skipped 1-6 days | 49.7% [46.6-52.8] | 167 | 141 |
| at-risk weekly | 15.4% [14.1-16.6] | 827 | 785 |
| at-risk monthly | 2.4% [2.2-2.7] | 1,807 | 1,057 |
| reactivated | 34.7% [31.1-38.6] | 61 | 366 |
| resurrected | 19.9% [16.1-23.8] | 35 | 394 |
| new (first tap) | 18.4% [12.4-24.4] | 13 | 152 |

Inflow per day: new 1.81 [1.55-2.13], comebacks 4.80 [4.32-5.29].

### Does it reproduce reality?

Fit on the previous 84 days, predict the next 28 days (21 months from April 2025): mean absolute error **9%**, bias +2%. Knowing the real inflow, 8%. "Same as last 28 days" gives 10%.

| check | horizon | mean error | mean absolute error |
|---|---|---|---|
| forecast | 28 days | +2% | 9% |
| forecast | 91 days | +17% | 20% |
| forecast | 182 days | +31% | 32% |
| same, rates taken from the period itself | 91 days | +0.5% | 2% |

- The structure is right. The long-range error comes from **rates drifting down** in 2025-2026. So long-range numbers below are optimistic.
- The one held-out month the brief asks for (from 2026-11-25): predicted 91, real 97 (-6%).
- Use it for ranking levers, not for effects under 10%.

**At today's rates DAU settles at 81 [70-93].** It is 97 now because the old stock still drains. Path: week 4 89, week 13 84, week 26 81.

## 3. Sensitivity

Gain in DAU. "Steady" = where DAU settles. "Room" = the rate at its best month since 2025 (all-time is the same or a launch/campaign month).

| lever | now | +10%: steady [95%] | +10%: at 13 weeks | weeks to half / 90% | +30% steady | best month | gain at best month |
|---|---|---|---|---|---|---|---|
| **power user returns next day** | 74.1% | **+16.7 [11-24]** | +15.0 | 3 / 14 | not possible (96%) | 80.3% (2025-10) | **+13** |
| at-risk weekly returns | 15.4% | +6.8 [6-8] | +6.1 | 3 / 14 | +21 | 17.4% (2026-01) | +9 |
| 10% fewer slip weekly to monthly | 11.2% | +6.2 | +5.2 | 5 / 17 | - | - | - |
| regular current returns next day | 45.3% | +6.0 [5-7] | +5.4 | 3 / 14 | +21 | 50.2% (2026-08) | +7 |
| comebacks after 30+ days | 4.8/day | +5.9 [5-7] | +4.7 | 6 / 19 | +18 | 13.8/day (2026-09 campaign) | +110 (not sustained) |
| skipping power user returns | 49.7% | +5.6 [4-7] | +5.1 | 3 / 12 | +19 | 54.1% | +5 |
| 10% fewer go monthly to dormant | 3.9% | +3.8 | +2.9 | 8 / 20 | - | - | - |
| at-risk monthly comes back | 2.4% | +3.5 [3-4] | +3.1 | 3 / 14 | +11 | 3.2% (2026-08) | +11 |
| **inflow of new people** | 1.8/day | +2.2 [2-3] | +1.8 | 6 / 19 | +7 | 8.0/day (2025-01); 103 (2024-04) | +76; +1,200 |
| regular becomes power | 3.4% | +1.9 | +1.6 | 5 / 16 | +6 | 3.9% | +3 |
| reactivated returns next day | 34.7% | +1.0 | +0.9 | 2 / 12 | +3 | 38.4% | +1 |
| resurrected returns next day | 19.9% | +0.3 | +0.3 | 1 / 13 | +1 | 30.0% | +2 |
| new user returns next day | 18.4% | **+0.1** | +0.1 | 1 / 13 | +0.3 | 29.4% | +0.6 |

Read it like this:

- **By elasticity:** power users first, by far. But they are already at 74 against a best ever of 80.
- **By room:** inflow has the most (4x to 50x). Then power users (+13), at-risk monthly (+11), at-risk weekly (+9).
- **Per +1 percentage point** (what a test measures): at-risk monthly +14 DAU, at-risk weekly +4.4, power +1.7, regular +1.3, skipping power +1.1. But +1 pp on at-risk monthly is +40% relative.
- **First-day work cannot move DAU now.** Even if every newcomer came back the next day, DAU rises by 4.6. One more new person a day, or one more comeback a day, is worth +12.

### Power users: half-life

26 snapshots, every 28 days, 2025-01 to 2026-12:

| later | still power | any tap in 28 days | share of their active days kept |
|---|---|---|---|
| 28 days | 71% [68-73] | 98% | 85% [83-86] |
| 84 days | 57% [53-60] | 87% | 70% [67-73] |
| 168 days | 46% [41-49] | 75% | 58% [54-61] |
| 252 days | 38% [34-42] | 67% | 49% [44-53] |
| 336 days | 33% [28-37] | 61% | 42% [38-47] |

- **Half-life of power status: about 5 months. Half-life of their DAU: about 8 months.**
- The 126 power users of 2025-12-22 gave 94 DAU then and 39 now. Total DAU went 152 to 97. Their fall (55) is as large as the whole fall in DAU: newer people only replaced what others lost.
- 119 people made 52% of user-days in the last 58 days (confirmed).
- Power-user next-day return by month in 2026: Jul 79%, Aug 80%, Sep 76%, Oct 75%, Nov 72%, Dec 74%. **Cannot tell** whether the autumn dip is real or why.

## 4. 10x test: DAU 1,000

Today 424 people tapped in the last 30 days. **1,000 DAU is more than twice the whole monthly audience**, so no retention change on the current audience can do it. 6,662 others tapped once before, are not blocked and are silent.

| route | what must be true | did any month come close? |
|---|---|---|
| retention alone | every return rate and comebacks +30% (power next-day 96%) | **No.** Best power month is 80%. All rates at their best months at once give 283 at 13 weeks, 361 steady |
| inflow alone | 77 new first taps a day = about 4,250 signups a month (55% of signups tap), for 18 weeks | Only the launch: April 2024 had 4,284 signups. Today: about 100 a month |
| both, mild | retention +10% (power 81%) and 45 first taps a day = 2,500 signups a month | Inflow only Mar-May 2024; retention near the best months |
| both, strong | retention +20% (power 89%) and 20 a day = 1,100 signups a month | Inflow Feb-Jun 2024; retention never |

Real past periods, applied to today's audience:

| if we had again | at 13 weeks | steady |
|---|---|---|
| rates and comebacks of Aug-Oct 2025 | 116 | 121 |
| rates, comebacks and inflow of Aug-Oct 2025 | 142 | 156 |
| rates and comebacks of Jan-Mar 2025 | 142 | 155 |
| rates, comebacks and inflow of Jan-Mar 2025 | 204 | 236 |

### Honest range for touchpoint work, next 3 months (DAU in week 13)

| scenario | assumed change | DAU |
|---|---|---|
| nothing changes | - | 84 (drift suggests 70-84) |
| small | at-risk weekly +3%, monthly +10%, comebacks +10% | 95 |
| mid | also new +10%, power +1%, regular +3%, monthly +15%, weekly +7%, comebacks +15% | 105 |
| everything at its best month | all rates at once | 152 (not a plan) |

**85 to 105.** That is stopping the slide, not 10x. Pushes at 15 minutes and 24 hours showed no 7-day effect (causal holdout), and push hour, frequency and streaks showed none either (description), so "mid" is already generous.

## 5. Measurement

Method: real history, fake 50/50 splits of users who tapped in the previous 28 days (380 to 800 per window), 500 times per window, 6 windows of 4 weeks and 4 of 8 weeks. Smallest detectable effect = 2.8 x standard error (80% power, 5% two-sided). Covariates: active days in the previous 28 and 7 days, previous next-day returns, taps.

| metric (per user) | base | 4 weeks | 8 weeks | covariates shrink interval | false positives |
|---|---|---|---|---|---|
| active days per week | 1.28 | **0.26** (20%) | 0.24 | 45% | 5.4% |
| NDR | 63.5% | **7.8 pp** | 7.2 pp | 25% | 5.1% |
| 7-day return | 91.5% | 3.5 pp | 2.9 pp | 22% | 4.5% |
| share of weeks with a tap | 37.6% | 6.7 pp | 6.0 pp | 34-38% | 5.7% |
| taps per week | 105 | 55 (53%) | 51 | 24% | 4.1% |

- A user-level test sees only effects worth about **+16 DAU or more**.
- 8 weeks is barely better than 4. A 56-day covariate is no better than 28.

### Which metric catches which effect (effects planted in real data, share of tests that detect, 4 weeks)

| planted effect | active days/week | NDR | weeks with a tap | taps |
|---|---|---|---|---|
| next-day return +4.5 pp | 10% | **41%** | 4% | 4% |
| lapsed people return more (+0.16 days/week) | 45% | **0%, NDR falls 6.5 pp** | **99%** | 4% |
| same, +0.25 days/week | 77% | 0%, NDR falls 9.6 pp | 100% | 6% |

**NDR must not be the only primary metric.** When a touch brings lapsed people back, NDR goes down while DAU goes up.

### Recommended standard readout

1. **Primary: active days per user per week**, all assigned users with a tap in the previous 28 days (ITT), adjusted for the previous 28 days. It never moves the wrong way and it is DAU. It is not the most sensitive for any single mechanism, so also pre-register one **mechanism metric**: NDR for in-session or next-day changes, share of weeks with a tap (or "any tap in 7 days") for reactivation.
2. **Guard:** blocks. **Report:** NDR, 7-day return, taps.
3. **4 weeks**, then decide. "Cannot tell" is a valid result.
4. **For push and message rules, randomise each user-day, not each user.** Same history, outcome "tapped that day":

| eligible day | base | 4 weeks | 8 weeks |
|---|---|---|---|
| skipped days, last tap 2-7 days ago | 19% | 3.2 pp | 2.2 pp |
| silent 7-28 days | 2.7% | 1.1 pp | 0.8 pp |
| tapped yesterday | 58% | 4.6 pp | 3.2 pp |

For next-day return this is about 1.7 times more sensitive than a user-level test (4.6 against 7.8 pp in 4 weeks). It cannot attribute blocks, and it can only measure short effects, so keep a small never-touched group for 7-day return and blocks.

5. **One-off touch to a lapsed group** (any tap in 7 days, 50/50): base 6% needs about 600 people to see 5.4 pp; base 17% about 1,000 to see 6.7 pp.

Code: `sql/H-readout.py <experiment_id> <start> <weeks> [control_variant]`. I ran it once against production to check that it executes; I did not read or report that experiment's result.

## 6. Proposals

Sizes are model arithmetic on assumed effects. All new messages need Dan's approval.

| # | change | who | expected DAU | expected NDR | risk | test |
|---|---|---|---|---|---|---|
| 1 | **One push on day 4 of silence.** Today there is nothing between 48 h and 1 week | about 145 user-days a week, about 775 people per 12 weeks | +2 pp on that day = 2.9 returns a week = **+1.6**; +5 pp = **+4** | about -0.3 pp (returners retain worse) | blocks: the 1w push had +2.8 pp [-2, +6] | day-level coin flip; base 10%; 8 weeks sees 4.8 pp, 12 weeks 3.7 pp. So only a large effect |
| 2 | **Run the proposed monthly meme for former heavy users** (`monthly_meme_heavy_users_v1`) | 323-582 people, once a month | about 60 extra returns a month: **+6** if they stay 3 days, up to +24 if they behave like natural comebacks. Plan on +2 to +6 | about -1.5 pp | blocks +1.3 pp (post-hoc group) | already designed: 30 days, +10.5 pp expected, about 5 pp detectable |
| 3 | **Watch power-user next-day return weekly and find out what changed since summer** (80% to 72-76%) | about 140 people | +1 pp = **+1.7**; back to 80% = **+10 to +13** | +0.5 pp per +1 pp | the dip may be noise | not testable as A/B; a guard line in the weekly report |

The only route to a multiple is inflow. That is outside touchpoint work.

## Limits

- The model is a Markov chain. It averages unlike people inside one state. That is why I split by power, and why newcomers and comebacks share rates with everyone after day 1.
- Rates are not independent levers. Moving one likely moves others. Elasticity is not cause.
- `ep` keeps taps only. Pushes have no label before 2026-08, so no rate here separates push from organic.
- Current segment labels are applied to the past: people who became moderators are absent from all history.
- Planted effects are a simple stand-in for real ones.
- I did not check what marketing could bring, or what it costs.

## Files

`sql/H-common.py` (panel, states), `H-model.py`, `H-levers.py`, `H-1-history.py` (`--mods`), `H-2-cohorts.py`, `H-3-backtest.py`, `H-3b-long.py`, `H-4-sensitivity.py`, `H-5-decompose.py`, `H-6-power.py`, `H-7-mrt.py`, `H-8-charts.py`, `H-9-proposals.py`, `H-readout.py`; outputs `H-*.out`, `H-*.csv`, `H-sensitivity.json` (no user ids); `H-charts.json`.
