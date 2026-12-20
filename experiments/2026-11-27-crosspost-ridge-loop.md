---
id: crosspost_ridge_loop_v1
status: killed
track: T7
hypothesis: A ridge re-ranker on decision-time features, refit nightly and iterated by a daily agent (offline walk-forward gate + 5-post live check), raises forwards per post over the hand formula
primary_metric: mean f24 per post by algorithm (no control arm after 2026-11-30)
guardrails: 3-day ln(1+f24) vs 28-day base
unit: channel_post
variants: RU ridge v1 / v5 rows, EN text ridge v5; uniform pick from top-3, eps 0.1
started: 2026-11-27
check_on:
decided: 2026-12-11
result: no measurable lift. RU f24 9.3 over the first 38 model posts vs 9.15 on the formula; 4 RU activations in 2 weeks, all inside noise (SE of two 15-post means ~1.5 f24). Randomized top-3 slice: exploit rank 1/2/3 f24 8.0/8.1/9.6 (n 15/18/29), so the model's order showed no live value
learning: Re-ranking a preselected top-20 by small offline Spearman gains (+0.01..0.03) cannot move f24 enough to see in months, and sequential before/after checks measure the calendar. Test pool/volume/format changes as concurrent randomized duels with a fixed horizon
code: crossposting_model rows deactivated; nightly refit unscheduled; CROSSPOST_TOP_N=1, CROSSPOST_EXPLORE_EPS=0 (src/config.py)
readout: experiments/2026-12-11-crosspost-source-proven-duel.md
---

# Experiment: crosspost ridge loop (postmortem)

## What ran
From 2026-11-27 a ridge row in `crossposting_model` re-ranked the formula's top-20 RU
candidates; the post was drawn uniformly from the top-3 with ε = 0.1. A daily lab agent
registered rows, activated them when an offline walk-forward on posted memes beat the
live one, and kept "the better of two" after 5+ labeled posts. A nightly refit could
promote rows on its own. EN ran a text-length ridge for 4 days.

## Numbers (labeled posts, f24 = forwards in 24 h)
| algorithm | channel | posts | mean f24 |
|---|---|---|---|
| formula v4q, 28 d before | RU | 140 | 9.15 |
| ridge v1 | RU | 14 | 10.57 |
| ridge v5 | RU | 22 | 10.05 |
| ridge v1 again | RU | 10 | 6.00 |
| ridge v5 again | RU | 16 | 7.50 |
| formula v2 | EN | 140 | 1.49 |
| text ridge v5 | EN | 13 | 1.00 (rolled back) |

Monthly RU mean f24, May–Dec: 9.4, 8.5, 9.5, 9.5, 10.3, 10.5, 9.3, 8.1 (Dec 1–11).
Views fell 390 → 332 and subscribers stayed at ~2040. The best months, Sep–Oct, came
before the model. Variance of ln(1+f24), Jun–Dec: source 8%, calendar week 5–6%,
posting hour and meme age under 1%. The rest is the meme itself.

## Postmortem
1. **Underpowered by construction.** RU SD of ln(1+f24) is 0.385, and two 15-post means
   differ by SE ≈ 1.5 f24. Each of the four switches was a coin flip.
2. **Sequential comparisons.** RU forwards per view fell from ~2.9% to ~2.2% on every
   algorithm from 2026-12-04. That time shock was larger than any effect tested.
   Without a concurrent arm, before/after measures the calendar.
3. **The wrong lever.** Picking 1 of 20 with rank correlation ρ gains about
   ρ × 0.385 × 1.87 in log. The tested gains (Δρ 0.01–0.03) are worth +1–2% f24, which
   needs thousands of posts per arm to see. The only shipped live win, the quirk fix
   (+0.18 zf), changed which memes enter the top-20, and it was a concurrent A/B.
4. **Posted-only walk-forward** scores only memes the old policy chose (range-restricted,
   week-bootstrap CI ±0.08 on ρ), so it cannot evaluate a different pool.
5. **Churn.** The agent ran daily and was asked to make a change each time, while the data
   allows one decision every 4–8 weeks. The strongest signal on file, the source-post
   forward percentile (offline ρ +0.52 RU), sat unused for six weeks because the collector
   read only posts aged 20–48h.

## Decision (2026-12-11)
- Killed.
- RU is back on formula v4q, rank 1 (`CROSSPOST_TOP_N=1`, ε = 0).
- Model rows are deactivated and the nightly refit is unscheduled.
- The `model.py` / `model_loop.py` code stays until the first duel readout, because the
  digest and the decision log still use it. Delete it in the cleanup PR after that readout.
- The new process is in [2026-12-11-crosspost-source-proven-duel.md](2026-12-11-crosspost-source-proven-duel.md).
