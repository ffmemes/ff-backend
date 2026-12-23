# E. Touchpoints where something real happened to the person (2026-12-23)

Production data, read-only. Segment `user` only. Window for volumes: last 90 days (12.9 weeks). Intervals are 95%, resampled by user. Scripts: `sql/E-*.py`.

## Verdict

**Personal events cannot be the 10x.** Few ordinary people have something real happen to them while they are away. The events the bot reports today arrive mostly while the person is already in the bot, or reach under 5 people a week. The one large silent stock, likes on old uploads, is about 65 idle people a week with a median of 2 likes.

Also found: defects (section 8).

**The hope "event-driven notices create visits" is not supported.** A notice pulls a person back within the hour. For upload verdicts, where there is a clean natural experiment, it does not add a day.

## 1. What the bot knows and what it says

| Event | Told? | Where |
|---|---|---|
| 10th meme of the day, +1 burger | yes, always mid-session | `flows/rewards/daily.py:13-37` |
| Upload approved, +5 | yes, two messages | `tgbot/handlers/upload/moderation.py:514-524` |
| Upload rejected (not funny, language, duplicate) | yes | `moderation.py:544-548` |
| Upload auto-rejected as duplicate | yes | `moderation.py:122-145` |
| Weekly top-5 upload | yes, winners only (Wed EN, Fri RU) | `flows/rewards/uploaded_memes.py:207, 262` |
| Your upload posted to the channel, +50 | yes | `flows/crossposting/meme.py:247-262, 308-323` |
| A new user came through your link, +100/200 | yes | `tgbot/handlers/deep_link.py:67-81` |
| An existing user opened your link, +10 | yes, max once a day, the text says "for sharing", not "a friend opened it" | `deep_link.py:84-104`, `start.py:226-237` |
| 100th and 1000th meme | yes, popup | `tgbot/senders/popups.py:43-46` |
| Every 500th meme (ru), moderator invite | yes | `tgbot/handlers/moderator/invite.py:76` |
| Your upload got likes today, or reached 10/50/100 | **silent** (only if you type `/uploads`) | `handlers/upload/stats.py:25` |
| Your upload did not make the top-5 | **silent** | `uploaded_memes.py` |
| A meme you liked was posted to the channel or became a hit | **silent** | - |
| A friend you invited is active | **silent** | - |
| Someone pressed like on a meme in a group | only the button counter | `handlers/chat/group_meme_reaction.py:56` |
| Taste match with a friend | does not exist | - |

## 2. Volume, last 90 days (`E-volume.py`, description)

"Idle" = no tap in the previous 24 h, and not blocked or churned. Only idle people can get a new visit from a message.

| Event | Events/week | People, 90 d | People/week | Idle people/week | In the bot or tapped in 24 h |
|---|---|---|---|---|---|
| **Silent** | | | | | |
| A meme you once liked went to the channel | 8,229 | 4,147 | 1,569 | 763 | 26% |
| Same, you were among the first 10 likes | 402 | 706 | 170 | 89 | 51% |
| Same, you liked it in the last 28 days (`E-extra.py`, 84 d) | 488 | - | 138 | 79 | - |
| Your upload got likes (that day) | 279 | 303 | 125 | 71 | 19% |
| A friend you invited was active | 25 | 41 | 10 | 5.5 | 15% |
| Upload reached 10 / 50 / 100 likes | 33 / 10 / 3 | 36 / 22 / 11 | 8 / 5 / 2 | 5.5 / 4 / 1 | 26% / 16% / 21% |
| **Told today** | | | | | |
| Daily reward | 459 | 529 | 174 | 0 | 100% |
| Achievement popup | 7 | 84 | 7 | 5 | 29% (64% are new users) |
| Upload approved | 17 | 16 | 4 | 1.7 | 63% |
| Upload rejected | 9 | 12 | 3 | 1.0 | 64% |
| Your meme in the channel | 10 | 13 | 3 | 2 | 39% |
| Click on your share link | 5 | 33 | 3.5 | 0.9 | 79% |
| Weekly top upload | 4 | 8 | 2 | 1.2 | 47% |
| Friend joined | 1 | 13 | 1 | 0.3 | 73% |

