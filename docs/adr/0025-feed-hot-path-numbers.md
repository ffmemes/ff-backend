# ADR-0025: Feed hot path, why it is built this way

Status: Accepted

## Database and Redis

- No pool pre-ping: it cost three round trips per query. The query helpers retry a
  connection that died or is still busy instead. `engine.begin()` has no retry.
- One statement is atomic by itself, so the helpers run in autocommit without BEGIN and COMMIT.
- A deadlock victim is rolled back by Postgres, so writes are retried.
- The queue lives 48 hours: an empty one makes a returning user wait about a second.
  Each meme is checked again when it is taken.
- The refill lock has a token, so a task that outlived its lock does not release the next one.

## Picking memes

- A queue older than 30 minutes, the pause that splits sessions, is replaced.
- New users (under 30 memes) refill at 3 memes by 5, others at 8 by 15. At 8, a new user
  saw a meme picked about 10 sends earlier. 3 is also the source gap: spacing sees only the queue.
- Engines return three times more than needed, so spacing has other sources to choose from.
- Cold start needs 25 reactions, a raw like rate of 0.5 and `lr_smoothed` of 0.1. The last one is
  centred on 0: 0.1 is ten points above what its users usually like.
- `cold_start_adapt` takes two memes of each source per round: the weight of a liked source
  has no cap and used to fill the list.
- A disliked source is demoted, not removed: a dislike means "next", and the feed must stay full.
- The moderator pool holds memes with under 10 reactions and no more dislikes than likes, at most
  4 per source. Votes of the last 2 hours are read live, because statistics lag 15 minutes.

## Sending

- A failed send is not retried: Telegram may have taken it.
- Once Telegram took a meme, the record of it survives cancellation. Without that row the reaction
  buttons do not work and the meme can come again.
- An error about a button is not the meme's fault and does not disable it.
- Pushes to people with under 100 reactions two weeks or more after they left cost more blocks
  than they bring active days (`docs/analyst/research/2026-12-23-touchpoints`).
- Weekly pushes: a reserved row owns the opportunity even if the process dies, and an accepted
  send stays accepted whatever fails later.
