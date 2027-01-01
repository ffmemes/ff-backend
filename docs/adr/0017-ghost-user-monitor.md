# ADR-0017: ghost user monitor

Status: accepted, 2026-12-31. Code: `src/flows/monitors/ghost_users.py`.

A new user can press /start, get a `user` row and never receive a meme (FFM-907). A ghost is
a user created 1-25 minutes ago with no `user_meme_reaction` row who has not blocked the bot:
1-5 minutes is a warning, over 5 minutes an error.

- The flow runs every 10 minutes; the 25-minute window overlaps runs, so a ghost older than
  5 minutes is reported at least once and a short Prefect outage does not lose it.
- Blocked acquisition channels are exempt (a silent drop is by design). A deep link branch
  that creates a user and on purpose serves no meme on the first /start adds its pattern to
  `GHOST_EXEMPT_DEEP_LINK_PATTERNS`.
