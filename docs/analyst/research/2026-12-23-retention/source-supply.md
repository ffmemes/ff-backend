# B. Source supply: how sources enter, how often, and is exposure matched to quality

Data: prod DB, read-only, pulled 2026-12-23. Window: feed sends 2026-09-24 to 2026-12-23, `segment='user'`, no `broadcast%`, no `uploaded_meme` / `share_link` rows: **693,458 sends, 965 users, like rate 42.5%** (likes / taps).

**Like rate measures used here**
- `raw`: likes / taps.
- `adj`: like minus the same user's own average in the window (users with 20+ taps), in pp.
- `adj-e`: `adj` minus the average `adj` of the engine that sent it. Engines pick very differently, so this is the fairer source comparison.
- `±` is a 95% interval clustered by user (not by meme, so it is a little too narrow).
- None of this measures return visits (other letters cover that).

Per-source table (637 sources): `sql/B-source-exposure.csv`. Uploader ids are removed.

## 1. Lifecycle from code

| Step | What happens | Where |
|---|---|---|
| Discover | Forwarded-from channels in **newly inserted** TG posts are upserted into `meme_source_candidate` (`times_forwarded`) | `src/storage/etl.py:102-156` |
| Add by hand | A moderator sends a t.me / vk / instagram link; row is `in_moderation`; language and status are set on the card | `tgbot/handlers/moderator/meme_source.py`, `moderator/registry.py:36-49`, `scripts/admin/advance_source.py` |
| Add by upload | Each uploader gets a `user upload` source; one reviewer approves each meme | `tgbot/handlers/upload/service.py:97`, `upload/moderation.py:441-510` |
| Vote | Weekly (Mon 10:00 MSK). Picks the most-forwarded unpolled candidate, needs Cyrillic text in 20 posts, poll is open 6 days | `scripts/serve_flows.py:121`, `storage/source_voting.py:627-663`, `:222-263` |
| Pass rule | 3+ voters, 2+ yes, more than 30% yes | `source_voting.py:49-53`, `:448` |
| Enable | `parsing_enabled`, cached posts run through the pipeline | `source_voting.py:537-570` |
| Parse | TG hourly, 25 sources per run, 10 posts each. VK hourly, 10 sources, 10 posts | `flows/parsers/tg.py:55-60`, `vk.py:62-63`, `storage/service.py:22-53` |
| Pick posts | From the latest 10, the top 5 **by views**; drop views < 30% of the source median; single media only | `storage/etl.py:26-27`, `:200-320` (VK `:379-500`) |
| Publish | `created` -> upload, ad check, dedup -> `ok` | `flows/storage/memes.py` |
| Auto-snooze after a parse | 3 empty parses, like rate < 10% (100+ reactions), or ad rate > 30% / >= 80% | `storage/service.py:170-290` |
| Auto-snooze stale (daily) | No parse and no raw posts for 7 days | `service.py:64-168` |
| Snooze by hand | `advance_meme_source` | `storage/moderation.py:36-55`, `:115-127` |

`handlers/admin/forward_channel.py` is not about sources: it forwards channel posts to users.

### What happens to existing memes

| Action | Memes leave the feed? |
|---|---|
| Snooze by moderator / CLI | **Yes** (`ok` -> `snoozed`; restored on re-enable) |
| Stale auto-snooze (daily flow) | **Yes** (`service.py:140-147`) |
| Auto-snooze after a parse (empty / low like rate / ad rate) | **No.** Only the source row changes (`service.py:199-283`). Engines filter `meme.status='ok'`, not the source status |
| `parsing_disabled` | **No** |

Today snoozed and disabled channels still have **26.9k `ok` memes** (no_posts_3x 17.8k, high ad rate 4.2k, disabled 4.3k, extreme ad rate 0.6k). Since 2026-12-19 they were **5.3% of regular feed sends** (1,919 of 36,174). The 16 sources snoozed by hand on 12-18 did leave the feed.

## 2. Sources

### By type and status

| Type | enabled | snoozed | disabled | in moderation | other |
|---|---:|---:|---:|---:|---:|
| telegram | 120 | 50 | 127 | 38 | |
| vk | 27 | 2 | 10 | 0 | |
| instagram | 0 | 11 | 3 | 1 | |
| user upload | 0 | 0 | 1 | 0 | 585 |

Enabled channel languages: ru 107, en 30, es 5, pl 2, uk 2, de 1. Active regular users (30 days, 472): ru 374, en 247, uk 44, es 7, hi 5, de 4 (a user can have several).

