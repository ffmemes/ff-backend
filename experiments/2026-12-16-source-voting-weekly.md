---
id: source_voting_weekly_v1
status: running
track: T4
hypothesis: One source poll a week instead of one a day raises votes per poll and brings voted-in sources back to the feed's like rate
primary_metric: like rate outside low_sent_pool of sources voted in after 2026-12-21, against other sources over the same 30 days
guardrails: votes per poll not below 5; at least 3 polls a month reach quorum; moderator chat activity
unit: source poll
variants: before = daily poll with a 24h window; after = Mon 10:00 MSK poll with a 6-day window
started: 2026-12-16
check_on: 2027-02-02
decided:
result: unknown
learning:
code: daily_moderator_source_voting cron in scripts/serve_flows.py; SOURCE_VOTE_WINDOW in src/flows/moderator/source_voting.py
readout: docs/analyst/source-voting-review.sql
---

# Experiment: weekly moderator source voting

## Why

The moderator chat has voted on new Telegram sources once a day since May 2026.
Voted-in sources now make up about 40% of the feed, so the ritual pays off.
The recent picks are worse, though, and fewer moderators vote.

Baseline, measured 2026-12-16 with the readout SQL. Feed reactions over the
last 30 days, broadcasts excluded:

| Sources | Share of feed | Like rate | Like rate outside low_sent_pool |
|---|---|---|---|
| Voted in during Q2 | 5.4% | 0.356 | 0.430 |
| Voted in during Q3 | 18.6% | 0.322 | 0.404 |
| Voted in during Q4 | 15.7% | 0.261 | 0.330 |
| Every other source | 60.3% | 0.337 | 0.400 |

- **Votes per poll** fell from 11.4 (May) to 4.5–6.1 (Sep–Dec).
- **November:** 4 of 17 polls passed, with 0.9 yes votes per poll.
- **Forward counts don't predict quality.** Q4 candidates had more forwards
  from our channels than earlier ones (avg 20.9 vs 11–13), yet perform worse.
  A forward-count threshold would not fix this.

## Decision rule (frozen)

On 2027-02-02, with at least 5 weekly polls:

- **Ship** if votes per poll are ≥ 7 and the sources voted in under the weekly
  poll reach a like rate outside low_sent_pool ≥ 0.38.
- **Revert to daily** if votes per poll are ≤ 5 and that like rate is ≤ 0.33.
- **Otherwise inconclusive.** Keep weekly, since it costs moderators less, and
  look at candidate selection instead of cadence.

## Confounds

- New sources get little exposure in their first weeks, so their like rate is
  noisy. Report the number of reactions next to each rate.
- Moderator chat activity also depends on unrelated chat topics.

## Log

- 2026-12-16: started (PR #424, deploy b82ac5ac). The current poll keeps its 24h window and closes at the first weekly run on 2026-12-21.
