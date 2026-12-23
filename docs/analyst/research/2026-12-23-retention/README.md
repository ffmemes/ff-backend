# Retention research, 2026-12-23

Question from the owner: what brings a person back to the bot on a later day, and what drives people away? Production data, read-only. Segment `user` unless a report says otherwise. Intervals are 95%.

| Report | Question | Answer in one line |
|---|---|---|
| [sources-and-return.md](sources-and-return.md) | Do some channels bring people back? | Cannot be measured: the effect of a channel does not repeat between two halves of a year. Like rate per channel does repeat, so judge channels by likes. |
| [source-supply.md](source-supply.md) | How do channels get in, and is the feed fair to good ones? | New channels come almost only from the weekly poll. Switched-off channels leave 26.9k memes in the feed. |
| [feed-algorithm.md](feed-algorithm.md) | Does the feed get stuck in one channel? | Yes, nothing limited it. A repeat costs about 1 pp of likes and does not end sessions. |
| [cold-start.md](cold-start.md) | Where do newcomers leave? | 47% of first sessions end at meme 1. Adaptation started at meme 16, not at meme 6. |
| [first-minute.md](first-minute.md) | Why did newcomers get worse, and what should the first minute be? | Popups at meme 5 and meme 10 stop people. The target is a Russian-speaking adult, best of all from a friend's link. |
| [power-users.md](power-users.md) | Who are the power users? | About 150 people, moderators included, 130 of them from 2024. |
| [moderators.md](moderators.md) | What does the moderator community give us? | They look at 99% of new memes first. Promotion does not make people more active and brings no growth. One skip says almost nothing about a meme. |
| [blocks-and-lifecycle.md](blocks-and-lifecycle.md) | Do pushes cause blocks? | Late ones do. Pushes after 15 minutes and 24 hours do not. 26% of newcomers block within an hour, before any push. |
| [description-tags.md](description-tags.md) | What can the stored meme descriptions do for the feed? | No tag is worth a filter and no new field is needed. Similarity to liked memes could add 1-2 pp of likes for heavy users. |
| [uzbek-sources.md](uzbek-sources.md) | Can we give Uzbek users Uzbek memes? | Not now: four live channels, all comedy video with ads. |

## What followed from it

| Finding | Outcome |
|---|---|
| Repeats and one-channel runs | Shipped: a channel returns after three other channels (decision log, 2026-12-23) |
| New users adapted ten memes late | Shipped with the same change |
| No record of what was queued and why | New table `recommendation_batch` |
| The parser put the channel language and raw caption back on existing memes | Fixed in #445, 2,978 languages and 12,991 captions repaired |
| No vision model had answered since 2026-12-18 | Fixed in #442, with a daily alert |
| Channels `c4misc` and `gundomrays` get clearly fewer likes from the same people | Snoozed |
| Lifecycle states | View `v_user_lifecycle` |
| Popup at meme 10, welcome text, first meme, "Other" in the language question | Shipped in #447 (decision log, 2026-12-23) |
| Only taps, links and popups were logged | New table `user_action`: every button, command, message and block (#449) |
| OCR stopped after a few memes because refused calls were counted as spent quota | Fixed in #448 |
| A channel with many new memes filled the moderator pool | Fixed in #450: at most 4 candidates per channel |
| One skip hides a new meme from the other moderators and carries about 1 point of information | Decide at the readout on 2027-01-08: two skips instead of one if hits fall below 45 a week |
| Similarity to liked memes | Proposed: `experiments/2026-12-23-text-similarity-rerank.md` |
| Video in personal pushes gets 9 pp fewer likes | After `dormant_push_exploration_v1` closes: it uses the same meme pool |
| Pushes: frequency, hour, streaks | Not worth tuning: no measurable effect on return at 7 or 28 days |
| A monthly meme for former heavy users: +10.5 pp return, +1.3 pp blocks (group chosen after seeing the data) | Proposed: `experiments/2026-12-23-monthly-meme-heavy-users.md` |

## Method notes worth keeping

- Count a return as caused by a push only when the push was opened within 15 minutes.
- `user_tg.deep_link` is not the origin of a user. It is overwritten when they tap their own share link. Use the first row in `user_deep_link_log`.
- Segment `user` leaves out moderators, who are almost half of the power users.
- About 3,300 first-session showings of one meme are needed to judge it by return, so judge meme properties, not single memes.

The reports were written by AI agents and checked by the main agent. The scripts stay outside the repository because their extracts contain user ids.
