# Dead feed buttons and "bot updated" dead ends — 2026-12-16

Status: fixed in PR #424 (dedup) and the unknown-command PR that adds this file.

## Impact

- A moderator reported "бот умер, не присылает следующий мем". The bot itself
  was healthy: deliveries and reactions ran as usual, and the logs had no errors.
- Over 72h, about 70 taps by 49 users landed on a meme that dedup had already
  merged away. The bot did not answer them: no new meme came in the next 20 seconds.
- Another moderator wrote "О, обнова на бота вышла". No deploy had happened.
  Any button the bot did not recognise answered "🔄 Бот обновился. Нажми /start".
- Unknown commands (such as `/get_meme`) got no answer at all.

## Root causes

1. **Dedup rewrote delivery history.** The resolver moved a duplicate's
   `user_meme_reaction` rows onto the original and then deleted them. Dedup
   often runs hours after delivery: one meme was merged 16 hours after it was
   created and delivered. Once its row was gone, `update_user_meme_reaction`
   matched nothing, and the buttons under the delivered message did nothing.
2. **Unmatched input ended in a dead end.** A stale callback produced the
   "bot updated, press /start" text. An unknown command was dropped. In both
   cases the fix the user found was the same: type `/start`.

## Fixes

- **Dedup archives instead of deleting.** The resolver moves a duplicate's rows
  into `user_meme_reaction_merged` (`_archive_user_reactions`).
  - The live tables and metrics are unchanged. Simply keeping the rows would
    have double counted about 6% of reactions, because the resolver also copies
    each delivery onto the original.
  - A tap under a merged meme is recorded in the archive and advances the feed.
  - If the original's live row is still unanswered, the tap is recorded there
    too, so the like reaches stats.
- **Anything unmatched continues the feed.** An unknown private command, and an
  unknown button in a private chat, both run `handle_start`. An existing user
  gets the next meme; a new user goes through onboarding. The
  `service.bot_updated` text is deleted.

## How to measure it again

"Taps without an answer" catches every dead end, whatever its cause. Take the
`🛜 reaction: user_id=…, meme_id=…` log lines (the logs survive only until the
next deploy). For each first tap per (user, meme), check whether the user got
another meme within 20 seconds (`user_meme_reaction.sent_at`). Baseline over
the 72h before the fix:

| What was tapped | Taps | No answer | Users |
|---|---|---|---|
| Normal meme without a reaction yet | 45,315 | 110 (0.24%) | 48 |
| Meme merged by dedup | 2,997 | 70 | 49 |
| Already reacted (`/last` or an old message) | 113 | 11 | 8 |

## Learnings

- **Delivery history is append-only.** Never delete a row of what the bot
  sent. Derived state (stats, exclusion) may move. The record of what the bot
  did stays, or goes to an archive table.
- **"Nothing happened" is the worst answer a feed bot can give.** Any input the
  bot cannot place should continue the feed, not explain itself.
- **A user report of "the bot died" usually means one user's dead end.** Check
  global delivery volume first, then that user's last rows and taps in the logs.

## Next hypotheses

- **Archive volume.** It should average roughly 1,000 rows a day; the first 20
  minutes after deploy archived 197. If it is far higher, dedup merges memes
  that were already delivered more often than we think. Moving dedup earlier,
  before delivery, would then cut duplicate exposures.
- **The dedup batch.** At 14:00 UTC on 2026-12-16, dedup merged 208 memes in one
  hour; the usual rate is 25–40. Find which sweep ran and whether it repeats.
- **Group chats.** `chat_meme_reaction` rows of merged memes are still deleted.
  Archive them too if group buttons start going dead.
- **`/last`.** It was used 621 times by 106 users in 30 days. Tapping the same
  reaction again under a `/last` meme does nothing (11 such taps in 72h). If
  `/last` is mostly an "unstuck me" gesture, it can retire once unmatched
  input always continues the feed.
