# A. Every touchpoint of the bot, and whether it works

2026-12-23. Segment `user`. Intervals are 95%, clustered by user. Nothing here is causal: all claims are **description** unless marked. Paths are under `src/`.

## Verdict: ISSUES, but no next-day-return lever

- Pushes are delivered as designed: 97-98% of people who should get one do.
- There are real places where a press gets no answer. They are cheap to fix.
- They do not move next-day return. Matched on the same person and the same number of taps, a day with a dead end is followed by a return just as often: **+0.4 pp [-4.6, +4.9]**, 308 days, 74 people (natural comparison, not randomised).

## 1. Inventory

| Touchpoint | Trigger and audience | Content | Code |
|---|---|---|---|
| Push 15m | cron */15; `last_active_at` 15-30 min ago and a reaction in the last 90 min; not blocked, not `waitlist`; 15% holdout; cap 3 per 24h and 2h apart | one meme (affinity x like rate) | `flows/broadcasts/meme.py:66-92`, `broadcasts/service.py:21-42` |
| Push 24h | hourly :05; 24-25h; same | meme | `meme.py:95` |
| Push 48h | hourly :05; 48-49h; no holdout, cap | meme | `meme.py:100` |
| Push 1w | hourly :07; 7d to 7d+1h; 20% holdout; no cap; inside it the running test of meme choice | meme | `meme.py:105`, `broadcasts/exploration.py:235` |
| Monthly reminder | 1st of month; off by flag | meme | `meme.py:110-124` |
| 2w, 4w pushes | removed 2026-12-10 | - | - |
| First meme | `/start`, new user | meme, no text | `tgbot/handlers/onboarding.py:31` |
| Friend's-link landing | `/start m_x_y` or `s_x_y` | the shared meme, nothing else (also for existing users) | `handlers/start.py:107-126,191-226` |
| `/start`, existing user | | next meme | `start.py:220-235` |
| Language question | new user with an unclear app language | 5 buttons | `handlers/language.py:118` |
| `/lang` | command | multi-select; "done" sends a meme only to a person with no history | `language.py:206,263-278` |
| Popup at 100 and 1000 | exact counter value inside `next_message` | text and one button, replaces the next meme | `senders/popups.py:44-45` |
| Daily reward | 10th meme of the UTC day | "+1 burger" | `flows/rewards/daily.py:15` |
| Moderator invite | every 500th meme, `ru`, not moderator | text and button | `handlers/moderator/invite.py:76-134` |
| Invite notice | friend joins by your link | **inviter gets +100 burgers (+200 if friend has Premium)** and a message | `handlers/deep_link.py:61-80`, `senders/invite.py` |
| Friend opened your meme | existing user opens your link | +10 once a day, message | `deep_link.py:86-104` |
| Upload replies | a photo, video or GIF | rules, channel-follow request, limit of 5 a day, "watch 10 first", "sent to review" | `handlers/upload/upload_meme.py:214-327` |
| Upload approved / rejected / duplicate / errors | moderator or auto check | message to the author | `handlers/upload/moderation.py:122,310-321,523,545` |
| Posted to our channel | your upload is crossposted | +50 burgers, link | `flows/crossposting/meme.py:252,313` |
| Weekly uploader top | RU Friday, EN Wednesday, needs 5 uploads | album in channel, burgers, message to authors | `flows/rewards/uploaded_memes.py:225,262` |
| Out of memes | queue still empty | text, **no button** | `senders/alerts.py:9-15` |
| Share button | under every meme | sends the meme by inline mode since 12-22 | `tgbot/sharing.py:85`, `handlers/inline_share.py` |
| Caption link "Fast Food Memes" | under every meme | link to `?start=m_<you>_<meme>` | `senders/meme_caption.py:15` |
| `/last`, `/help` | menu | previous meme with buttons; help text | `handlers/help.py:31,39` |
| `/b /kitchen /leaderboard /nickname /stats /uploads /chat /delete` | commands | balance, rules, etc. | `handlers/treasury/commands.py`, `handlers/stats`, `handlers/upload/stats.py` |
| Unknown command, old button | anything unmatched | runs `/start` (private only) | `tgbot/app.py:379-383`, `handlers/broken.py:12` |
| Crash message | unhandled error | "Something broke... press /start" | `handlers/error.py:44-83` |
| Group chats | bot added to a group | random emoji on 5% of messages, anti-spam delete in our RU chat; no memes posted | `handlers/chat/chat.py:40-62` |

## 2. Health

### Pushes, 2026-10-31 to 12-23 (7.6 weeks), rebuilt from taps, `/start` and popup presses

"Should get" = eligible by the rule, not in holdout, not capped. Script `sql/A-push.py`.

