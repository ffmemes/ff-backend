# D. Cold start: the first session, where new users leave, what goes with return

Data: prod DB read-only, 2026-12-23. 2,322 signups since 2025-11-01, segment `user` only, with their sends in the first 16 days. Intervals are 95%.

## Short answer

- The leak is meme 1. In the current flow (signups since 10-31) 47% of first sessions end after the first meme.
- Organic return is very low: 6% on days 1-7 (14/250, last 90 days). It did not clearly change.
- Adaptation to the new user's likes starts at meme 16, not meme 6. Only 16% of signups ever reach it.
- The one-source runs look bad, but I found no sign that they make users leave.
- Dan's idea: median time per meme does predict return better than like share among users with 3+ taps. It works as a **user** signal. It cannot yet judge single memes or sources by return (not enough exposures).

## 1. What a new user gets (from code)

| Step | What happens | Where |
|---|---|---|
| /start | `likefollowbot` and `tapps*` links are ignored for new users | `src/tgbot/handlers/start.py:82-88` |
| Language | Cyrillic name or a "CIS" Telegram language (includes **uz**) -> ru. uk/es/fa/hi -> same. Bare `en` or unknown -> `en` silently, picker sent **after** the first meme | `start.py:174-212`, `language.py:72-95`, `localizer.py:9-23` |
| Shared-meme link | New user gets that meme, no welcome, no picker | `start.py:185-207` |
| Welcome + meme 1 | One text, then meme 1 at once. Buttons: share, heart, "next" | `onboarding.py:9-27` |
| Picker tap | Queue cleared, next meme sent. Meme 1 stays "no tap" in the DB | `language.py:138-173` |
| Meme 10 | Achievement popup replaces the next meme (one more button press). Fires reliably only since 12-21 | `senders/popups.py:44`, `next_message.py:66` |
| 10th meme of the day | Daily reward message | `flows/rewards/daily.py:15` |
| Planner | sends <6 `cold_start_explore`; 6-15 `cold_start_adapt`; 16-29 blend; 30+ growing. A second session before 30 sends jumps to growing | `feed_turn/planner.py:78-143` |
| Queue | Refill when <=8 items, 5 at a time under 30 sends. Phase is chosen by sends at **generation** time | `meme_queue.py:213-237` |
| Guardrails | Positions 2-10 exclude 4 sources | `pipeline.py:390-420`, `candidates.py:28` |
| explore SQL | >=25 reactions, `lr_smoothed`>=0.10, like rate>=50%, <=30 OCR words | `candidates.py:25-27, 424-476` |
| adapt SQL | `GREATEST(weight+0.5, 0.1) * lr_smoothed`; weight = +1 per like, -0.5 per other send, last 15 sends | `candidates.py:479-525` |
| First push | 15 min, then 24 h, 48 h, 1 week. **Needs a recent reaction**, so a user who never tapped gets none of these | `broadcasts/service.py:19-44`, `flows/broadcasts/meme.py:96-113` |

**The queue lag.** The queue holds about 9-13 memes, so the engine for meme N was chosen around meme N-10. Measured since 10-31: the first `cold_start_adapt` meme is at position **16** (25th and 75th percentile 16-17). Positions 6-15 are still explore.

## 2. Funnel

Return windows: d1-3 = hours 24-96, d1-7 = 24-192, d7-14 = 168-360 after signup.

**Important limit:** pushes are only labelled from 2026-08-09. Before that, a delivered push looks like a feed send. So organic/push columns for "previous 90 days" use signups from 08-09 to 09-24 only. "Tap return" (any reaction in the window, feed or push) is comparable for both full periods.

