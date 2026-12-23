# F. What to do with OCR / vision results, and which new fields to extract

Date 2026-12-23. Read-only on repo and prod. Regular users only, feed sends only (pushes separate). Intervals are 95%, clustered by user and meme.

## Short answer

1. **No existing tag is strong enough to filter or boost by itself.** Most effects are 1 to 3 pp of like rate. As a global feature, all tags together add +0.2 to +0.4 pp to the like rate of the top 20% of candidates.
2. **Personal content taste does repeat**, on top of meme quality and source affinity.
3. **A "similar to what you liked" score built from the descriptions we already store is the one thing worth building.** Offline: top-20% like rate +1.8 to +2.3 pp per user (+2.9 to +3.9 pp inside a session). It needs no new vision calls. It is proven only for users with 200+ taps. For new users we cannot tell.
4. **New fields: none.**
5. Nothing here shows an effect on return or on shares. We cannot measure it.

## 1. Coverage

| Set | n | described | v1 tags (format, relatable, politics) | v2 tags |
|---|---|---|---|---|
| Feed sends, last 28 days | 200,030 | 79% | 53% | 22% |
| Image sends only | 179,710 | 88% | 59% | 24% |
| Unique memes sent | 39,925 | 73% | 34% | 11% |
| First 15 sends of a user's life | 676 | 89% | 41% | 22% |
| `ok` image pool | 278,056 | 32% | 14% | 2.7% |
| `ok` video pool (10% of sends) | 41,718 | 0% | 0% | 0% |

Image memes sent at least N times in 28 days, and calls still needed:

| N | memes | share of image sends | need description | no v1 | no v2 | days for v2 at 100-250/day | at 900-1,700/day |
|---|---|---|---|---|---|---|---|
| 3 | 16,111 | 86% | 1,232 | 7,793 | 12,906 | 52-129 | 8-14 |
| 5 | 10,460 | 75% | 841 | 3,947 | 7,790 | 31-78 | 5-9 |
| 10 | 4,855 | 55% | 604 | 1,442 | 3,381 | 14-34 | 2-4 |
| 20 | 1,487 | 30% | 249 | 420 | 1,000 | 4-10 | 1 |

- New `ok` images arrive at about 424 a day. At 100-250 calls a day the queue cannot even keep up with new ones, so tag backfill should not take calls from first descriptions.
- Code gap: the backfill adds only v2 keys (`describe_memes_repository.py:426-434`), and `get_memes_to_describe` picks only memes without a description. So memes described before 10-31 never get `format`, `relatable`, `politics_news` through either path. Not worth fixing on the evidence below.
- Described memes are not a random sample: inside the same user x engine x language, a described meme has +4.9 pp [+2.9, +7.0] like rate. Coverage follows what was recently served.

## 2. Which existing fields predict behaviour

Method: difference inside the same user x engine x meme language, last 90 days, images only. "+src" also removes the source. Time on meme is log seconds (0.10 = about 10% longer). "Next" = the next meme was tapped within 30 min (base 93%). About 25 fields x 4 outcomes were tested, so a single interval that barely excludes 0 is weak.

| Field | n sends | like, pp | like +src, pp | time on meme | next, pp |
|---|---|---|---|---|---|
| video (not OCR) | 667k | -6.0 [-9.9, -2.2] | -5.9 [-9.5, -2.4] | +0.14 [-0.02, +0.30] | -1.5 [-2.1, -0.9] |
| fits_ru_audience (ru memes) | 44k | +5.6 [+2.2, +9.1] | +4.5 [+1.8, +7.1] | +0.19 [0.01, 0.37] | -0.4 [-2.6, +1.8] |
| tweet screenshot | 211k | +2.7 [+1.4, +4.0] | +1.8 [+0.7, +2.8] | +0.38 | -0.2 [-0.6, +0.1] |
| chat screenshot | 211k | +1.7 [+0.4, +3.0] | +1.3 [+0.2, +2.4] | +0.32 | +0.1 [-0.3, +0.6] |
| photo, no text | 211k | -2.0 [-3.1, -0.8] | -1.6 [-2.7, -0.5] | -0.35 | +0.5 [+0.2, +0.9] |
| no text | 538k | -2.1 [-3.8, -0.4] | -1.5 [-3.2, +0.1] | -0.45 | +0.5 [-0.2, +1.2] |
| text over 250 characters | 538k | +1.5 [+0.0, +3.0] | +1.0 [-0.3, +2.4] | +0.67 | -1.3 [-1.6, -1.0] |
| needs_context | 58k | -2.2 [-3.7, -0.7] | -1.5 [-2.8, -0.2] | 0.01 | -0.2 |
| politics_news | 210k | -1.7 [-2.9, -0.5] | -1.1 [-2.0, -0.2] | +0.10 | -0.2 |
| relatable | 211k | +1.5 [+0.5, +2.6] | +1.2 [+0.3, +2.0] | -0.02 | -0.2 |
| addressable | 58k | +1.4 [+0.4, +2.4] | +1.2 [+0.3, +2.2] | 0.00 | -0.4 [-1.0, +0.2] |
| it_work | 58k | +1.4 [+0.2, +2.7] | +1.4 [+0.1, +2.6] | +0.10 | 0.0 |
| vulgarity 2 | 58k | -2.3 [-5.7, +1.1] | -1.6 [-4.6, +1.5] | +0.11 | -0.8 [-2.3, +0.7] |
| timely, stock_template, valence, fits_en | | cannot tell | cannot tell | small | cannot tell |

