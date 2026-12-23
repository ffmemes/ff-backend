# G. Power users: who they are, where they come from, how to get more (2026-12-23)

## Answer

- **Definition: tapped on 14 or more of the last 28 days.** Today: **82 people**, 20% of the 418 regular users active in that window. They make 76% of regular users' feed sends and 74% of their likes.
- **They are old users.** 68 of 82 signed up in 2024 (30 of them in February 2024). Median account age is about 2.7 years. Their entry channel is mostly unrecorded (67 of 82 are older than the deep-link log).
- **New power users are rare: 2.2% of signups** (39 of 1,793, 95% 1.6-3.0) within 90 days. That is about 4 a month.
- **The bot slowly loses them:** 122 in the window ending 2026-01-20, 82 now. About 70% stay from one 28-day window to the next.
- **No early product signal is proven to be a cause.** What separates future power users on day 1 is mostly that they already use the bot a lot.
- **I found no quality problem before people stop** (like rate, repeats and meme age do not change).

Data: prod DB read-only plus report A's extract. Segment `user` only. Days are Moscow days. Intervals are 95%.

Moderators and admins, one line: 263 active in the last 28 days, 249.5k feed sends and 59k likes, against 200k sends and 91k likes from all regular users.

## 1. Definition and sensitivity

"Active day" = a day with at least one tap. Raw taps are not used.

| min active days of 28 | users | % of active | % feed sends | % likes | uploads (of 98) |
|---|---|---|---|---|---|
| 4 | 190 | 45% | 95% | 96% | 77 |
| 8 | 131 | 31% | 89% | 90% | 35 |
| 12 | 88 | 21% | 77% | 76% | 18 |
| **14** | **82** | **20%** | **76%** | **74%** | **18** |
| 16 | 68 | 16% | 72% | 68% | 10 |
| 20 | 39 | 9% | 49% | 51% | 5 |
| 24 | 17 | 4% | 30% | 39% | 0 |

The group is stable around 12-16. Of last window's 73 power users, 60 are still in (82%, 72-89).

### What share of growth they make (last 365 days)

| | current 82 | everyone who was power at any time in 12 months (275) |
|---|---|---|
| feed sends | - | 87% |
| likes | - | 86% |
| non-self clicks on share links | 33 of 201 (16%) | 74 of 201 (37%) |
| invited signups | 12 of 87 (14%) | 30 of 87 (34%) |
| uploads | 241 of 3,446 (7%) | 2,890 of 3,446 (84%) |

Uploads are very concentrated: 10 people made 82% of them. 7 of those 10 were power users this year, 3 are now. None of the 10 blocked the bot. One is silent for 171 days, one for 354.

Shares and invites are tiny numbers (8 share clicks and 3 invites in 28 days across everyone).

## 2. Where they come from

### Current power users against all signups

| group | became and still are power users |
|---|---|
| signed up 2024 | 0.4% [0.3-0.5], 68/18,619 |
| signed up 2025 | 0.1% [0.0-0.3], 3/2,963 |
| signed up 2026 | 0.6% [0.3-1.0], 11/1,986 |
| Telegram Premium / not | 0.8% [0.6-1.2] 31/3,744 vs 0.3% [0.2-0.3] 51/19,824 |

Feed languages of the 82: ru+en 43, ru 31, en 6, other 2. Telegram app language: ru 67, en 14, other 1. Languages can be changed later, so "ru+en" may be a result of long use.

**A warning about `user_tg.deep_link`.** It looks like 65 pre-2025 power users came from a shared meme. That is false. 98% of those links are the user's own share link, and 86% point to a meme published after signup. They tapped their own link later, and the field was overwritten. Do not use this field as the origin.

### Recent signups (from day 0, fair comparison)

Signups 2025-12-15 to 2026-09-23, reached power within 90 days: 39/1,793 = 2.2%.

| first link | rate | n |
|---|---|---|
| plain /start | 2.0% [1.4-2.9] | 25/1,248 |
| channel link (`sc_`) | 4.8% [2.3-9.5] | 7/147 |
| shared meme | 2.8% [1.1-6.9] | 4/145 |
| other | 0.5% [0.1-2.6] | 1/211 |

| Telegram app language | rate | n |
|---|---|---|
| ru | 3.2% [2.3-4.6] | 31/957 |
| en | 1.4% [0.7-3.0] | 7/483 |
| **uz** | **0.0% [0.0-1.6]** | **0/232** |

