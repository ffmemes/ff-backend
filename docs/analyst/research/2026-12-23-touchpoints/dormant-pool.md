# F. The dormant pool: who can still be reached, and what it is worth (2026-12-23)

Segment `user`. "Active day" = Moscow day with a tap. "Extra" = treated minus control. Intervals are 95%.
**Causal** = randomised. **Natural** = compared with a similar group on another date. **Description** = no comparison.

## Short answer

| Question | Answer |
|---|---|
| Is a win-back worth something? | Yes. Monthly reminder to everyone 29-365 days silent: about +4.6 DAU averaged over the month of the send [2.5-6.7] on a base of about 100 (causal). Two thirds of it lands in week 1 |
| Do woken people stay? | Few. Of 101 people the first reminder brought back, about 17 more were active in week 2 and about 7 more in week 4 |
| Does it help next-day return (NDR)? | No. It lowers it: woken people return the next day 33% of the time, against about 57% for everyone else |
| Is 300+ taps the right line? | Not proven. 100+ gives more days with slightly more blocks |
| Is once a month right? | The second send worked about as well as the first. Nothing is known after two |
| Does the choice of meme matter? | Cannot tell. No property shows a reliable difference |
| Blocked people (13,083) | No surface reaches them in useful numbers |
| Channels | About 4 comebacks and 3 new users a week. No proven way to multiply it |
| Ceiling | +3 to +9 DAU steady state, mostly depending on how fast repeat sends wear out (not measured) |

## 1. Value of a win-back

### Monthly reminder, sent 2026-11-01 (causal), `F-1-winback.py`

869 treated, 843 holdout (segment `user`; the experiment file says 941/925 with all segments). Holdout got nothing. The Dec 1 send went to treated people who were still idle, so anything after day 30 is the effect of **two** sends.

| Group | n T/H | Return in 30 d, T vs H | Extra days per treated, 30 d | Extra days per treated, 52 d | Extra blocks, 30 d | Days per block, 30 d |
|---|---|---|---|---|---|---|
| all | 869/843 | 9.7 vs 3.2%: **+6.5 [4.2, 8.8]** | +0.158 [0.086, 0.231] | +0.334 [0.20, 0.47] | +2.4 pp [1.2, 3.8] | 6.6 |
| 300+ taps | 301/304 | 16.6 vs 6.6: **+10.0 [5.0, 15.2]** | +0.228 [0.05, 0.40] | +0.602 [0.27, 0.96] | +1.3 [-0.2, 3.4] | 17 |
| under 300 taps | 568/539 | 6.0 vs 1.3: +4.7 [2.5, 7.0] | +0.124 [0.07, 0.19] | +0.199 [0.12, 0.29] | +3.0 [1.2, 4.9] | 4.2 |
| silent 29-56 d | 169/157 | 12.4 vs 6.4: +6.1 [-0.4, 12.6] | +0.099 [-0.02, 0.22] | +0.278 [-0.04, 0.64] | +2.3 [-1.5, 6.4] | 4.3 |
| 57-90 d | 53/51 | +7.3 [-5.6, 20.1] | +0.202 [-0.09, 0.53] | +0.630 [-0.06, 1.51] | 0.0 | - |
| 91-180 d | 226/190 | +7.3 [2.0, 12.5] | +0.151 [-0.06, 0.34] | +0.260 [-0.10, 0.60] | +2.1 [-0.7, 5.2] | 7.1 |
| 181-365 d | 421/445 | +5.8 [3.2, 8.7] | +0.170 [0.09, 0.27] | +0.337 [0.20, 0.49] | +2.9 [1.2, 5.0] | 5.9 |
| like rate 50%+ (20+ taps) | 345/332 | +9.4 [4.9, 13.9] | +0.238 [0.08, 0.39] | +0.395 [0.13, 0.66] | +2.3 [0.5, 4.6] | 10 |
| like rate under 50% | 312/294 | +5.6 [2.0, 9.4] | +0.148 [0.06, 0.25] | +0.428 [0.22, 0.67] | +2.2 [0.2, 4.7] | 6.7 |