### New channel sources per month (by current status)

| Month | enabled | snoozed | disabled | in moderation | How they arrived |
|---|---:|---:|---:|---:|---|
| 2025-12 | 0 | 0 | 0 | 11 | link added by a user |
| 2026-01 to 04 | 0 | 0 | 5 | 4 | hand / legacy |
| 2026-05 | 4 | 2 | 17 | 0 | vote starts |
| 2026-06 | 7 | 0 | 14 | 1 | vote |
| 2026-07 | 5 | 4 | 12 | 2 | vote |
| 2026-08 | 9 | 2 | 12 | 1 | vote |
| 2026-09 | 4 | 3 | 9 | 2 | vote |
| 2026-10 | 10 | 2 | 9 | 2 | vote |
| 2026-11 | 4 | 0 | 15 | 2 | vote |
| 2026-12 | 3 | 2 | 5 | 1 | vote |

Since May almost every new channel source comes from the weekly poll. "Disabled" here is mostly polls that did not pass or failed preparation. Upload sources: 1 to 15 new per month.

Poll health: 111 polls, 56 passed, 47 rejected, 8 no quorum. Voters fell from 11 (May) to 5-6. **2,153 candidates wait** and about 4 polls a month are run.

### Sources added in the last 90 days (22 voted in)

| Group | Sends | raw | adj | adj-e |
|---|---:|---:|---:|---:|
| 22 new sources | 66.7k (9.6% of feed) | 36.7% | -0.8 ± 0.5 | -0.2 ± 0.6 |
| everything else | 627k | 43.1% | | |

After controlling for user and engine they are **average**. The spread inside is large:

| Good (adj) | Bad (adj) |
|---|---|
| tetrapozor +3.9 ± 1.1 (12.0k sends), most_na +3.8 ± 1.6 (5.8k) | gundomrays -9.5 ± 3.2, kenobimemes -7.5 ± 2.2*, smallpisi -5.9 ± 2.0*, c4misc -5.0 ± 1.9 (5.2k), onion_sorrow -4.3 ± 3.1* |

\* snoozed 12-18. The yes-share of a poll does predict quality somewhat (rank correlation 0.41, 53 passed sources), but a 100% yes can still be weak (c4misc).

### Freshness

| Check | Telegram (120 enabled) | VK (27 enabled) |
|---|---|---|
| Parsed how often | about every 5 h | about every 3 h |
| No new raw post for 30+ days | 12 | 8 posted nothing in 30 days (5 silent since 2024 to May 2026) |
| No meme that became `ok` in 30 days | 13 | 8 |
| New `ok` memes per day | 418 total, median 2.6 per source | 69 total, median 0.7 |

Dead sources are never snoozed: the page still returns old posts, and every parse moves `parsed_at`, so neither rule fires. The cost is only parser slots.

**Parsed but rarely `ok`** (memes created 09-24 to 12-16): overall 68.5% ok, 25.1% duplicate, 3.1% snoozed, 1.6% ad. Worst: wtf.rasha 24% ok, inscriptions_on_pics 32%, abstract_memes 33%, idontall 34%, screenshots_of_despair 36%. These are duplicate-heavy and several of them are good in the feed, so this is not a reason to switch them off.

## 3. Exposure against quality (90 days)

### By group

| Group | Share of feed | raw | adj | `ok` inventory |
|---|---:|---:|---:|---:|
| telegram | 69.6% | 41.5% | 0.0 ± 0.2 | 243k |
| vk | 16.4% | 45.1% | +0.9 ± 0.8 | 70k |
| user upload | 14.0% | 44.5% | -1.0 ± 0.7 | 8k |

Sources that are now snoozed: 4.9% of the window's sends at adj -2.3 ± 0.7. Disabled: 0.6% at -0.6.

### Biggest sources

| Source | Lang | Share | raw | adj-e | Verdict |
|---|---|---:|---:|---:|---|
| goat_mem | ru | 3.0% | 53.1 | +4.3 ± 1.3 | good |
| twitt_ota | ru | 2.8% | 54.0 | +4.4 ± 1.6 | good |
| vk/mysterious_conditions | ru | 2.5% | 50.0 | +3.2 ± 1.0 | good |
| **vk/eternalclassic** | en | 2.4% | 40.6 | **-3.5 ± 1.6** | over-shown, 1,700 new ok in 90 days |
| vk/dfzwe4 | ru | 2.3% | 51.3 | +3.5 ± 1.7 | good, but **blocked from new users** (below) |
| creamofmemes | ru | 2.3% | 44.0 | +1.6 ± 0.8 | good |
| irish_myst | ru | 2.3% | 49.9 | +3.0 ± 1.0 | good |
| **admeme** | en | 2.2% | 39.6 | **-3.6 ± 1.9** | over-shown |