| All channels | Last 90 days | Previous 90 days |
|---|---|---|
| Signups | 292 | 356 |
| Got first meme | 92% [88-95] 269/292 | 95% [92-97] 338/356 |
| Tapped meme 1 | 48% [42-54] 129/269 | 57% [51-62] 192/338 |
| >=5 taps in 7d | 38% [33-44] 97/253 | 38% [33-43] 128/338 |
| >=10 taps in 7d | 28% [23-34] 72/253 | 25% [21-30] 84/338 |
| >=30 taps in 7d | 15% [11-20] 39/253 | 14% [11-19] 49/338 |
| Tap return d1-7 | 16% [12-21] 40/250 | 17% [14-22] 58/338 |
| Organic return d1-3 | 4% [2-7] 11/261 | 2% [1-6] 4/176 |
| Organic return d1-7 | 6% [3-9] 14/250 | 3% [2-7] 6/176 |
| Push return d1-7 | 15% [11-20] 37/250 | 19% [14-25] 33/176 |
| Organic return d7-14 | 2% [1-5] 5/230 | 2% [1-6] 4/176 |
| Blocked <24h | 27% [22-32] 74/276 | 33% [28-38] 117/356 |

| By channel, last 90 days | organic /start (n=236) | share (n=31) | other: vc.ru, kitchen, inline (n=25) |
|---|---|---|---|
| Tapped meme 1 | 43% [36-49] | 71% [53-84] | 67% [47-82] |
| >=10 taps | 24% [19-31] | 48% [31-66] | 39% [22-59] |
| >=30 taps | 13% [9-19] | 24% [12-42] | 22% [10-42] |
| Tap return d1-7 | 15% [11-21] | 21% [10-40] | 17% [7-37] |
| Organic return d1-7 | 6% [3-10] | 4% [1-18] | 4% [1-21] |
| Blocked <24h | 30% [24-36] | 10% [4-26] | 21% [9-40] |

The same for previous 90 days (organic/share/other): tapped meme 1 56/58/60%; >=10 taps 24/39/21%; tap return d1-7 15/30/21%.

**Weekly, around 12-18 and 12-21**

| Week of | signups | tapped meme 1 | >=10 taps | organic d1-7 |
|---|---|---|---|---|
| 11-23 | 24 | 8/24 | 6/24 | 0/24 |
| 11-30 | 9 | 3/9 | 2/9 | 1/9 |
| 12-07 | 22 | 11/22 | 7/22 | 3/22 |
| 12-14 | 18 | 8/18 | 1/7 | 1/4 |
| 12-21 | 5 | 2/5 | - | - |

Cannot tell anything about the 12-21 releases. Five signups.

**Language** (signups since 10-31, first 7 days)

| Telegram language | n | only got 1 meme | tapped anything | >=5 taps | blocked |
|---|---|---|---|---|---|
| ru | 63 | 17 | 45 | 35 | 16 |
| en | 54 | 26 | 20 | 13 | 13 |
| uz (served **ru** memes) | 33 | 24 | 9 | 3 | 23 |

- `en`: many never react to anything and do not block. It looks like low intent or automated accounts, but I cannot tell.
- "Tapped meme 1" for bare-`en` users is broken as a metric: a picker tap leaves meme 1 as "no tap".

## 3. Position by position (current flow, signups since 10-31)

Tap and like are % of sends. Leave = this was the last meme of the first session. Sec = median seconds to tap. Same = same source as previous meme.

| pos | n | tap | like | leave | sec | same | engine |
|---|---|---|---|---|---|---|---|
| 1 | 156 | 38 | 16 | **47** | 11.9 | - | explore 88, shared link 12 |
| 2 | 82 | 78 | 23 | 17 | 9.6 | 6 | explore_guarded |
| 3 | 68 | 84 | 22 | 13 | 6.4 | 0 | explore_guarded |
| 4 | 59 | 85 | 36 | 14 | 9.1 | 3 | explore_guarded |
| 5 | 51 | 92 | 24 | 4 | 7.9 | 6 | explore_guarded |
| 6 | 49 | 86 | 27 | 10 | 7.2 | 10 | explore_guarded |
| 7 | 44 | 80 | 30 | 16 | 9.0 | 2 | explore_guarded |
| 8 | 37 | 92 | 32 | 5 | 7.1 | 11 | explore_guarded |
| 9 | 35 | 89 | 37 | 6 | 8.2 | 3 | explore_guarded |
| 10 | 33 | 97 | 36 | 0 | 7.4 | 3 | explore_guarded |
| 11-15 | 27-33 | 87-97 | 19-36 | 0-10 | 7-9 | 0-9 | **explore** (should be adapt) |
| 16 | 25 | 84 | 16 | 12 | 7.4 | 0 | adapt 60, explore 40 |
| 17-25 | 16-22 | 81-95 | 25-38 | 0-12 | 6-10 | **26-69** | adapt |
| 26-30 | 14 | 86-100 | 21-43 | 0 | 5-10 | 7-50 | adapt, then blend |

