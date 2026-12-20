# Fast Food Memes

➡️ https://t.me/ffmemesbot ⬅️

An endless, personal meme feed in Telegram. You press /start, get a meme with
two buttons (like / next) and each tap brings the next one. The bot learns your
taste from those taps. Memes come from public Telegram channels and VK
communities and from user uploads; the most viral ones are reposted to our
Telegram channels.

**Help improve it with your agent.** Paste this into Claude Code, Codex or any
coding agent:

```text
Clone https://github.com/ffmemes/ff-backend. Read AGENTS.md and follow
the research skill in research/SKILL.md. Pick one open
track from research/TRACKS.md (or the most useful task it suggests if I gave
you no idea), decide the plan yourself, try to disprove your own idea, and
prepare one pull request with the evidence. A negative result is a fine result.
I authorize you to fork the repo, push a branch to my fork and open one PR.
Leave merging to the maintainer.
```

[Research tracks](research/TRACKS.md) · [Everything we tested](experiments/README.md) · [Open PRs](https://github.com/ffmemes/ff-backend/pulls) · [Agent rules](AGENTS.md)

## Goals

1. **Viral content.** People forward our memes, and the friends they send them
   to come to the bot. Measured as non-self share clicks on the link under each
   meme and new users they bring, plus forwards of our channel posts.
2. **Retention.** People come back: d1/d7 return, reactions per user per week.

Session length (memes per session), like rate and block rate are guardrails: a
change must not hurt them. Definitions live in SQL views, not prose:
[`docs/analyst/README.md`](docs/analyst/README.md) and
[`docs/analyst/north_star.sql`](docs/analyst/north_star.sql).

## How it works

```
Sources (TG channels, VK, uploads) -> parsers -> ETL -> download + watermark
  -> ad filter + dedup -> describe (free vision OCR) -> recommendation engines
  -> blend -> per-user Redis queue -> meme in the bot -> like / next
  -> stats -> ranking, retention pushes, and crossposting the best memes to channels
```

Python, python-telegram-bot, FastAPI, PostgreSQL, Redis, Prefect. Details:
[`SPEC.md`](SPEC.md), domain vocabulary: [`CONTEXT.md`](CONTEXT.md).

## Constraints

- **The bot cannot see forwards.** When someone forwards a meme from the bot,
  Telegram tells the bot nothing. We only see a click on the
  `s_{sharer}_{meme}` link under the meme, so real sharing is larger than what
  we measure. Channel posts are different: their views and forwards are collected.
- The bot can only message people who started it, and they can block it.
  Pushes cost blocks; block rate is a guardrail.
- Telegram rate limits apply to every send; the hot path is tap -> next meme.
- Image understanding uses **free** OpenRouter models only.
- This repository is public: no secrets, hosts or personal data in it
  ([rule](docs/public-repo-rule.md)).

## How to contribute

- **Pick a track** in [`research/TRACKS.md`](research/TRACKS.md): users,
  cold start, ranking, meme supply, content understanding, sharing,
  channel crossposting, pushes, new Telegram Bot API features, bot speed and
  reliability, pipeline refactoring. Any step from finding memes to showing
  them and crossposting is open for improvement.
- **The main feed UI is frozen.** The meme with its like / next buttons is the
  core product. Any visible change to the bot (buttons, texts, messages, menus)
  needs the maintainer's approval in the PR before it is built.
- **A/B tests:** propose one as an experiment file (see
  [`experiments/README.md`](experiments/README.md)) with the code behind a flag
  and the readout SQL. If accepted, we run it on production and put the results
  in your PR description when the test is done.
- **Data:** contributors get no production access. For a current dataset write
  to [t.me/okhlopkov](https://t.me/okhlopkov). You can also put SQL in your PR:
  we run it read-only and post the aggregates.
- Only the maintainer merges.

## Local development

Tests run like CI, without production or a `.env`: they need Docker for a
throwaway Postgres and Redis, Python 3.14 and `pip install -r requirements/dev.txt`.

```shell
just test-local                     # whole suite
just test-local tests/feed_turn -x  # one folder
just lint-check                     # what CI lints (runs in the app container)
```

Running the bot itself needs your own test bot token from @BotFather:

1. `cp .env.example .env` and fill it in
2. `docker network create ffmemes_network`
3. `docker-compose up -d --build`

Then `docker compose exec app ipython` to call functions directly (top-level
`await` works). Migrations: `just mm "name"` creates one from `src/database.py`,
`just migrate` applies, `just downgrade -1` rolls back. Backups: `just backup`,
`just restore <file>`. All shortcuts: `just --list`.
