# J. Onboarding: who to design for and what the first minute should be (2026-12-23)

Prod DB read-only, signups since 2025-07-01, segment `user` (3.5k). Intervals are 95%. "Tap" = a reaction in the first 24 h. "d1-7" = any reaction from 24 h to day 7. "20+" = 20 or more taps in 24 h. I did not get an independent review of this analysis.

## Short answer

- **The fall of May to September is mostly over.** Russian-app newcomers since 09-07 are at or above the old level on 5+, 10+ and 20+ taps. d1-7 since 10-31 is 18% [10-30] (n=56) against about 27% before: cannot tell.
- The one change that clearly lines up with the depth fall is the **channel popup at meme 5** (04-20 to 08-09). It is already gone.
- **A second popup, at meme 10, is still live** and fires again since 12-21. It is the clearest thing to remove.
- Target: a **Russian-speaking adult**, best of all one who came from a friend's link. Do not design for Uzbek-app users.
- Dan's "one language choice for English" **already exists**. Two of its six buttons (fa, hi) lead to 3 memes each.
- "First meme = most forwarded" is reasonable for sharing, but there is no evidence it raises taps or return.
- Proven-forwarded memes are **never shown in the bot**: crossposting sets `status='published'`, and every feed query needs `status='ok'`.

## 1. Why newcomers got worse

### By month, Russian app language

| month | n | tapped | 5+ | 10+ | 20+ | d1-7 |
|---|---|---|---|---|---|---|
| 2025-07 | 100 | 61 [51-70] | 47 | 34 | 17 [11-26] | 37 [28-47] |
| 2025-08 | 87 | 68 [57-76] | 52 | 43 | 24 [16-34] | 30 [21-40] |
| 2025-09 | 160 | 64 [57-71] | 48 | 36 | 18 [12-24] | 26 [20-34] |
| 2025-10 | 109 | 64 [55-73] | 40 | 30 | 19 [13-28] | 30 [22-39] |
| 2025-11 | 112 | 77 [68-84] | 60 | 45 | 31 [23-40] | 32 [24-41] |
| 2025-12 | 81 | 62 [51-72] | 46 | 33 | 19 [12-28] | 20 [13-30] |
| 2026-01 | 112 | 58 [49-67] | 44 | 31 | 23 [16-32] | 29 [21-38] |
| 2026-02 | 125 | 63 [54-71] | 44 | 34 | 11 [7-18] | 22 [16-30] |
| 2026-03 | 156 | 80 [73-86] | 56 | 38 | 22 [17-30] | 31 [24-38] |
| 2026-04 | 173 | 68 [61-75] | 51 | 39 | 24 [18-31] | 25 [20-32] |
| 2026-05 | 79 | 76 [65-84] | 54 | 32 | 22 [14-32] | 28 [19-39] |
| 2026-06 | 98 | 76 [66-83] | 56 | 26 | 14 [9-23] | 16 [10-25] |
| 2026-07 | 56 | 68 [55-79] | 43 | 23 | 14 [7-26] | 18 [10-30] |
| 2026-08 | 59 | 64 [52-75] | 41 | 24 | 14 [7-25] | 15 [8-27] |
| 2026-09 | 61 | 69 [56-79] | 46 | 34 | 23 [14-35] | 26 [17-38] |
| 2026-10 | 44 | 86 [73-94] | 73 | 64 | 41 [28-56] | 32 [20-47] |
| 2026-11 | 35 | 66 [49-79] | 49 | 37 | 14 [6-29] | 17 [8-33] |
| 2026-12 | 27 | 74 [55-87] | 63 | 56 | 44 [28-63] | 20 [8-42] (n=20) |

Months swing more than chance allows even with the same code (20+: 31% in 2025-11, 11% in 2026-02; month-to-month chi2 46 on 17 df). So a one-month or one-quarter move of 8 points is weak evidence by itself.

06-17 to 09-06 (n=156) against all other months (n=1,518): tapped 69 vs 69; 5+ -6 pp [-14, +2]; 10+ -12 [-19, -5]; 20+ -8 [-13, -2]; d1-7 -11 [-17, -4]. These intervals treat users as independent, so they are too narrow.

