# ADR-0010: Which raw posts become memes, and when a source is snoozed

Status: Accepted

## Promotion

Raw rows are always stored, so a threshold can be replayed later. A post becomes a meme when:

- its source is `parsing_enabled` (ADR-0003) and it has exactly one attachment;
- it is among the top 5 by views of the source's latest 10 posts;
- its views are at least 30% of the source's 24h median (posts without views pass);
- Telegram only: a post with out-links needs at least half of the median (likely an ad).

An existing meme is never rewritten: the caption filter and OCR correct caption and language
after the insert.

## Auto-snooze after a parse

- 3 parse attempts in a row with no posts;
- like rate under 10% with at least 100 reactions;
- ad share over 7 days: at least 80% of 10 or more processed memes, or over 30% of 30 or more.
  A pure ad source needs no large sample. `published` memes count as processed, so a good
  source does not shrink the denominator.

Sources with no successful parse or raw posts for 7 days are snoozed by a separate flow: the
floor keeps one quiet day from snoozing a low-volume source.
