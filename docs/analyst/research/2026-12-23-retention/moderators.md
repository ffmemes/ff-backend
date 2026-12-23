# The moderator community: what it does and how to use it (2026-12-23)

## Short answer

- **Moderators are heavy users who pressed an invite button.** Promotion did not make them more active or more likely to stay.
- **Their real job is supply.** They see almost every new meme first and cast about 8 of its first 10 votes. They also cast 88% of source-poll votes.
- **A single skip from one moderator says almost nothing** about whether regular users will like a meme (about 1 point).
- **Source-poll results do say something.** Sources with a stronger "yes" got about 6 points more likes later.
- **No growth effect is visible.** An apparent doubling of share clicks after promotion is moderators clicking each other's links.
- Proposals: (1) a second look before one skip buries a meme, (2) a higher pass bar in source polls, (3) build nothing new for recruiting; check that invites restarted.

Data: production DB, read-only. Segments from `v_metric_user`. Intervals are 95%. "Skip" is the next button.

## 1. How people become moderators

| Path | Rule |
|---|---|
| Invite (`handlers/moderator/invite.py`) | every 500th meme sent, Russian feed, not yet a moderator. One button, one-time link to the moderator chat |
| Admin (`/promotemod`) | by hand |

The two paths cannot be told apart in the data. No promotion date column exists, but the chat membership row is written at promotion. It exists for 367 of 370 moderators; the first pool meme follows it after a median of 5 minutes. All rows start on 2025-10-05, the day the pool label first appears. I use it as the promotion date. The sample below is 382 people: 367 moderators and 15 who later got the type `blocked_bot`.

| Month | 2025-10 | 11 | 12 | 2026-01..07, per month | 08..12, per month |
|---|---|---|---|---|---|
| Promotions | 130 | 51 | 29 | 11-33 (about 23) | 1-5 |

The fall from August matches the counter bug fixed on 2026-12-21 (decision log). Active moderators went from 232 (July) to 181 (now).

| At promotion (median, middle half) | Oct 2025 wave (n=130) | later (n=252) |
|---|---|---|
| days since signup | 569 (462-598) | 626 (452-730) |
| memes tapped before | 17,863 (6,323-44,583) | 3,302 (890-16,615) |
| active days in the 28 days before | 18 (11-25) | 9 (4-17) |

Only 6% joined within 30 days of signup. 310 of the 382 signed up in 2024. So the path is not "new user, active, power user, moderator" within weeks: most moderators were old heavy users when the invite appeared.

## 2. Did promotion change behaviour?

Comparison: for each moderator, up to 5 Russian-feed users who never joined, tapped on the same day, and had similar activity (same day, last 28 days, the 56 days before, lifetime). 296 of 382 matched; 320 different comparison users. Balance is good: 14.8 vs 14.8 active days before.

| After promotion | moderators | comparison | difference |
|---|---|---|---|
| active days, days 1-28 | 15.2 | 15.2 | +0.1 [-0.7, +0.8] |
| active days, days 29-56 | 12.2 | 13.0 | -0.8 [-1.7, -0.0] |
| active days, days 57-84 | 10.9 | 12.0 | -1.0 [-1.9, -0.2] |
| any tap in days 57-84 | 82% | 79% | +3 pts [-2, +8] |
| taps, days 1-28 | 1,843 | 1,778 | +65 [-154, +290] |
| blocked within 84 days | 1.0% | 0.4% | +0.6 pts [-1, +2] |
| invited signups, 84 days | 0.07 | 0.05 | +0.01 [-0.03, +0.06] |

n is about 290 per row. **No gain. A small loss of about one active day in weeks 5-12 is possible**, but it is one of many comparisons.

**Share clicks are a trap.**

| Clicks on the person's links, 84 days before -> after | total | change vs comparison |
|---|---|---|
| any clicker | 39 -> 78 | +0.13 per person [+0.03, +0.23] |
| clickers who are not moderators | 36 -> 43 | -0.00 [-0.08, +0.09] |

