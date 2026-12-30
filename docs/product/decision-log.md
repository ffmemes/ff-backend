# Product decision log

What we saw, what we decided, how we will know it worked. Newest first.
A/B tests live in [`experiments/`](../../experiments/README.md); this file is for
product changes shipped without a split. Add the result under the entry on its check date.

## 2026-12-30: memes that people send to friends go first

**Trigger.** Dan: show the memes a person is most likely to send to someone. The more different people a meme brought back to the bot, new or not, the higher it ranks. Pressing Share is a strong sign too. We have few signals, so none is filtered out.

**Observed** (production, sends of the feed without `low_sent_pool`)

- A meme that had already brought one person through its share link brought the next ones about ten times more often: 0.85 against 0.063 people per 1,000 sends (split at 2026-07-01), 0.62 against 0.066 (split at 2025-10-01).
- Forwards per view of the original post predict it as well: 0.03 people per 1,000 sends in the lowest two fifths, 0.13 in the highest.
- It costs no likes. Same people, same engine: memes that brought someone +0.1 pp (1,998 answers since October), the top fifth by forwards +1.4 pp, the lowest fifth -3.1 pp.
- Links under the posts of our own channels do not predict sharing inside the bot (2 people in 21,000 sends), so they are not in the weight.

**Decided.** `meme_stats.share_weight`, recomputed every hour, multiplies the score of every feed engine:

- 0.8, 0.9, 1.0, 1.1 or 1.2 by the fifth of forwards per view, 1 when unknown (42% of sends: VK, uploads, posts younger than a day or two);
- times 1 + ln(1 + people who pressed Share or came through the link): 1.7 for one person, 2.1 for two. A merged copy counts for its original.

`recently_liked` had no score and gave the newest memes. It now gives memes that somebody shared first, the two lowest fifths last, and the rest from the newest as before: new memes, VK and uploads have no forward count and must not lose their place. The two cold start engines and retention pushes are not changed.

**Replayed on 24 active users** (top 15 of each engine): expected people per 1,000 sends 0.07 to 0.09 before, 0.18 to 0.41 after, 0.10 for `goat`; the engine's own score keeps 92 to 98%.

**The price.** Memes without a forward count (VK, uploads, the newest posts) lose places to the top two fifths in the other engines. An author can lift an own upload by pressing Share once.

**Fixed on the way.** A hand-typed link with a too long meme number stopped the hourly stats job until its row was deleted. Nobody had sent one yet.

**Check on 2027-01-27**

| Metric, 28 days, regular users | Before | Expected |
|---|---|---|
| Feed memes from the top fifth by forwards, of those with a known count | 20% | 30% or more |
| Feed memes that had brought or been shared by someone | 0.9% | 4% or more |
| Feed like rate, `python scripts/ff.py ab 2026-12-30 --days 28` | same people before | not lower by more than 1 pp beyond the placebo |
| Like rate by engine: `lr_smoothed`, `recently_liked`, `best_uploaded_memes`, `like_spread_and_recent`, `es_ranked` | 50.9, 46.0, 45.8, 48.5, 50.4% | none lower by more than 2 pp |
| Feed memes without a forward count | 42% | not below 30% |
| People who came through a meme link | 17 (26 clicks) | more; 30 would be a clear sign, under 30 says nothing |

The fresh queue and the return of `goat` (entry below) shipped the same evening, so the total like rate shows all three together. The rows by engine tell them apart: if one of these engines falls, take the weight out of that engine.

## 2026-12-30: only unseen memes are picked, a new session gets a fresh queue

**Trigger.** Dan: a meme the person has already seen must not even get into the queue, and every new session should use what the last one taught us.

**Observed** (production, 2026-12-27 to 12-30)

- `goat`, the all-time best memes, looked back only 30 days for "already seen". 5,266 of its 5,519 queued memes were already seen and were thrown away when taken. The best memes of the bot were 402 of about 130k sends in a week, with a like rate of 61%.
- Since the queue lives 48 hours (2026-12-23), 21% of the memes shown to regular users were picked more than an hour before.

**Decided**