With all signups since 08-09 (n=445 at position 1) the shape is the same: leave 41% at meme 1, 17% at meme 2, then 3-12%. Full tables: `sql/D-pos.py`.

### Why cold_start_adapt repeats one source

1. Ranking is `max(weight + 0.5, 0.1) * lr_smoothed` with no upper cap (`candidates.py:519-521`).
2. An unseen source has weight 0, so multiplier 0.5. One like gives 1.5 (3x). Four likes give 4.5 (9x). Meme scores differ by much less than that.
3. There is no per-source limit, and 5 memes are taken per query. So one query returns 5 memes of the liked source.
4. Disliked sources fall to 0.1, but the queue lag means old picks still arrive after the user's opinion changed.

Last 14 days, regular users: adapt same source 54%, three in a row 36% (85 sends, only **7 users**). Explore: 0-4%. Over 13 months, first 16 days: 28% same source (4,626 sends, 351 users).

Five real sequences (first 20 adapt memes; `+` like, `-` next, `.` no tap):

| User | Sequence |
|---|---|
| U1, 12-21 | goat_mem+ goat_mem+ goat_mem- goat_mem+ creamofmemes- irish_myst- irish_myst+ irish_myst+ irish_myst+ irish_myst+ irish_myst- irish_myst- irish_myst+ irish_myst+ irish_myst+ goat_mem+ goat_mem- goat_mem+ goat_mem+ |
| U2, 12-19 | goat_mem- goat_mem- twitt_ota- goat_mem- goat_mem- terraidiotica+ goat_mem- goat_mem- goat_mem- goat_mem- twitt_ota- twitt_ota- |
| U3, 12-18 | irish_myst- irish_myst- irish_myst- irish_myst+ irish_myst- geekshit- x5, goat_mem- x4 |
| U4, 12-16 | goat_mem+ goat_mem- goat_mem- goat_mem+ goat_mem- irish_myst- irish_myst- irish_myst+ irish_myst+ irish_myst- creamofmemes- goat_mem- goat_mem- goat_mem+ creamofmemes- |
| U5, 12-14 | irish_myst+ x3 dfzwe4+ eblanprivet- irish_myst+ x4 eblanprivet+ tetrapozor+ x3 mysterious_conditions+ |

### Do runs hurt?

Compared "same source as previous" with "other source", inside the same session-position bin and previous reaction, bootstrap by user:

| Sends | like (of taps) | left the session | tapped |
|---|---|---|---|
| adapt only (4,626 sends, 351 users) | +6.4 pp [+2.7, +10.0] | +0.7 pp [-0.4, +2.0] | +0.1 [-2.2, +1.9] |
| all feed, first 16 days (108k, 1,590 users) | +1.1 pp [-0.5, +3.8] | +0.2 pp [-0.2, +0.6] | -0.4 [-0.9, +0.1] |

Within the same user (n=75 adapt users): like difference +0.1 pp +-4.6. The +6 pp is mostly selection (runs happen to people who like that source). **No evidence that runs make users leave or like less.** A run of 3+ could still cost up to about 2 pp of leave rate per meme.

### The candidate pool after the 12-21 score recompute

| Imaginary new user | explore pool (sources) | adapt pool | adapt with `lr_smoothed`>=0.10 |
|---|---|---|---|
| ru | 3,680 memes (117) | 164,589 | 10,095 |
| en | 1,401 memes (73) | 72,397 | 2,676 |

Before the fix the decision log reports 106 recent explore memes against 3,164 with full history. So the pool is much larger now. Explore sends since 12-21: 19 (4 users), median meme age 27 days against 51 before, like per tap 53% against 39%. Cannot tell.

Top 15 today (explore order; adapt gives the same 15 for ru, because a new user has no weights). `lr` = lr_smoothed, `like` = likes / reactions.

