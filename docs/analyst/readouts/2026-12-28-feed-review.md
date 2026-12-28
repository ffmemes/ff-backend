# Feed review, 2026-12-28

Monthly review. Read-only production SQL on the `v_*` views, `segment = 'user'`
for activity (moderators, admins and excluded accounts dropped),
`segment <> 'excluded'` for new users. P1 = the 28 days ending 2026-12-27,
P0 = the 28 days before.

## Activity

| | P0 | P1 |
| --- | --- | --- |
| active users (>= 1 reaction) | 398 | 383 |
| reactions per active | 480 | 488 |
| active days per active | 7.93 | 8.21 |
| feed sessions | 5,649 | 5,574 |
| median memes per session | 13 | 14 |
| sessions started by a push | 8.7% | 7.1% |

Time in the feed is flat to slightly up. The audience shrinks slowly
(-4%), which is inflow, as found on 2026-10-30 and 2026-12-23.

## Return

People active in one 28-day window who were active again in the next:

| | all | active 1 day | active 8+ days |
| --- | --- | --- | --- |
| days -84..-57 to -56..-29 | 314/540 (58%) | 71/198 (36%) | 163/176 (93%) |
| days -56..-29 to -28..-1 | 225/398 (57%) | 28/116 (24%) | 140/153 (92%) |

Habitual users stay; nearly everyone lost is a one-day user.

## New users (signups with a mature 7-day window)

| signups | n | got a meme | first tap | first like | reached 5 | d1 return | d7 return | blocked < 24h |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| days -63..-36 | 100 | 92 | 35 | 15 | 26 | 6 | 3 | 23 |
| days -35..-8 | 73 | 73 | 30 | 10 | 29 | 5 | 2 | 23 |

Over both windows (173 people): 21 of the 46 blocks within 24 hours came in
the first minute after signup, before any meme could be judged. Organic empty
`/start` arrivals were 141 of 173, with 47 first taps and 5 day-7 returns.
Share-link arrivals: 21, 13 first taps, 2 blocks.

## Where most people are lost

Between the first meme and the first tap of a new user: 43 of 73 recent
signups never pressed a button, and a third blocked the bot within a day.

## New idea

None this month. The 2026-12-23 onboarding changes (no texts in the first
session, language menu with "Other", faster start) target exactly this step
and have checks on 2027-01-06 and 2027-02-17. Another onboarding change now
would make both checks unreadable, and with about 18 new users a week an A/B
test of it could not finish (decision of 2026-12-23). Next review: read the
2027-01-06 numbers before proposing anything for the first minute.

## Closed or checked experiment

`dormant_push_exploration_v1`: operations clean, sample 145/123 of the 200
per arm needed; final readout fixed for 2027-02-01. See its file.