Like rate does not separate anything reliably. Blocks at 52 days: all +3.8 pp [2.3, 5.4], 300+ +1.7 [-0.2, 4.0].

DAU from the experiment: +4.6 [2.5, 6.7] over days 0-30, +5.6 [3.3, 7.8] over 52 days (two sends). Extra active days per week, all: **91**, 26, 10, 14, then after the second send 48, 54, 31, 17.

Still active later (extra people against holdout, as a share of the extra returners):

| Group | Extra returners in 52 d | Week 2 | Week 4 | Days 45-52 (includes second send) |
|---|---|---|---|---|
| all | 101 | 17 (17%) | 7 (7%) | 15 (14%) |
| 300+ | 57 | 10 (18%) | 7 (12%) | 12 (21%) |
| under 300 | 44 | 7 (16%) | 0 | 3 (7%) |

Habit: 34 of 869 treated had 4+ active days in 52 days, against 8 of 843 holdout. NDR of the treated people who came back: 32.6% (92/282 user-days).

### 2026-09-07 blast (natural, no holdout), `F-2-blast.py`, `F-2b-check.py`, `F-2c-habit.py`

9,688 delivered to people silent 29+ days or never tapped. Control: the same silence x taps cells on 2026-05-20, followed 106 days. The same method on 07-01 and 08-01 gives 0.022 and 0.017 days per person in 30 days, against 0.019 for 05-20 and **0.109** for the blast, so the baseline is stable (April was higher, 0.048, when DAU was 170). Treat the numbers as an upper estimate: the control includes people who were already silently gone, and Nov 1 / Dec 1 reminders fall inside the window.

| Group | n | Opened in 24 h | Extra days, 30 d | DAU over 30 d | Extra days, 106 d | Extra blocks, 30 d | Days per block, 30 d |
|---|---|---|---|---|---|---|---|
| all | 9,688 | 2.2% | +876 [725, 1028] | +29 | +1,865 | +230 | 3.8 |
| 300+ taps | 1,142 | 6.6% | +462 | +15 | +1,049 | +15 | 30 |
| 30-299 taps | 2,186 | 3.5% | +228 | +7.6 | +426 | +41 | 5.5 |
| 1-29 taps | 3,455 | 1.4% | +156 | +5.2 | +345 | +95 | 1.7 |
| never tapped | 2,898 | 0.4% | +28 | +0.9 | +43 | +77 | **0.4** |
| silent 29-90 d | 329 | 8.2% | +198 | +6.6 | +400 | +1 | 139 |
| 91-180 d | 730 | 6.2% | +230 | +7.7 | +709 | +9 | 27 |
| 181-365 d | 700 | 3.3% | +120 | +4.0 | +272 | +11 | 11 |
| over a year | 5,031 | 2.0% | +299 | +10 | +440 | +131 | 2.3 |

Extra active days by week 1..15: 360, 175, 179, 85, 140, 125, 138, 150, 145, 70, 24, 24, 100, 55, 57. It fades to near nothing for the over-a-year group after about 10 weeks.

People who opened the blast within 24 h (n=210, description): active in week 2: 21%, week 4: 10%, week 8: 15%, week 12: 5%, week 15: 7%. For 300+ (n=75): 29, 17, 28, 9, 13%. Their NDR is 38%.

## 2. The rule

### Extra days per block, and what a block costs

A block costs what the person would have done by themselves. From the 05-20 control (no monthly reminder existed), upper bound per person per year:

| Silent 29-365 d | Own active days a year | Days gained per extra block, one send |
|---|---|---|
| 300+ taps | at most 3.1 | 17 |
| under 300 taps | at most 0.5 | 4.2 |
| all | at most 1.4 | 6.6 |

A block also loses future sends (about 0.15 days each, so under 2 days a year). **Counted in active days, one send is positive for every group that ever tapped, clearly so for 100+ taps.** The never-tapped are clearly negative: do not message them. The "blocks under 2 pp" bar that killed `monthly_reminder_v1` is much stricter than this.

### Which line (causal, Nov send, `F-3-rule.py`, `F-12-lines.py`)

