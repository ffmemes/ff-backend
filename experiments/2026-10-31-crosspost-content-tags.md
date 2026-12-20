---
id: crosspost_content_tags_v5c
status: killed
track: T7
hypothesis: Relatable jokes and tweet screenshots get ~8-10% fewer RU forwards at equal source and likes; down-weighting them raises forwards per post
primary_metric: Gate A kappa >=0.6; Gate B refit coefficient <= -0.05 with CI excluding 0
guardrails: tagged_pct, corr_v5c - corr_v5
unit: channel_post
variants: shadow (logged only, score_v5c)
started: 2026-10-31
check_on:
decided: 2026-11-15
result: Gate A fails on 477 post-prompt-change labels; relatable kappa 0.235 vs required 0.60, tweet_screenshot 0.769; no live rollout
learning: Retire this tag multiplier candidate for failed measurement quality; the underlying content effect remains untested online
code: Describe Memes content tags, src/crossposting/scoring.py
readout: docs/analyst/crossposting-content-tags-gates.py, docs/analyst/crossposting-content-tags-shadow.sql
---

# Experiment: Crosspost content tags (relatable / tweet screenshot)

- **Created:** 2026-10-31
- **Status:** current candidate rejected on 2026-11-15. Tags and shadow scores still log; the production pick is unchanged.
- **Channels:** `tgchannelru` decides. `tgchannelen` is logged for reference only.
- **Check date:** closed **2026-11-15**; no automatic prompt-repair cycle.
- **Research:** [`docs/analyst/research/2026-10-30-forward-drivers/`](../docs/analyst/research/2026-10-30-forward-drivers/README.md)
- **Gates:** [`docs/analyst/crossposting-content-tags-gates.py`](../docs/analyst/crossposting-content-tags-gates.py)
- **Shadow readout:** [`docs/analyst/crossposting-content-tags-shadow.sql`](../docs/analyst/crossposting-content-tags-shadow.sql)

## Evidence

We blind-labeled 870 RU posts (25 weeks). The single-feature screen controlled for
source, ln(1+nlikes), hour and age:

- relatable joke: −0.11 zf;
- tweet or Threads screenshot: −0.10 zf.

Both survive BH correction over 55 features and a train/test time split. Adding both to a
source + likes baseline lifts test Spearman from 0.01 to 0.24. politics_news has
+0.19 zf (n=57) and is logged only.

## Hypothesis

Relatable everyday jokes and tweet screenshots get about 8–10% fewer forwards on the RU
channel, at equal source and bot likes. Down-weighting them should raise forwards per post.

## What shipped

- Describe Memes asks for three more fields and stores them in `meme.ocr_result`:
  - `format`: one of single_caption, multi_panel, tweet_screenshot, chat_screenshot, photo_no_text, drawing_comic, other;
  - `relatable`: bool;
  - `politics_news`: bool.

  Invalid values are stored as null.
- Each candidate in `crossposting_decision_log.candidates[]` gets these fields (RU and EN):
  - `content_format`, `relatable`, `politics_news`;
  - `content_mult_v1 = 0.85 ** (relatable + tweet_screenshot)`, or 1.0 when the tags are missing;
  - `score_v5c = score_v5 * content_mult_v1`;
  - `shadow_v5c_rank` and `shadow_v5c_pick_meme_id`.

## Gates (run once the backfill covers ≥150 blind-labeled memes)

- **A:** κ(model tag, blind label) ≥ 0.6 for both `relatable` and `tweet_screenshot`, on
  at least 150 overlapping memes.
- **B:** refit `zf ~ n_flags + C(src) + lnl + nl_na + C(hour)` on the model's tags over all
  RU posts that have tags, with SE clustered by week. Pass if the coefficient is ≤ −0.05
  and its 95% CI excludes 0. The blind labels give −0.092 [−0.127, −0.056].

## Decision rule (frozen 2026-10-31)

| Outcome | Action |
|---------|--------|
| A and B pass | Make `score_v5c` the live RU pick multiplier. Monitor for 8 weeks (about 280 posts). Roll back if the refit coefficient on the new posts is > 0 |
| A fails | The free-model tags are too noisy. Keep logging, try a prompt revision, then re-run A |
| B fails while A passes | Kill: the effect does not carry over to the model's tags. Remove the multiplier fields |

Also report `crossposting-content-tags-shadow.sql`:
`corr_v5c − corr_v5`, `tagged_pct`, and `zf_flagged` against `zf_clean`.

## Metrics after

See the 2026-11-15 readout and decision below.

- 2026-10-31 ~16:00 UTC: prompt example changed from `false` to `true or false` for both booleans (models echoed the example). Count Gate A only on tags with calculated_at after this deploy.

## Log
- 2026-10-31: scoring refactor: every crosspost score now lives in
  `src/crossposting/scoring.py` (`FACTORS`, `SCORES`, `LIVE`). Promote this shadow =
  set `LIVE[channel]` to `"v5c"` (score_version 6); readouts unchanged, new rows
  also carry `factors`, `scores`, `ranks`, `picks`, `picked_by` dicts. Caveat (unchanged):
  shadow scores rank only the production top-5 (`PRESELECT`), not the whole pool.
  Replay before/after: same pick and top-5 on 120 local fixture runs, the last 40 prod
  decisions and the current prod pool (both channels).


## Readout 2026-11-15

Gate A on 477 overlapping labels with post-prompt-change tags: relatable kappa .235 (<.6), tweet_screenshot .769. A fails; no live multiplier. Gate B not run in this review. RU chosen-pick tagging 9.2%. [Reconciled evidence](../docs/analyst/readouts/2026-11-22-experiment-check.md).

## Decision 2026-11-15 — retire this version

Reject the current implementation as a rollout candidate. The original A-failure
branch above proposed another prompt revision; this dated prioritization decision
supersedes that next action after the request to replace failed tests with ideas
that can materially grow the project. Do not silently tune the prompt and reopen
the same evidence window. A future version needs a new record, versioned tags,
fresh Gate A validation and Gate B before any live change.

`killed` describes the rollout candidate, not proof that content tags cannot work.
No online growth effect was tested. Existing free OCR/tag collection and shadow
logging remain in production; this documentation change does not disable them or
claim that cleanup was deployed. New effort goes first to activation and channel
acquisition rather than another multiplier repair.