| # | ru source | like | n | en source | like | n |
|---|---|---|---|---|---|---|
| 1 | irish_myst | .66 | 166 | shaurmenervbl | .55 | 146 |
| 2 | irish_myst | .60 | 256 | idontall | .50 | 475 |
| 3 | user upload | .59 | 54 | most_na | .50 | 56 |
| 4 | most_na | .59 | 173 | about50posts | .57 | 131 |
| 5 | irish_myst | .68 | 96 | bestmemes | .60 | 486 |
| 6 | vk mysterious_conditions | .60 | 42 | r_me_irl | .67 | 118 |
| 7 | goat_mem | .61 | 170 | vk mysterious_conditions | .60 | 187 |
| 8 | creamofmemes | .65 | 117 | afrosidemoon (video) | .63 | 81 |
| 9 | irish_myst | .58 | 370 | vk reddit | .52 | 29 |
| 10 | tetrapozor | .60 | 205 | vk reddit | .60 | 90 |
| 11 | sashaonline | .58 | 139 | memnydealer | .53 | 246 |
| 12 | tetrapozor | .58 | 52 | r_me_irl | .59 | 46 |
| 13 | goat_mem | .57 | 416 | sarcastticmemes | .68 | 277 |
| 14 | somuchwork | .56 | 208 | admeme | .64 | 224 |
| 15 | technoerd | .55 | 132 | admeme | .61 | 173 |

The order is deterministic, so every new ru user gets the same memes in the same order. In en adapt, `vk eternalclassic` (15 reactions) is #3; guardrails remove it from positions 2-10.

## 4. Which first-session signal predicts return

Logistic regression, 5-fold x5 cross-validation, AUC with bootstrap interval. Baseline = signup month + share channel + ru.

| Signal added to baseline | A: tap return d1-7 (n=2,194, 468 returned) | B: same, users with >=3 taps (n=1,074, 395) | C: organic return d1-7, since 08-09 (n=426, **20**) |
|---|---|---|---|
| baseline | .584 [.56-.61] | .519 [.48-.55] | .46 [.30-.59] |
| + taps count | .799 [.78-.82] | .628 [.59-.66] | .68 [.54-.81] |
| + like share | .706 [.68-.73] | .577 [.54-.61] | .51 [.37-.65] |
| + median dwell | .639 [.61-.67] | **.631** [.60-.66] | .44 [.29-.58] |
| + first-meme dwell | .737 | .548 | .57 |
| + distinct sources | .782 | .606 | .67 |
| + same-source share | .616 | .522 | .52 |
| + taps + like share | .806 | .652 [.62-.69] | .67 |
| + taps + median dwell | .819 [.80-.84] | **.696** [.66-.72] | .67 |
| + all | .820 | .703 | .64 |

Against "taps count only", median dwell adds +.068 [.044, .092] in B and like share adds +.025 [.009, .042].

| Users with >=3 taps, tap return d1-7 | | | | | | |
|---|---|---|---|---|---|---|
| median dwell | <=4 s: 15% (21/136) | 4-7: 26% (63/242) | 7-10: 38% (105/273) | 10-15: 46% (124/272) | 15-30: 52% (65/125) | 30-60: 65% (17/26) |
| like share | 0: 24% (61/258) | 1-25%: 36% (97/271) | 26-50: 42% (96/229) | 51-75: 45% (76/168) | 76-100: 44% (65/148) | |

Taps in first session (all users): 0: 3% | 1-2: 18% | 3-5: 24% | 6-10: 30% | 11-20: 44% | 21+: 55%.

Read this carefully:

- Dwell is capped at 60 s and only counts taps. It still can include time away from Telegram.
- It is mostly a trait of the person (someone who reads). It does not show that slower memes would bring people back.
- Distinct sources is just a count of memes seen. Same-source share shows no harm.
- For organic return only the tap count is above chance. 20 events. Cannot tell more.

### Per meme and per source

- 28,210 first-session sends, 10,162 memes. Only 14 memes reached 100 exposures, 1 reached 280.
- Among those 14, none differs from expected return (adjusted for position and month). Among 29 sources with 300+ exposures, none does either (1.5 expected by chance).
- Meme dwell is a real meme property: split-half correlation .76 (like rate .52, continuation .43, tap .42, return **-.14**). But it correlates -.47 with like rate. It mostly measures how long the meme takes to read.