| Line | Return 30 d | Block 30 d | Days per treated | Audience 01-01 | DAU if sent to all |
|---|---|---|---|---|---|
| any tap | +6.5 [4.2, 8.8] | +2.4 | 0.158 | 1,736 | +9.1 [5.0, 13.4] |
| 30+ | +8.0 [4.9, 11.1] | +2.1 | 0.208 | 1,226 | +8.5 [4.5, 12.7] |
| 100+ | +8.9 [4.9, 12.9] | +1.8 [0.4, 3.6] | 0.244 | 918 | +7.5 [3.4, 11.6] |
| 300+ | +10.0 [5.0, 15.2] | +1.3 [-0.2, 3.4] | 0.228 | 623 | +4.7 [1.2, 8.1] |

Correction for choosing the group after looking:
- Testing 8 tap lines, 3 silence bands and like rate together (permuted arm labels), the chance of seeing a "300+ is different" gap this large by luck is 0.37 for return, 0.91 for 30-day days, 0.16 for 52-day days. **The line is not established.**
- The effect inside 300+ is real: with a correction for 15 cuts its return difference is still +10.0 [2.5, 17.6].
- Shrunk toward the average, expect about +7 pp return and +0.13 days for 300+ (raw +10, +0.23).
- Independent randomised data (1w/2w/4w holdouts): 7-day return +12.2 [4, 19] for 300+ and +9.0 [3, 13] under 300. Heavy people are not special there either; at 28 days nothing can be told.

### Rhythm

Second send (Dec 1) among people with no tap between Nov 1 and Dec 1, next 22 days. The group is defined after the first send, which removed responders from treatment, so this leans low.

| | Return | Extra days | Block |
|---|---|---|---|
| second send, all (785/816) | +5.8 [3.8, 8.0] | +0.138 [0.08, 0.20] | +1.5 [0.6, 2.7] |
| second send, 300+ (251/284) | +11.2 [6.4, 16.4] | +0.299 [0.16, 0.46] | +0.4 [-1.3, 2.5] |
| second send, under 300 | +3.4 [1.5, 5.5] | +0.064 | +2.1 [0.8, 3.7] |
| first send, same 22 days, all | +6.4 [4.3, 8.6] | +0.148 | - |

Monthly is fine. There is no evidence for faster.

### The design in `experiments/2026-12-23-monthly-meme-heavy-users.md`

First send 2027-01-01, if nobody taps meanwhile: **623** people at 300+ taps (191 silent 29-90 d, 166 91-180, 266 181-365). 265 had the old reminder, 302 were its holdout, 56 are new. With 50% holdout, 311 are sent:

| | Expected (raw Nov effect; true value probably about 0.6-0.7 of it) |
|---|---|
| extra returns in 30 d | 31 [15-47] |
| extra active days | 71 [18-122] = +2.4 DAU for that month |
| extra blocks | about 4 |

Is it large enough? For return, yes: power 0.98 at +10 pp, 0.84 at +7 pp (holdout base 6.6%). For blocks, no: if the true extra is 2 pp, the "under 2 pp" rule is a coin flip. For active days, only just (smallest detectable 0.24 per person, Nov saw 0.23).

Change before launch:
1. **Line 100+ instead of 300+** (459 per arm, power 0.92-1.0 for return). Cost: blocks about +1.8 pp.
2. **Replace the block rule** with "at least 5 extra active days per extra block" and report blocks in pp next to it.
3. Read days 0-30 only (before the Feb 1 send). Keep the holdout on for 3 sends to measure how fast the effect wears out.
4. Jan 1 is a holiday; the holdout protects the comparison, but the size of the effect may not repeat.

Code needed: a tap filter in `get_monthly_reminder_user_ids` (`src/broadcasts/service.py:80`) and a new experiment id (`src/flows/broadcasts/meme.py:25`). The flag is off.

## 3. What to send (description), `F-4-pull.py`, `F-5-content.py`

8,490 sends to people silent 28+ days (6,790 blast, 1,700 reminders), 211 memes, 3.2% opened in 24 h. Two memes are 69% of sends. "Excess" removes wave x silence x taps; intervals resample memes.

