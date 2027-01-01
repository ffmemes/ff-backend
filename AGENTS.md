# ff-backend Agent Notes

## Research contributions
- Goals, constraints and the starter prompt are in [`README.md`](README.md). Directions to work on are in [`research/TRACKS.md`](research/TRACKS.md); outside agents follow [`research/SKILL.md`](research/SKILL.md).
- **The bot's visible UI is frozen without the owner's approval.** Do not add, remove or reword buttons under memes, bot messages, menus or commands unless the owner approved that change in the PR or chat. The meme with like / next buttons is the core product.
- One question per PR, titled `[T<n>] ...`. Claim work with a draft PR. Freeze the plan (metric, comparison, kill condition) before looking at outcomes. Negative results are merged.
- Contributors have no production access. Their SQL is run read-only by the maintainer; datasets are given on request. A/B tests are proposed as experiment files; the maintainer runs them and posts results in the PR description.
- Only the owner merges external PRs.

## Code rules
- Run `python scripts/strict.py` before every commit; CI runs it too. It fails on any finding the base commit does not have. Rules and real fixes: [`docs/code-rules.md`](docs/code-rules.md).
- CI also runs [`scripts/image_smoke.sh`](scripts/image_smoke.sh) (the production image migrates an empty database, the API and the Prefect runner start) and [`tests/test_user_paths.py`](tests/test_user_paths.py) (what users do, through the real app). If you break one, fix the code, not the check.
- `production` merges only through the GitHub merge queue, one pull request at a time, and every merge deploys. Direct pushes are refused for everyone. Queue with `gh pr merge <n>`, no `--squash` or `--delete-branch`. To roll back, queue a revert pull request. Apply a migration by hand before queueing its pull request.
- No comments, `noqa` or `type: ignore` in `src/` and `scripts/`. If code needs a comment, change the code. If a decision needs a record, add it to [`docs/adr/`](docs/adr/).
- Reviewing a change: start from `python scripts/strict.py --brief` (what the change adds and removes, plus the review questions).

## Automated parsing & Prefect storage flows
- The Prefect flows in [`src/flows/storage/memes.py`](src/flows/storage/memes.py) orchestrate ingestion from automated sources:
  - `tg_meme_pipeline` and `vk_meme_pipeline` ETL raw posts, download media, watermark images, push them into the storage bot chat, and hand off to `final_meme_pipeline`.
  - `final_meme_pipeline` performs duplicate checks, normalizes captions, and promotes records by calling `promote_if_ready`.
  - **Instagram pipeline is removed.** `meme_raw_ig` may still exist for historical rows; do not reintroduce `ig_meme_pipeline` without a product decision.
- Legacy Modal OCR has been removed. The active image analysis system is **Describe Memes** (see below).

## Manual upload & moderation workflow
- User uploads arrive via the upload handler, then `uploaded_meme_auto_review` in [`src/tgbot/handlers/upload/moderation.py`](src/tgbot/handlers/upload/moderation.py) downloads the submission, watermarks it, and sends it to the storage chat.
- After preprocessing, `send_uploaded_meme_to_manual_review` posts the media into the upload review chat (`settings.UPLOADED_MEMES_REVIEW_CHAT_ID`) with approve/reject buttons. People in that chat interact with the buttons to complete review.
- `handle_uploaded_meme_review_button` accepts review callbacks only from the upload review chat, updates meme status (`OK` or `REJECTED`), handles payouts, and sends outcome notifications back to the uploader. Approved memes automatically receive "like" reactions from both the uploader and reviewer to seed downstream stats.

## Moderator source scouting vocabulary
- The canonical domain vocabulary is in [`CONTEXT.md`](CONTEXT.md), in Russian. Use those terms when discussing moderator/community/source flows.
- Keep the moderator community chat (`TELEGRAM_MODERATOR_CHAT_ID`) separate from the upload review chat (`UPLOADED_MEMES_REVIEW_CHAT_ID`).
- The daily source-voting design is in [`specs/moderator-community-loop.md`](specs/moderator-community-loop.md). It uses "подготовленный источник": a `meme_source` parked in `in_moderation` with cached raw Telegram posts, not visible to users until the source vote passes.
- When implementing prepared sources, the Telegram ETL must only transform raw posts for `meme_source.status = 'parsing_enabled'`; this guard prevents pre-parsed candidates from leaking into recommendations before a successful vote.

## Recommendation queue generation
- Recommendation queues are stored in Redis; see [`src/recommendations/meme_queue.py`](src/recommendations/meme_queue.py).
  - `check_queue` refills when queue length drops to **≤ 8** (**≤ 3** for users with fewer than 30 memes) and replaces the queue when the last batch is older than 30 minutes; `generate_recommendations` runs `build_batch` (maturity plan from [`src/feed_turn/planner.py`](src/feed_turn/planner.py) + engines + blend + source spacing; every engine must return `meme_source_id`).
  - Cold start is **3-phase** (`cold_start_explore` → `cold_start_adapt` → blend). Mature default weights live in `feed_turn.planner` (`MATURE_BLEND_WEIGHTS`); blender experiments must import that map for control.
  - Accepted recommendations are pushed to Redis with `add_memes_to_queue_by_key`; consumption pops entries one-by-one.
