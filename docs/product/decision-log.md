# Product decision log

What we saw, what we decided, how we will know it worked. Newest first.
A/B tests live in [`experiments/`](../../experiments/README.md); this file is for
product changes shipped without a split. Add the result under the entry on its check date.

## 2026-12-23: no source twice within four memes, faster start for new users

**Trigger.** Dan asked that two memes in a row never come from the same source and that the feed never gets stuck in one source.

**Observed** (production, 14 days before the change)

- Nothing limited repeats. Same source as the previous meme: 6.0% of sends for regular users, 13.2% in the moderator pool, 54% in `cold_start_adapt` (three in a row: 1.0% and 36%).
- `cold_start_adapt` multiplies the score by likes minus skips of a source without an upper limit. For 3 of 6 real new users 14-15 of its first 15 memes came from one source.
- New users got the adapted plan at meme 16, not at meme 6: the queue was refilled at 8 memes, so memes were picked about ten sends before they were shown.
- Which source brings people back on a later day cannot be measured: over a year the per-source effect on return does not repeat between two halves of the data. So no source is judged by retention.

**Decided**

1. A source returns only after three memes from other sources, for everyone, moderators too.
2. `cold_start_adapt` takes the best two memes of every source, then the next two.
3. Users with fewer than 30 memes refill at 3 queued memes.
4. Every refill and push writes a `recommendation_batch` row, so the next feed change can be compared.

No A/B test: at about 200 weekly users the effect on return cannot be detected, and the simulation shows no loss of quality.

**Check on 2027-01-13**

| Metric | Before | Expected |
|---|---|---|
| Same source as the previous meme, regular / moderator pool / adapt | 6.0% / 13.2% / 54% | near 0 |
| First adapted meme for a new user | 16th | 11th |
| Like rate, regular users | 45.7% | not below 44% |
| New users who reach 5 memes | see `docs/analyst/onboarding-funnel.sql` | not lower |

## 2026-12-23: a meme keeps its own language, two weak sources are off

**Observed**

- The parser put the source's language and raw caption back on a meme at every pass, over the language read from the picture. 2,978 memes had the wrong language and 12,991 a raw caption.
- People who read only Russian like English-text memes from Russian channels less: 31% against 41%, -5.8 pp [-10.2, -3.2] in the same person.
- `c4misc` and `gundomrays` get clearly fewer likes than other sources from the same people.
- Uzbek-app users: 0 power users of 428, 58% block within a day. There are only four live Uzbek humour channels, all video with ads.

**Decided**

