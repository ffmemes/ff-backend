---
id: monthly_meme_heavy_users_v1
status: running
track: T8
hypothesis: One meme a month to former users (100+ taps, last tap 29 to 365 days ago) adds at least 5 active days per extra block
primary_metric: active days per person within 30 days, treated minus holdout
guardrails: blocks within 30 days; at least 5 extra active days per extra block
unit: user
variants: treatment:50,holdout:50
started: 2027-01-01
check_on: 2027-01-31
decided:
result: unknown
learning:
code: MONTHLY_REMINDER_ENABLED, broadcast_monthly_reminder in src/flows/broadcasts/meme.py
readout: docs/analyst/heavy-user-pushes-v1.sql
---

# Experiment: monthly_meme_heavy_users_v1

**Why.** `monthly_reminder_v1` was killed: for all idle users the monthly meme added 7 pp of return
and 2.4 pp of blocks. In the same data the group with 300+ taps shows +10.5 pp return and +1.3 pp
blocks. The group was chosen after seeing the data, so it needs a new test. Evidence:
[blocks-and-lifecycle.md](../docs/analyst/research/2026-12-23-retention/blocks-and-lifecycle.md).

**Design.** The same flow, only users with 100+ lifetime taps, half held out, first send 2027-01-01
(about 1,000 people, half of them get the meme). The holdout is stable: the same people stay without
the meme on every send.

**Decision rule.** Read days 0-30 on 2027-01-31 after 13:10 MSK (the window closes then), before the
second send. The rule uses the point estimates. Keep if the tap-within-30-days gain is at
least +5 pp and there are at least 5 extra active days per extra block (no extra blocks also passes).
Otherwise set `MONTHLY_REMINDER_ENABLED=false` before 2027-02-01 13:00 MSK. If it stays, keep the
holdout until 2027-04-01 and then compare active days per person over the first 90 days: set 30 to 90
in the readout.

**Why not the first draft (300+ taps, blocks under +2 pp).** In the November data the 100+ group gains
+0.26 active days per person [0.13, 0.40] and +2.0 pp blocks (449 / 427 people); under 100 taps it is
+0.05 days and +3.3 pp. 300+ is not proven better than 100+, and with about 450 people per arm a
"under 2 pp" rule is a coin flip. Evidence:
[touchpoints research](../docs/analyst/research/2026-12-23-touchpoints/README.md).

**The line is not an artefact of returning.** The numbers above count taps as of today, so a person
who came back and tapped could cross 100 because of the meme. Counted before the send, the effect is
+0.24 active days [0.11, 0.37], +8.9 pp return and +2.0 pp blocks (442 / 427), 12 extra active days per
extra block. Under 100 taps: +0.07 days and +3.3 pp blocks, 2 days per block.

**Same idea, one step earlier.** [The 2w push for the same people](2026-12-24-push-2w-heavy-users.md).

## Log
- 2026-12-23: proposed.
- 2026-12-23: line moved from 300+ to 100+ taps and the block rule changed to days per block, before any send.
- 2026-12-23: approved by the owner. Code and env flag go live before the first send on 2027-01-01 13:00 MSK.
