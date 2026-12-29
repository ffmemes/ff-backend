---
id: crosspost_en_tech_duel_v1
status: running
track: T7
hypothesis: In our EN channel a tech / programming / AI joke picked by the formula gets >= +0.12 more ln(1+f24) than the formula's unrestricted pick
primary_metric: mean ln(1+f24) per EN post, arm B minus arm A; arms alternate by slot within each day (first arm by date parity)
guardrails: mean raw f24 not lower; reactions per view and views per post not worse; channel unsubscribes not worse; forwards at 7 days logged
unit: channel_post
variants: A = v2 (formula); B = v2t: the same score, only memes whose OCR text or description matches TECH_REGEX
started: 2026-12-31
check_on: 2027-02-10
decided:
result: unknown
learning:
code: AB_ARMS / v2t / TECH_REGEX in src/crossposting/scoring.py; _tech_rows in src/crossposting/service.py; duel_status in src/flows/crossposting/model_loop.py
readout: docs/analyst/crosspost-en-tech-duel.sql; duel line of `python scripts/ff.py metrics`
---

# Experiment: tech jokes in the EN channel

## Why
Observational, EN posts since September 2026: mean f24 2.72 for tech posts (n 120) against
1.44 for the rest (n 462); ln(1+f24) +0.21 (SE 0.07), within the same source +0.16. The
channel's five biggest breakouts are all tech jokes. Mechanism: they get forwarded into
developer chats. EN waits for no RU winner here: the pool differs, not the formula.

## Arms
- **A** posts the v2 pick from the whole EN pool (tech memes included).
- **B** posts the v2 pick among tech memes. The restriction acts before the top-N cut, and
  exploration draws from tech memes only.
- **Fallback.** With no tech candidate (or a failed tech query), B posts the formula's pick as
  score_version 2 with policy `duel_fallback_v1`; it counts for neither arm.
- Labels before 2026-12-31 00:00 UTC do not count (`AB_SINCE`). Slots alternate from the deploy.

## Size and rule (frozen before the first counted post)
100 labeled posts per arm, about 40 days (SE of the difference about 0.08; power about 85%
at a true +0.2).
- **One futility look** on the first 50 posts of each arm: stop if the difference is <= 0.
- **At 100 per arm:** ship if the difference is >= +0.12 and mean raw f24 is not lower;
  otherwise kill. No early ship.
- **Broken** (shared with RU): z <= -2.8 with >= 20 per arm, remove the arm at once.
- Guardrails are read before shipping. Unsubscribes are per channel, not per arm, so they are
  only compared with the weeks before the duel.
- Shipping means a tech quota (for example 2-3 of 5 daily slots), a separate decision.
- **Rollback:** remove the `tgchannelen` entry from `AB_ARMS`.

## Pool and precision check (2026-12-29, before start)
948 unposted EN images with >= 5 bot likes match. Of the 40 the arm would post first, 39 are
tech or AI jokes by eye.

## Limits
- Arm A also posts tech memes, and B uses up the best ones first, so the difference is between
  the two policies, not between tech and non-tech memes. Report the tech share of arm A.
- EN forwards can jump 72-96 hours after posting, which f24 misses: compare f7d as well.

## Log
- 2026-12-29: code ready; starts with the deploy, counted from 2026-12-31.