### Mix does not explain it

- Re-weighting every period to the 2025H2 mix of channel x Premium changes no number by more than 3 pp.
- By channel (organic only) the same dip is there: 20+ 17, 21, 20, 19, 14, 18, 32, 27 across the eight periods.
- Premium share (31-46%) and night signups (7-14%) show no matching step.
- Server speed did not change: median 0.1-0.2 s from a tap to the next meme in every month.
- What did move: block within 1 h was high in June to August for every app language (ru 27-34%). Block dates before April 2026 do not exist, so there is no earlier baseline. This could be worse traffic or a worse first screen. Cannot separate.

### Every change to the first 30 memes

Source: full git history.

| date | change |
|---|---|
| until 06-17 | new organic user got **only the multi-select language menu**; "done" -> welcome -> 3-2-1 -> meme |
| 2025-10-12 | share button under every meme |
| 2026-03-15..31 | cold start rewritten several times; `lr_smoothed` bug starts 03-27 (fixed 12-21) |
| 03-29 | upload promo replaces meme 10 for half of users; `likefollowbot`/`tapps` blocked |
| 04-01 | first 10-30 memes come almost only from `cold_start_explore` (before: fast_dopamine + best_uploaded) |
| **04-20** | **channel popup moved from meme 50 to meme 5** (no readout) |
| 04-28..10-30 | first-meme nudge, 50% |
| 05-03..06-25 | lazy language init; engine gate by sessions; like-count and share-button tests; random button colours |
| **06-17** | menu **and** welcome + 3-2-1 + meme sent at once |
| 07-02, 07-08, 07-16 | cold-start routing, queue and source guardrails |
| **08-09** | counter bug starts: popups almost stop firing (fixed 12-21). Explore floors raised |
| **08-11** | menu removed for new users; auto language; picker **before** meme for `en`; cold queue refills 5 |
| 09-07 | countdown removed; fresh-meme test (treatment was worse) until 10-30 |
| 10-30/31 | extra popups deleted (including channel at 5); picker moved **after** the first meme |
| 12-18 | 16 sources snoozed (all fa/hi/am) |
| 12-21/22 | scores recomputed; achievement popups at 10/100 fire again; faster skip; share sends the meme |

### Where people leave more: meme position, first 24 h

"% of users who got meme k and never got meme k+1". ru + en.

| k | 07-25..04-19 | popup at meme 5 (04-20..08-08) | since 08-09 |
|---|---|---|---|
| 5 | 8 (n=896) | 12 (n=252) | 6 (n=161) |
| **6** | 8 (824) | **22** (222) | 7 (151) |
| 7 | 6 (756) | 9 (173) | 8 (140) |
| **10** | **15** (635) | 8 (134) | 6 (121) |
| 11 | 12 (541) | 13 (124) | 8 (114) |

Reached 10+ memes, of those who reached 5 (ru):

| period | share |
|---|---|
| 07-25..01-26 | 70 [66-75] n=419 |
| 02-01..04-19 | 71 [65-76] n=251 |
| 04-20..06-16, popup at 5 | 57 [48-65] n=122 |
| 06-17..08-08, popup at 5 | 50 [38-62] n=58 |
| 08-09..10-30, popup mostly missed | 81 [71-88] n=79 |
| 10-31.., no popup at 5 | 81 [66-91] n=37 |

The step appears when the popup starts and goes away when it stops firing by accident. `en` shows the same direction (70 -> 48-54 -> 64).

Against it: 94-96% of users got "some later meme" after this popup, but before 08-09 pushes are not labelled, so a 15-minute push looks like a later meme. Inside the window, the 25 users who reached 6 without a logged popup did worse (24% vs 65%); I do not know how they were selected.

The second localized signature: stop after memes 2-4 was 41% [33-49] in 06-17..08-08 (menu and meme at once), against 21-29% in the other periods (ru+en).

### Ranked suspects