- Channel and share links: **cannot tell** (intervals overlap with plain /start).
- uz against everyone else is a real gap. We have no Uzbek content.
- Premium: no difference for recent signups (1.9% vs 2.3%).
- Invited users: 2.9% (4/139) vs 2.1% (35/1,654). Cannot tell.
- By signup month the count is 1 to 9. No month is clearly better.

## 3. Behaviour (last 28 days, per-user medians, or means for %)

| metric | power (82) | 4-13 days (108) | 1-13 days (336) | power minus 1-13 [95%] |
|---|---|---|---|---|
| active days per week | 4.8 | 1.8 | 0.5 | 4.0 to 4.5 |
| feed memes per active day | 67 | 28 | 17 | +36 to +69 |
| sessions per active day | 2.2 | 1.3 | 1.0 | +1.0 to +1.4 |
| session length, memes | 16 | 13 | 9 | +4 to +10 |
| session length, minutes | 4.0 | 3.7 | 2.2 | +0.8 to +3.3 |
| seconds per meme | 7.4 | 8.7 | 9.0 | -2.4 to -0.3 |
| like share of taps | 47% | 57% | 44% | cannot tell |
| sessions that start after a push tap (30 min rule) | 73% | 81% | 63% | +4 to +18 |
| ... after a push opened within 15 min | 7% | 9% | 8% | cannot tell |
| pushes delivered per week | 11.0 | 4.5 | 1.5 | +8 to +11 |
| pushes tapped | 82% | 55% | 34% | +44 to +52 |
| uploaded in 12 months | 23% | 16% | 11% | +3 to +22 |
| had a share click in 12 months | 18% | 15% | 9% | +1 to +18 |
| invited someone in 12 months | 9% | 8% | 4% | cannot tell |
| in a group chat with the bot | 48% | 44% | 37% | cannot tell |

- Returns: by the brief's rule 73% of power sessions follow a push tap. But idle users always have a push as the last message. Only 7% follow a fresh push. So most returns are their own habit, with the old push button as the way in.
- Time of day (share of sends, no interval): 09:00-18:00 MSK is 52% for power users and 38% for others. Others lean to the evening and night.
- Engines: power users get more `lr_smoothed` (41% vs 31%) and `recently_liked` (29% vs 20%), less `best_uploaded_memes` (9% vs 19%). Media: video 11% vs 7%. This comes from the planner and from depth of history, not from their choice.

## 4. Sources they like

Method: for each power user's tap, compare with how non-power users rated the **same meme**, with one personal level per user per language. Sources need 10 power users and 100 taps. Shrunk toward zero.

**Result: taste differences are small and only weakly repeatable.** True spread about 3 points, split-half correlation 0.37. A first version without the same-meme control showed 25-point effects; those were artefacts.

| language | liked relatively more (shrunk points) | liked relatively less |
|---|---|---|
| ru | kabinet_memologini +4.6, a3moh_streams +4.4, idontall +4.1, rzhets +3.3, most_na +3.0, rubberduckdebug +2.9 | eblakanae -5.2, profunctor_io -4.7, memy_pro_kotow -4.1, low_content -3.9 |
| en | nuclear_memes +4.1, updateee +3.6, ru9gag +2.2 | admeme -2.0, pfff_funny_memes_gifs -1.5 (cannot tell) |
| user uploads | some single uploaders +5 to +6 | |

Sources that give most of their likes (last 180 days):

| ru source | % of power ru likes | % of others' | en source | power | others |
|---|---|---|---|---|---|
| goat_mem | 5.1 | 7.0 | eternalclassic | 15.1 | 14.1 |
| twitt_ota | 4.8 | 7.2 | admeme | 14.7 | 14.3 |
| dfzwe4 | 4.0 | 5.0 | r_me_irl | 12.9 | 11.8 |
| mysterious_conditions | 4.0 | 7.1 | reddit (vk) | 11.3 | 11.2 |
| saintbeobanka | 3.5 | 3.3 | afrosidemoon | 7.9 | 7.1 |

Power users' ru likes are spread wider (top 10 sources = 35% vs 45%). They have simply seen more of the catalogue. Their feed is 71% ru, 18% en, 10% uploads.

## 5. First day and first week

Signups 2025-12-15 to 2026-09-23 (39 future power users, 1,754 others).

