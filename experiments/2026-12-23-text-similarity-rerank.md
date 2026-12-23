---
id: text_similarity_rerank_v1
status: proposed
track: T3
hypothesis: Putting memes whose description is close to what the user liked first raises the like rate of re-ranked sends by at least 1 pp for users with 200+ taps
primary_metric: like rate of re-ranked sends minus the other half of the same batch, within user
guardrails: next meme tapped within 30 min not down >0.5 pp, tap-to-meme p95 not up >20%
unit: send
variants: control:50,rerank:50
started:
check_on: unknown
decided:
result: unknown
learning:
code: none yet
readout: none yet
---

# Experiment: text_similarity_rerank_v1

**Why.** Topic taste repeats between two halves of a user's history (r = 0.42). In an offline
model, similarity to liked and skipped descriptions adds 1.8 pp [1.3, 2.3] to the like rate of a
user's top 20% of candidates. With shuffled vectors the gain is zero. Evidence:
[description-tags.md](../docs/analyst/research/2026-12-23-retention/description-tags.md).

**Design.** One 64-number vector per described meme, made locally without vision calls. Per user,
the mean vector of liked and of skipped memes. At queue refill, half of the batch is ordered by
closeness to liked minus closeness to skipped. Memes without a vector score 0.

**Decision rule.** After 14 days: ship if the difference is at least +1 pp and the interval
excludes zero.

**Why it waits.** It helps about 150 people who already come almost every day. It says nothing
about return or shares, and the growth bar asks for a less leaky first minute or more shares.
Descriptions also cover only 32% of the image pool, and free vision models answer rarely.

## Log
- 2026-12-23: proposed.