- User reactions are persisted through `create_user_meme_reaction` / `update_user_meme_reaction` (see [`src/recommendations/service.py`](src/recommendations/service.py)). These records drive stats aggregation and recommendation eligibility.
- Share attribution: deep links `s_{user_id}_{meme_id}` in `user_deep_link_log` — see `CONTEXT.md` **Share Attribution**. Growth thesis and measurement plan: [`docs/growth/virality-loop.md`](docs/growth/virality-loop.md).

## Production answers: `python scripts/ff.py` (read-only, opens the tunnel itself; use it before writing SQL or SSH)
- How are the bot and channels doing: `ff.py metrics`. Did change X help: `ff.py ab 2026-12-21 --after 2026-12-24`.
- What is due / already tried: `ff.py checks`, `ff.py checks --tried`. Show me memes: `ff.py memes 123 456`.
- Anything else: `ff.py schema user_meme_reaction`, then `ff.py sql -c "SELECT ..." q2.sql` (users are table `"user"`).

## Experiments
- Experiments live in [`experiments/`](experiments/), one file each with flat front matter (id, status, track, check_on, result, learning, readout, ...). `track` is a row ID from [`research/TRACKS.md`](research/TRACKS.md).
- Before designing an experiment, read [`experiments/README.md`](experiments/README.md): open checks plus every decided result and learning.
- When starting or closing one, edit its file, then run `python scripts/experiments.py index` and commit the README (CI fails if it is stale).
- `python scripts/experiments.py readout <id>` names the readout SQL; run it with `ff.py sql <file>`.
- Metrics: use the `v_*` views and [`docs/analyst/north_star.sql`](docs/analyst/north_star.sql) (sessions, actives, shares, funnel); never redefine them ad hoc.
- Product changes that are not A/B tests (observation, decision, what to check) go to [`docs/product/decision-log.md`](docs/product/decision-log.md). Add an entry with every such change.
- Always exclude `segment = 'excluded'` (automated accounts, `v_metric_user`) from metrics and readouts.

## Operational notes
- Manual upload review happens entirely inside the designated Telegram upload review chat. Keep communications and escalations there for traceability.
- Weekly maintenance (Prefect flow health checks, data hygiene jobs, etc.) runs through Prefect deployment definitions. Use Prefect CLI to trigger flows during scheduled operations.
- Architecture decisions live in [`docs/adr/`](docs/adr/).
- Telegram-facing DB helpers live in [`src/tgbot/repo/`](src/tgbot/repo/), one module per table group.

## Describe Memes (OpenRouter Vision)

The `describe_memes` flow (`src/flows/storage/describe_memes.py`) uses **FREE OpenRouter vision models only** to extract text and descriptions from meme images.

- **Schedule**: current deployment runs every 15 minutes, up to 18 memes/batch
- **Priority**: processes recent user uploads first, then most-liked memes (`nlikes DESC`)
- **Storage**: writes to `meme.ocr_result` JSONB with `calculated_at` timestamp
- **Monitoring**: use `ocr_result->>'calculated_at'` to check recency, NOT `meme.created_at`
- **Circuit breaker**: auto-pauses after 3 failures in 1 hour
- **Quota guard**: Redis stops OpenRouter calls after 900 served free-model calls/day per account (UTC), refused 429/503 calls are not counted; each run is paced to `remaining budget / runs left today`
- **Backpressure strategy**: treat free-tier 429s/timeouts/invalid model output as normal; cool down that model in Redis and retry in later scheduled runs

### OpenRouter constraints (CRITICAL)

- **NEVER add paid models** to `VISION_MODELS` list — balance below $0 blocks ALL models (402)
- Need $10+ lifetime purchases for 1,000 req/day (otherwise only 50/day)
- Free model rate limit: 20 rpm
- `describe_memes` refuses model IDs that do not end in `:free`
- See [specs/describe-memes.md](specs/describe-memes.md) for full constraints

### Handling circuit breaker pauses

```bash
prefect deployment resume "Describe Memes (OpenRouter Vision)/Describe Memes (OpenRouter)"
```

Before resuming, verify the root cause is fixed (check recent flow run logs).

## Admin meme inspect (agents)

`ff.py memes <ids>` covers pictures; the HTTP API behind it is in [`docs/admin-meme-inspect.md`](docs/admin-meme-inspect.md).

- OCR health SQL: [`docs/analyst/describe-memes-health.sql`](docs/analyst/describe-memes-health.sql)

## Key settings & environment toggles
- Redis, Postgres, and Telegram configuration live in [`src/config.py`](src/config.py).
- `OPENROUTER_API_KEY` — required for describe_memes. Balance must stay >= $0.
- `ADMIN_API_TOKEN` — shared secret for `/admin/*`: inspect a meme, switch one meme off and back on (optional; 503 if unset).

## Public repo hygiene
- This repository is public. Follow [`docs/public-repo-rule.md`](docs/public-repo-rule.md).
- Never commit production hostnames/IPs, Coolify app UUIDs, SSH recipes that grant access, or secret values. Use env var **names** only.