| early signal | future power | rest | difference [95%] |
|---|---|---|---|
| memes on day 1 (median) | 45 | 4 | +22 to +71 |
| sources liked on day 1 (median) | 9 | 0 | +7 to +13 |
| tapped on day 2 | 87% | 11% | +65 to +86 points |
| active days in week 1 (median) | 6 | 1 | +3 to +5 |
| like share on day 1 | 49% | 36% | +5 to +21 points |
| seconds per meme on day 1 | 11.5 | 9.2 | -0.2 to +5.7 (cannot tell) |
| two or more languages on day 1 | 26% | 33% | cannot tell |

| step | became power |
|---|---|
| 0-1 memes on day 1 | 0.2% (1/504) |
| 2-5 | 0.8% (4/493) |
| 6-15 | 1.1% (5/450) |
| 16-30 | 3.7% (5/134) |
| 31-60 | 8.3% (9/108) |
| 61+ | 14.4% (15/104) |
| did not tap on day 2 | 0.3% (5/1,570) |
| tapped on day 2 | 15.2% [11-21] (34/223) |
| 4-7 active days in week 1 | 24.2% [17-33] (29/120) |
| tapped a push in week 1 (signups 08-09 to 09-23 only) | 3/46 vs 0/148 |

### Model (logistic, train before 2026-05-01 with 25 positives, test after with 14)

| features | test AUC [95%] |
|---|---|
| day-1 meme count only | 0.88 [0.79-0.96] |
| all day-1 features | 0.93 [0.88-0.97] |
| day-1 memes + day-2 tap + ru | 0.95 [0.89-0.98] |
| week-1 memes + active days + ru | 0.99 [0.97-1.00] |

The same picture holds with a softer target (8 of 28 days; 103 positives).

The signals that matter: **day-1 volume, coming back on day 2, Russian (not Uzbek) audience.**

- **Consequences of being engaged** (predict, but not levers): meme count, sources liked, week-1 active days, like share. The week-1 model partly measures the target itself.
- **Things the product or marketing can change:** which audience we acquire (language); whether there is a reason to come back on day 2 (push). Neither is proven causal here.

## 6. Life cycle

| 28 days ending | power | gained | of which back again | lost | lost: still 1-13 days | lost: silent |
|---|---|---|---|---|---|---|
| 01-20 | 122 | | | | | |
| 02-17 | 139 | 44 | 0 | 27 | 26 | 1 |
| 03-17 | 110 | 18 | 6 | 47 | 44 | 3 |
| 04-14 | 94 | 26 | 14 | 42 | 41 | 1 |
| 05-12 | 95 | 33 | 13 | 32 | 31 | 1 |
| 06-09 | 84 | 22 | 19 | 33 | 32 | 1 |
| 07-07 | 84 | 25 | 16 | 25 | 24 | 1 |
| 08-04 | 72 | 14 | 5 | 26 | 22 | 4 |
| 09-01 | 82 | 29 | 16 | 19 | 19 | 0 |
| 09-29 | 76 | 21 | 13 | 27 | 25 | 2 |
| 10-27 | 85 | 32 | 21 | 23 | 19 | 4 |
| 11-24 | 73 | 16 | 13 | 28 | 27 | 1 |
| 12-22 | 82 | 22 | 13 | 13 | 11 | 2 |

("Back again" counts only what is visible inside this year, so early rows are low.)

- Losing power status is **usually a slowdown, not a departure**. Most lost users are still active the next month, and more than half of recent gains are returns.
- Still power after 1 window 69%, after 3 54%, after 6 44%, after 12 35%.
- 275 people were power users at some point this year. 15 were in all 13 windows.

### The two weeks before they stopped

159 stop events. Each compared with their own earlier 4 weeks, minus the same change in users who stayed power on the same dates.

| metric | earlier | last 14 d | change vs stayers [95%] |
|---|---|---|---|
| like share | 52.0% | 51.6% | -0.3 [-1.4, +0.9] |
| seconds per meme (median of users) | 8.9 | 8.9 | -0.1 [-0.4, +0.3] |
| meme age, days | 90 | 87 | -12 [-28, +4] |
| same source as previous meme | 6.0% | 5.8% | -0.1 [-0.6, +0.4] |
| pushes per day | 0.5 | 0.6 | -0.0 [-0.1, +0.1] |
| pushes tapped | 73% | 70% | -2.6 [-6.2, +1.1] |
| sends without a tap | 7.3% | 9.9% | +2.1 [+1.0, +3.4] |
| feed memes per active day | 62 | 52 | -13 [-21, -6] |