`COLD_START_GUARDRAIL_SOURCE_URLS` (`recommendations/candidates.py:32-37`) still hides `vk/dfzwe4` and `vk/eternalclassic` from new users. dfzwe4 is now one of the best sources. New-user taste may differ, so test it on new users only.

### Over-shown weak sources

27 enabled channel sources are below average with the whole interval (adj-e): **14.7% of feed**. 15 of them are below -3 pp: **51.8k sends, 7.5% of feed**, 64 of 487 new `ok` memes a day, 48k in stock. Those 15: susiety, johndeesdankmemes, likedtiktoks, pan_gik, memyrekreacyjne, profunctor_io, admeme, eternalclassic, riftenelite, meme_gifland, weirdanimals, memesclubxd, gundomrays, afrosidemoon, c4misc. Several have wide intervals near zero on the upper side; use the CSV `ci2_pp` before acting. Many are en/es/pl/uk, so check what those readers would get instead.

Through which engine (share of that engine's sends going to the 27 weak sources):

| Engine | Share to weak sources | Engine adj (all sources) |
|---|---:|---:|
| recently_liked | 21.9% | **-2.8** |
| es_ranked | 17.8% | -1.2 |
| lr_smoothed | 15.2% | +2.1 |
| fresh_viral | 10.9% | +2.5 |
| like_spread_and_recent | 10.1% | +2.0 |
| goat | 5.9% | +6.0 |
| best_uploaded_memes | 0.2% | -1.2 |

`recently_liked` is the main weak-source channel: 95% of its sends are memes under 30 days old, taken newest first (`candidates.py:368-428`).

### Under-shown good sources

The best sources are not starved of sends; they run out of fresh supply. tetrapozor (19 sends per `ok` meme), most_na (16), creamofmemes (13), terraidiotica (11), goat_mem (10) against a median of 1.5. Good sources with large old stock and few sends per meme: memnydealer (1.4), wtf.rasha (1.7), paper.comics (2.1), geekshit (2.5), notreallyalke (2.5).

Why:
- **First moderator skip** (since 12-18): 67 to 80% of new memes get skipped first whatever the source. Among memes created 12-18 to 12-21, only 19 to 23% of goat_mem, dfzwe4, mysterious_conditions and most_na memes had reached a regular user (young cohort, but a skipped meme cannot come back).
- Lack of reactions is **not** the reason for ru/en: only about 1% of their `ok` stock has under 10 reactions.
- Language: memyrekreacyjne (pl) has 8,535 `ok` memes, 98.5% with under 10 reactions, and almost no Polish readers. es and de are similar (93% and 80% under 10).

### Never-shown inventory

About 0% of ru/en `ok` memes were never sent to anyone (moderators included). Overall 3%, mostly pl. I could **not** cheaply measure "never shown to a regular user" over all time; section 4 gives it for new memes.

### User uploads

| Fact | Value |
|---|---|
| Upload sources sent in 90 days | 408, 97k sends (14% of feed), 88% via `best_uploaded_memes` |
| Concentration | top 1 = 14.7% of upload sends, top 5 = 48% (6.8% of the whole feed), top 10 = 62.5% |
| Median user's feed that is uploads | 13% (90th percentile 27%) |
| Top 10 uploaders, adj-e | from -2.0 ± 2.0 to +5.7 ± 1.9; none is clearly bad |
| Auto likes (uploader + reviewer), all time, `ok` upload memes | 12.8k of 1.24M likes (1.0%); like rate 46.5% with, 46.3% without |
| Same, memes with <= 20 reactions (40 memes) | 65.5% with, 58.9% without |
| New uploads, 90 days | 208 ok + 85 published, 187 rejected, 135 duplicate; 36 uploaders |

Auto likes do **not** inflate upload like rates in any material way. They do act as an entry ticket: two likes satisfy the `nlikes > 1` filters at once, and `best_uploaded_memes` has no floor. So an approved upload skips the moderator first-skip gate. In the 09-24 to 11-23 cohort, 134 of 197 approved uploads got 50+ regular sends, against 738 of 30,023 channel memes (68% vs 2.5%).

## 4. Funnel for a new channel meme

Memes created 09-24 to 11-23 (at least 30 days old, mostly under the old moderator rule):

| Stage | All | ru | en |
|---|---:|---:|---:|
| Parsed into `meme` | 40,582 | 32,150 | 6,434 |
| `ok` | 30,023 (74%) | 22,821 (71%) | 5,321 (83%) |
| First moderator look | 29,366 | 22,816 | 5,321 |
| 10 reactions | 27,676 | 22,544 | 4,943 |
| Any regular-user send | 21,366 (71% of ok) | 16,845 (74%) | 4,210 (79%) |
| 10+ regular sends | 10,203 (34%) | 8,646 | 1,522 |
| 50+ regular sends | 738 (2.5%) | 717 | 19 |

| Time from `meme` row (hours) | median | p90 |
|---|---:|---:|
| First send / moderator look | 0.2 | 159 |
| First regular-user send | 1.6 | 310 |
| 10th reaction | 3.3 | 512 |

Source publish -> `meme` row is another 9 h (median).

**Biggest loss:** `ok` -> a regular user. 8,657 never got there, and 7,046 of them (81%) had a first moderator skip. (The other big loss, parsed -> ok, is mostly duplicates and is expected.)

**After the 12-18 rule** (created 12-18 to 12-21, 1 to 5 days old, 2,685 `ok`):

| First moderator vote | Memes | Reached a regular user | Mean regular sends |
|---|---:|---:|---:|
| like | 800 (30%) | 72.5% | 12.9 |
| skip | 1,785 (66%) | **3.8%** | 0.5 |
| no tap | 66 | 24% | 3.4 |

### Does the source still matter after a first skip? Yes, more than the vote

Memes created 09-24 to 12-10. Source class comes **only from memes older than 09-24** (out of sample; good = adj-e above +1 pp, weak = below -1 pp, 200+ taps). Numbers are regular-user `adj`.

| Source history | First vote like | First vote skip |
|---|---:|---:|
| good | +4.0 ± 1.1 | **+2.9 ± 0.8** (3,309 memes) |
| middle | -0.1 ± 0.7 | -1.3 ± 0.8 |
| weak | -2.0 ± 0.7 | -2.1 ± 0.8 |

A skipped meme from a good source beats a liked meme from a middle source. Caveat: skipped memes are counted only if they survived the old flow and reached regular users.

### Age of what regular users see

| Meme age at send (from `meme.created_at`) | <= 1 d | <= 7 d | <= 30 d | <= 90 d | <= 180 d | <= 1 y |
|---|---:|---:|---:|---:|---:|---:|
| Share of feed sends | 39.7% | 50.8% | 57.4% | 65.2% | 70.7% | 81.0% |

Raw like rate by age: <7 d 42.5, 7-30 d 42.2, 30-180 d 41.5, 180-365 d 40.8, >1 y 44.1. Old memes are not worse.

## 5. "Top 5 of the last 10 by views"

It is still there (`etl.py:26-27`, `:269-272`). **But it barely filters.** The window is re-ranked on every hourly run, so **80% of single-media posts get promoted** (median source 90%). Changing only the sort key would change little.

What the signal itself is worth: posts 10-24 to 12-15, percentile inside the source, 11.9k memes with 5+ regular taps. Interval resamples sources.

| Signal (read about 23 h after posting) | adj LR, bottom -> top fifth (pp) | top minus bottom, 95% CI | Spearman | Keep only top half: adj vs all |
|---|---|---|---:|---|
| views | -0.4, -1.0, -0.3, 0.0, +0.6 | 0.1 to 1.8 | 0.03 | +0.24 vs -0.09 |
| forwards / views | -2.7, -0.3, +0.4, +0.9, +1.3 | 2.9 to 5.0 | 0.08 | +0.95 vs +0.18 |
| **reactions / views** | -2.8, -1.3, -0.4, +0.8, +2.4 | **4.0 to 6.4** | 0.14 | +1.36 vs +0.10 |

- For like rate, **reactions beat forwards**. The decision log's forward finding was partly about share clicks, which I did not re-test (too few).
- Data: forwards present on 89% of posts (80% above zero), reactions on 80%. VK and channels without reactions have nothing.
- Forwards are read about a day later, so a forward rule needs a delay. Reaction counts are already scraped hourly and `raw_impr_rank` already uses them.
- A real effect needs a tighter gate (top half), which halves supply: about +1.3 pp on channel memes.
- Caveat: only memes that passed moderation and were shown are scored.

## Problems, ranked

| # | Problem | Evidence | Fix | Size | Expected effect |
|---|---|---|---|---|---|
| 1 | One moderator skip kills two thirds of new supply, including from the best sources | Skip-first reaches regulars 3.8%; good-source skips score +2.9 pp, above middle-source likes (-0.1) | For sources with good history, ask for two skips before dropping a meme | S/M | More new memes from good sources: about 1.5x if a second moderator likes a quarter of them (an assumption), up to 3x if they skipped the gate. About 22% of first skips would need one more view, under 2% of moderator sends. Like-rate gain likely under 1 pp; cannot promise. Fits the 2027-01-08 check |
| 2 | Weak sources take a large part of the feed | 15 sources below -3 pp = 7.5% of feed; 27 = 14.7% | Snooze the clearly bad ones (start: eternalclassic, admeme, c4misc, gundomrays); or demote by source history | S | About +0.3 pp if 7.5% of sends move to average sources. Too small to detect in one week. Check en inventory first (eternalclassic, admeme are big en sources) |
| 3 | `recently_liked` leans on weak sources | 21.9% of its sends to weak sources; engine adj -2.8 pp | Add the source-quality factor to its order (it only demotes personally disliked sources) | S | Engine is about 27% of sends; +1 to 2 pp inside it is plausible, so 0.3 to 0.5 pp overall. Unproven |
| 4 | Snooze and disable do not remove memes (parse auto-snooze, `parsing_disabled`) | 26.9k `ok` memes, 5.3% of feed since 12-19 | Call the same meme cascade for ad-rate and low-like snoozes; decide for disabled. Do **not** cascade `no_posts_3x` blindly (those are average, adj-e -0.3 ± 0.7) | S | Removes ad-heavy sources (4.9k memes). Like rate about unchanged |
| 5 | `no_posts_3x` probably snoozes live channels | 8 TG sources snoozed within 4 hours on 2026-03-26 (6.8k memes), which looks like a scraper failure; 18 sources in this state today | Check they are alive and re-enable; count an empty parse only when the page loaded correctly | S | Restores fresh supply from sources such as bugagashe4ki2 (+0.9), rzhets (+1.7, 11-07). Not checked against Telegram |
| 6 | Cold-start block list is stale | dfzwe4 now +3.5 ± 1.7 and hidden from new users | Recompute or remove the list; watch new-user first-likes | S | Better first impression possible; new users too few to measure fast |
| 7 | Parser gate is nearly a no-op and ranks by the weakest signal | 80% of posts promoted; views Spearman 0.03, reaction rate 0.14 | If supply must shrink (moderator time), keep the top half by reaction rate | M | About +1.3 pp on channel memes, half the supply |
| 8 | Sources with no audience or no life stay enabled | pl 8.5k memes, 98.5% with under 10 reactions; 8 VK and 12 TG silent 30+ days | Snooze by hand; add "no new post_id for N days" to the stale rule | S | Cleaner pipeline, moderator and describe budget; no like-rate effect |
| 9 | Good candidates wait too long | 2,153 waiting, about 1 poll a week, voters falling | Rank candidates by the forward/reaction rate of their posts, not only by forward count | M | Better sources per poll; `source_voting_weekly_v1` (2027-02-02) is running, do not change cadence before it |
| 10 | Uploads bypass the quality gate and are concentrated | Top 5 uploaders = 6.8% of the feed; 68% of uploads get 50+ sends | Nothing now. Top uploaders are not clearly bad | - | - |

## Not checked

- Effect of any source on return visits.
- Whether snoozed or silent channels are alive (I did not call Telegram or VK).
- "Never shown to a regular user" for all-time inventory.
- Intervals are not clustered by meme. Source comparisons are observational: who receives a source depends on affinity.
- Share clicks against forward rate (too rare).
- Whether the cold-start guardrail flag is on by config (guarded sends exist in the data, so it was on for some users).

## Files

`sql/B-pull.py`, `B-pull2.py` (pulls; caches with user ids go to a temp dir given as argument), `B-a1.py` to `B-a7.py`, `B-a8.py` (skip by source history), `B-a9-anonymize.py` (run after `B-a4.py`), `B-upload-autolikes.sql`, `B-vk.sql`, `B-source-exposure.csv`. The `B-a*.py` scripts run from the cache dir; `B-a3.py` to `B-a7.py` reuse the head of `B-a2.py` / `B-a3.py` or its pickles.
