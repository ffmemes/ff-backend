# G. Outside evidence: what raises next-day return

2026-12-23. Web sources, the Bot API docs, the ohldbot bot store, one script on the local extract (`sql/G-1-reach.py`).

## Answer

**Nothing outside promises a 10x.** The best randomised results for feeds and notifications are small: about +0.5% daily users from choosing notifications better, a few percent relative from streak changes, and "no loss" from sending fewer. Telegram has no unused feature with published evidence that it brings people back.

At our size most of these effects cannot be measured:

| 8-week test, next-day return (baseline 56.7% +/- 3.3, 5,382 user-days, 593 users) | Smallest effect we can see (80% power) |
|---|---|
| Split people 50/50 | 9.5 points |
| Split each user-day 50/50 (only for effects that do not carry over; optimistic) | 3.8 points |

## 1. Evidence

"Relative" = percent of the baseline, not points. "Fit" = how well it carries over to a meme bot with about 100 DAU.

### Randomised

| Finding | Effect and size of test | Source, year | Fit |
|---|---|---|---|
| Duolingo picks the reminder text with a bandit | DAU +0.5%, new-user next-day-type return +2%, lessons +0.4% (relative). Millions of users, strong baseline | [Yancey and Settles, KDD](https://research.duolingo.com/papers/yancey.kdd20.pdf), 2020 (read) | Medium. Our pushes are memes, not texts. At 100 DAU +0.5% is half a person |
| Twitter decides whether each push is worth sending | 5.8% fewer sends: opens +8.0%, DAU +0.20%. 13% fewer: opens +14.5%, DAU -0.34%. Sending everything: DAU +0.4 to +0.5%, opens -12 to -16% | [O'Brien et al.](https://arxiv.org/abs/2202.08812), 2022 (read; sample size not given) | Low to medium. Volume moves DAU by well under 1% |
| LinkedIn chooses notifications with offline RL | Volume -1.7%, sessions +0.24%, weekly users +0.18% | [Prabhakar et al.](https://arxiv.org/abs/2207.03029), 2022 (read) | Low. Tiny effects |
| Facebook sends far fewer notifications, over a year | Visits fell first, then ended above control. No numbers I could read | [Analytics at Meta](https://medium.com/@AnalyticsAtMeta/notifications-why-less-is-more-how-facebook-has-been-increasing-both-user-satisfaction-and-app-9463f7325e7d), 2022 (page refused the fetch; direction confirmed in [this 2026 review](https://arxiv.org/abs/2608.08043)) | Direction only |
| Duolingo "streak wager" | Return on day 7 +14% (day 1 and 14 up, not given). No sample size | [Duolingo blog](https://blog.duolingo.com/how-streaks-keep-duolingo-learners-committed-to-their-language-goals/), 2017 (read) | Low to medium. A learning goal is not a meme feed |
| Duolingo weekend streak protection | 4% more likely to return a week later, 5% less likely to lose the streak | same post | Same |
| Duolingo makes the streak easier to keep | Day-14 return +3.3%, daily users +1% (relative) | [Duolingo blog](https://blog.duolingo.com/improving-the-streak/), 2020 (read) | Same |
| Kuaishou ranks videos to shorten return time | Next-day return +0.053%, 7-day +0.063%, DAU +0.2% after 100 days | [RLUR paper](https://arxiv.org/abs/2302.01724), 2023 (read) | None at our size |
| Alcohol app, daily notification, micro-randomised | Opening within 1 hour 3.5x (95% CI 2.9-4.3), n=566. Time until people stopped using it: no significant difference, but that part was underpowered (about 100-120 per policy, 372 needed; median 11 days with notifications, 7 without) | [Drink Less trial](https://pmc.ncbi.nlm.nih.gov/articles/PMC10337295/), 2023 (read) | Same shape as our 15m/24h result (return now, later effect unproven) |
| Video site, a nudge from another user | Recipient uploads within 24 h +13% (1.3 points). n=993,676 creators | [Zeng et al., Management Science](https://pubsonline.informs.org/doi/fpi/10.1287/mnsc.2022.4622), 2023 (search summary of the appendix) | Low. Measures uploading, not watching; needs a social graph |
| Phone operator, proactive "keep you" message | Churn rose from 6% to 10%. n=65,000 | [Ascarza et al., JMR](https://business.columbia.edu/faculty/research/perils-proactive-churn-prevention-using-plan-recommendations-evidence-field), 2016 (search summary) | Caution only: win-back can push people out |
| Broken streaks, 7 lab studies | Showing a broken streak lowers later engagement; a way to repair it softens this. Effect sizes not read | [Silverman and Barasch, JCR](https://udspace.udel.edu/items/42ce576b-8e1f-429a-8541-e29e48dbcfbb), 2023 (summary) | A warning for any streak without repair |

### Description only (not an effect)

| Finding | Source | Note |
|---|---|---|
| Duolingo's growth model: the retention of current users (CURR) has 5x the DAU effect of the next lever in their simulation; they raised it 21% in four years | [Mazal](https://www.lennysnewsletter.com/p/how-duolingo-reignited-user-growth), 2023 (read) | A way to choose a target, not a tactic. Here our regulars already are half of user-days |
| Returning users (30+ days away) are a separate state; they are about 20% less likely than new users to still be there 7 and 14 days later | [Duolingo blog](https://blog.duolingo.com/back-from-the-brink-what-duolingo-learned-about-its-resurrected-users), 2017 (read) | Ours are worse: next-day 17.8% after 28+ days against 46.9% for days 1-6 |
| Pinterest sent resurrected users 17% more and dormant users 3% fewer notifications; weekly users +1% | [Pinterest Engineering](https://medium.com/pinterest-engineering/user-state-based-notification-volume-optimization-7764118f73ff), 2020 (search summary only) | Test of the whole budget system, not of resurrected users alone |
| Widget owners keep coming back more | [Duolingo blog](https://blog.duolingo.com/widget-feature/), 2023 (read) | No number, not randomised. Reject |

### Rejected or not found

- **Daily fixed set ("today's 10"):** no published test with numbers found. Our heavy users tap about 100 memes a day, so a cap would remove use.
- **Send-time personalisation:** only vendor open-rate claims (Airship, Segment "800%", Klaviyo). Nothing on DAU or return. Our own data shows no hour effect.
- **Friend streaks "+22%":** Duolingo's own comparison of users with and without one, not a test.
- **Win-back campaigns:** vendor case studies without holdouts. Our `monthly_reminder_v1` holdout (+7.0 points 30-day return, +2.4 points blocks) is better evidence than anything I found.
- **iFunny/FunCorp push tests:** the article refused the fetch; the search snippet says fewer pushes lowered retention, with no numbers. Not used.
- **Snap, Instagram friend-activity notices:** no numbers found. Instagram [says](https://engineering.fb.com/2022/10/31/ml-applications/instagram-notification-management-machine-learning/) it sent much less with no engagement loss, without figures.

## 2. Telegram

Checked against `core.telegram.org` (Bot API 10.5, 2026-11-22) and `src/`. "Used" = what the code does today. Rows without a version are long-standing methods. Sources: [changelog](https://core.telegram.org/bots/api-changelog), [API](https://core.telegram.org/bots/api), [features](https://core.telegram.org/bots/features), [Mini Apps](https://core.telegram.org/bots/webapps).

| Feature (docs) | Used here? | Can it raise next-day return? | Cost |
|---|---|---|---|
| Reactions on messages as input (`message_reaction`, 7.0, 2023-12-29) | No handler. `allowed_updates=ALL_TYPES`, so updates may already arrive and be dropped (`user_action_log.py` ignores them) | Not by itself. It is one more like signal | 1 h. The docs say the bot "must be an administrator in the chat"; whether private chats deliver it must be tried on a test bot |
| Message effects (`message_effect_id`, 7.4, 2024-05-28, private chats) | No | No evidence. Plays when the chat is opened, so it cannot bring anyone in | 1 line |
| `disable_notification` | Only on one mod-chat pin | Not return. Maybe fewer blocks: notification still shows, without sound. No outside evidence | 1 line |
| Pin in private chat (`pinChatMessage`, always silent) | Only source poll | No: no notification, seen only after the chat is opened | small |
| Delete an old unread push (`deleteMessage`, only under 48 h) | Only when an edit fails | No evidence. Less clutter. 4,448 of 21,324 pushes (20.9%) landed on an unread one younger than 48 h. Dan's rule keeps the DB row | small |
| Edit a push in place (`editMessageMedia`) | On skip | No: an edit gives no notification, so it cannot call anyone back | small |
| Draft streaming (`sendMessageDraft`, 9.3, 2025-12-31; all bots 9.5, 2026-03-01) | No | No: a 30-second text preview for AI answers | - |
| Media groups | Moderators only | No: a group cannot carry like/next buttons | - |
| Mini App and home screen shortcut (`addToHomeScreen`, 8.0, 2024-11-17) | No | Possibly: an icon is a daily cue. Evidence is only Duolingo's widget description | Weeks: a second product and a new UI |
| HTML widgets in a message (`sendWidget`, 10.4, 2026-11-09; private chats only in production) | No | No evidence. Interactive cards, no home screen presence | days, new UI |
| Stories (`postStory`, 9.0, 2025-04-11) | No | No: only on behalf of a connected business account. Mini Apps can only open the story editor (`shareToStory`) | - |
| Attachment menu | No | Not available: approved bots only | - |
| Topics in private chats (9.3, 2025-12-31; 9.4, 2026-02-09) | No | No | - |
| Chat menu button | Default commands | Only as a Mini App entry | 1 line |
| Inline mode | Yes (share) | Done | - |
| Guest mode (10.0, 2026-05-08): answer when @mentioned in any chat | No | Reach in friends' chats, more a growth path than return. No evidence | 1 day, visible |
| Business connection / chat automation (7.2, 2024-03-31) | No | The base of the "streak between friends" bots below. Needs users to connect their account | weeks |
| Suggested posts (9.2, 2025-08-15) | No | No: channel direct messages | - |
| `my_chat_member` | Yes (block/unblock) | Already used | - |
| Broadcast limits, paid broadcasts (7.11, 2024-10-31) | Not needed | No: free limit about 30/s; paid needs 100k MAU and 100k Stars ([FAQ](https://core.telegram.org/bots/faq)) | - |
| Gifts, emoji status, rich and ephemeral messages | No | No evidence; emoji status needs a Mini App permission | - |

## 3. Other bots (ohldbot store)

**What they send on later days: the store cannot say.** Stored dialogues are sessions of a few seconds after `/start`; broadcasts and earlier history are left out of the search index. In the runs I opened (@chatbot, @voprosy, @taro_mem_bot, @MessageAnonBot, @chatruIetkabot, @FlameStreakBot) there is no message from a later day.

| Bot | Kind | Monthly users | What the stored first contact shows |
|---|---|---|---|
| @chatruIetkabot | anonymous chat, RU | 513k (2026-10-23) to 1.99M (+287%) | gender and age form, VIP, invite for VIP hours |
| @MessageAnonBot | anonymous chat, RU | 766k to 1.83M (+139%) | same flow |
| @bibinto_bot | dating | 966k to 2.37M (+145%) | not opened |
| @chatbot | anonymous chat, EN | 1.85M (Jul) to 1.60M | partner search, VIP |
| @voprosy | anonymous questions, RU | 1.21M to 1.23M, flat | a personal link to put in a profile: friends' messages are the reason to return |
| @taro_mem_bot | daily "meme prediction", RU | 162k (Dec 2025), 808k (Sep), 250k now; jumps a lot | "a personal prediction every day with a meme"; has a notification settings command |
| @seriychikkbot, @FlameStreakBot | streak with a friend, RU | 137k; 65k (Nov) to 27k (Dec) | connect to your chats, keep a daily "flame" |
| @Vinoriousbot | jokes and videos, RU | 342k, the same value in every reading since January | not opened |

The growing ones give a person **another person** as the reason to return (chat, question, streak partner). That is a product change, not a touchpoint fix, and MAU says nothing about their return rate.

## 4. Pushes on unread pushes (our data, description only)

21,324 pushes to 1,524 users since 2026-10-19, without the last 8 days for this table. Intervals 95%, clustered by user.

| Unread pushes already in the chat | Tapped within 24 h | Pushes a week |
|---|---|---|
| 0 | 66.6% +/- 4.5 | 1,677 |
| 1 | 33.2% +/- 2.6 | 474 |
| 2 | 28.1% +/- 2.6 | 198 |
| 3 | 18.2% +/- 3.2 | 75 |
| 4 or more | 11.9% +/- 3.3 | 53 |

Who gets an unread pile differs from who does not, so this is not the effect of the pile. It does show that pushes on unread chats are still tapped often, so "never stack" would cost taps.

## 5. Five ideas, ranked (evidence x fit x low cost)

NDR = next-day return. DAU arithmetic uses 5,382 user-days in 56 days (96 a day).

| # | Idea | Honest expected effect | Cost | Tested already? |
|---|---|---|---|---|
| 1 | **Better choice of the pushed meme** (bandit). Do not build more: finish `dormant_push_exploration_v1` (254 people enrolled, final readout 2027-02-01) | Duolingo's +0.5% DAU is +0.5 people a day; NDR +0.3 points at most. Not measurable | none now | Running |
| 2 | **Returning user (28+ days) starts on proven memes** for the whole first visit. No visible UI change | 0 to +3 points for this group (309 user-days in 58 days, 37 a week). +3 points = 1.1 more next-day visits a week = +0.16 DAU | a day | Not for returners. For newcomers proven hits beat fresh ones (`cold_start_fresh_viral_v1`, first tap 60% vs 48.5%) |
| 3 | **Show a streak in the existing daily reward message**, with a way to repair it. Needs Dan's approval (visible text) | 0 to +2 points for mid users (45.4%, about 200 user-days a week). 4% relative = 1.8 points = 3.7 visits a week = +0.5 DAU | hours; repair is more | No experiment. This morning's research saw no streak effect and said no test could see one |
| 4 | **Send the late, block-heavy pushes silently** (`disable_notification` on 1w and monthly). Aim: blocks, not return | About 129 pushes a week. NDR 0. Blocks: unknown. Monthly reminder blocks were 2.87% vs 0.43% holdout; about 940 per arm can see a fall from 2.9% to 1% | 1 line | No. No outside evidence |
| 5 | **Tell the sharer when a friend opens their meme** | NDR about 0 now: 11 sharer-meme pairs with a friend's click in 28 days (13 people), 3 a week (`docs/product/decision-log.md`, 2026-12-22) | hours, visible text | No. Revisit after the 2027-01-22 share check |

Not recommended: a daily cap, a Mini App for the home screen icon alone, message effects, cutting all pushes to unread chats.

### Time to measure (ideas 2 and 3)

| Test | Needed | Our traffic | Weeks |
|---|---|---|---|
| Returners, 17.8% to 20.8% | about 2,700 per arm | 37 a week | about 145 |
| Returners, 17.8% to 27.8% | about 280 per arm | 37 a week | 15 |
| Streak, +2 points | far below the 9.5-point floor | - | cannot tell |

So 2 and 3 can only be shipped on judgement with a guard against harm.

## Not checked

- Later-day messages of other bots. Following them needs a test account that stays subscribed for days (I did not start any interaction).
- Whether `message_reaction` arrives in private chats.
- Full texts of the Meta, Pinterest, Ascarza, Zeng and Silverman sources (marked above).
- Snap and widget A/B results: none found.
