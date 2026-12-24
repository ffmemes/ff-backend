# Reaction Flow (Critical Hot Path)

The most important code path in the system. A bug here breaks the core UX.

## Sequence

```
1. User taps Like/Dislike button
   └─> Telegram sends callback_query to webhook

2. handle_reaction() [src/tgbot/handlers/reaction.py]
   ├─> update_user_info_counters()     — increment cached counters
   ├─> maybe_send_moderator_invite()   — check if user qualifies
   ├─> update_user_last_active_at()    — DB: set last_active
   ├─> update_user_meme_reaction()     — DB: SET reaction_id WHERE reaction_id IS NULL
   │     └─> returns reaction_is_new (bool)
   └─> if reaction_is_new:
         └─> next_message()            — deliver next meme

3. next_message() [src/tgbot/senders/next_message.py]
   ├─> get_user_info()                 — from Redis cache or DB
   ├─> get_next_meme_for_user()        — pop from Redis queue (up to 10 attempts)
   │     ├─> meme_queue.get_next_meme_for_user()  — Redis pop + DB check already seen
   │     └─> if queue empty: generate_recommendations(limit=7)
   ├─> create_user_meme_reaction()     — DB: INSERT with sent_at (pre-reactive)
   ├─> send meme (edit_last_message or send_new_message)
   ├─> send_popup() if applicable
   └─> check_queue()                   — trigger refill if queue length <= 8
```

## Bot API calls per tap

The webhook reply carries one Bot API method for free, so the handler makes the rest.

| Tap | Webhook reply (`router.py`) | Handler |
|---|---|---|
| Skip | `answerCallbackQuery` | `editMessageMedia` with the media, HTML caption and keyboard |
| Like | `editMessageReplyMarkup` removes like and skip, the share button stays | `answerCallbackQuery` (not awaited), `sendPhoto` / `sendVideo` / `sendAnimation` |

- Do not edit a skipped message before `editMessageMedia`, not even its buttons. Telegram runs edits
  of one chat in order, so the next meme waits for the first edit. Do not split the caption into a
  second edit either: users see raw tags in between.
- When a popup or an empty queue leaves the skipped meme in the chat, the handler removes its buttons.
- After about 6 hours the bot can no longer touch its message. The press comes with `date = 0` and only
  the chat and message id, and Telegram answers "Message to edit not found" and "Message to delete
  not found" (all 44 such skips in the night to 2026-12-24; up to 5.5 hours edits work). So the old meme stays
  in the chat with its buttons and the next one comes as a new message. Do not retry by id.
- The result of a method in the webhook reply is unknown, so never deliver a meme this way.
- Polling (local) has no webhook reply: there the handler answers the skip itself.

The bot keeps idle connections to Telegram open for 50 s (`setup_application`). A new connection
costs 48 ms at the median against 15 ms for an open one, and sometimes over a second.

`BadRequest` is never retried. A 429 pauses every request of that worker; it is logged as
"Rate limit hit" by `telegram.ext.AIORateLimiter`.

## Race Conditions

**Double-tap**: User taps Like twice fast. Both callbacks arrive. First `update_user_meme_reaction()` succeeds (rowcount=1), second fails (rowcount=0, reaction already set). Handler checks `reaction_is_new` to prevent double next-meme delivery. Works correctly, but generates 391 warnings/day.

**Queue stale entries**: Meme added to queue at time T. User reacts to that meme via another path. Queue still contains stale entry. `get_next_meme_for_user()` pops it, DB check catches it, retries up to 10 times.

## Production Errors (from this path)

*Historical counts from 2026-03-12/13. asyncpg contention has since been fixed (see PR #163).*

- asyncpg contention: 8/day — multiple async ops on same connection
- Telegram timeouts: 5/day — send_video/edit_media fails
- Queue exhaustion: 22 warnings/day — 10 retries all hit already-seen memes

## Files

| File | Functions |
|------|-----------|
| `src/tgbot/handlers/reaction.py` | `handle_reaction()` |
| `src/tgbot/senders/next_message.py` | `next_message()`, `get_next_meme_for_user()` |
| `src/tgbot/senders/meme.py` | `send_new_message_with_meme()`, `edit_last_message_with_meme()` |
| `src/recommendations/service.py` | `update_user_meme_reaction()`, `create_user_meme_reaction()` |
| `src/recommendations/meme_queue.py` | `check_queue()`, `generate_recommendations()` |
| `src/redis.py` | `pop_meme_from_queue_by_key()`, `get_meme_queue_length_by_key()` |

## Test Coverage

Tests now exist: `tests/tgbot/test_reaction_handler.py` and `tests/recommendations/test_reaction_service.py`.