| Step | Eligible | Holdout / capped | Should get | Got | Share | People who should | Tap <=15 min | Tap <=24 h | Median time to tap |
|---|---|---|---|---|---|---|---|---|---|
| 15m | 11,980 | 1,569 / 873 | 9,590 | 9,417 | **98.2%** [97.6, 98.8] | 468 | 16% | 73% | 1.3 h |
| 24h | 3,135 | 479 / 0 | 2,656 | 2,594 | **97.7%** [96.5, 98.6] | 451 | 8% | 45% | 2.6 h |
| 48h | 1,739 | 0 | 1,739 | 1,686 | **97.0%** [95.6, 98.1] | 539 | 4% | 33% | 3.3 h |
| 1w | 726 | 152 / 0 | 574 | 558 | **97.2%** [95.8, 98.5] | 374 | 4% | 18% | 1.9 h |

| Week of | 15m | 24h | 48h | 1w |
|---|---|---|---|---|
| 10-26 (from 10-31) | 97.3 | 97.2 | 92.0 | 100 |
| 11-02 | 98.4 | 98.4 | 98.2 | 97.6 |
| 11-09 | 98.6 | 97.6 | 97.6 | 97.5 |
| 11-16 | 97.9 | 96.8 | 97.8 | 98.8 |
| 11-23 | 98.5 | 99.1 | 98.9 | 95.5 |
| 11-30 | 98.2 | 98.0 | 97.9 | 100 |
| 12-07 | 97.4 | 97.4 | 94.4 | 98.7 |
| 12-14 | 98.2 | 96.0 | 94.2 | 92.7 |
| 12-21 (3 days) | 99.2 | 97.6 | 98.7 | 96.0 |

Checked and clean:

| Suspect | Result |
|---|---|
| Late or missed flow runs | send lag p95 under 1 min; 25 of 3,923 15m slots, 17 of 1,047 24h slots got nothing (mostly slots with one person) |
| Same push twice (retry) | 0 pairs within 10 min of 16,675 |
| Push to a person in a session | 3 of 16,675 within 10 min of a tap |
| Holdout leaking | holdout people got 0.0-0.4% |
| Wrong language | 41 of 8,694 pushes in 30 days (0.5%) do not match the person's languages today |
| Pushed meme already seen | excluded by the query and the primary key |
| Sends the rules do not explain | 2,377, of them 1,727 on 11-01 and 12-01 (monthly), the rest mostly 2w/4w before 12-10; 13 since 12-12 |
| Excluded user types | all 653 tapping people are type `user`, none `waitlist` |
| 1w meme-choice test | enabled, 355 accepted, 1 forbidden, 1 preparation error |

222 misses have no cause in the data (about 29 a week). Cannot tell whether they are send errors or gaps in my rebuild.

Latent, **zero people hit so far**: a push whose meme Telegram refuses is only logged (`meme.py:58-62`), the meme stays `ok`, and the pick is deterministic. Nobody eligible twice or more got nothing.

### The rest