**Cannot be removed:** they chose to press the button. The comparison group includes people who were offered and ignored it, or never got it (invites are not logged). The intervals do not account for reuse of comparison users.

## 3. What they do for us

Last 28 days unless said.

| Contribution | Moderators | Note |
|---|---|---|
| people who tapped | 179 | regular users: 410 |
| taps / likes | 256k / 60k | regular: 203k / 92k. Like rate 23% vs 45% |
| new memes they vote on (created Oct-Nov, ok, n=28,810) | 99% | first vote is a moderator's on 99.7% |
| share of the first 10 votes on a new meme | 80% | |
| source-poll votes (all time, 726) | 88% | 72 moderators; 37 voters in the last 8 weeks, median 6 votes per poll |
| uploads, 28 days | 88 of 193 (46%) | only 9 people |
| uploads, 365 days | 1,808 of 5,455 (33%) | 81 people |
| non-moderator clicks on share links, 365 days | 141 of 377 (37%) | by people who are moderators today, including before promotion |
| invited signups, 365 days | 76 of 167 (46%) | 38 people; same caveat |

### Concentration

| | people | top 10 share |
|---|---|---|
| pool votes | 170 | 41% |
| all moderator taps | 179 | 38% |
| poll votes, last 8 weeks | 33 | 69% |
| uploads, 365 days | 81 | 67% |
| invites, 365 days | 38 | 63% |

### If the top 10 pool raters leave

| per week (last 28 days) | now | without top 10 |
|---|---|---|
| pool votes | 35,800 | 21,000 |
| different memes voted | 7,900 | 5,700 |
| new ok memes created | 3,350 | 3,350 |

**New-meme supply would survive.** About 6 votes per new meme remain. But these numbers are mostly from before the 12-18 one-skip rule; since 12-19 there are far fewer pool votes. Uploads and polls are more fragile than rating.

## 4. Do moderator votes predict regular users' likes?

### Memes

64,150 ru/en memes with moderator votes before any regular send, and at least 10 later regular reactions.

| First moderator vote | memes | later regular like rate | share that reached 50% likes |
|---|---|---|---|
| like | 26,431 | 41.4% | 26.0% |
| skip | 37,719 | 40.3% | 23.7% |

The difference is +1.2 points [+0.8, +1.6], or +0.8 within the same source (intervals resampled by source). Rank correlation with 5 moderator votes is only 0.07. With 5 of 5 likes (188 memes) the later rate is 44%, with 0 of 5 it is 39%.

It does not matter who skips. After a skip from a moderator who likes under 20%, 20-60% or over 60%, the later rate is 40.4%, 40.3% or 39.3%.

**Which moderators predict best** (142 with 50+ likes and 50+ skips; regular like rate of memes they liked minus memes they skipped, within source):

| percentile | 10 | 25 | 50 | 75 | 90 |
|---|---|---|---|---|---|
| points | -0.2 | +0.5 | +1.4 | +2.6 | +3.4 |

68 are clearly above zero, 3 clearly below. Picking "best" moderators buys little: split-half correlation 0.26, true spread about 1 point, the top quarter on one half scores 2.2 vs 1.4 average on the other.

**Why this matters now.** Since 12-18 one first skip stops other moderators from seeing the meme. 70% of first pool votes in the last 28 days came from people who like under 20% of memes (7 of the top 10 raters like 12% or less). Since 12-19, 71% of new memes got a skip first. [source-supply.md](source-supply.md) found that only 3.8% of skip-first memes reach regular users.

The rule did its job for moderators (decision log check, 4 days only): pool share of their feed 67% -> 16%, like rate 22% -> 30%.

Selection: engines choose which memes regular users get, partly from moderator likes. Only memes that got 10+ regular reactions are compared.

### Source polls

55 passed sources with 50+ regular reactions. Rejected sources get no memes, so only passed ones can be checked.

| "yes" share in the poll | sources | later regular like rate (mean per source) |
|---|---|---|
| 60% or less | 24 | 30% |
| 60-85% | 16 | 35% |
| over 85% | 15 | 37% |