| # | suspect | what it explains | strength | status |
|---|---|---|---|---|
| 1 | channel popup at meme 5 | 10+ and 20+ fall, stop after meme 6 | moderate to strong (on/off/on, localized; not randomized) | removed |
| 2 | 06-17 menu + welcome + countdown + meme at once | early stops (memes 2-4), maybe d1-7 | weak to moderate | removed 08-11 |
| 3 | traffic quality (blocks high in all languages) | d1-7, early stops | cannot tell | - |
| 4 | feed: explore-only cold start since April, score bug | d1-7? | cannot tell; 09-10 recovered with the same engine | bug fixed 12-21 |
| - | ruled out: nudge (A/B flat), like count, share-button variants, speed, channel/Premium mix | | | |

The d1-7 fall starts in June, two months after popup 1. I have no proven cause for it.

## 2. Language picker for `en`

Cohort: app `en`, Latin name, not from a friend's link.

| | picker before meme (08-11..10-30) | meme then picker (10-31..) | difference |
|---|---|---|---|
| n | 81 | 50 | |
| got a meme | 62 | 94 | **+32 [+20, +45]** |
| tapped a meme | 41 | 32 | -9 [-26, +8] |
| 5+ taps | 22 | 20 | -2 [-17, +12] |
| d1-7 | 11 | 14 (n=44) | +3 [-10, +15] |
| blocked < 1 h | 19 | 6 | **-13 [-23, -2]** |
| got 2+ memes | 56 | 44 | |

Russian-app block within 1 h did not fall the same way (14% vs 16%), so the drop for `en` is probably real. This is before/after, not random. **Keep meme first.**

Who tapped the picker (language row rewritten after signup):

| | picker first: tapped / ignored | meme first: tapped / ignored |
|---|---|---|
| n | 36 / 45 | 20 / 30 |
| tapped a meme | 58 / 27 | 70 / 7 |
| 5+ taps | 33 / 13 | 45 / 3 |
| d1-7 | 6 / 16 | 22 / 8 |
| median seconds to the tap | 4.3 | 5.6 |

Tappers are self-selected; this is not the effect of the picker. 40% tap it after a meme. In the meme-first flow only 38% react to meme 1.

Choice (56 tappers): en 39, **ru 9 (16% [9-28])**, hi 5, fa 2, uk 1, es 0. Since 12-18 there are **3 ok memes each in `fa` and `hi`** (ru 197k, en 88k, uk 14k, es 11k).

## 3. Welcome text and countdown

| | tapped | 5+ | 20+ | d1-7 |
|---|---|---|---|---|
| ru, friend's link, no welcome (n=198) | 69 [62-75] | 51 | 28 | 34 [28-41] |
| ru, organic, welcome (n=1,137) | 71 [68-73] | 51 | 20 | 27 [24-30] |
| en, friend's link (n=60) | 62 | 42 | 15 | 38 [27-51] |
| en, organic (n=525) | 57 | 41 | 16 | 20 [16-23] |

This cannot measure the welcome: link arrivals chose a meme and have a friend. The welcome text has not changed since June 2024. Removing the countdown (09-07) took the first meme from 11.6 to 2.8 s with flat first tap (registry H11). The nudge, a text after meme 1, was flat in a real A/B (15.8 vs 16.0% first tap, n about 1,500 per arm). **Conclusion: short texts do not move first tap by much; removing the welcome is a taste call with an expected effect near zero.**

## 4. The first meme: which properties matter

1,934 newcomers (ru/en app, not from a link), 883 different first memes. Linear model with app x signup month x channel fixed effects, errors clustered by meme. Like rate and rating count are as of the month before signup.