Context: DAU 102, WAU 236 in the window.

- Likes on uploads among idle people: 65 idle uploaders a week (12 full weeks), 20 of them with 5+ likes, 6.5 with 20+. 50 of the 65 are dormant (29-365 days). Today 105 idle uploaders got a like in the last 30 days, 51 got 5+.
- "A meme you liked went to the channel" is large but weak: the median like is 638 days old when the meme is posted. It is a push with a story, not something that happened to the person.
- Three uploaders make about two thirds of the approval, rejection and weekly-top events.
- Nothing can be spent: zero burger spending since 2026-11-01.

## 3. Response to the notices sent today

### Method

For each notice since 2025-12-01 that landed outside a session: did the person tap within 1 h, 24 h, 7 d? Compare with the same person after an equally long silence, at the same hour of day, with no notice (`E-response.py`). Placebo (same people, one week earlier): -2.7 pp [-7.6, +1.1], so the method is not obviously biased. It still assumes that the event itself does not mark an engaged moment. For friend events it does (you shared, then they joined).

| Notice | n (users) | 1 h diff | 24 h: after vs expected | 24 h diff | 7 d diff |
|---|---|---|---|---|---|
| Upload approved | 673 (52) | +2.7 [-1.1, +5.9] | 45 vs 47% | -1.7 [-4.6, +11.9] | +5.2 [-0.3, +16.4] |
| Upload rejected | 429 (41) | +9.2 [+1.6, +19.9] | 49 vs 46% | +3.6 [-1.7, +26.7] | -0.3 [-6.1, +20.2] |
| Weekly top | 250 (18) | +6.6 [-2.2, +11.8] | 45 vs 35% | +9.4 [-11.3, +15.8] | +3.9 [-4.4, +11.0] |
| Your meme in the channel | 273 (7) | +5.3 [-0.7, +9.6] | 47 vs 32% | +14.6 [-2.8, +24.7] | +8.0 [-2.1, +17.8] |
| Friend joined | 36 (27) | +11.1 [-1.8, +23.3] | 61 vs 49% | +12.5 [-5.2, +30.0] | +10.8 [-5.9, +24.7] |
| Share link opened | 45 (25) | +5.7 [-6.7, +22.4] | 58 vs 47% | +10.4 [-3.0, +28.1] | +8.7 [-2.8, +17.5] |
| Daily reward | cannot be measured: always mid-session | | | | |

Pooled, by how long the person had been silent (all personal notices, popups out), 24 h:

| Silent | n (users) | diff |
|---|---|---|
| 30 min - 1 day (these people decide next-day return) | 1,049 (88) | -2.5 [-6.0, +10.8] |
| 1-7 days | 598 (36) | +15.5 [+7.6, +25.2] |
| 7+ days | 59 (17) | +17.5 [-0.6, +25.5] |

### Natural experiment: the moderator delay (`E-review.py`)

Median delay 2.4 h, p90 28 h. Same hour after upload, verdict arrived against still pending:

| Verdict window | n vs pending | tap in next 24 h | tap in days 2-7 |
|---|---|---|---|
| 0.25-1.25 h | 157 vs 238 | -4.0 [-15.1, +6.8] | +3.6 [-7.6, +12.4] |
| 1-6 h | 162 vs 95 | -0.5 [-11.8, +11.5] | +1.8 [-9.3, +13.7] |
| 1-24 h | 236 vs 21 | -4.7 [-27.2, +13.9] | -5.5 [-22.8, +20.8] |

Placebo (activity before the upload) is balanced. **Hearing the verdict does not add a visit.** This is the best causal-like evidence in the slice.

### Other natural experiments