Rank correlation 0.43 [0.20, 0.61]. Over 60% yes beats the rest by 5.8 points [1.9, 10.0]. All passed groups are below the overall regular rate (42%). Part of the link may be that moderators who said yes also rate the first memes, which steers what regular users get.

## 5. Who looks like a future moderator

Regular Russian-feed users with a tap in the last 28 days: 340. None of them is a moderator.

| Rule | people today | share of real promotions that met it (later wave) |
|---|---|---|
| 4+ active days of 28 | 164 | 75% |
| 4+ days and 500+ memes | 151 | 65% |
| 8+ days and 500+ | 114 | 51% |
| 14+ days and 500+ | 71 | 33% |
| 20+ days and 1,000+ | 32 | 21% |

**Smallest entry rule: the one that exists** (500th meme, Russian feed). A stricter activity rule would have turned away most current moderators. How many of those offered accept is unknown, because invites are not logged.

## 6. Moderator chat

The chat is stored since March 2026. Counts only.

| window | messages | moderators who wrote | moderators active in the bot | share who wrote |
|---|---|---|---|---|
| 28 days | 125 | 13 | 179 | 6% of active (10 of the writers were active) |
| 90 days | 424 | 25 | 236 | 11% |
| 300 days | 2,626 | 105 | 351 | 30% |

The top 10 write 94% of moderator messages in 28 days (60% over 300 days). Median active days of writers vs silent: 20.5 vs 12 (28 days, only 10 writers), 19 vs 26 (90 days). **No stable link between chatting and using the bot.** How many are still members and only read is unknown.

## 7. Proposals

What we do with them: 1 waits for the readout on 2027-01-08, where the decision log already says to ask for two skips if hits fall below 45 a week. 2 is not worth it: 0.2 points for 44% fewer new channels. 3 is a check on 2027-01-21.

### 1. Do not let one skip bury a meme (at least for good sources)

- Evidence: one skip carries about 1 point of information, whoever casts it; most first votes come from very frequent skippers. This supports [source-supply.md](source-supply.md), proposal 1.
- Expected size ([source-supply.md](source-supply.md) estimate, assumption-based): 1.5x to 3x more new memes from good sources reach regular users; like-rate gain likely under 1 point.
- Cost: small to medium code change in the pool rule; under 2% more moderator sends. Moderator like rate may fall a little. No new message or button, but it changes your 12-18 decision, so it is your call.
- How we know: at the 2027-01-08 readout, hits per week (target 45+), moderator like rate (30%+), regular like rate (43%+).

### 2. Raise the source-poll pass bar from over 30% yes to over 60% (needs your approval)

- Evidence: +5.8 points [1.9, 10.0] in later source like rate, 55 sources.
- Expected size: **small.** It would have dropped 24 of 55 sources, which carried 2.6% of regular taps since 12-15. The whole-feed gain is about 0.2 points, too small to measure.
- Cost: one constant, but 44% fewer new sources. Polls are in the moderator chat, so the rule change is visible there.
- How we know: like rate of sources added after the change against today's 35% median, after about 15 new sources (several months). A softer option is over 50%: +4.8 [0.7, 9.9], drops 16 of 55.

### 3. Recruit nothing new; check that invites restarted

- Evidence: active moderators fell 232 -> 181 while invites were broken. The fix shipped on 12-21.
- Expected size: about 20 promotions a month, as in January-July.
- Cost: zero. Count new membership rows on 2027-01-21.
- Do not use invites as a retention or growth tool: section 2 shows no effect.

**No growth proposal.** Shares and invites by moderators are mostly what heavy users did anyway, and the numbers are tiny (28 days: 6 non-moderator clicks on moderator links, 2 invited signups). For the few uploaders, write to them by hand ([power-users.md](power-users.md)).

## Unknown

- How many people saw the invite and said no.
- Who left the moderator chat, and who only reads.
- Whether rejected sources would have been bad.
- The effect of the one-skip rule on hits (only days of data; readout 01-08).
- Moderators promoted before 2025-10-05 cannot be dated (3 people without a row).