| property of meme 1 | share | tapped, pp | 5+, pp | d1-7, pp |
|---|---|---|---|---|
| like rate +0.1 | - | +0.6 [-1.8, +2.9] | -0.9 [-3.7, +1.9] | -0.8 [-3.2, +1.6] |
| 10x more ratings | - | +0.5 [-1.2, +2.3] | -1.2 [-3.1, +0.8] | -0.7 [-2.4, +1.1] |
| video | 14% | +2.0 [-4.5, +8.6] | +4.5 [-2.7, +11.7] | +1.0 [-5.5, +7.5] |
| 5 words or fewer | 45% | +2.9 [-1.1, +7.0] | +5.1 [+0.4, +9.7] | +3.6 [-0.6, +7.9] |
| over 30 words | 15% | +0.6 [-5.3, +6.4] | -6.5 [-12.7, -0.2] | -3.7 [-9.4, +2.0] |
| has a caption | 8% | +1.1 [-6.2, +8.4] | +4.9 [-1.8, +11.7] | +1.8 [-5.8, +9.4] |
| under 30 days old | 37% | -0.6 [-4.9, +3.6] | +4.1 [-0.8, +9.0] | +0.9 [-3.5, +5.3] |
| posted in our channel before | 2% | -0.8 [-16, +14] | +2.3 [-11, +16] | +4.9 [-8, +18] |
| a share link of it brought someone | 2% | +2.7 [-9, +15] | +10 [-3, +23] | +4.5 [-7, +16] |
| source post forwarded above its source's norm | 43% of read | -7.2 [-14, -0.8] | -4.4 [-12, +3] | -4.0 [-11, +3] |
| uploaded by a user / VK | 18% / 22% | -3 / +2, ns | -4 / -2, ns | -4 / -1, ns |

- Language match cannot be read: every mismatch comes from a person's own choice or a Cyrillic name, so it describes the person.
- About 30 tests. The three intervals that exclude zero are what chance gives. **The only usable hint: a short meme (few words) is safer than a long one.**

## 5. Forwarded memes

The list (30 `ru` + 30 `en` image memes, kept outside the repo). Score = ln((forwards+10)/(expected forwards+10)) + 0.3 ln(1+clickers), where expected = our channel's rate that month x views. Filters: tags say no context needed, no politics, vulgarity 0, not timely, fits the audience, at most 25 words; 3 `ru` memes removed by hand from their descriptions. **I did not look at the images.**

- With `status='ok'` only, the list is almost empty (1 ru, 3 en). All 60 are `published`.
- Tags exist for crossposts since April 2026 only, so older hits are left out.
- Counts are small: about 500 views and 20 forwards per ru meme, 130 views and 6 forwards per en meme. Treat the order as noise and the set as "better than average".
- Share-link evidence is thin: 1,190 non-self clicks over 888 memes in all history.

**Do forwarded memes differ from liked ones? Yes.** 6,399 crossposted memes with 50+ ratings:

| | clickers per 1k bot sends |
|---|---|
| channel forward ratio, bottom quarter -> top quarter | 0.09, 0.13, 0.20, **0.24** |
| like rate, bottom quarter -> top quarter | 0.26, 0.10, 0.15, 0.19 |

Rank correlation of forward ratio with like rate: -0.01. Like rate does not find shareable memes; channel forwards do, weakly.

**Do people who arrive by a friend's link behave better?** ru: 20+ 28 [22-34] vs 20 [18-23], d1-7 34 [28-41] vs 27 [24-30], tap and 5+ the same. en: d1-7 38 [27-51] vs 20 [16-23]. Some of this is who has friends in the bot, not the meme.

## 6. Who to design for

Since 2025-07. "Power" = 14+ active days in some 28 of the first 90 (signups before 09-24). "Brought" = at least one invite or a non-self click on their link.

| group | per week, last 90 d | tapped | d1-7 | power | brought |
|---|---|---|---|---|---|
| **ru app, no link** | 7.3 | 76 [66-83] | 25 (all: 25) | 48/1,382 (3.5%) | 33/1,476 (2.2%) |
| **friend's link, ru** (+ en 0.2) | 2.1 | 70 | 19 (all: 34) | 10/171 (5.8%) | 12/198 (6%) |
| en app, no link | 6.7 | 34 [25-44] | 11 (all: 18) | 18/633 (2.8%) | 7/719 (1%) |
| uz app | 4.8 | 29 | 0 (all: 2) | **0/428** | 0/490 |
| other app | 1.6 | 30 | 5 (all: 12) | 4/203 | 3/223 |