- Longer time on text memes is reading time. Do not treat it as interest.
- Share clicks: **cannot tell for any field.** Only 137 non-self clicks matched to a sent meme in a year.

First 15 memes of a new user (same method):

| Field | n | like, pp | verdict |
|---|---|---|---|
| text over 250 characters | 8,156 | -6.0 [-9.0, -3.0] | real, and already handled: the explore phase caps OCR at 30 words; since 10-01 long text is 3.4% of first-15 sends, mostly from `lr_smoothed` |
| addressable | 743 (55 memes) | +14 [+4, +24] | cannot tell: small, one of many tests |
| everything else | 560-1,900 | wide intervals | cannot tell |

## 3. Does personal taste repeat? Yes

Each user's taps split into first and second half by time. Residual = like minus a model of meme quality, user, engine and (second block) source affinity. Correlation of "user likes this value more than others do" between halves (cells with 20+ taps in each half).

| Dimension | users | r, beyond meme quality | r, beyond quality + source | 2nd-half gap, top vs bottom fifth of taste (+source) |
|---|---|---|---|---|
| source | 480 | 0.56 [0.49, 0.62] | 0.30 [0.23, 0.37] | 4.0 pp |
| topic (40 clusters of descriptions) | 389 | 0.45 [0.39, 0.52] | **0.42 [0.36, 0.47]** | 6.4 pp |
| text length | 877 | 0.52 | 0.47 [0.41, 0.54] | 6.6 pp |
| format | 345 | 0.45 | 0.39 [0.29, 0.48] | 5.5 pp |
| politics_news | 490 | 0.34 | 0.28 [0.17, 0.37] | 3.7 pp |
| relatable, vulgarity, valence, it_work, addressable | 380-450 | 0.15-0.25 | 0.10-0.22 | 1-3 pp |

### Offline like model: train 06-01 to 11-10, test 11-11 to 12-23

766k train and 237k test taps on described memes, 452 test users. Features use only the past. Baseline: meme like rate, user rate, user's source affinity, source rate, engine, position, the user's last 1/5/30 taps (mood), meme language and the user's rate in it. Logistic regression (gradient boosting gives the same picture).

| Model | within-user AUC | top-20% like rate per user | within-session AUC | top-20% per session |
|---|---|---|---|---|
| baseline | 0.658 | 51.3% | 0.597 | 46.3% |
| + static tags and topic | 0.658 | +0.2 pp [0.0, 0.4] | 0.603 | +0.5 pp [0.1, 0.8] |
| + personal tag/topic taste | 0.681 | +1.5 pp [0.9, 2.1] | 0.640 | +2.7 pp [2.0, 3.6] |
| + text similarity only | 0.699 | +1.8 pp [1.3, 2.3] | 0.653 | +2.9 pp [2.2, 3.7] |
| + taste + similarity | 0.706 | +2.2 pp [1.6, 2.9] | 0.666 | +3.9 pp [3.0, 4.8] |

- **Placebo:** each meme got the text vector of another random meme in the same language. Text similarity alone then gained 0.000 AUC and 0.0 pp. So the gain comes from content, not from leakage or activity level. Tag taste (format, length) keeps part of its gain, as expected, because tags were not shuffled.
- **Encoder choice matters little:** local bge-small 0.704, TF-IDF + SVD(64) 0.697 (within-user AUC, run without the language features).
- **By history size** (within-session AUC, baseline to full):

