# Touchpoints and next-day return, 2026-12-23

Question from the owner: is there a place left that can be improved 10x, so that every touchpoint and every reactivation works and people come back the next day? Production data, read-only, segment `user`, Moscow days, 95% intervals.

## Answer

**No 10x in touchpoints.** 385 to 424 people tapped in the last month, so 1,000 a day cannot come from returning them. The touchpoints that exist arrive as designed (97-98% of due pushes are delivered).

**But three reactivations that brought people back were switched off on 2026-12-11** (2w, 4w, monthly). The rule looked at blocks and at days 7-14, not at the active days gained. Restoring them for people with 100+ taps is worth roughly +10 daily users on a base of about 97. That stops the decline, it does not multiply the bot.

**A multiple can only come from new people.** One more new tapping person a day is worth about +7 to +9 daily users within a year: as much as the monthly meme.

## Reports

| Report | Question | Answer in one line |
|---|---|---|
| [inventory.md](inventory.md) | Does every touchpoint work? | Yes for pushes. Small dead ends: a repeated tap on an answered meme gets nothing. |
| [comeback.md](comeback.md) | Who returns after 28+ days, and is that visit broken? | Four times more people than newcomers. The visit is healthy; the message that brought most of them is off. |
| [next-day.md](next-day.md) | What do pushes do for tomorrow? | 24h: +18 pp next day, extra days cannot be told. 1w: a real extra day. Push ceiling about +30 daily users. |
| [second-day.md](second-day.md) | Why do newcomers not come back on day 2? | They leave on day 1. Doubling the second day gives +0.3 to +4.4 daily users. |
| [social-triggers.md](social-triggers.md) | Do personal events create visits? | Too few people: under 2 daily users at best. |
| [dormant-pool.md](dormant-pool.md) | What is a win-back worth? | The monthly meme is positive for people who tapped before, negative for those who never did. |
| [outside-evidence.md](outside-evidence.md) | What works elsewhere, what does Telegram offer? | Best published notification tests move daily users by 0.5%. No unused Telegram feature has evidence. |
| [growth-model.md](growth-model.md) | Which rate moves daily users most? | Power users coming back (74%, best month ever 80%), then inflow. |

## Checked again by the main agent with separate code

| Claim | Result |
|---|---|
| Monthly meme, 2026-11-01, 30 days, 100+ taps (449 / 427) | return +9.3 pp [5.5, 13.3], active days +0.26 per person [0.13, 0.40], blocks +2.0 pp [0.7, 3.6] |
| Same, under 100 taps (420 / 416) | return +3.1 pp, active days +0.05 [0.02, 0.08], blocks +3.3 pp [1.2, 5.5] |
| 1w push, 7 days (350 / 109) | active days +0.27 [0.03, 0.51], return +11.3 pp [3.1, 19.5]; blocks in 28 days +3.6 pp [1.6, 6.0] |
| 2w push, 14 days, 100+ taps (222 / 44) | active days +0.49 [0.07, 0.85], blocks +1.8 pp [0.4, 3.6] |
| 4w push, 14 days, 100+ taps (183 / 47) | active days +0.30 [-0.10, 0.66], no extra blocks seen |
| Active days in the first year of a new tapping person (2025 cohorts) | mean 7.2 to 9.3, median 1 |

The 100+ line was chosen after seeing the data. The 2w holdout is only 44 people.

**Correction to `comeback.md`:** it forecasts 1 to 2 comebacks a day after the reminders stopped. From 12-14 to 12-23 there were about 3.4 a day, against 5.3 on average before.

## Proposals

| # | Change | People | Daily users | Next-day return | Cost |
|---|---|---|---|---|---|
| 1 | Keep the 1w push at the 2026-12-25 decision | 89 a week | keeps about +3.4 [0.4, 6.5] | about 0 | about 3.6 blocks per 100 people in 28 days |
| 2 | Monthly meme from 2027-01-01 for 100+ taps, half held out | about 870 to 920, half get it | +3.8 now, +7.5 [3.8, 11.6] when sent to all | about -1 pp | 8 to 9 blocks in the first send |
| 3 | 2w push back for 100+ taps, 20% held out | 49 a week | +2.7 [0.4, 4.8] | slightly down | about 1 block a week |
| 4 | Every tap gets a meme, also a repeated one | 2 to 12 a week | about 0 | about 0 | none |
| 5 | End the 15m and 24h holdout. The experiment says it ended on 12-11, the code still withholds | 83 people since 12-12 | 0 to +1 | +0.9 pp | the control group is gone |

2 and 3 are in [`monthly_meme_heavy_users_v1`](../../../../experiments/2026-12-23-monthly-meme-heavy-users.md). The owner approved keeping the 1w push, the monthly meme and [the 2w push](../../../../experiments/2026-12-24-push-2w-heavy-users.md) on 2026-12-23.

## Method notes worth keeping

- **Next-day return must not be the goal.** Bringing back a lapsed person lowers it (they return the next day 33% of the time against 57%) while daily users go up. Use active days per user per week, with blocks as the guard.
- **Judge a push by active days gained per extra block, not by blocks alone.** Monthly meme: about 13 days per block at 100+ taps, about 1.5 under 100. A dormant heavy user gives at most 3.1 active days a year without a message.
- A 50/50 user-level test sees only +0.26 active days a week (20%) in 4 weeks. Smaller ideas cannot be proven at this traffic.
- Uploads write a like for the uploader (`recommended_by = 'uploaded_meme'`). Drop these rows from activity metrics.

The reports were written by AI agents. The scripts stay outside the repository because their extracts contain user ids.