1. `goat` uses the same filter as every other engine: no meme that was ever sent to this person. The query also got faster (20 to 70 ms on eight active users). Every engine now has a test with a meme sent 400 days ago.
2. If the last batch is older than 30 minutes, the pause that splits sessions, the queue is replaced by a new batch. The first meme after a pause still comes from the old queue, so nobody waits; the new batch is picked while the person looks at it. If nothing new is found, the old queue stays. Memes a moderator asked for with `/show` stay too.

**The price.** `goat` can take up to 7 to 10% of the feed of active users instead of 0.3%, so the readouts of 2027-01-05 and 2027-01-06 below should use data up to 2026-12-30.

**Check on 2027-01-13**

| Metric | Before | Expected |
|---|---|---|
| Queued `goat` memes already seen | 95% | under 2% |
| `goat` share of regular sends, like rate | 0.3%, 61% | 4% or more, at least 45% |
| Shown memes picked over an hour before | 21% | under 5% |
| Like rate of memes 2 to 9 of a session minus memes 10 to 40, same people (87 regular users, 7 days) | +2.2 ± 0.6 pp | not lower |
| Regular-user feed like rate, `python scripts/ff.py ab 2026-12-30` | same people before | not lower by more than 1 pp beyond the placebo |
| Taps over 800 ms after a pause of 1 to 48 hours | see 2027-01-06 | no change |

If the like rate falls, lower the `goat` weight in `src/feed_turn/planner.py` first.

## 2026-12-30: the word "мемы" in the bot name

**Trigger.** Fewer people find the bot by themselves: 239 a month without a link in the first half of 2025, 82 a month in September to December 2026. The Russian name was "Фаст Фуд Мемес", without the plain word "мемы".

**Decided** (Dan approved the texts). Set through `setMyName`, no code involved.

| Telegram language | Before | Now |
|---|---|---|
| `ru` | Фаст Фуд Мемес | Фаст Фуд Мемес / Мемы |
| `uk` | Fast Food Memes (default) | Фаст Фуд Мемес / Меми |
| all others | Fast Food Memes | no change |

No Uzbek name, although `uz` is the third largest group of new people: we have no Uzbek memes, and only 20 of 78 new people in 120 days rated any meme.