1. The parser only adds new memes, it never rewrites existing ones (#445). Old values were repaired once in production.
2. `c4misc` and `gundomrays` are snoozed (801 memes). To undo, set `parsing_enabled` with `scripts/admin/advance_source.py`.
3. No Uzbek section for now.
4. Lifecycle (`new`, `active`, `dormant`, `churned`) is the view `v_user_lifecycle`. It is separate from the role in `user.type`, so no rule for moderators or blocked users changes.

**First effect.** In a simulation on the same day about a third of the memes picked for nine active users were repaired ones that had been hidden from them.

## 2026-12-22: the share button sends the meme itself

**Trigger.** Dan pressed the share button and the friend's chat got a link with "Посмотри мем".

**Observed** (production, 28 days before the change)

- Shares with a click from someone else: 11 (sharer, meme) pairs, 13 people. The 28 days before
  that: 33 pairs, 26 people. New users from them: 5 and 14.
- How many links were sent is unknown: Telegram does not report it for links.

**Decided** (Dan)

1. The button opens the chat picker and sends the meme itself with a "more memes" button, for
   everyone. This replaces the planned 50/50 test `inline_share_v1`, so there is no control group.
2. `INLINE_SHARE_ENABLED=false` brings the link back.

**Check on 2027-01-22**

| Metric, 28 days | Before | Expected |
|---|---|---|
| Pairs with a click from someone else (`s_` and `m_` links) | 11 and 33 | above 33 |
| New users from shares | 5 and 14 | above 14 |
| Memes sent (`sent_` rows) | not measured | first number |

Fewer than 11 pairs would mean friends laugh in the chat and never open the bot.

## 2026-12-21: achievement popups and moderator invites fire on time again

**Trigger.** Found while profiling the tap handler.

**Observed** (production, read-only)

- Since 2026-08-09 (commit c75e11ef) `get_user_info` returned rows without two keys that its Redis
  cache requires, so every tap skipped the cache and read the counters from Postgres.
- `user_stats.nmemes_sent` moves in steps, when the stats job runs. The popups for 10, 100 and 1000
  memes need an exact count, so most were missed: 102, 83 and 57 sent in May to July, 6, 5 and 4 in
  September to November.
- The moderator invite (every 500th meme, Russian-language users) uses the same counter. While the
  counter is stuck one below a milestone, every tap sends the invite again. Simulated on 60 days of
  reactions: 639 invites to 51 users with the stale counter, 801 to 177 users with a live one.
- The daily reward counts reactions live and kept working: paid on 99% of user-days with 10+
  reactions in July, 89% to 93% in September to November.

**Decided** (Dan approved the popups; the invite change follows from the same fix)

1. Restore the two keys. The counter grows by one per tap again, so popups and invites fire once.
2. Texts and thresholds stay as they are. No catch-up: users already past a threshold get nothing.

**Check on 2027-01-21**

| Metric | Before | Expected |
|---|---|---|
| Achievement popups per month | 4 to 6 | at least 50 |
| Daily rewards / user-days with 10+ reactions | 89% (November) | not below 89% |

## 2026-12-21: meme scores from each user's full history

**Trigger.** Found while cutting the cost of the stats jobs.

**Observed** (copy of production, 2026-12-21)

- Since 2026-03-27 (commit c4f8763a) the 15-minute meme_stats job built each user's like baseline
  only from their reactions to the memes in that run's 3-hour window. Few users have 10 such
  reactions, so most reactions were dropped, and the rest were compared with a partial baseline.
- Mean `lr_smoothed` of rated ok memes: -0.160 stored, -0.058 from full history. The order is
  mostly kept (Spearman 0.93 to 0.96).
- Pools behind score thresholds were starved. `goat` (`lr_smoothed` >= 0.20): 59 memes, 1,798 from
  full history. Recent cold-start explore (>= 0.10): 106 against 3,164. `engagement_score` > 0:
  33k against 118k. In 14 days regular users got 183 `goat` sends and 89 `cold_start_explore`.

**Decided** (Dan: no A/B test, compare before and after)

1. The 15-minute job writes counts only. The hourly heavy flow recomputes `lr_smoothed` and
   `engagement_score` of every meme from full history: one pass over the table, about a minute,
   only changed rows are written. A new meme gets its scores up to an hour later.
2. Thresholds stay as they are.

**Check on 2027-01-05** with [`lr-smoothed-full-history.sql`](../analyst/lr-smoothed-full-history.sql)

| Metric | Before (14 days to 2026-12-21) | Expected |
|---|---|---|
| Regular-user feed like rate | 45.6% (100k sends) | not below 44.5% |
| `lr_smoothed` engine like rate | 46.1% | at least 46% |
| `goat` + `cold_start_explore` sends | 272 | more, like rate at least 42% |
| New users with 10 reactions on day one | 30% (23 users a week) | too few users; watch only |
| New users back on days 1 to 7 | 13% | too few users; watch only |

If the feed like rate falls by more than 1 pp, raise `GOAT_MIN_LR` and
`COLD_START_EXPLORE_MIN_LR_SMOOTHED` until the pools are back to their old sizes.

## 2026-12-18: moderators pick the best memes, not label everything

**Trigger.** Moderators got an Iranian meme in the ru/en feed, and four of them had to skip it.

**Observed** (production, read-only)

- Describe Memes took the text "Nov 1381" for English and moved a `fa` meme to the `en`
  audience. 309 memes from `fa`/`hi`/`am` sources had changed language. Persian memes moved
  to `en` get 17% likes, against 41% for memes from English sources.
- Active users in the last 30 days: 2 with `fa`, 4 with `hi`, 0 with `am`.
- Moderators get 56% of all feed sends and like 22% of them. Regular users like 45%.
- 73% of `low_sent_pool` sends went to memes that the first moderator had already skipped.
- The first moderator skips 76% of new Russian memes. Regular users later like those memes
  40% of the time, against 44% for memes whose first vote was a like.
- Source history plus the forward rate of the original post predict a meme's like rate before
  any bot reaction (Spearman 0.27, last 30 days, Russian). Top fifth 41% likes in the feed,
  bottom fifth 31%. Views of the original post do not predict it (0.03).
- Memes in the top quarter by forward rate get about 5x more share clicks per 1k sends than the
  bottom quarter. Small sample: 18 clicks against 3 in 150 days.
- Share clicks are rare: 125 in 150 days, 2 to 6 a week lately.

**Decided**

1. A meme from a `fa`, `hi` or `am` source keeps its language (PR #426).
2. 16 sources snoozed, 17,978 memes left the feed: all 11 `fa`/`hi`/`am` sources, plus five
   Russian ones that are 4 to 5 pp below the same users' average (95% interval clustered by user
   and meme): `kenobimemes`, `smallpisi`, `mvkpsn`, `puernoe`, `onion_sorrow`. To undo, set the
   source back to `parsing_enabled` with `scripts/admin/advance_source.py`.
3. Moderators see unseen memes first, then memes with at least as many likes as skips, until a
   meme has 10 reactions. If the first vote is a skip, no other moderator gets the meme. The check
   runs on live votes when the queue is built and again right before sending.
4. `explore_budget_v1` is removed. It was killed on 2026-11-22 but kept assigning users.

**Cost we accept.** About half of the future hits (at least 15 regular-user reactions, at least
half likes) got a skip as their first vote: 507 of 975 over 46 days. One skip is a noisy signal.
We trade these for moderator time, because we have far more memes than sends to new users.

**Check on 2027-01-08** with [`moderator-first-look.sql`](../analyst/moderator-first-look.sql)

| Metric | Before (14 days to 2026-12-17) | Expected |
|---|---|---|
| Moderator like rate | 22% | at least 30% |
| `low_sent_pool` share of moderator sends | 67% | under 30% |
| Regular-user like rate | 45% | not below 43% |
| New hits per week (20+ reactions, at least half likes) | 67 to 120 | at least 45 |

If hits fall below 45 a week, ask for two skips instead of one before dropping a meme.

**Next**

- Use source history and forward rate to choose which new memes moderators see at all. Forwards
  are read about 23 hours after posting, so new memes would have to wait for a day.
- Today the parser picks the top 5 of the last 10 posts by views, which do not predict likes.
  Compare with forward rate.
- The `low_sent_pool` skip-rate alert needs 10 pool sends per meme and will now rarely fire.
  Remove it if it stays silent until the check date.

## 2025-10-12: share button under every meme

**Decided.** A persistent "share" button under every meme links back to the bot through the
same deep link as the caption. Telegram strips callback buttons (like / next) from forwarded
messages but keeps URL buttons, so the button should survive forwards and bring viewers to the bot.

**Check.** Roll back if it hurts the meme experience. (Moved from the README on 2026-12-20.)