| taps before the send (since 2025-12) | sessions / users | change |
|---|---|---|
| 0-30 | 63 / ~60 | cannot tell |
| 30-200 | 123 / 65 | +0.02 [0.00, +0.04] |
| 200-2,000 | 390 / 101 | +0.04 [+0.02, +0.06] |
| 2,000+ | 3,134 / 146 | +0.07 [+0.06, +0.09] |

Limits: the test re-orders memes the current ranker already chose and users already saw. It is not a counterfactual on the whole pool. Overall AUC (0.94) is not informative here: it mostly separates generous likers from strict ones. The meme like rate in the baseline is built from the last 12 months only, weaker than prod `lr_smoothed`.

## 4. New fields: none

220 memes with 30+ taps from 45 sources, the best and worst by like rate inside each source (56% vs 29%). Labelled from stored description and text, blind to the rate, one labeller (me). Difference = like rate of memes with the trait vs the rest, same source.

| Candidate | n with trait | difference, pp | decision |
|---|---|---|---|
| topic (11 values) | 6-36 | every interval spans 0 (IT +3.6 [-0.2, +9.7]) | no field; embeddings already give topic for free |
| humour: wordplay | 33 | +5.7 [+2.3, +9.6] | no: 1 of 23 tests, one labeller; per-meme like rate captures quality after a few sends |
| humour: relatable, visual, cute, dark, vulgar, irony, niche | 10-49 | all span 0 | reject |
| sexual content | 11 | -7.5 [-15.5, 0.0] | no: `vulgarity` exists and shows -2.3 [-5.7, +1.1] on 1,600 sends |
| sensitive / depressing | 27 | -1.6 [-7.0, +3.3] | reject |
| joke needs the dropped caption / no joke alone | 17 | -4.3 [-10.9, +2.6] | cannot tell |
| ad / promo | 0 of 220 | | reject: a keyword scan of 28 days (1.4% of sends) returned memes about ads, no real promo in 30 checked |
| amount of text | | | already have `text` length |
| image quality / readability | not tested | | cannot be judged from stored text |

A longer JSON answer has a parsing cost and old memes would need new calls, so the bar is high.

## 5. Uses without a ranking model

| Use | Evidence of a gap | verdict |
|---|---|---|
| Leave video out of the personal push | within user: like -9.0 pp [-15.1, -2.9], open -2.3 pp [-4.3, -0.3]; 1,731 of 59k pushes in 2026 (3%) | small, cheap. Uses `meme.type`, not OCR |
| Duplicates | report C: near-duplicate images 0.06-0.2% of sends; text duplicates 6 in 28 days | no new work; `phash_shadow_v1` covers it |
| Block ads | none found | no |
| Wrong-audience filter (`fits_ru_audience=false`) | 1.2% of ru v2 sends, about -5 pp each | about +0.06 pp overall: not worth it |
| Newcomer first memes | long text already capped in explore | keep the cap if `cold_start_adapt` changes |
| Push meme by format / relatable / addressable | no field moves open rate clearly | no |
| Search | no data on demand | cannot tell |
| Moderator pre-filter | not tested (needs moderator-pool labels) | open |

## Recommended actions

1. **Interleaved test of a content-similarity re-rank** (users with 200+ taps).
   Build: one 64-d vector per described meme (TF-IDF + SVD or bge-small, local); per user a liked and a skipped vector; at queue refill generate twice as many candidates and re-order by `cos(liked) - cos(skipped)` inside the existing blend. Memes without a vector score 0.
   Test: half of each batch re-ranked, marked in `recommended_by`, compared inside the same user. About 2 weeks of sends gives a standard error near 0.3-0.5 pp.
   Expected: +1 to +2 pp like rate on re-ranked sends (my guess from the offline +2 to +4 pp; offline gains usually shrink, see `crosspost_ridge_loop_v1`). No claim on return.
2. **Spend vision calls on first descriptions of served and candidate memes, not on tags.** Effect: similarity coverage (88% of image sends now).
3. **Video out of the HQ push.** One filter. Expected about +0.3 pp push like rate overall.
4. **Do not add tag filters or boosts, and do not extend the prompt.**

Not checked: image quality, video content, moderator rejection, effect on return, whether OCR text (not only the English description) improves similarity.