**What we do not know.** Telegram documents the username as used in search and says nothing about the name. So this is a cheap try, not a fix with a known cause. Do not change the name often: one developer [reports](https://qna.habr.com/q/1304778) a wait of 35,118 seconds after setting it for many languages.

**Check on 2027-01-27**

New people without a link (`user_tg.deep_link` empty), by Telegram language, in 28 days:

| 28 days ending | `ru` | `en` (name unchanged) |
|---|---|---|
| 2026-10-07 | 25 | 25 |
| 2026-11-04 | 24 | 29 |
| 2026-12-01 | 12 | 28 |
| 2026-12-29 | 26 | 16 |

- `ru` at 40 or more while `en` stays under 35: the name helped, keep it.
- `ru` at 30 to 39: unclear, look again after 28 more days. New Year holidays can move both groups.
- `ru` under 30: no visible effect. Leave the name and stop working on it.

## 2026-12-29: no more dead ends, exact copies are merged, bad memes go off by hand

**Trigger.** Dan asked whether the December changes helped, what loses new people, and to act on what moderators report in their chat.

**Observed** (production; numbers in [the readout](../analyst/readouts/2026-12-29-december-changes.md))

- A person who sent the bot a text got no answer, and an unknown user who sent a picture got an error. The feed stopped there.
- 1,916 live memes were exact copies of another live meme. In 30 days 187 people got about 3,100 repeats. Copies are the most common complaint of the moderators.
- Of 16 moderator complaints checked by eye, 12 were right and 7 of those memes were still shown.

**Decided**

1. Any text or refused upload in a private chat continues the feed with the next meme (#464). No new words on the screen.
2. A new picture with the same hash, type and language as a live or rejected meme becomes its duplicate (#465, [experiment](../../experiments/2026-10-31-phash-shadow-dedup.md)). A copy of a rejected meme does not come back. The same picture with a different caption is a different joke and stays.
3. 20 memes viewed by hand were switched off (17 `rejected`, 3 `ad`). An agent may switch off single memes it has looked at, up to 15 a week, and bring back only what it switched off itself (#468). A source is switched off only by Dan or a moderator vote.
4. The weekly feed task reads new complaints with [`mod-chat-inbox.sql`](../analyst/mod-chat-inbox.sql).

**Check on 2027-01-26**

| Metric, 28 days | Before | Expected |
|---|---|---|
| Live exact copies (same hash, type, language) | 1,916 | under 50 |
| People who got a repeat of a picture | 187 | under 40 |
| Moderator complaints about copies | about 5 (10 in 60 days) | under 2 |

Undo the merge if more than 1 in 20 merged pairs turn out to be different pictures.

**Note, 2026-12-30.** The old copies are merged: about 2,630, more than the 1,916 above because 11,188 pictures got their hash only on 2026-12-29. No live exact copy is left. Events of the copies are on the kept memes and the originals in `user_meme_reaction_merged`.

## 2026-12-28: the channel digest is sent only when something is broken

**Trigger.** The daily forwards-per-post message carried no action on a normal day.

**Decided.** It is sent only when nothing was posted for 24 hours, snapshots, decisions or labels are behind, or the duel line has a verdict (stop, finish, boundary). The numbers stay in the database and the twice-weekly channel research run reads them there. `SEND_DAILY_NUMBERS = True` in `model_loop.py` brings the daily message back.

**Check.** 2027-01-11: the duel readout was still done on time without the message.

## 2026-12-27: Telegram loses some reports of sent memes

**Trigger.** Since 2026-12-24 the share button shows 9 chats picked by 7 people (4 regular users, 3 moderators) and no `sent_` row. It was read as "nobody sends".

**Observed** (production, live sends from an owner account to its own Saved Messages, 2026-12-27)

- 22:52 UTC: the meme arrived with its button and `pick_` was logged, but not `sent_`. `user_action`, a separate log of the same update, has nothing either. The webhook showed no delivery error at that time and the app log no share error.
- 23:07 UTC: `inline_feedback_share_denominator` set to 1 again (report every send), then five sends 29 seconds apart. All arrived, 5 `pick_` rows, 4 `sent_` rows. The first one is missing.
- Of 12 sends known for certain since 2026-12-22, 9 were recorded. Nothing in our code changes the setting.
- All three losses were the first send after a pause: 3 of 6 such sends, against 0 of 6 that followed within a minute. Noticed afterwards on a small sample. People send one meme at a time, so for them the loss may be closer to a half than to a quarter.

**What it means for the 9 picks.** Some sends may be missing, but hardly most: at a loss of one half, five real sends would leave no row in 3% of cases. Most of these people probably did not send. Why is not known.

**Not excluded.** The lost send came half a minute after the setting call, so the setting may have needed time to apply.

**Decided.** `sent_` is a lower bound, never proof that nothing was sent. The button is judged by clicks from friends and new users, as in the check of 2027-01-22 below. No job to repeat the setting: it would not bring lost reports back.

## 2026-12-23: the queue waits two days for a returning user

**Trigger.** Dan asked to test the speed of the bot to the end and fix what is slow.

**Observed** (production, 2026-12-16 to 12-23, 2,212 returns after an hour or more without a feed meme)

- The queue of picked memes lived in Redis for one hour. A user who answered a meme later than that waited for a full selection: over 800 ms in 9 taps of 10, against 0.1-0.2 s for a normal tap.
- 77% of these returns come within 24 hours of the last feed meme, 91% within 48.

**Decided.** The queue lives 48 hours. A queued meme is still checked when it is taken: status, already seen, moderator votes, cold start rules.

**The price.** Up to 23 memes after a return were picked before the pause. New users (under 30 memes) gain nothing: their queued memes are dropped after a pause of 30 minutes by the cold start rules.

**Check on 2027-01-06.** The share of taps over 800 ms after a pause of 1 to 48 hours, expected under 20%. Undo if the like rate of the first 8 memes after a pause of an hour or more falls by more than 2 points, compared within the same people (pooled it was 41.3% on 45,624 answers, 2026-12-02 to 12-23; a pooled rate moves with who was active).

## 2026-12-23: the first minute is only memes

**Trigger.** Dan: onboarding is half of the bot's success, and 130 of 152 power users came in 2024. Show a meme at once, make the language choice a single tap.

**For whom.** A Russian-speaking adult, best of all one who came from a friend's link. Since July 2025 48 of 1,382 organic Russian-app newcomers became power users, 10 of 171 from a friend's link, 0 of 428 with the Uzbek app. We have no Uzbek memes to show them.

**Observed** (signups since July 2025, details in [the research](../analyst/research/2026-12-23-retention/README.md))

- The popup at meme 10 ("looks like you've figured out how the bot works", the neural network, `/lang`) stops people: 15% of newcomers leave at that meme, 5-6% at the memes before it (n=635). In a wider cohort 10% never tap again after meme 10, 2-4.5% after memes 6-9 and 11-14 (n=1,646). The channel popup at meme 5 did the same (22% against 7-8%) and was removed on 2026-10-30.
- The popups at 100 and 1000 do no harm: 0.7% leave at meme 100, 0-0.9% around it. 92% press their button.
- Short texts around the first meme did not change the first tap in earlier tests.
- For English-app newcomers, a meme before the language menu works better than the menu first: 6% against 19% block the bot within an hour (n=50 and 81, before and after).
- The language menu offered Persian and Hindi with 3 memes each.
- No property of the first meme predicts taps or return. Forwards in our channels predict share clicks (0.24 against 0.09 clickers per 1,000 sends, top and bottom quarter), like rate does not.

**Decided**

1. `/start` sends a meme with no welcome text.
2. For `ru` and `en` the first meme is a random one of 12 that channel subscribers forwarded more than usual, chosen by eye (`FIRST_MEMES`). Label: `first_meme`.
3. No text in the first session: the popup at meme 10 is removed. 100 and 1000 stay, so the bot still speaks to people who already like it.
4. Persian and Hindi are gone from the language menus and are never set automatically.
5. A friend's link works as before: the shared meme and nothing else.
6. The language question has a fifth answer, "🌍 Другой · Other". It continues with English memes. The answer is kept in `user_action` (`data = 'ol:other'`), the app language in `user_tg.language_code`.
7. People whose app is in a language we have no memes in (mostly Uzbek, 62 of about 290 newcomers in 90 days) get the question too, after the first meme. Before this they silently got Russian.

**What we expect.** 3 to 4 more of every 100 Russian-app newcomers pass meme 10. No visible change in first tap: with 18 `ru` and `en` signups a week only a change of 13 points shows after 8 weeks. The check below protects from harm, it cannot prove a gain.

**Check on 2027-01-06:** newcomers who stop at meme 10, expected near 6%. How many press "Other" and with which app language: 10 or more people with one language is a reason to look for memes in it.

**Check on 2027-02-17** (`ru` and `en` apps, `uz` excluded): undo if the first tap is more than 13 points below 59%, or blocks within an hour more than 10 points above 19%.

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
| Like rate, regular users, `python scripts/ff.py ab 2026-12-23` | same people before | not lower by more than 2 pp beyond the placebo |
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
| Memes sent (`sent_` rows) | not measured | a lower bound, see 2026-12-27 |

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
| Achievement popups per month | 4 to 6 | about 20 (corrected 2026-12-29: 50 counted the popup at meme 10, removed on 2026-12-23) |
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
| Regular-user feed like rate, `python scripts/ff.py ab 2026-12-21` | same people before | not lower by more than 1 pp beyond the placebo |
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
| Regular-user like rate, `python scripts/ff.py ab 2026-12-18` | same people before | not lower by more than 2 pp beyond the placebo |
| New hits per week (20+ reactions, at least half likes) | 67 to 120 | at least 45 |

If hits fall below 45 a week, ask for two skips instead of one before dropping a meme.

**Note, 2026-12-23.** On 64,150 memes a first skip lowers the later like rate by 1.2 points (40.3% against 41.4%), whoever casts it. So two skips lose little quality. We wait for the readout before changing it ([research](../analyst/research/2026-12-23-retention/moderators.md)).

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