- **Weekly reward cut-off.** 113 winner-weeks (20 users) against 264 weeks of eligible non-winners (72 users). Tap within 24 h of the run +12 pp [-8, +27]; change in active days of 7, after minus before: +0.24 [-0.43, +0.72]. Cannot tell. The non-winners are not strictly "just below the line" (the rank at run time is not stored).
- **Rewards to dormant uploaders.** 36 channel or weekly-reward notices to people silent 28+ days (11 users). **1 tapped within 7 days** (Wilson 0.5-14%, treating notices as independent). Telling a dormant uploader that his meme is in the channel, with 50 burgers, does not reactivate.
- **The broken period (08-09 to 12-21).** Only popups and moderator invites broke. The daily reward kept paying, so there is no on/off experiment for it.

## 4. Uploaders (`E-ever.sql`, `E-first.py`)

- 860 ordinary users ever sent a meme to the bot. **402 (47%) never completed an upload** (never got past the channel-follow, rules and language steps). 306 sent exactly one file; 136 completed exactly one upload.
- In the last 90 days: 37 senders, 19 completed nothing. First-time uploaders: 15 (99 in 365 days, 77 of whose first file never became a meme). The stream of new uploaders is about one a week.
- Ten people made 53% of the ordinary users' uploads (82% counting everyone, per the power-user report).

First upload and activity later (856 first uploads with 29 days of follow-up, mostly 2024, description):

| First upload | n | active days in 28 before | any tap d1-7 | any tap d22-28 |
|---|---|---|---|---|
| Approved | 77 | 4.7 | 79% [70-88] | 48% [38-60] |
| Rejected | 46 | 5.0 | 67% [54-80] | 46% [33-61] |
| Duplicate | 31 | 3.4 | 68% [52-84] | 52% [35-68] |
| Never completed | 660 | 4.9 | 68% [64-72] | 38% [34-42] |
| Never reviewed (silence) | 7 | 3.1 | 43% [14-86] | 14% [0-43] |

- Approved against rejected or duplicate, same prior-activity band: d1-7 +14 pp [-0, +27], week 4 -0.1 pp [-15, +15]. Confounded (quality, experience, spam, language; rejected people know less about what fits). At most a short effect, nothing by week 4.
- Verdict against silence: +24 pp [+2, +60] at d1-7, but silence is 7 people. Cannot tell.
- Median wait for a first verdict: 0.7 h.
- **What they heard about how it did: nothing, in most cases.** 12% of approved first memes were ever posted or rewarded as published. The median approved first meme now has about 300 likes and 97% have 10+. The uploader learns this only by typing `/uploads`.
- 337 uploads since 2025-11-20 (23 ordinary uploaders, mostly 2025-12 to 2026-03) are still `waiting_review` and never got an answer. Only 1 from the last 90 days, so the queue works now.

## 5. Groups and friends (`E-chat.py`)

- Ordinary users who wrote in a group with the bot: 14 in 90 days, about 2.6 a week. **Only 4 of 823 ordinary users active in the bot are in any group.**
- Group meme like buttons: 1 press by an ordinary user in 90 days. The chat agent was removed on 2026-10-31, so there are no agent replies.
- After a group message while not in the bot: a private tap within 24 h in 6.5% of 62 person-days, against 1.9% on the same person's days without a group message (diff +4.6 [0, +23]). Nothing to build on.
- Friends: 15 invite rewards to 13 people in 90 days. 41 inviters had an invited friend active.

## 6. Daily reward and burgers (`E-burgers.py`)

Does anyone stop at exactly meme 10? Probability to stop at k, among user-days that reached k:

| Period | at 9 | at 10 | at 11 | excess at 10 over neighbours |
|---|---|---|---|---|
| Before the reward (2024-02 to 06-06) | 3.3 | 4.3 | 3.3 | +1.08 pp |
| Reward, first year | 2.8 | 4.0 | 2.9 | +1.19 pp |
| Last 12 months | 2.5 | 2.9 | 2.4 | +0.46 pp |
| Exact taps since 10-19 | 2.0 | 2.6 | 2.5 | none |

**The reward added no bunching** (+1.08 before it existed, +1.19 after; natural experiment). Nobody stretches or stops for it. 73% of user-days pass 10 anyway.