| Property | n | Opened | Excess, pp |
|---|---|---|---|
| picture / video | 8,344 / 146 | 3.2 / 0.7% | +0.0 / -1.9 [-4.4, -1.0] (19 videos) |
| ru / en | 4,578 / 3,549 | 3.9 / 2.3% | +0.4 [-0.3, 1.2] / -0.5 [-3.8, -0.2] |
| liked source / disliked / unseen | 496 / 312 / 7,572 | 7.1 / 8.0 / 2.7% | +1.0 [-1.9, 2.6] / +1.7 [-0.2, 5.5] / -0.2 |
| age up to 7 d / 31-180 d / over 180 d | 1,139 / 3,727 / 3,415 | 4.7 / 2.6 / 3.3% | all cross zero |
| meme with 50 likes or fewer | 452 | 1.5% | -2.5 [-4.1, -1.1] |

- A liked source does not help: disliked sources were opened as often. A push does not show its content before it arrives, so the open rate is mostly about the person.
- Video: opened less here (146 sends), more in the one-week push (30% of 23 vs 18% of 736). Cannot tell.
- The only thing to keep: do not push memes with very few likes. `broadcast_reengagement_hq` already requires 15 reactions and 45% likes. **No change proposed to the pick.**
- `dormant_push_exploration_v1`: primary outcome not read, arms not compared.

## 4. Blocked people (description), `F-6-blocked.py`, `F-7/F-9.sql`

| | n of 13,083 |
|---|---|
| found when we sent (mostly legacy and the 09-07 blast) | 8,959 |
| no date | 2,970 |
| real block time (`my_chat_member`) | 1,154 |
| never tapped / 1-29 taps / 30-299 / 300+ | 5,892 / 4,928 / 1,671 / 592 |
| of real-time blocks: within 1 day of signup / more than 180 days after | 26% / 60% |

- **Unblocks happen, rate unknown.** `/start` and unblock clear the field, so history is gone. `user_action` started on 2026-12-23 and in its first hours logged 2 blocks and 2 unblocks. Count again after 2 weeks.
- Our channels: of 139 blocked people whose membership was checked in Sep-Oct, **1** was a member. (445 blocked were seen in a channel at some earlier time.)
- Group chats: 19 group chats with a message in 90 days; **1** blocked person wrote there.
- Friend meme links: only 1.1 comebacks a week after 29+ days, from anyone.
- Conclusion: nothing to build for this group.

## 5. Channels

### What the membership tables record

| Table | What it really holds |
|---|---|
| `user_channel_membership` | `getChatMember` snapshots from 2026-09-05 to 10-30 for bot users who had been active. No writer since: the worker was deleted on 10-31 (`ac4c6e98`). Stale |
| `user_tg_chat_membership` | Only positive sightings (someone checked and the person was a member). Never removed |

Subscribers: RU 2,030, EN 644.

| State | Users | Checked | Member at check | Ever seen in a channel |
|---|---|---|---|---|
| active | 396 | 269 | 89 (33%) | 160 |
| dormant 29-365 | 1,639 | 595 | 144 (24%) | 499 |
| silent over a year | 5,011 | 48 | 13 | 706 |
| blocked | 13,083 | 139 | 1 | 445 |
| never tapped | 3,438 | 87 | 1 | 121 |

The checked people were more recently active than the unchecked, so 24% of dormant is probably high.

### Clicks on post links (`sc_`), `F-10-sc.py`

Posts link to the bot only through a text link in the caption: `t.me/ffmemesbot?start=sc_{meme}_{channel}` (`src/flows/crossposting/meme.py:137` RU "CTA: @ffmemesbot", `:169` EN "Fast Food Memes"). No button. 5 posts a day in each channel.

975 click-days, 449 people, 55 weeks (the log starts 2025-12-01). The 20 most frequent people make 38% of them.

| Who clicks | Per week (year / last 8 weeks) | Tapped that day | Next day | Any of days 1-7 | Week 4 |
|---|---|---|---|---|---|
| active (<7 d) | 8.3 / 7.4 | 85% | 47% | 84% | 63% |
| lapsed 7-28 d | 1.9 / 1.5 | 82% | 36% | 64% | 30% |
| **comeback 29-365 d** | **2.6 / 2.3** | 66% | 20% | 50% | 15% |
| comeback over a year | 1.5 / 0.5 | 50% | 15% | 38% | 13% |
| new | 3.0 / 0.9 | 68% | 25% | 37% | 11% |