The last two are the slowdown itself, not its cause. Blocks: 6 of 159 within 14 days, 12 ever.

**Not checked:** empty queue and feed errors (not stored per user).

### Who could be won back

| former power users (this year) | people |
|---|---|
| total | 193 |
| blocked | 13 |
| not blocked, tapped in the last 7 days | 44 |
| not blocked, 8-28 days ago | 40 |
| silent 29-90 days | 32 |
| silent 91-180 days | 32 |
| silent 181+ days | 32 |

Also 341 people with 30+ lifetime active days, silent for over a year and not blocked (from `user_stats`, a different definition).

## 7. Actions, ranked

Traffic is about 20 signups a week. **No onboarding A/B test can show a change in power-user conversion** (2% to 4% needs about 1,100 per arm, over two years). Judge by the counts below and say "cannot tell" when so.

| # | action | type | evidence | expected size | cheapest test |
|---|---|---|---|---|---|
| 1 | Look after the top uploaders and the 82 | keep | 10 people = 82% of uploads; 7 of them were power users | 10 uploaders, 82 readers | Dan writes to the 10 by hand (asks what annoys them, thanks them). Track the weekly count of 14/28 users as a guard metric |
| 2 | One win-back message to silent former power users | win back | 96 silent 29+ days, not blocked; no quality cause found | about 5-10 return, 1-3 block (from the killed monthly reminder: +7 points wake, 2.4% block; this group is warmer, unproven) | Send to a random half, compare taps at 14 days. Needs Dan's approval of the text. Only a large effect will be visible |
| 3 | Buy or earn Russian-speaking traffic through channel links; do not count uz signups as growth | find similar | ru app 3.2% vs en 1.4% vs uz 0/232; `sc_` 4.8% (cannot tell) | 100 ru signups give about 3 power users | A tagged link per placement, read day-2 tap (about 11% baseline) and week-1 active days |
| 4 | Give a reason to return on day 2 | convert | 15% of day-2 returners become power users vs 0.3%; not proven causal | if 5 extra points of signups returned (about 1 a week), at most 1 extra power user every 1-2 months | Check the pending push-cap and dormant-push readouts first; do not add a new experiment now |
| 5 | Do not change the source mix for power users | - | source taste effect about 3 points, weakly repeatable | 0 | None. Keep report A's conclusion |

## Certain and noise

**Certain:** concentration of use and uploads; power users are old accounts; about 2% of signups become power users; day-1 volume and day-2 return predict it; most losses are slowdowns.

**Noise or cannot tell:** channel differences; source preferences; like share; invites and group chats; any cause of stopping.

**Could not check:** entry channel of most current power users (signed up before the log); push labels before 2026-08-09 (push metrics here use the last 28 days, except the stop table, where pushes are partly unlabelled for older events); queue or delivery errors.

## Earlier work

`specs/data-hypotheses.md` H5 (segments by reaction count) and `experiments/active/2026-05-17-crossposting-superuser-predictor.md` (taste for channel picks) are different questions. The monthly reminder was killed for blocks. Push cap and dormant push are running.

## Files

`sql/G-pull.py`, `G-pull2.py`, `G-load.py`, `G-common.py`, `G-1-define.py` to `G-7-lifecycle.py`. `G-power-users-charts.json`. `data_G/` holds local extracts with user ids.

## Added after review: moderators are power users too

The tables above use segment `user`. Moderators are regular users who were promoted for heavy use, so leaving them out hides almost half of the group. "Active" here means at least one tap in the 28 days before the date (`sql/P-power-with-mods.sql`).

| 28 days before | regular, active | regular, 14+ days | moderators, active | moderators, 14+ days | all, 14+ days |
|---|---|---|---|---|---|
| 2026-07-22 | 457 | 73 | 232 | 72 | 145 |
| 2026-10-28 | 474 | 85 | 194 | 84 | 169 |
| 2026-12-23 | 420 | 83 | 181 | 69 | 152 |

- The bot has about 150 power users, not 82.
- The number is stable since July. The fall from 122 to 82 regular power users happened before that.
- 130 of the 152 signed up before 2025, 13 in 2026.
- The moderator count in the text above (263) counts everyone who was sent a meme; 181 of them tapped.