- 531 ordinary users got a daily burger in 90 days. Spending: 65 chat-reply charges by 13 users since 2025-12, the last on 2026-09-14, none after. There is nothing to spend on now.
- 12.6% of user-days with 10+ taps since 10-20 got no daily reward (570 user-days, 233 users). Consistent with the cache bug fixed on 12-21 (8% of 134 user-days since; too early to judge; already has a check on 2027-01-21).

## 7. The three best personal events

DAU arithmetic: `recipients per week x extra chance to come x active days per return / 7`. The effect for idle people is **borrowed**, not measured: our own notices give +15 pp at 24 h for heavy uploaders silent 1-7 days, and 1 of 36 for people silent 28+ days.

| Rank | Event | Reach, idle people/week | Defensible effect | DAU |
|---|---|---|---|---|
| 1 | "Your memes got N likes" (silent today) | 51 (5+ likes in 30 d), 105 with any like | 0 to 15 pp | **0 to +2**, central under 1 |
| 2 | Keep and fix the wording of what exists: "a friend opened your meme", "your meme is in the channel" | about 4 | +10 to +15 pp at 24 h, intervals include 0 | about +0.1 |
| 3 | "A friend you invited is active" | 5.5 | unknown | under +0.2 |

"A meme you liked is now in the channel" reaches more (79 idle a week who liked it recently), but there is no evidence that it is personal. It is another push.

**Ceiling.** Without the liked-meme event, under 80 idle people a week have a personal event. If every one of them came back one extra day each week, DAU would rise by about 11 (10%). A realistic effect is under 2 DAU. NDR would not move: the people who decide NDR (tapped in the last 24 h) show -2.5 pp [-6, +11] after a notice.

## 8. Defects

1. **`/kitchen` advertises things that do not exist.** `tgbot/handlers/treasury/commands.py:88, 91-92` (ru) and `:115, 118-119` (en): earn burgers in chats, spend them on bot replies, transfer with `+10`. The code was removed on 2026-10-31 (commit `ac4c6e98`); nothing charges or transfers. Hit: 11 people opened the kitchen link in 90 days (the `/kitchen` command was not logged before today); 531 people receive burgers they cannot use.
2. **The bot writes a like for the person and it counts as a tap.** `tgbot/handlers/upload/moderation.py:496-502` (approval) and `:134-140` (auto-duplicate) insert `reaction_id=1, reacted_at=now`. Hit: 7 ordinary users and 28 user-days in 90 days (134 user-days, 31 users since 2025-12). NDR moves by 0.01 pp, so headline numbers are safe. Uploader analysis is not: with these rows in, approval looked like +66 pp at 1 h; without them +2.7. Exclude `recommended_by='uploaded_meme'` in any activity metric.

Not a defect, a gap: half of the people who send a meme never finish the upload (`upload_meme.py:225-234` stores the file before the channel-follow check). Which step loses them can be read from `user_action` (logging since today) in a few weeks. At about 1.5 such people a week it does not matter for DAU.

## 9. What could be tried

1. **Likes digest to idle uploaders** (needs Dan's approval: new message). Who: about 105 people, 51 with 5+ likes, at most monthly. Expected: DAU +0.3 to +1, NDR 0. Risk: blocks (the monthly reminder added 2.4 pp). Measure: randomise by uploader, tap within 7 days; today 17% of the 5+ group return alone. With about 52 per arm only a lift of about +23 pp is detectable, and waiting does not add people. So it can only be shipped on judgement, or tested for a very large effect. Honest recommendation: low priority.
2. **Delete the dead lines in `/kitchen`.** DAU 0. Honesty fix, visible text, needs approval.
3. **Do not build more rewards or notices for DAU.** The daily reward shows no behaviour change, verdicts add no day, groups touch 4 active users.

## 10. Not checked

- Delivery: whether each notice reached the person (a blocked bot is not always recorded).
- Effect of notices on blocks.
- Anything about messages that do not exist today. All effect sizes for them are borrowed.
- Inline sends (`sent_` rows) started on 12-22: too new to say whether friends open them.
- The weekly reward cut-off uses current meme stats, not the rank at run time.
- No independent review of this analysis (the brief forbids subagents).
