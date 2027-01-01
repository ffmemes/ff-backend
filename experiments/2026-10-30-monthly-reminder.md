---
id: monthly_reminder_v1
status: killed
track: T8
hypothesis: One monthly HQ meme raises 30d activity of idle users who reacted before by >=3 pp at <2% blocks
primary_metric: react_30d_pct treated - holdout
guardrails: blocked_30d_pct treated <2%
unit: user
variants: treatment:50,holdout:50
started: 2026-10-31
check_on: 2026-11-28
decided: 2026-12-11
result: react_30d 10.8% treated vs 3.8% holdout (+7.0 pp, n 941/925); blocked_30d 2.87% vs 0.43% (bar <2%)
learning: A monthly HQ meme wakes ~7% of idle reactors but makes ~2.4% block; net harmful under the frozen bar
code: MONTHLY_REMINDER_ENABLED (false from 2026-12-11, true again since 2026-12-23 for heavy users, see 2026-12-23-monthly-meme-heavy-users.md), MONTHLY_REMINDER_HOLDOUT_PCT, broadcast_monthly_reminder flow
readout: docs/analyst/broadcast-holdout-v1.sql
---

# Experiment: Monthly reminder v1

Code shipped 2026-10-30 (PR #366) with
[broadcast_cadence_holdout_v1](2026-10-30-broadcast-cadence-holdout.md); the full
design and decision rules are in that file. The flow runs on the 1st of the month
at 13:00 MSK only once `MONTHLY_REMINDER_ENABLED=true` (default false, the owner flips
it after deploy). When the flag goes on: set `status: running` and `started:`.

- Audience: `user_stats.last_reaction_at` 29-365 days ago, not blocked (1,859 users on
  2026-10-30, so about 930 pushed). One HQ meme via `send_meme_broadcast`,
  `broadcast_id = monthly-reminder-YYYY-MM`.
- Holdout 50% (`MONTHLY_REMINDER_HOLDOUT_PCT` in `src/flows/broadcasts/meme.py`), kept on until the readout so the 30d
  window stays clean.
- Prior evidence: the 2026-09-07 dormant blast brought about +110 returns in 24h,
  about 95 still active a month later, about 20 blocks.

## Decision rule (frozen 2026-10-30)

Keep if `react_30d_pct` treated - holdout >= +3 pp and `blocked_30d_pct` treated < 2%,
then set `MONTHLY_REMINDER_HOLDOUT_PCT=0`. Otherwise set `MONTHLY_REMINDER_ENABLED=false`.
Fewer than 150 users per arm: extend 2 weeks.

## Log
- 2026-10-30: code merged, flag off.

- 2026-10-31: verified MONTHLY_REMINDER_ENABLED=true in the prod Prefect runner; status set to running (started = date verified, first send follows the flow schedule).

## November 22 review

At individual D21, 90/941 send users and 25/925 holdout users reacted. Recorded blocks were 24/941 and 2/925 respectively. D30 has zero mature users. Check the harm threshold on November 28 ahead of the December 1 repeat. Recommend suppressing that repeat, subject to an operational decision and verification. The frozen final D30 decision remains December 11. [November 22 evidence](../docs/analyst/readouts/2026-11-22-experiment-check.md).

## December 10 readout (prod, D30-closed users)

react_30d: 10.8% treated (n=941) vs 3.8% holdout (n=925), a +7.0 pp gain that
passes the >= +3 pp bar. blocked_30d: 2.87% treated vs 0.43% holdout, which
fails the < 2% bar. By the frozen rule the reminder is switched off
(`MONTHLY_REMINDER_ENABLED=false`). This waits for the owner's decision
because it is a production env change.
- 2026-12-11: killed per the frozen rule; MONTHLY_REMINDER_ENABLED=false in prod env (bot + Prefect runner).
