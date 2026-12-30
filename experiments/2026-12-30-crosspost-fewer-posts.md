---
id: crosspost_fewer_posts_v1
status: proposed
track: T7
hypothesis: With 3 posts a day instead of 5 each post of our RU channel gets at least +0.15 more ln(1+f24), because posts stop competing for the same readers
primary_metric: mean ln(1+f24) per RU post in the three shared slots, 3-post days minus 5-post days
guardrails: forwards per day in total; views per post; unsubscribes per day
unit: channel_day
variants: A = 5 posts a day (now); B = 3 posts a day in the slots 08:20, 14:20 and 21:20 Moscow; days go in blocks of two (A A B B)
started:
check_on:
decided:
result: unknown
learning:
code: none yet
readout: none yet
---

# Experiment: fewer posts a day in the RU channel

**Why.** Dan, 2026-12-30: we post a lot and much of it is weak. The goal is the most forwards per
published meme.

**What we know** (RU channel, March to December 2026, forwards about a day after posting; the
days were not chosen at random, so this is a hint, not proof)

| Posts that day | Days | Forwards per post | Forwards per day |
|---|---|---|---|
| 4 | 16 | 15.3 | 61 |
| 5 | 189 | 9.3 | 47 |
| 6 | 53 | 11.3 | 68 |
| 8 and more | 34 | 7.8 | 62 or more |

**The price.** At 9.3 forwards a post, 3 posts a day must reach 15.5 each to keep today's total.
The per-post number decides, as Dan asked; the total is reported next to it, because forwards
bring new people.

**Why days in blocks of two.** The duel arms alternate by slot and start by date parity. Blocks of
two days are balanced against parity, so this test can run together with one duel.
Both arms take the best meme left for each slot, so the test measures crowding. The slower use of
the pool is a bonus it does not see.

**Rule.** 42 days, 21 per arm. The mean of three posts varies by 0.25 from day to day, so SE is
about 0.08.

- +0.15 or more: 3 posts a day stay.
- 0 to +0.15: Dan decides with the daily total in view.
- Below 0: 5 posts a day stay, and the idea is closed.

**When.** After the source-proven duel ends, about 2027-01-25. It may overlap with
[the breakout duel](2026-12-29-crosspost-source-breakout.md). Dan approves the start.

## Log
- 2026-12-30: proposed.
