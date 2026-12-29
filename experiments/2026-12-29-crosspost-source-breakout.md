---
id: crosspost_source_breakout_v1
status: proposed
track: T7
hypothesis: A meme that is being forwarded right now in its source gets >= +0.09 more ln(1+f24) in our RU channel than the current pick
primary_metric: mean ln(1+f24) per RU post, arm B minus arm A; arms alternate by slot within each day
guardrails: mean raw f24 not lower; views per post; forwards at 7 days and posts with >= 4x median views logged
unit: channel_post
variants: A = the winner of crosspost_source_proven_duel_v1; B = image memes whose source post is <= 4 days old with forwards >= 3x the 45-day median of its source, ranked by that ratio
started:
check_on:
decided:
result: unknown
learning:
code: none yet
readout: none yet
---

# Experiment: post a source's breakout while it is hot

**Why.** One post with 89 forwards brought 26 of the 60 people who came to the bot from the RU
channel since April 2026. Our own breakouts were memes that also did best in their source: median percentile
0.95 (n=12) against 0.61 for the rest. No RU post reached 30 forwards in the last quarter
of 2026, while the median age of our picks grew from days to almost two years.

**Supply.** About 58 usable RU memes a week, 16 of them with 5 or more likes in the bot, so arm B
drops the likes floor. EN has 3 a week: RU only.

**Rule.** 100 labeled posts per arm, about 40 days (SE 0.06). Ship if the difference is at least
+0.09 and mean raw f24 is not lower. Weekly looks and stops as in
[the source-proven duel](2026-12-11-crosspost-source-proven-duel.md).

**When.** After the source-proven duel ends, about 2027-01-25. One duel per channel at a time.
Dan approves the start.

## Log
- 2026-12-29: proposed.
