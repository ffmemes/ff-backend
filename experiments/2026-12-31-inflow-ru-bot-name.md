---
id: inflow_ru_bot_name_v1
status: proposed
track: T6
hypothesis: A Russian bot name for Russian-language Telegram ("Смешные мемы · Fast Food Memes") makes the bot findable by "мемы" and raises organic Russian-app signups by at least 50% against other organic signups
primary_metric: organic signups with a ru app per week, and their ratio to organic signups with any other app language (concurrent control: the name is shown only to ru apps)
guardrails: share of organic ru signups that block within 24h not above 40%; reached-5 of organic ru signups not lower
unit: week
variants: none (before/after, ru-only name; other languages are the concurrent control)
started:
check_on: 4 weeks after the name is set
decided:
result: unknown
learning:
code: none; Bot API setMyName(name, language_code="ru"), no deploy
readout: docs/analyst/inflow-ru-bot-name.sql
---

# Experiment: a Russian bot name for Telegram search

Owner: the weekly inflow loop (everything before the first /start).

## Why
- 78% of new users come with no link ("organic"); the bot cannot see from where. The likely
  ways are Telegram search and the @ffmemesbot mark on pictures.
- Telegram search by "мемы", "мемы бот", "смешные мемы" did not show the bot on 2026-12-27
  (checked from one account); by "мем" and "memes" it did.
- A bot can have a separate name for ru apps (`setMyName` with `language_code="ru"`);
  everybody else keeps "Fast Food Memes". Undo takes one call.
- Not known: whether Telegram's global search matches the localized name, and how many people
  search for "мемы". This test answers both at a cost of one call.

## Change (visible, needs Dan's yes)
`setMyName(name="Смешные мемы · Fast Food Memes", language_code="ru")`. Nothing else.

## Base (8 full weeks, 2026-11-05 to 2026-12-30, `docs/analyst/inflow-ru-bot-name.sql`)
- Organic ru signups: 47 (5.9 a week; 8 a week in the last 4 weeks). Organic other: 87.
  Ratio ru/other: 0.54.
- Of the organic ru signups 32% blocked within 24h (15/47); reached 5 taps 20 of 34 old enough.
- All signups 161 (20 a week); reached 5 taps 45 of 137 old enough (6.4 a week).

## Frozen decision rule (written before the change)
After 4 full weeks from the day the name is set:
- **Keep** if the ratio organic ru / organic other is at least 0.81 (+50%) and organic ru
  signups are at least 7 a week on average.
- **Undo** if the ratio is under 0.54 or the 24h block share of organic ru signups is above 40%.
- Anything in between: keep (it costs nothing), record as no measurable effect.
Power, honestly: about 24 organic ru signups in 4 weeks; only a rise of about half is visible.

## Stop and undo
- Stop early if the organic ru 24h block share is above 50% after at least 10 such signups.
- Undo: `setMyName(name="", language_code="ru")` with the bot token; the default name returns
  at once.

## Confounds
- New Year holidays change traffic for all languages; the ratio to other languages absorbs
  part of it.
- 2026-12-31 01:00-03:00 UTC: 21 organic signups with an en app and no tap at all. Looks like
  automated accounts; they inflate "organic other". Exclude signups with no first tap from
  the ratio if such bursts repeat.
- The share button check of 2027-01-22 runs at the same time; it counts friends' links, not
  organic signups, so the two do not mix.

## Log
- 2026-12-31: designed by the weekly inflow loop; waits for Dan's yes.
