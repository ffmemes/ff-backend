# Architecture Decision Records

Lightweight records for durable architecture decisions. Keep records short and
link the operational source of truth.

| ADR | Status | Decision |
|-----|--------|----------|
| [ADR-0003](0003-prepared-source-etl-guard.md) | Accepted | Prepared sources must not enter ETL until `parsing_enabled`. |
| [ADR-0015](0015-crosspost-scores.md) | Accepted | Only the scores that pick a channel post are computed and logged. |
| [ADR-0016](0016-channel-stats-reads.md) | Accepted | One read per source post, one Telethon session. |
| [ADR-0017](0017-ghost-user-monitor.md) | Accepted | A new user with no meme after a minute is an alert. |
| [ADR-0020](0020-settings-pool-and-inline-share.md) | Accepted | Why pool pre-ping is off and how the inline share switch works. |
| [ADR-0021](0021-batch-stats.md) | Accepted | How batch stats are split, scored and kept cheap. |
| [ADR-0025](0025-feed-hot-path-numbers.md) | Accepted | Why the feed hot path has these retries, thresholds and limits. |
| [ADR-0035](0035-start-side-effects.md) | Accepted | What every `/start` does before it branches. |
| [ADR-0036](0036-table-notes.md) | Accepted | What the tables hold that their columns cannot say. |