"Next day" and later are shares of those who tapped that day. Median 15-19 taps in the first hour for comebacks. New users from channels block within 7 days 16.5% of the time. All comebacks after 29+ days by any route are 45 a week, so channels are about 9%.

Trend: unique clickers fell from 52-104 a month (Jan-May) to 19-42 (Jun-Dec). RU views fell less (about 750 to 450 per post), EN clicks are almost zero (1-11 a month). Now about 0.3 clicks per RU post, under 0.1% of views. The caption link did not change in spring. I do not know why clicks fell.

**Raise it several times?** Nothing in the data shows a way. The one untested, cheap thing is a URL button under the post.

## 6. The ceiling

Reachable = tapped before, silent 29-365 d, not blocked: 1,736 (segment `user`, on 01-01). Monthly flows (from `H`): about 210 people join the pool, 134 age out, 77 return by themselves, sends add about 2% blocks. So the pool does not run out; a person stays about 8 months.

First send to all: +9 DAU for that month [5, 13], about +26 in week 1 and little after. Steady state depends on how fast repeat sends wear out, which two sends cannot show:

| Each further send keeps | Steady-state DAU added (rough model) |
|---|---|
| 100% of the effect | about +9 |
| 85% | about +4.5 |
| 70% | about +3 |

So **+3 to +9 DAU on about 100, lasting as long as sends continue**. The over-a-year group (5,000 delivered) can add a one-off bump of about +10 DAU for a month at about 130 blocks, fading in 10 weeks; a second blast is unmeasured and I do not propose it. Never-tapped and blocked add nothing.

NDR effect (woken days have NDR about 33%): 300+ to all -1.1 pp, 100+ to all -1.8 pp, everyone -2.1 pp. **This slice grows DAU and lowers NDR. It is not a next-day-return lever.**

## Proposals

| # | Change | People | DAU | NDR | Risk | Measure |
|---|---|---|---|---|---|---|
| 1 | Turn the monthly reminder on 01-01 for 100+ taps, 50% holdout, days-per-block rule (owner approval) | 459 sent a month (about 105 a week) | +3.7 for January [1.7, 5.8]; about +7.5 if later sent to all (918) | -0.9 pp at 50%, -1.8 pp at 100% | about 8 extra blocks per send; holiday date | return and days at 30 d against holdout; read 01-31 (5.5 weeks) |
| 2 | If 1 holds after 3 sends, widen to everyone who ever tapped | 1,736 a month | +9 first month, +3 to +9 steady | -2 pp | about 40 blocks a month | same holdout; read April |
| 3 | A URL button under every second channel post (owner approval) | about 17 RU posts a week | at most +0.7 if clicks triple (3 comebacks a week today x 2.25 active days per comeback in 28 d; not causal) | about 0 | button may cut forwards | `sc_` clicks and forwards per post, button vs none; 6-8 weeks to see a doubling |

Arithmetic for 1: 459 x 0.244 days = 112 extra days / 30 = 3.7 DAU. NDR: a month has about 2,900 user-days at 57.5%; adding 112 at 33% gives 56.6%.

## Not checked

- Effect of a third and later send. This drives the whole ceiling.
- The blast has no holdout; its numbers are upper estimates.
- Unblock rate (logged only since 2026-12-23).
- Who is in the channels today; no `getChatMember` calls were made. Channel views cannot be split into bot users and others.
- Why channel clicks fell after May.
- Video for dormant people: too few sends.

Scripts: `sql/F_common.py`, `F-1-winback.py`, `F-2-blast.py`, `F-2b-check.py`, `F-2c-habit.py`, `F-3-rule.py`, `F-4-pull.py`, `F-5-content.py`, `F-6-blocked.py`, `F-7.sql`, `F-8.sql`, `F-9.sql`, `F-10-sc.py`, `F-11.sql`, `F-12-lines.py`. New extracts `data/F-*.pkl` hold user ids.
