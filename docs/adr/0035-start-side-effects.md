# /start: what runs before any branch

Every `/start` upserts `user_tg` and `user`, refreshes the cached user info, logs the deep link,
tells the admin chat and makes sure `user_language` has a row (feed queries join on it). Only then
may a branch (kitchen, shared meme, first meme) return. A branch that skipped this left kitchen
link users registered without ever getting a meme (FFM-907: 9.4% of the April 2026 cohort).
Put a new universal side effect above the branches. `tests/tgbot/test_start.py` checks it.

Links from channels with no retention (`likefollowbot`, `tapps*`, cohort analysis of 2026-03-29)
do not create new users; existing users are served as usual.

## First meme

`FIRST_MEMES` were forwarded by our channel subscribers more than usual and checked by eye: clear
at a glance, no swearing, no politics. The feed never shows them, because a crossposted meme gets
the status `published`.
