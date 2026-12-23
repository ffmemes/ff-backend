# B. People who come back after 28+ days of silence (2026-12-23)

Segment `user`. A **comeback** is a Moscow day with a tap, after 28 days with no tap, by someone who tapped before.
Window "58 days" = 2026-10-26 to 12-21: **302 comebacks, 292 people** (the brief's 309 also has about 8 first-ever taps a month or more after signup).
Intervals are 95%. **Causal** = randomised holdout. **Description** = everything else.

## Short answer

1. **The comeback session is not broken.** Like rate is the same as the person's own past, the session is as long as for rare users, the engines are the normal ones. No special "welcome back" feed is justified by the data.
2. **Comebacks are mostly made by messages that no longer go out.** 65% of comebacks in the window tapped a 4w, 2w or monthly message, another 14% an old blast or other odd-delay message. Since 12-12 nothing at all is sent to a person silent 28+ days.
3. **One lever with causal proof:** a meme to silent people. It adds DAU, not NDR.
4. **Raising comeback NDR from 18% to 30% is worth 0.6 to 2.8 DAU**, and I found nothing that would do it.
5. One small defect: a friend's-link visit to an already answered meme can end in silence.

## 1. Who they are (description, n=302)

| | 25% | median | 75% |
|---|---|---|---|
| Taps before the comeback | 150 | 596 | 3,904 |
| Active days before (counted since 2024-02) | 8 | 23 | 133 |
| Days of silence | 49 | 112 | 224 |

| Signup year | 2024: 203 | 2025: 42 | 2026: 57 |
|---|---|---|---|
| Telegram app language | ru 202 | en 74 | uk 13 / other 13 |
| Silence | 29-56 d: 94 | 57-180 d: 96 | 181+ d: 112 |

Only 14 of 302 had under 10 taps ever. These are former users, many of them heavy. 10 people came back twice.

### By month (description)

| Month | Comebacks | Next day | 7 days | Median day | Biggest day |
|---|---|---|---|---|---|
| 2025-01 | 286 | 21% | 51% | 9 | 15 |
| 2025-02 | 353 | 25% | 51% | 8 | 92 (02-18) |
| 2025-03 | 211 | 21% | 44% | 7 | 12 |
| 2025-04 | 219 | 19% | 46% | 7 | 13 |
| 2025-05 | 230 | 24% | 47% | 8 | 14 |
| 2025-06 | 174 | 20% | 48% | 6 | 9 |
| 2025-07 | 326 | 23% | 51% | 8 | 64 (07-22) |
| 2025-08 | 200 | 20% | 45% | 6 | 12 |
| 2025-09 | 185 | 18% | 45% | 5 | 17 |
| 2025-10 | 200 | 24% | 47% | 6 | 11 |
| 2025-11 | 155 | 32% | 52% | 6 | 8 |
| 2025-12 | 165 | 24% | 50% | 5 | 13 |
| 2026-01 | 272 | 28% | 52% | 6 | 70 (01-16) |
| 2026-02 | 141 | 24% | 49% | 5 | 10 |
| 2026-03 | 177 | 19% | 48% | 5 | 20 |
| 2026-04 | 424 | 24% | 44% | 8 | 92 (04-01) |
| 2026-05 | 151 | 24% | 44% | 5 | 9 |
| 2026-06 | 147 | 25% | 48% | 4 | 10 |
| 2026-07 | 122 | 25% | 46% | 4 | 9 |
| 2026-08 | 93 | 24% | 53% | 3 | 7 |
| 2026-09 | 421 | 17% | 36% | 5 | 193 (09-07) |
| 2026-10 | 143 | 25% | 46% | 4 | 9 |
| 2026-11 | 154 | 16% | 38% | 4 | 36 (11-01) |
| 2026-12 (to 23) | 134 | 20% | 40% | 3.5 | 40 (12-01) |

Spike days (over 3x the running median) hold 16% of all comebacks since 2025-01. In the window the two monthly-reminder dates plus two days each gave 115 of 302 (38%) in 6 days.
Spikes do not bring worse people: the 09-07 week had 17% next day, the reminder days 16-18%.

## 2. What brought them (window, description)

| First tap of the comeback day | n | Share | Next day | 7 days | Days 8-28 |
|---|---|---|---|---|---|
| Push tapped within 24 h of delivery | 78 | 26% | 19% [12-29] | 44% | 27% |
| Push that had waited 1-28 days | 104 | 34% | 19% [13-28] | 43% | 41% |
| Push that had waited over 28 days | 68 | 23% | 12% [6-22] | 32% | 25% |
| Old feed meme (over 28 days) | 22 | 7% | 23% [10-43] | 32% | 23% |
| Fresh meme after `/start` | 11 | 4% | 45% [21-72] | 64% | 36% |
| Fresh meme after a channel link `sc_` | 11 | 4% | 9% | 36% | 18% |
| Friend's link `m_`/`s_`, other link | 3 | 1% | 0% | 0% | 0% |
| Fresh meme, no `/start` logged | 5 | 2% | 20% | 60% | 0% |

(Days 8-28 is not complete for the latest comebacks, so read that column low.)

Which message was tapped, for the 250 who tapped a push (step inferred from the delay after the last tap):

| Step | n | Still running? |
|---|---|---|
| Monthly reminder (1st, 13:00) | 143 | no (off 12-11) |
| 4w | 43 | no (removed 12-11) |
| 2w | 10 | no |
| Odd delay, mostly the 09-07 blast | 42 | no |
| 15m, 24h, 48h, 1w | 12 | yes |

- Only 22 of 302 (7% [5-11]) first tapped within 15 minutes of a delivery. A tap on an old push does not prove the push caused the visit; the holdout (section 4) does.
- In 2025 41% of comebacks started on a message older than 28 days, in 2026 29%.
- **What they got next:** a normal feed meme (`lr_smoothed` 158, `like_spread` 128). All 302 got one. Wait from the first tap: median **2.05 s**, 90% within 3.4 s, 89% over 0.8 s (the queue is empty after 48 h). Same for old and fresh messages. The second meme was tapped by 81% after an old message and 71% after a fresh one.
- Wait and drop-off: second meme not tapped 13% under 1 s (n=30), 22-25% at 1-3 s (n=214). Cannot tell.

**Knocked but did not tap:** 58 times a long-silent person opened `/start` or a link in the window, 25 times with no tap that day (19 of those 25 did get a meme) and none of the 25 tapped within 7 days. About 3 a week. Not a lever.

## 3. The comeback session (description)

First session of the day, taps:

| Group | n | Median | Ends at 1 | at <=2 | at <=3 | at <=5 | Day taps (mean) |
|---|---|---|---|---|---|---|---|
| comeback | 302 | 8 | **18% [14-22]** | 28% | 33% | 40% | 32 |
| rare (1-3 days of 28) | 529 | 9 | 23% | 30% | 34% | 41% | 30 |
| mid | 1,684 | 14 | 15% | 20% | 25% | 31% | 54 |
| power | 2,823 | 16 | 12% | 18% | 22% | 28% | 100 |

| Check | Result |
|---|---|
| Like rate on the comeback day minus own past (30+ past taps, n=269) | 55.8% vs 56.1%: **-0.3 pp [-3.9, +3.3]** |
| Like rate, first (pushed or old) meme / later memes | 61% / 46% |
| Meme age, comeback session / all regular feed, 7 days | median 39 d / 31 d; over a year 25% / 23% |
| Memes from snoozed or disabled channels | 5.5% / 6.0% |
| Engines | normal blend; no `cold_start_*`, no `low_sent_pool` |
| New-user or mature plan by mistake? | No. 33 people with under 30 taps get the "growing" plan, on purpose (`planner.py`, `dormant_returner`) |
| Profile | source affinity is all-time counts, no decay; it is old, and likes show no harm from it |
| Popups on the comeback day | 2 people |

61% of the memes they got were created while they were away. Content is not the problem.

## 4. What the bot does next

### They do get the pushes (window, n=275 with 8 days after)

| Step | Got it | Tapped within 24 h |
|---|---|---|
| 15m | 86% | 30% |
| 24h | 70% | 16% |
| 48h | 84% | 19% |
| 1w | 55% | 12% |

99% got at least one. Real blocks within 7 days of a comeback: 2.2% [1.0-4.7] (6/275).

### Randomised: pushes after a comeback (causal, small)

The holdout arm is a hash of the user id, so it covers every comeback since 10-31 (n=261 people).

| Step | Outcome | Push | Held out | Difference |
|---|---|---|---|---|
| 24h | next day | 19.8% (42/212) | 8.2% (4/49) | +11.6 pp [-0.4, +19.3] |
| 24h | 7 days | 42% | 35% | +7 [-8, +21] |
| 15m | next day | 18.4% | 13.2% | +5 [-10, +15] |
| 1w | 7 days | 41% | 39% | +3 [-12, +16] |

The 24h push may carry about half of the comeback next-day return; the interval still includes zero. It points the same way as the known +19 pp for all users.

### Randomised: pushes to people whose last 28 days were empty (causal)

| Test | n push / held out | Came back | Active days per person | Real blocks |
|---|---|---|---|---|
| Monthly, 11-01, 28 d | 869 / 843 | 9.3% vs 2.8% (**+6.5** [4.3, 8.8]) | 0.216 vs 0.057 (**+0.159** [0.09, 0.23]) | 2.9% vs 0.2% |
| Monthly, 11-01, two days in a row | same | 2.9% vs 0.5% | | |
| Monthly, newly eligible 12-01, 7 d | 103 / 94 | 15.5% vs 7.4% (+8 [-1, +17]) | +0.14 [-0.06, +0.36] | 1 vs 0 |
| 4w step, 7 d | 270 / 62 | 16.7% vs 4.8% (**+11.8** [2.5, 17.7]) | +0.24 [0.08, 0.38] | 0.4% vs 0% |
| Pooled monthly + 4w, 28 d | 1,036 / 873 | 12.3% vs 3.3% (+8.9 [6.6, 11.3]) | +0.23 [0.15, 0.32] | 2.6% vs 0.2% |

The push raises returns per person who gets it. It does not show that those returners stay better: among returners the comparison is not randomised.

### By group (monthly arms; split chosen after seeing data)

| Group | Active days added per person, 28 d after 11-01 | Real blocks push / held |
|---|---|---|
| all | +0.159 [0.09, 0.23] | 2.8% / 0.2% |
| 300+ past taps | **+0.241** [0.08, 0.41] | 1.3% / 0% |
| 300 or fewer | +0.119 [0.06, 0.18] | 3.5% / 0.4% |
| silent 29-90 d | +0.120 [0.01, 0.23] | 2.7% / 0.5% |
| silent 90-365 d | +0.172 [0.09, 0.26] | 2.8% / 0.2% |

**The second send still works** (same arms, 22 days from 12-01; the arms now differ by two sends): all +0.173 [0.09, 0.27], blocks 1.6% vs 0.2%; 300+ taps +0.367 [0.14, 0.64], blocks 0.7% vs 0.3%. This was the open question in the retention report.

## 5. Who is still active in days 8-28 (description; 4,920 comebacks since 2025-01)

41% [39-42] are. 40% never tap again after the comeback day (days 1-28).

| Factor | Low | High |
|---|---|---|
| Active days before | <=3: 22% | over 100: 63% |
| Taps before | <30: 22% | 1000+: 56% |
| Silence | 29-56 d: 51% | over 365 d: 29% |
| First session | 1 tap: 30% | 31+ taps: 51% |
| Like rate that day | <=20%: 36% | 80-100%: 43% (flat above 20%) |
| Tapped next day | no: 35% | yes: 60% |

Logit, clustered by user: more past days (OR 1.43 per log step), shorter silence (0.84), longer first session (1.25), like rate (1.20). AUC 0.69.
Inside the same history band a longer first session still goes with staying (light 21/25/36%, heavy 52/61/70% for 1-3, 4-15, 16+ taps).
**Description, not cause:** someone who wants the bot more both scrolls longer and returns. Nothing here says that making the session longer would keep them.
"Tapped next day" is part of the same behaviour, not a predictor to act on. The one thing we can change that is causal is whether a message goes out.

## 6. Value in DAU

Real curve, comebacks since 2025-01 (n=4,920): active on day 1 22%, day 7 12%, day 28 8.6%; **3.64 active days** per comeback in days 0-28; taps per active day 33 (day 0), 44 (days 1-7), 53 (days 8-28).
The latest matured cohort (10-26 on, n=146) is weaker: 16%, 10%, 4%; 2.8 days.

DAU from comebacks = arrivals per day x active days each. Window: 5.3 x 3.64 = 19 (5.3 x 2.8 = 15). Measured: 17% of the window's user-days were by people who came back in the last 28 days.

| Change | Arithmetic (5.3 a day) | DAU | At today's 3.6 a day |
|---|---|---|---|
| NDR 18 to 30%, extra next day only | 5.3 x 0.12 | +0.6 | +0.4 |
| Same, extra returners act like today's returners (6.0 vs 1.7 days; upper bound) | 5.3 x 0.12 x 4.3 | +2.8 | +1.9 |
| Double every day after day 0, to day 28 | 5.3 x 2.64 | +14 | +9.5 |
| Same on the latest curve | 5.3 x 1.79 | +9.5 | +6.4 |
| Double days 22-28 only | 5.3 x 0.46 | +2.5 | +1.7 |

For the headline: comebacks are 5.5% of user-days, so 18 to 30% moves overall NDR by +0.7 pp.

### What happens now (forecast, description)

Comebacks were 5.3 a day in the window and 3.6 a day on 12-12 to 12-21. Of 43 comebacks since 12-12, **30 tapped a message sent before the pushes stopped** (12-01 reminder 13, 4w/2w/1w 9, 09-07 blast 6, 11-01 reminder 2). The other 13 (old feed meme 7, links and `/start` 6) are about 1 a day.
As old messages get used up, expect 1-2 comebacks a day, so DAU from comebacks of about 3-7 instead of 15-19. Old 1w and 24h messages will keep adding some, so I cannot give a floor more exactly. DAU since 12-12 is 87 against 96 in the window; holidays and season are not separated.

## 7. The "welcome back" design I can defend

1. **One meme, no text, once a month, to people with 300+ taps silent for 29-365 days.** The same HQ pick as today. This is `experiments/2026-12-23-monthly-meme-heavy-users.md`.
2. **After the tap, the ordinary feed.** No special mode, no popup, no "we missed you", no reset of the profile.
3. **Fill the queue when that push is sent** (`check_queue` after the send), so the first swipe takes 0.2 s, not 2 s. Helps only taps within 48 h (54% of monthly-reminder taps in the window came within 24 h). Its effect on return is not measurable; do it only if it stays a two-line change.

Nothing else: no evidence for a different first meme, a text, a digest or a new engine.

## Proposals

### P1. Monthly meme to former heavy users (needs Dan)
- **Change:** filter `get_monthly_reminder_user_ids` to 300+ taps, new experiment id, 50% holdout, flag on (`src/broadcasts/service.py`, `src/flows/broadcasts/meme.py`).
- **Who:** 575 non-blocked people today (158 silent 29-90 d, 417 silent 90-365 d); about 135 a week on average, all on the 1st.
- **DAU:** 575 x 0.24 active days / 28 = **+4.9 DAU** (interval 1.7 to 8.4) when all get it; +2.5 during a 50% test. Second-send data says +7.5 is possible; do not plan on it.
- **NDR:** goes **down** by about 1.5 pp, by construction: comeback user-days have 26% NDR (window) against about 55%. (90 x 55 + 4.9 x 26) / 94.9 = 53.5. This is more visits, not a better next day.
- **Risk:** blocks 1.3% vs 0% on the first send, so about 7 per send [0, 15]. The group was chosen after seeing the data.
- **Measure:** any tap in 30 days and active days, 288 per arm. A 10 pp lift (6 to 16%) is readable after one send, 30 days.
- **For comparison:** sending to all 1,639 silent 29-365 d gives about +9 DAU and about 43 blocks per send. Dan killed that; this takes about half the DAU for a sixth of the blocks.

### P2. Do not build a special comeback feed; watch the DAU drop
- **Change:** none in product. Add comebacks per week (and their source) to the weekly report, so the fall from the removed pushes is seen and not read as a product regression.
- **If P1 is refused:** the other causal option is the 4w step: about 55 people a week x 0.24 active days / 7 = **about +2 DAU**, blocks under 1% in the test (1/270). It was removed on 12-11 on an all-user metric (active day 7-14) with block numbers that included blocks found at send. Needs Dan.

### P3. Fix the dead end on an already answered shared meme (defect)
- **Where:** `src/tgbot/handlers/start.py:221-228` sends the shared meme with fresh buttons and returns without `next_message`. The row in `user_meme_reaction` already has a reaction (`ON CONFLICT DO NOTHING`), so pressing the same button makes `update_user_meme_reaction` return False and `src/tgbot/handlers/reaction.py:58-59` returns: **nothing happens**.
- **Who:** 2026: 37 visits by other people's links to an already answered meme, 15 with no new meme and no tap in 10 minutes (12 people); among long-silent visitors 27 such visits. 1,148 more are people opening their own link (testing). Old button presses were not logged, so I cannot count who pressed and got silence.
- **Fix:** for an already answered meme, call `next_message` after sending it, or treat the press as new.
- **Effect:** NDR and DAU not measurable (about 1 person a week). A bug fix, not growth.

## Not checked

- What people see on screen: no live Telegram test. The fix of old-message taps (`609b9a8f`) shipped today; before it, a skip on a message several hours old left the old meme and sent a new one, which may have shaped the older data.
- Which text messages or channel posts caused the older spikes (02-18, 07-22, 01-16, 04-01): text sends are not logged per user.
- Push steps are inferred from the delay; `recommendation_batch` is new.
- Before 2026-08 pushes had no label, so the trigger split for older months cannot separate pushes from old feed memes.
- History before 2024-02 comes only from lifetime counters.
- Taps only: a person who looked at a meme and did not press is invisible.
- Monthly reminder beyond the second send.

## Scripts

`sql/B-core.py` (build the table) then `B-pull.py` (read-only pull), `B-1-who.py`, `B-2-trigger.py`, `B-3-steps.py`, `B-4-random.py`, `B-5-session.py`, `B-6-survive.py`, `B-7-knock.py`, `B-8-start.py`, `B-9-reshared.py`, `B-10-recent.py`, `B-11-strata.py`, `B-12-base.sql`, `B-13-ndr.py`. Intermediate files with user ids: `data/B-*.pkl`.
