---
id: inline_share_v1
status: proposed
track: T6
hypothesis: Share button that sends the meme itself via inline mode (via @ffmemesbot + "more memes" button) yields >=2x more shared memes with a non-self click than the current link-only share
primary_metric: distinct (sharer, meme) pairs with >=1 non-self share click, inline arm vs url arm (fixed-N binomial)
guardrails: memes disabled as BROKEN_CONTENT_LINK per day not above baseline, new-user invites not lower in inline arm, block rate
unit: user x meme send (within-user)
variants: url_button:50,inline_button:50
started:
check_on: 2027-01-08
decided:
result: unknown
learning:
code: INLINE_SHARE_ENABLED, src/tgbot/sharing.py, src/tgbot/handlers/inline_share.py
readout: docs/analyst/inline-share-v1.sql
---

# Experiment: inline_share_v1

## Why

The share button opens t.me/share/url with the text "Посмотри мем" and a bot
link. The friend sees no meme until they open the bot. Shares follow the sender,
not the meme, so this experiment changes the share act itself, not the ranking.
Earlier ranking-side tests (viral_shares_blender, channel_hits) and a new
behaviour (friend_challenge) all failed. Users acquired through shares retain
about 3x better (D30 28% vs 8.5%).

## Design

- The arm is set per send: inline when `(user_id + meme_id) % 2 = 0` and
  meme.type is image or video; otherwise the current URL button. Animations stay
  on the URL button and are excluded from the readout.
- No experiment_assignment rows: the arm is a pure function of the pair, so
  every user is their own control. This removes sender heterogeneity (one
  inviter made 4 of 7 invites in viral_shares_blender_v1). It deliberately
  departs from the assignment-table rule.
- Inline button: `switch_inline_query_chosen_chat` with query `m{meme_id}`.
  The user picks a chat and taps the single result. The chat receives the meme
  by its cached file_id, "via @ffmemesbot", with a URL button "Ещё мемы" to
  `start=s_{sharer}_{meme}`.
- `chosen_inline_result` is logged as `sent_{sharer}_{meme}` in
  user_deep_link_log. This is the first direct share count. It exists only in
  the inline arm, so it is a diagnostic, not the primary metric.
- Only memes delivered after launch count; older messages keep the old button.
- Orthogonal to push_cap_v1.

## Frozen decision rule

Count (sharer, meme) pairs with >=1 non-self click, excluding segment
'excluded'. Under H0 a pair lands in either arm with p = 0.5. Stop at N = 30
pairs or on 2027-02-05, whichever comes first.

- **Ship** if inline >= 20/30 (one-sided alpha 0.049) and new-user invites in
  the inline arm are not lower.
- **Kill** if inline <= 14/30.
- **15-19 of 30:** extend to N = 60; ship if inline >= 37.
- **Fewer than 16 pairs by 2027-02-05:** inconclusive.
- **Immediate off:** BROKEN_CONTENT_LINK disables rise above baseline, or there
  are 0 `sent_` rows in the first 72h.

## Power

Ship probability at N = 30: 58% at a true 2x, 79% at 2.5x, 89% at 3x. The
baseline is about 10-20 pairs per 28 days, so the test needs 4-8 weeks. Freeze
the baseline over the 28 days before launch.

## Rollout checklist

1. BotFather: `/setinline`, then `/setinlinefeedback` at 100%.
2. Smoke test on the local polling bot: image and video, private chat and group.
3. Then set `INLINE_SHARE_ENABLED=true`. Doing it earlier is unsafe: Telegram
   rejects the button with BadRequest and the meme is marked
   BROKEN_CONTENT_LINK.

## Main risk

The friend may laugh in the chat and never click through. The primary metric is
clicks, not sends; the comparison is within-user; and new-user invites gate
shipping.

## Log
- 2026-12-10: proposed (planned by a Fable subagent; not built).
