# Research tracks

Directions anyone (person or agent) can pick up. Each track is a question that
moves one of the [goals](../README.md#goals). Experiments link to their track
with `track: T<n>` in their front matter, so `grep -l "track: T3" experiments/`
lists everything tried in a direction, and [`experiments/README.md`](../experiments/README.md)
shows each result with its track.

Before you start: read the track's decided experiments, check
[open PRs](https://github.com/ffmemes/ff-backend/pulls) for an owner, then claim
the work with a draft PR titled `[T3] ...`. Rules: [`AGENTS.md`](../AGENTS.md#research-contributions).

## Open tracks

| ID | Track | The question | Metric it moves | Start from | Useful without prod data |
| --- | --- | --- | --- | --- | --- |
| T1 | Users | Who stays, who leaves, who shares? Which segments behave differently and why? | d1/d7 return, share clicks per user | `v_metric_user`, `v_new_user`, `v_user_day` in [`docs/analyst/README.md`](../docs/analyst/README.md) | Analysis plan + SQL against the views; we run it and post aggregates |
| T2 | Cold start | What makes a new user tap the first meme and reach 5 reactions? | first tap, first like, reached-5, d1 | [`src/feed_turn/planner.py`](../src/feed_turn/planner.py), onboarding handlers; decided T2 experiments | Read the onboarding path end to end and propose a test with a frozen decision rule |
| T3 | Feed ranking | Which engines/blend keep sessions longer without hurting like rate? How to explore new memes cheaply? | memes per session, like rate (guardrail) | [`specs/recommendations.md`](../specs/recommendations.md), `src/recommendations/` | Offline replay of engines on a dataset; engine SQL review |
| T4 | Meme supply | Where do we find better memes, and how do they get into the bot faster and cleaner? | like rate and share clicks of new sources, memes ready per day | [`specs/parsing-etl.md`](../specs/parsing-etl.md), [`specs/moderator-community-loop.md`](../specs/moderator-community-loop.md), `src/storage/`, `src/flows/parsers/` | Source discovery research, parser fixes and tests, ETL quality guards |
| T5 | Content understanding | Can we read, tag and dedupe memes better with free models? | OCR coverage and freshness, dedup precision on samples | [`specs/describe-memes.md`](../specs/describe-memes.md), [`specs/dedup.md`](../specs/dedup.md) | Benchmarks of free vision models on public memes; dedup precision on sampled pairs |
| T6 | Sharing and virality | What makes people forward a meme, and makes the friend come to the bot? | non-self share clicks, new-user invites | [`docs/growth/virality-loop.md`](../docs/growth/virality-loop.md), `src/tgbot/sharing.py` | Mechanism ideas within Telegram limits; UI changes need owner approval |
| T7 | Channel crossposting | Which memes to post to our Telegram channels to get the most forwards? | forwards 24h after posting (f24) per post | [`experiments/2026-12-11-crosspost-source-proven-duel.md`](../experiments/2026-12-11-crosspost-source-proven-duel.md), `src/crossposting/` | Challenger proposals that change the pool, volume or format (see the duel protocol) |
| T8 | Retention pushes | Which pushes bring people back without spam or blocks? | organic reactions per user per week, block rate | `src/broadcasts/`, decided T8 experiments | Cadence/content proposals; read the running holdouts first |
| T9 | Telegram Bot API features | Which newer Bot API features could make the bot more fun or more shareable? | any goal metric; name which one | [Bot API changelog](https://core.telegram.org/bots/api-changelog), [`docs/product/surface-and-commands.md`](../docs/product/surface-and-commands.md) | A ranked write-up: feature, what it enables here, cost, which metric, how to test |
| T10 | Bot speed and reliability | Where does the bot waste Telegram API calls, retry, fail or make some users wait? | time from tap to next meme, error rate, empty-queue rate | Hot path: [`specs/reaction-flow.md`](../specs/reaction-flow.md), `src/tgbot/senders/`, `src/tgbot/telegram_retry.py`, `src/recommendations/meme_queue.py` | Count API calls per delivered meme from code; local benchmark with a mocked Bot API; ask for a log or Sentry excerpt |
| T11 | Pipeline refactoring | Which step of the meme pipeline can be simpler, faster or safer with the same behavior? | fewer lines/queries, same tests green | [`SPEC.md`](../SPEC.md#data-flow), any `src/` package | Fully: `just test-local` runs the suite without production |

## What we already know per track

Short version of the decided experiments. The full result and learning of each
is in [`experiments/README.md`](../experiments/README.md).

- **T2** New users need all-time proven hits first, not variety or freshness. First tap is the onboarding leak; a faster first meme, stricter floors and a nudge did not move it.
- **T3** Skip means "next", not "dislike". Meme age is not a quality signal. A fixed top-N engine exhausts its pool per user. Ranking by past share clicks did not raise sharing. Explore budget (fresh-meme exploration for ordinary users) cut sessions and was killed.
- **T5** Watermark text made unrelated memes look like duplicates; strip boilerplate before text similarity. Exact image-hash dedup is in shadow.
- **T6** Channel hits in the feed did not create invitees. The friend challenge was never played, so the idea is untested, not disproven. Inline share is next.
- **T7** Bot like volume (not like rate) predicts channel forwards. Offline ranker wins did not survive live checks three times; test pool, volume or format changes as concurrent duels.
- **T8** Push reactions are delayed opens. A monthly reminder woke ~7% of idle users but made ~2.4% block. Affinity × like rate is a solid push pick.
- **T9** Ranked list of features from Bot API 8.2 to 10.5: [`bot-api-features.md`](bot-api-features.md). Nothing tried yet. HTML widgets cannot be forwarded, so they do not help sharing for now.
- **T10** A skip costs 2 Bot API calls (4 until December 2026), a like costs 3. One of them rides in the webhook reply: see [`specs/reaction-flow.md`](../specs/reaction-flow.md). `tests/tgbot/test_tap_api_calls.py` guards this, `scripts/e2e/tap_smoke.py` checks it on the live bot.
- **T1, T4, T11** No decided experiment yet.

## How tracks grow, split and close

- **New track:** open a PR that adds a row with ID `T<next>` and says which goal it moves.
- **Split:** when a track holds two separate questions, add a child row `T3.1`
  with the parent in its question ("from T3: ...").
- **Close:** move the row to the table below with the date, why, and the
  experiment or PR that settled it. Never delete a row.

## Closed tracks

| ID | Track | Closed | Why | Evidence |
| --- | --- | --- | --- | --- |
