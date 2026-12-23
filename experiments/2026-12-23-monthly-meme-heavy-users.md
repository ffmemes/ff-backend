---
id: monthly_meme_heavy_users_v1
status: proposed
track: T8
hypothesis: One meme a month to former users (100+ taps, last tap 29 to 365 days ago) adds at least 5 active days per extra block
primary_metric: active days per person within 30 days, treated minus holdout
guardrails: blocks within 30 days; at least 5 extra active days per extra block
unit: user
variants: treatment:50,holdout:50
started:
check_on:
decided:
result: unknown
learning:
code: broadcast_monthly_reminder flow (off), needs a filter by lifetime taps
readout: docs/analyst/broadcast-holdout-v1.sql
---

# Experiment: monthly_meme_heavy_users_v1

**Why.** `monthly_reminder_v1` was killed: for all idle users the monthly meme added 7 pp of return
and 2.4 pp of blocks. In the same data the group with 300+ taps shows +10.5 pp return and +1.3 pp
blocks. The group was chosen after seeing the data, so it needs a new test. Evidence:
[blocks-and-lifecycle.md](../docs/analyst/research/2026-12-23-retention/blocks-and-lifecycle.md).

**Design.** The same flow, only users with 100+ lifetime taps, half held out, first send 2027-01-01
(about 870 to 920 people, half of them get the meme).

**Decision rule.** Read days 0-30, before the second send. Keep if the tap-within-30-days gain is at
least +5 pp and there are at least 5 extra active days per extra block. Keep the holdout for three
sends to see how fast the effect wears out.

**Why not the first draft (300+ taps, blocks under +2 pp).** In the November data the 100+ group gains
+0.26 active days per person [0.13, 0.40] and +2.0 pp blocks (449 / 427 people); under 100 taps it is
+0.05 days and +3.3 pp. 300+ is not proven better than 100+, and with about 450 people per arm a
"under 2 pp" rule is a coin flip. Evidence:
[touchpoints research](../docs/analyst/research/2026-12-23-touchpoints/README.md).

**Same idea, one step earlier.** The 2w push (removed 2026-12-11) gave people with 100+ taps +0.49
active days in 14 days [0.07, 0.85] and +1.8 pp blocks (222 / 44 people). If the owner agrees, bring it
back for 100+ taps with a 20% holdout.

**Needs.** The owner's approval: it sends messages to people who stopped using the bot.

## Log
- 2026-12-23: proposed.
- 2026-12-23: line moved from 300+ to 100+ taps and the block rule changed to days per block, before any send.
