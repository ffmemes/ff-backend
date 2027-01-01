# ADR-0020: Database pool settings and the inline share switch

Status: Accepted

- `DATABASE_POOL_PRE_PING` is off: the DB helpers in `src/database.py` retry stale
  connections, and a ping per checkout cost 3 extra round trips on every query. A direct
  `engine.begin()` has no retry.
- `DATABASE_POOL_TIMEOUT` is how long a query waits for a free connection before failing.
- `INLINE_SHARE_ENABLED`: the share button sends the meme itself; `False` brings the link
  back. It needs inline mode on in BotFather, or Telegram rejects the button.
- When `ADMIN_API_TOKEN` is unset, `/admin/*` routes return 503. Use a long random token.
- `telegram.error.Forbidden` is not sent to Sentry: the bot's error handler records
  `blocked_bot_at`.