Exposures needed per meme (baseline return 21%, 80% power):

| Effect to detect | single meme | with correction for ~50 memes |
|---|---|---|
| +-10 pp | ~130 | ~280 |
| +-5 pp | ~520 | ~1,100 |
| +-2 pp (more realistic for one meme) | ~3,300 | ~7,000 |

At 20 signups a week, judging single memes by return is not possible. Continuation after a meme is detectable sooner (~170 users per meme for 15 pp).

Sources with 300+ exposures, adjusted return (pp vs expected, +-CI): top `memnydealer` +4.4+-6.0, `ukrmemesmineproblemes` +4.4+-10.8, `matroskina_memes` +4.0+-5.4; bottom user uploads -7 +-8, `ru9gag` -5.3+-9.9. All noise. Full list: `sql/D-meme.py`.

## 5. Recommendations (ranked)

Checked against `experiments/README.md`: fresh memes, nudge, faster first meme, stricter floors, variety-first cold start were tried. None of the below repeats them. Expected effects are guesses, not measurements.

| # | Change | Smallest code | Expected on d1-7 | How we would know |
|---|---|---|---|---|
| 1 | One best meme about 24 h after signup to users who got a meme and never tapped | New query (signed up 24-25 h ago, got a send, no reaction) + one step using `broadcast_next_meme_to_users`; `recommended_by='broadcast_first_day'` | +1 to +3 pp of all signups returning with a tap. Organic: likely none | Never-tappers with a tap on d1-7: baseline 3/193 (1.6%). About 30 users (3-4 weeks) show a rise to 10%; 5% needs ~15 weeks. Guardrail: 7-day block rate |
| 2 | Start adaptation earlier **and** cap the source weight, as one change | `meme_queue.py:231`: refill at <=2 when sends <30. `candidates.py:520`: `LEAST(GREATEST(...,0.1), 1.5)` | About 0, not measurable. It makes cold start do what the code says | Within 2 weeks: first adapt position 16 -> about 8-11; three in a row 36% -> under 10%; no rise in empty-queue alerts |
| 3 | Do not silently give uz users Russian memes | `language.py:89`: return None for `uz`, so they get the picker | Under 1 pp. They may be low-intent anyway | uz block rate (23/33) and any-tap (9/33). ~10 weeks to see a 30 pp change |
| 4 | Use taps and median dwell as the weekly first-session readout (Dan's idea, user level). Do **not** rank cold-start memes by dwell or return yet | Readout SQL only | 0 (measurement) | Median dwell among users with 3+ taps is a leading sign: 15% return at <=4 s, 52% at 15-30 s |

About #1: 108 of 174 never-tappers (signups 08-09 to 12-07) never got any push. The killed `first_meme_nudge` was a text nudge at delivery, and `monthly_reminder` was for long-idle users and raised blocks, so watch blocks.

No proposal for the meme-1 leak itself (47% leave). The data does not show which first meme is better: the first-meme samples are 25-50 users each and come from different months.

Watch: since 12-21 a new user gets the "10 memes" popup in place of meme 10. Too few cases to judge (0 rows of that popup in the log since 12-21). Check the leave rate at position 10 (0-6% now) in a month.

## What I could not check

- Organic vs push before 2026-08-09 (no push labels).
- Any effect of the 12-18 / 12-21 releases (5 signups after 12-21).
- Whether `en` / `uz` no-tap users are bots. No message content or images were inspected.
- Queue position and reason are not stored; the queue lag is inferred from positions and code.
- Moderator promotion removes a user from segment `user`, so a few very engaged new users may be missing.
- I did not run a separate review of this analysis.

## Files

All in `sql/`: `D-pull.py` (data, takes a cache dir), `D-build.py`, `D-funnel.py`, `D-pos.py`, `D-runs.py`, `D-signal.py`, `D-meme.py`, `D-pool.sql`, `D-top.py`. The cache with user ids stayed in the session scratchpad.
