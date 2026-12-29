# Did the December changes help? 2026-12-29

Read-only production SQL, `segment = 'user'` unless said, moderators and excluded accounts
dropped. A tap is a like or a next. Weeks run Tuesday to Monday, UTC.

**Answer.** The bot became faster and repeats itself less, and people read slightly longer. The
number of people keeps falling, because fewer new people find the bot by themselves.

## Inside the bot

| | before | now |
|---|---|---|
| Next meme slower than 0.8 s after a pause of 1-48 h | 85% (n=1,193) | 7.5% (n=614) |
| Same source as the previous meme | 5.9% | 0.09% |
| Median memes per session | 13 | 15 |
| Like rate, same people before and after | placebo +0.8 (SE 1.2) | +2.5 (SE 1.1) |
| Weekly actives, weeks of 12-01 / 12-08 / 12-15 / 12-22 | 265, 213 | 199, 181 |

- The net like-rate gain is +1.8 points with an error of 1.6: not proven. The pooled rate jumped
  from 45% to 53%, but that is a change in who was active. Use `python scripts/ff.py ab <date>`.
- 12-01 is a week with the monthly reminder (about 50 people more), and the last week has holidays.

## Where people are lost

Weekly actives fell by 57 from the week of 11-03 to the week of 12-22: long-time regulars -26,
people returning after a week or more of silence -12, light users -12, newcomers -7. Turning off
the two- and four-week pushes explains 10-15 of the 57.

New people per month by how they came (`v_metric_user.acquisition_channel`, average):

| | Jan-Jun 2025 | Jul-Dec 2025 | Jan-Apr 2026 | May-Aug 2026 | Sep-Dec 2026 |
|---|---|---|---|---|---|
| without a link | 239 | 156 | 176 | 103 | 82 |
| a friend's share | 24 | 19 | 18 | 11 | 11 |
| our channels | 12 | 8 | 21 | 13 | 4 |

People without a link are four in five signups. Among those with a Russian app the average fell
from 79 a month in July to December 2025 to 28 in September to December 2026. The cause is not
known: Telegram does not say how they found the bot.

Of 224 newcomers with a Russian app (July to November 2026): 161 tapped once, 70 came back on
a later day, 39 reached 100 memes. The biggest step is the return on another day.

## Channels

- RU: 8.4-9.3 forwards per post in 24 h (9-11.5 in October), subscribers 2,052 to 2,028.
  In the duel the source-proven pick leads, 9.4 against 7.9 on 40 posts each (z 1.9), not
  decided yet: the verdict is due about 2027-01-25.
- EN: 1.6-2.9 forwards per post (1.3 before), subscribers 618 to 647.
- One breakout brings more people than a month of normal posts: 26 of the 60 people who came
  to the bot from the RU channel since April came from one post.

## Are the memes relevant?

120 sends viewed by eye: none in a wrong language, expired or an ad. About one in ten needs
context a stranger does not have. The age of a meme does not change its like rate by more than
a few points (352,559 answers of 215 people), so freshness is not worth an experiment.

## Tested ideas that will not be built

- **Rank new memes by forwards of the source post.** Within a source, the top quarter gets
  33.8% likes in the bot against 24.6% for the bottom quarter. But forwards come about 20 hours
  after the post, memes go live after 5, and regular users spend about 5% of sends on untested memes.
- **Show unseen memes to moderators first.** They already see 500-750 new memes a day, at a
  median age of 10 minutes.
- **Season and freshness boosts.** New Year memes get the same likes as others (-0.9, SE 1.8).
