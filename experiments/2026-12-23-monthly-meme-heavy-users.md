---
id: monthly_meme_heavy_users_v1
status: proposed
track: T8
hypothesis: One meme a month brings back former heavy users (300+ taps, last tap 29 to 365 days ago) by at least 5 pp more than no message, at under 2 pp more blocks
primary_metric: any tap within 30 days, treated minus holdout
guardrails: blocks within 30 days not up more than 2 pp
unit: user
variants: treatment:50,holdout:50
started:
check_on: unknown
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

**Design.** The same flow, only users with 300+ lifetime taps, half held out.

**Decision rule.** After 30 days: keep if return is at least +5 pp and blocks are under +2 pp.

**Needs.** The owner's approval: it sends messages to people who stopped using the bot.

## Log
- 2026-12-23: proposed.
