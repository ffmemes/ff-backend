---
id: broadcast_cadence_holdout_v1_2w_100taps
status: running
track: T8
hypothesis: One meme after 14 silent days to people with 100+ taps adds at least 0.15 active days in the next 14 days at 5 or more extra active days per extra block
primary_metric: active days per person within 14 days, treated minus holdout
guardrails: blocks within 14 days; at least 5 extra active days per extra block
unit: user
variants: treatment:80,holdout:20
started: 2026-12-24
check_on: 2027-01-31
decided:
result: unknown
learning:
code: broadcast_next_meme_to_active_2w_ago in src/flows/broadcasts/meme.py
readout: docs/analyst/heavy-user-pushes-v1.sql
---

# Experiment: the 2w push for people with 100+ taps

**Why.** The 2w push was removed on 2026-12-11 for everyone: active days 7-14 did not move and blocks
were 2.1%. That rule did not count the days people came back for. For people with 100+ taps before the
push it added +0.46 active days in 14 days [0.02, 0.90] and +1.8 pp blocks. The control group had only
44 people and the group was chosen after seeing the data, so this is a new test. Evidence:
[touchpoints research](../docs/analyst/research/2026-12-23-touchpoints/README.md).

**Design.** The old flow and schedule, only people with 100+ lifetime taps, 20% held out. The experiment
id is new, so people are split again and the November assignments are not mixed in. About 50 people a
week reach 14 silent days. The 1w push and the monthly meme reach both arms the same way.

**Decision rule.** One readout on 2027-03-31, people with a full 14 days after the first assignment.
Keep the push if the gain is at least +0.15 active days per person and there are at least 5 extra active
days per extra block (no extra blocks also passes). Otherwise remove the flow and its schedule. If the
holdout has fewer than 80 people, wait two more weeks once.

**What it can show.** With about 400 and 100 people the 95% interval is about +-0.27 active days. A gain
like November's is visible, a gain of 0.15 is not told apart from zero. The rule therefore uses the
point estimate and the block price, and the readout must say so.

**Harm check on 2027-01-31**, together with the monthly meme: stop if blocks within 14 days are more
than 5 pp above the holdout with 100 or more people in treatment. If it passes, set `check_on` to
2027-03-31.

## Log
- 2026-12-23: approved by the owner.