1. **Primary: Russian-speaking, organic.** The largest group that taps and stays.
2. **Friend's link.** Small, and the best: more power users, brings others about 3x more often. Do not add anything to their first screen.
3. **English app.** Keep cheap: meme, then one-tap language. Some of them are Russian speakers (16% of picker taps).
- **Not worth designing for:** Uzbek app (58% block within a day since 10-31, none became a power user), other languages.

Note: who becomes a power user is mostly visible on day 1 (20+ taps: 12%; under 20: 1-3%).

## 7. The first minute

### Russian or CIS app, or Cyrillic name

1. `/start` -> one meme with the usual like / next buttons. **No text at all.**
2. Each tap -> next meme.
3. **No popup at meme 10** (remove `achievement.nmemes_sent_10`; keep 100).

Removed: the welcome message ("Лайкай то, что нравится…"), the 10-meme achievement.

### English or unknown app, Latin name

1. `/start` -> one English meme. No welcome.
2. Right under it, the picker, one tap: **"Pick your meme language 👇"** (Russian interface: "Выбери язык мемов 👇"). Buttons: `English`, `Русский`, `Українська`, `Español`. **Remove فارسی and हिन्दी.**
3. Tap -> picker disappears, next meme. No tap -> nothing more.
4. No popup at meme 10.

### Friend's link

Unchanged: the shared meme, nothing else.

### First meme (optional, judgement)

For organic ru and en: pick at random from the 30 in `J-first-memes.csv` for that language, then the normal feed. This needs code to send `published` memes. Skip it for arrivals from our channel (`sc_`), who may have seen them.

### Evidence per step

| step | basis |
|---|---|
| remove popup at 10 | data: 15% stopped there against 5-6% around it (07-25..04-19, n=635); popups are live again since 12-21 |
| keep meme first, picker second | data: before/after, got +32 pp, 1 h block -13 pp |
| remove fa/hi | fact: 3 memes each; 7 of 56 picker users chose them |
| no welcome | judgement (Dan's idea); data says near zero either way |
| forwarded first meme | judgement; forwards predict share clicks, not taps or return |
| ask `en` only, not ru | existing behaviour |

### Expected effect, honestly

- Popup at 10: about 40% of ru signups reach 10 memes; removing it should keep about 9 in 100 of those, **about +3 to +4 pp of all ru signups going past meme 10**. Too small to see at our traffic.
- No welcome: 0, maybe +2 pp on first tap.
- fa/hi: helps roughly 1 person in 10 weeks or fewer.
- Forwarded first meme: taps and return unchanged; share clicks may rise, but there are only 2-6 a week, so we will not see it for months.

### How we will know

ru + en signups are **18.5 a week** (last 24 weeks; uz excluded). Smallest change detectable (80% power, before = the last 24 weeks):

| metric | baseline | 4 weeks | 8 weeks | 12 weeks | 26 weeks |
|---|---|---|---|---|---|
| tapped | 59% | 17 pp | 13 pp | 11 pp | 9 pp |
| 5+ taps | 41% | 17 | 13 | 11 | 9 |
| d1-7 | 19% | 14 | 10 | 9 | 7 |
| blocked < 1 h | 19% | 14 | 10 | 9 | 7 |

Month swings make these optimistic. So: **the before/after will not prove a gain.** Use it as a safety check:

- After 8 weeks (about 150 ru+en), revert if first tap among got-a-meme ru+en is more than 13 pp under the previous 24 weeks, or 1 h block is more than 10 pp over.
- After 2 weeks, count directly: stops after meme 10 (should be near 6%), share of `en` picker taps.
- Report ru and en separately and leave uz out of the onboarding number.

## What stays unknown

- Why d1-7 fell from June, and whether it is still low (18% on 56 users).
- Why 47% stop after meme 1 (report D). Nothing here fixes that.
- Whether newcomers from June to August were a different kind of traffic.
- The effect of the welcome text itself. No clean experiment exists.
- Which single meme is a better first meme. Impossible at this traffic.
- Organic vs push before 2026-08-09; block dates before April 2026.
- Picker taps are not logged; I inferred them from `user_language.created_at` (a later `/lang` change would also count).
