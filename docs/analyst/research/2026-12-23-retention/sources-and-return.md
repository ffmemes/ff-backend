# A. Do sources change whether a regular user comes back? (2026-12-23)

## Answer

- **A per-source effect on return cannot be measured with this data.** Source effects do not repeat: time-split correlation is about 0 (-0.07 for the primary outcome), user-split 0.0 to 0.35.
- **Sources do differ in like rate, and that repeats** (split-half r 0.54 to 0.68). The differences are small: true SD about 1.3 pp after adjusting for user and engine.
- **No source is bad on several reliable signals.** Like rate is the only reliable per-source signal, so there are no strong candidates to disable.
- **Do not disable sources to improve return.** A watch list of 5 enabled sources with reliably low like rate is below. It is a taste call, not a retention fix.

## Data

Feed sends, segment `user`, 2025-12-23 to 2026-12-23. 3,999 users, 132,667 sessions, 3.51M sends. Median session 5 memes; 35% of sessions are one meme. The top 1% of users make 28% of sessions.
Outcome window: a new session starting 12 h to 72 h after the session's last send.

### Problem with "organic vs push" (read this)

- Push rows are labelled `broadcast%` only **since 2026-08-09**. Before that, a return from a push looks organic. So `org72` drops from 80-90% to about 30% in August. This is a labelling change, not a product change.
- Since 2026-08-10, **81% of sessions start with a push tap** by the brief's rule, but only **9%** start with a push opened within 15 min of delivery. Most are taps on an old push button that was simply the last message in the chat.
- So I report: `org72` (brief's primary), `any72` (no classification, consistent all year), and `org72_f` (push only if opened within 15 min). Conclusions are the same for all three.

Since 2026-08-10 (32,141 sessions, 1,448 users): org72 36%, org72_f 83%, push72 80%, any72 85% (session weighted); user weighted org72 6%, any72 26%.

## 1. Baseline

| outcome (full year) | session weighted | user weighted | n sessions |
|---|---|---|---|
| org72 (brief) | 72.6% | 35.0% | 132,026 |
| push72 | 19.4% | 4.1% | 132,026 |
| any72 | 84.2% | 38.5% | 132,026 |
| next Moscow day, organic | 65.8% | 33.1% | 132,349 |
| 7 days, organic | 81.8% | 44.5% | 131,264 |

The two weightings differ a lot because heavy users come back anyway.

| R2 of return (org72) | value |
|---|---|
| user identity only (adjusted) | 0.19 |
| activity, time, push flag, week; no user | 0.44 |
| both | 0.51 |

Within-user effects (user fixed effect, controls: session length, trailing 7-day activity, gap since previous session, push start, new user, week, weekday; clustered by user), pp of return:

| session feature | org72 [95%] | next day [95%] | 7 d [95%] |
|---|---|---|---|
| like rate 0% -> 100% | +1.3 [-0.1, +2.7] | +2.1 [+0.8, +3.4] | +1.1 [-0.2, +2.4] |
| no tap at all | -18.3 [-19.5, -17.1] | -12.1 [-13.2, -10.9] | -10.1 [-10.9, -9.3] |
| session length x2.7 | +2.5 [+2.1, +2.8] | +3.0 [+2.6, +3.3] | +0.3 [+0.1, +0.5] |
| distinct sources x2.7, same length | -0.8 [-2.6, +1.0] | -1.7 [-3.5, +0.0] | -0.3 [-2.0, +1.3] |
| repeat share 0 -> 100%, same length | +2.7 [-0.1, +5.6] | +4.5 [+1.7, +7.3] | +1.8 [-0.7, +4.3] |

- Like rate barely matters for return. Without top 1% users: +0.6 (se 0.8). Since August: +0.9 [-0.7, +2.5].
- "No tap" is large, but it is the user already leaving, not a source property.
- Source variety and repeats have **no stable effect**. With only a linear log-length control repeats looked harmful (-10 pp); with length bins that disappears. In sessions of 8+ memes the sign flips again (repeats -4.0 [-7.5, -0.5] on org72, -1.2 [-4.0, +1.5] next day). Treat as noise or a length artifact.

Raw table (org72; "within user" = session minus that user's average):

| session length | sessions | org72 | within user pp |
|---|---|---|---|
| 1 | 46,983 | 60% | -5.8 |
| 2-3 | 12,320 | 81% | +6.6 |
| 4-15 | 27,214 | 77% | +2.1 to +2.7 |
| 16-60 | 28,947 | 79-80% | +2.4 |
| 61+ | 16,562 | 82% | +3.5 |

## 2. Source effect on return

227 sources with >=1,000 sends and >=30 users (97.5% of sends). Effect = change in return when a source's share of a session goes from 0 to 100%, same user, same controls. Empirical Bayes shrinkage, user-clustered errors.

| outcome | true SD est. | median SE | user-split r (Pearson / precision-weighted) | time-split r (Pearson / weighted) | q<0.1 (BH) |
|---|---|---|---|---|---|
| org72 | 2.1 pp | 4.3 pp | -0.02 / 0.20 | -0.07 / 0.06 | 10 |
| next day | 2.3 | 4.5 | 0.04 / 0.23 | 0.01 / 0.07 | 12 |
| 7 days | 2.0 | 3.4 | 0.09 / 0.28 | -0.01 / -0.05 | 11 |
| any72 | 2.6 | 3.7 | 0.16 / 0.35 | 0.08 / 0.24 | 21 |
| org72_f | 2.6 | 3.8 | 0.14 / 0.33 | 0.09 / 0.25 | 21 |
| push72 | 1.0 | 1.5 | 0.31 / 0.35 | not computable (no labelled push early) | 12 |
| org72, since August only | 4.6 | 8.2 | 0.16 / 0.10 | - | 1 |

The user split still shares calendar time, so the time split is the stricter test.

**Minimum detectable effect (80% power, org72):**

| source | per +100% share, one test / 227 tests | per +10 pp of a session |
|---|---|---|
| median source | 11.9 / 19.3 pp | 1.2 / 1.9 pp |
| top-20 by volume | 3.6 / 5.8 pp | 0.36 / 0.58 pp |

For scale: even if the estimated 2 pp true SD is real, a source with 3% of the feed moves return by about 0.06 pp. Switching sources off cannot move return by a visible amount.

Five sources are nominally significant and keep their sign in both time halves: vk.com/wtf.rasha (+4.6 / +4.6), vk.com/mysterious_conditions (+2.9 / +2.8), vk.com/ru9gag (+5.4 / +14.0), am_devs (-6.6 / -6.8), matroskina_memes (-4.3 / -5.2). They were picked **after** looking at the full sample, so this is not independent evidence. They are hypotheses only. Others flip (ithumor +12.9 / -2.8, eblakanae -6.8 / +3.8).

## 3. Faster signals (per send)

Adjusted for user x engine, feed position and month. 3.5M sends.

| signal | base | true SD between sources | user-split r (Pearson / weighted) | time-split r (Pearson / weighted) | reliable? |
|---|---|---|---|---|---|
| like (among taps) | 42.7% | 1.26 pp | 0.57 / 0.68 | 0.54 / 0.62 | yes, moderately |
| continues (tap <30 min and next tapped) | 90.8% | 0.26 pp | 0.27 / 0.33 | 0.22 / 0.31 | weak |
| session killer (last meme) | 3.8% | 0.16 pp | 0.34 / 0.37 | 0.02 / 0.05 | no |

Without the engine adjustment, unshrunk like differences have SD 2.6 pp (5th to 95th percentile about -5 to +3.5), so the conclusion does not depend on it.

**Do they predict return?** Each session gets the average source score of its memes, with scores estimated on the other half of users:

| score, +1 SD (within user) | org72 pp [95%] | next day | 7 d |
|---|---|---|---|
| source like (1 SD = 0.75 pp like) | +0.50 [+0.19, +0.81] | +0.47 [+0.20, +0.74] | +0.33 [-0.01, +0.67] |
| source continuation | +0.11 [-0.12, +0.34] | +0.20 [-0.04, +0.43] | -0.02 [-0.22, +0.17] |
| source killer | -0.15 [-0.39, +0.08] | -0.21 [-0.44, +0.02] | +0.03 [-0.18, +0.24] |

Sessions with more well-liked sources are followed by slightly more returns. Do not read it as causal: the session's own like rate going from 0 to 100% moves return by only 1.3 pp, so a 0.75 pp shift in source like cannot by itself produce 0.5 pp. It more likely marks what the engines and inventory serve to users who are in an active phase. At source level, like rate vs return effect correlate +0.10 [-0.02, +0.20]: not established. Continuation and killer: zero.

## 4. Ranked sources

Full table: `A-source-ranking.csv` (227 sources). Columns: id, url, type, language, status, sends and users 90 d, feed share, like / continuation / killer adjusted (pp, with intervals and q), return effects (org72, next day, 7 d, any72) with intervals, raw like, ok memes. Signals use 365 d; sends and share use 90 d. "like pp" is versus the typical source; "killer pp" positive is worse. The sort order (composite of like, continuation, killer) includes two weak signals, so read `like pp` first.

### Top 20 (>=300 sends in 90 d, by composite like+continuation-killer)

| id | source | lang | status | sends 90d | users | feed % | like pp | cont pp | killer pp | return org72 pp [95%] | any72 pp | ok memes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 23276 | t.me/tetrapozor | ru | enabled | 12014 | 396 | 1.75 | +2.5 | +0.30 | -0.37 | -0.2 [-4.0, +3.6] | +4.2 | 628 |
| 85 | t.me/ripbadmemes | ru | disabled | 1188 | 195 | 0.17 | +0.8 | +0.42 | -0.33 | -0.2 [-3.4, +3.1] | -1.0 | 1587 |
| 23466 | t.me/most_na | ru | enabled | 5780 | 319 | 0.84 | +2.5 | +0.25 | -0.19 | +0.1 [-3.9, +4.0] | +2.5 | 354 |
| 23237 | t.me/creamofmemes | ru | enabled | 15784 | 414 | 2.29 | +1.8 | +0.31 | -0.15 | -0.1 [-4.0, +3.8] | +0.6 | 1264 |
| 50 | vk.com/pesbl | ru | enabled | 1627 | 171 | 0.24 | +1.3 | +0.24 | -0.23 | -0.7 [-4.5, +3.2] | -1.9 | 1110 |
| 149 | t.me/sarcastticmemes | en | snoozed | 552 | 93 | 0.08 | +0.1 | +0.28 | -0.29 | +0.9 [-2.7, +4.5] | +1.5 | 854 |
| 63 | vk.com/reddit | en | enabled | 10356 | 295 | 1.50 | +0.4 | +0.39 | -0.19 | -0.3 [-2.3, +1.7] | +0.2 | 5125 |
| 22752 | upload:uploader-1 | - | created | 1802 | 206 | 0.26 | +2.7 | +0.17 | -0.11 | +0.7 [-3.1, +4.5] | +1.4 | 33 |
| 1522 | upload:uploader-2 | - | created | 1080 | 133 | 0.16 | +0.9 | +0.19 | -0.24 | -1.2 [-5.0, +2.5] | -0.7 | 212 |
| 7 | vk.com/wtf.rasha | ru | enabled | 7041 | 324 | 1.02 | +2.0 | +0.11 | -0.18 | +4.0 [+2.0, +5.9] | +4.1 | 4280 |
| 64 | vk.com/mysterious_conditions | ru | enabled | 17324 | 494 | 2.52 | +2.0 | +0.29 | -0.06 | +2.6 [+1.0, +4.1] | +2.4 | 5919 |
| 160 | t.me/sarcasm9 | en | enabled | 2433 | 164 | 0.35 | -0.3 | +0.33 | -0.22 | -1.9 [-5.1, +1.4] | -2.1 | 1528 |
| 23 | t.me/low_content | ru | enabled | 1700 | 149 | 0.25 | +0.0 | +0.50 | -0.07 | +0.1 [-3.3, +3.6] | -0.2 | 1767 |
| 22958 | t.me/sick_sad_memes | ru | enabled | 6959 | 284 | 1.01 | -1.0 | +0.36 | -0.22 | +0.4 [-3.6, +4.5] | -0.4 | 1533 |
| 147 | t.me/unfilteredhumour | en | snoozed | 595 | 89 | 0.09 | -0.0 | +0.24 | -0.20 | +0.4 [-2.9, +3.7] | +0.9 | 908 |
| 4998 | upload:uploader-3 | - | created | 9425 | 193 | 1.37 | +0.8 | +0.14 | -0.19 | -1.5 [-4.7, +1.8] | -0.3 | 1236 |
| 35 | t.me/about50posts | ru | enabled | 4380 | 277 | 0.64 | +0.0 | +0.28 | -0.15 | -0.2 [-2.8, +2.5] | -0.5 | 3806 |
| 10 | t.me/twitt_ota | ru | enabled | 19093 | 428 | 2.77 | +2.3 | +0.07 | -0.09 | +0.0 [-1.6, +1.7] | +0.7 | 4559 |
| 23061 | t.me/terraidiotica | ru | enabled | 6289 | 318 | 0.91 | +1.3 | +0.16 | -0.12 | +1.4 [-2.4, +5.2] | +6.4 | 561 |
| 67 | vk.com/ru9gag | en | enabled | 2625 | 233 | 0.38 | +0.2 | +0.18 | -0.19 | +4.1 [+1.2, +7.0] | +4.9 | 1984 |

### Bottom 20 (worst first)

| id | source | lang | status | sends 90d | users | feed % | like pp | cont pp | killer pp | return org72 pp [95%] | any72 pp | ok memes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 29 | t.me/shitpost | en | enabled | 4375 | 182 | 0.64 | -1.1 | -0.49 | +0.20 | -1.4 [-4.0, +1.3] | -0.6 | 4215 |
| 23076 | t.me/scsmem | ru | enabled | 5259 | 290 | 0.76 | -1.2 | -0.20 | +0.25 | -0.5 [-4.4, +3.4] | +0.8 | 882 |
| 16588 | upload:uploader-4 | - | created | 493 | 76 | 0.07 | -3.9 | -0.07 | +0.08 | +0.5 [-3.3, +4.3] | +1.1 | 72 |
| 106 | t.me/kabinet_memologa | ru | enabled | 8190 | 307 | 1.19 | -0.9 | -0.07 | +0.25 | -0.2 [-2.8, +2.5] | -0.5 | 3730 |
| 23358 | t.me/kenobimemes | ru | snoozed | 1407 | 179 | 0.20 | -3.4 | -0.02 | +0.02 | +0.2 [-3.9, +4.3] | +0.4 | 0 |
| 21942 | t.me/somuchwork | ru | enabled | 2794 | 255 | 0.41 | +0.5 | -0.31 | +0.15 | +0.9 [-2.3, +4.1] | +0.5 | 565 |
| 39 | t.me/johndeesdankmemes | en | enabled | 776 | 104 | 0.11 | -0.9 | -0.12 | +0.15 | -0.3 [-4.2, +3.6] | -0.3 | 725 |
| 22644 | t.me/puernoe | ru | snoozed | 530 | 124 | 0.08 | -2.9 | -0.11 | -0.01 | +0.0 [-4.1, +4.1] | +0.6 | 0 |
| 23413 | t.me/kivaspizditmoney | ru | enabled | 3973 | 224 | 0.58 | +0.1 | -0.22 | +0.17 | -0.7 [-4.7, +3.3] | +1.7 | 453 |
| 23005 | t.me/shaurmenervbl | ru | enabled | 4664 | 328 | 0.68 | -1.2 | -0.11 | +0.13 | +1.1 [-2.8, +5.0] | +1.3 | 734 |
| 23115 | t.me/cdlulz | ru | enabled | 5403 | 275 | 0.79 | -0.0 | -0.27 | +0.12 | +0.2 [-3.6, +3.9] | +0.9 | 743 |
| 79 | t.me/thedankestmemes | ru | enabled | 8396 | 318 | 1.22 | -0.2 | -0.22 | +0.14 | +0.1 [-2.1, +2.2] | -0.6 | 6051 |
| 36 | t.me/insane_memes | en | enabled | 5036 | 232 | 0.73 | -0.3 | -0.28 | +0.09 | +0.4 [-1.8, +2.6] | +1.1 | 4696 |
| 142 | t.me/admeme | en | enabled | 15179 | 283 | 2.20 | -1.3 | -0.17 | +0.07 | -0.7 [-2.8, +1.4] | -1.9 | 10467 |
| 20 | t.me/ithumor | ru | snoozed | 993 | 135 | 0.14 | +0.5 | -0.20 | +0.20 | +4.4 [+1.3, +7.5] | +6.0 | 1191 |
| 78 | t.me/godnosklad | ru | enabled | 4715 | 246 | 0.69 | -1.5 | -0.13 | +0.07 | -2.1 [-4.7, +0.5] | -2.7 | 5035 |
| 27 | t.me/afrosidemoon | en | enabled | 8102 | 248 | 1.18 | -1.4 | -0.18 | +0.04 | +1.0 [-1.2, +3.2] | +1.2 | 6986 |
| 419 | upload:uploader-5 | - | created | 333 | 114 | 0.05 | -2.3 | -0.12 | -0.01 | +0.1 [-3.8, +4.1] | +1.6 | 19 |
| 23219 | t.me/gringo_sc | ru | snoozed | 2976 | 228 | 0.43 | -1.1 | -0.16 | +0.08 | -0.2 [-4.2, +3.9] | -0.4 | 361 |
| 54 | vk.com/zogolovok | ru | enabled | 4514 | 190 | 0.66 | -1.1 | -0.09 | +0.11 | -0.9 [-4.3, +2.5] | -4.0 | 3543 |

### Watch list: enabled, like reliably below average

| id | source | lang | status | sends 90d | users | feed % | like pp | cont pp | killer pp | return org72 pp [95%] | any72 pp | ok memes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 32 | t.me/profunctor_io | ru | enabled | 760 | 143 | 0.11 | -2.0 | +0.23 | -0.15 | -0.3 [-4.2, +3.6] | -0.4 | 477 |
| 23284 | t.me/c4misc | ru | enabled | 5234 | 278 | 0.76 | -2.0 | +0.02 | -0.03 | +0.2 [-3.8, +4.2] | +0.6 | 744 |
| 22457 | t.me/sadcorporategirls | ru | enabled | 2170 | 222 | 0.32 | -1.8 | +0.20 | +0.04 | -0.4 [-4.4, +3.7] | -0.6 | 562 |
| 23206 | t.me/sorokaplu | ru | enabled | 2655 | 234 | 0.39 | -1.6 | +0.01 | -0.10 | -0.6 [-4.6, +3.5] | -0.1 | 343 |
| 22902 | t.me/homelanderlol | ru | enabled | 4287 | 269 | 0.62 | -1.4 | +0.22 | -0.03 | -0.2 [-4.1, +3.8] | -0.1 | 903 |


### Cost of disabling the watch list

| set | sources | share of 90 d feed sends | ok memes lost | expected gain |
|---|---|---|---|---|
| watch list (like q<0.05, still enabled) | 5 | 2.2% | 3,029 of 321,170 (0.9%) | about +0.04 pp overall like rate; return: not measurable |

Also reliably low but already snoozed or disabled: hindi_jokes_desi_memes (-4.2), kenobimemes (-3.4), smallpisi (-3.1), puernoe (-2.9), abstracthumor (-2.6), hod_kotami (-2.3), mvkpsn (-2.0). The 2026-12-18 snoozes agree with this data. A few user uploaders are low too (ids in the CSV), each with a tiny share.
Large English sources admeme (2.2% of feed), afrosidemoon (1.2%) and shitpost (0.6%) are about 1.1-1.4 pp low over the year and 2.8-4.7 pp low in the raw 90-day residual, but not significant after shrinkage. Recheck them in a few months.

## Recommendations (ranked)

1. **Do not switch off any source for retention.** Evidence: time-split r about 0; minimum detectable effect is far above any plausible effect.
2. **Optional:** snooze c4misc, homelanderlol, sorokaplu, sadcorporategirls, profunctor_io. Expected: +0.04 pp like rate. Low value, low risk.
3. **Judge sources by adjusted like rate**, not by return, continuation or last-meme rate.
4. **If Dan wants a causal answer** on a source or a quality floor, it needs a randomized holdout by user. With 200-300 WAU even that will only detect large effects (several pp).
5. **Fix the organic/push definition** before the next retention readout: a tap on a stale push button makes 81% of sessions "push". Use "opened within 15 min of delivery" (what `v_feed_session` already does).

## Not checked

- Why any source would affect return (content topics, media type).
- Returns through anything other than a feed send or push tap (inline share, group chats, commands without a meme).
- Accounts that are automated but not in the exclusion list.
- Queue position and what else was available at serving time (not stored), so engine selection is only partly controlled.
- Blocks as an outcome.
- Sources under 1,000 sends (2.5% of sends).

## Files

`sql/A-pull.py`, `A-build.py`, `A-analyze.py`, `A-robust.py`, `A-check.py`; local data in `data_A/` (contains user ids, keep local; `data_A/analyze.log` is the full output).