| Touchpoint | Eligible | Received | Response | Note |
|---|---|---|---|---|
| Newcomer gets a meme | Nov 102, Dec 54 signups | all but 2 (Nov), all (Dec) | never tapped: 56 and 24 | late October: 9 of 31 got none (fixed 10-31) |
| Popup 100 (new accounts since 10-31) | 13 | 1 | - | cache bug, **fixed 12-21** (#438) |
| Popup at 10 (removed today) | 38 | 2 | - | same bug |
| Daily reward | 4,135 user-days with 11+ taps, 428 people | 88.8% [87.8, 89.7]; 100% on 12-22, 98% on 12-23 | - | same bug, fixed (`sql/A-reward.py`) |
| Moderator invite | not logged | 2 joins in the 7 h of `user_action` | - | same counter, off 08-09 to 12-21 |
| Invite reward | 20 signups by link | 20 | - | |
| "Friend opened your meme" +10 | 32 sharer-days | 32 | - | |
| RU weekly top | 8 Fridays | 8 | - | EN ran 2 of 8 (needs 5 uploads) |
| Uploads by users (60 days) | about 340 | approved 131, rejected 98, duplicate 45, waiting 1 | - | 66 (22 people) stopped before choosing a language; delivery of notices is not logged |
| Share button, new inline | since 12-22 | no `pick`/`sent` from segment `user` yet | - | 2 days, cannot tell |

## 3. Dead ends

A tap with no new meme or popup within 60 s, 10-24 to 12-23. Scripts `A-dead*.py`.

| Measure | Value |
|---|---|
| Taps | 435,299 by 618 people |
| Dead taps | 602 (0.14% [0.09, 0.21]), 86 people |
| With no newer unanswered meme below (real dead ends) | 532, 80 people, **about 21 people a week** |
| By week (all dead taps) | 0.06-0.29%; last three weeks 0.08-0.13% |
| By hour UTC | 0.04-0.25%, no outage hour; no 5-minute window with 3 or more people |
| Fresh meme (<10 min old) | 429 taps, 74 people: cause not recorded |
| Skip on a meme older than 10 min | 67 taps, 16 people: old-message bug, fixed 12-22 and 12-23 |
| Who | top 5 people, all with 55,000+ lifetime sends, have 45% |
| What rescued it | 60% of next sends were a push; 25% tapped again within 5 min, 43% within 30 min, 92% within 24 h |

**Return afterwards** (`A-deadndr.py`), same person, same taps-per-day bin:

| Exposure | Days / people | Next day | Days +1..+7 |
|---|---|---|---|
| Day has a dead end | 308 / 74 | +0.4 pp [-4.6, +4.9] | +0.3 pp [-1.0, +1.5] |
| Last tap of the day is a dead end | 81 / 45 | -0.1 pp [-10.7, +8.9] | +0.2 pp [-3.5, +3.0] |

## 4. Defects, by proof

| # | Defect | Where | People a week | Smallest fix |
|---|---|---|---|---|
| 1 | A press whose reaction is already stored gets nothing. On a like the webhook also removes both buttons, so nothing is left to press. Happens after `/last`, the caption link, a friend's link to a seen meme, or on old messages | `tgbot/handlers/reaction.py:58-59`, `recommendations/service.py:69-83`, `tgbot/router.py:28-41` | 2 people (7 presses) in the 7 h of `user_action`. Exposure upper bound about 11 (`/last` and own link with no new meme) | treat a repeat older than 10 s as new: add `OR reacted_at < now - 10 s` to the update condition |
| 2 | A press on a meme with no row gets nothing (sent but not recorded) | same lines | 2 people in 7 h | if no row in either table, still call `next_message` |
| 3 | The caption link under your own meme re-sends the same meme, usually already rated | `senders/meme_caption.py:15`, `handlers/start.py:220-226` | 286 opens, 80 people in 8.6 weeks; 84 on a rated meme; 48 got no new meme for 10 min (20 people) | if sharer is the user, skip the shared meme and call `next_message` |
| 4 | `/lang` then "done" deletes the menu and sends nothing to anyone with history | `handlers/language.py:275-276` | about 1 (13 uses, 6 people in 8 weeks had no new meme) | delete the two lines |
| 5 | A Telegram timeout on a new meme ends in silence: raise, then the error handler returns without a word | `senders/next_message.py:112-119`, `handlers/error.py:27-33` | path proven; share of the 429 unexplained fresh dead ends unknown | first record it (one `user_action` row), decide after a week |
| 6 | "Out of memes" has no button, and nobody counts it. The handler for its old button is dead code | `senders/alerts.py:9-15`, `handlers/alerts.py:14-35` | not logged, cannot tell | record it; add `/lang` or a retry button (UI, needs approval) |

Found and **already fixed**: dead user_info cache (08-09 to 12-21), skip on old messages (12-22, 12-23), newcomers with no meme (10-31), bare `/start` with no meme for very heavy users (155 cases, 15 people; 1 since 12-07).

## 5. Proposals

1. **Every press gets a meme** (defects 1, 2, 4). Touches about 2-12 people a week. Expected NDR: 0. Ceiling: dead-end days are 308 of about 5,500 user-days (5.6%); even the top of the interval (+4.9 pp) gives +0.27 pp NDR, about +0.3 DAU. Risk: a double tap older than 10 s gives an extra meme. Measure: silent presses in `user_action` go to about 0, one week.
2. **Own caption link gives the next meme** (defect 3). About 3-9 people a week. NDR and DAU: 0, same ceiling. Risk: a person who checks their own link no longer sees that meme. It changes visible behaviour: needs Dan's yes. Measure: `/start m_<own>` followed by a meme, one week.
3. **Record dead ends** (defects 5, 6): one row for a failed send and for "out of memes". No user-visible change, NDR 0. After one week we know the cause of about 50 dead ends a week.

Not proposed: anything on push delivery. Fixing all of the 2-3% misses changes too few pushes to see.

## What I could not check

- Cause of the fresh-meme dead ends: Sentry CLI is not signed in, app logs reach back only minutes.
- Silent presses before today: they leave no row. `user_action` started 2026-12-23 15:25 UTC.
- Delivery of upload, invite, weekly and crash messages: not logged.
- The 1,000 popup and moderator invite since the fix: too few days.
- Group chats: not measured.
- Telegram's own delivery (muted chat, notification seen).
