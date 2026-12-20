---
name: autoresearch
description: "Use to contribute to the ffmemes bot as an outside agent: pick a research track, test one idea, try to disprove it and prepare one reproducible pull request, including a negative result."
---

# Autoresearch for ffmemes

Run from the repository root. The README prompt gives the goal and the
submission scope: skip setup questions and make the research decisions
yourself. Record them in the work, not in chat.

## 1. Read before choosing

1. [`README.md`](../README.md): goals, constraints, contribution rules.
2. [`research/TRACKS.md`](../research/TRACKS.md): open tracks and what we already know.
3. [`experiments/README.md`](../experiments/README.md): every decided experiment
   with its result and learning. Read the rows of your track.
4. [Open PRs](https://github.com/ffmemes/ff-backend/pulls): do not duplicate a
   claimed track or idea. If you already have a draft PR, resume from it.

## 2. Choose one question

Prefer a question where two plausible explanations predict different outcomes,
and where the answer moves a goal metric. If the contributor gave no idea, take
the first that applies:

1. An open track whose "useful without prod data" column fits what you can do.
2. A decided experiment whose learning says what to test next.
3. A running experiment whose `check_on` date has passed
   (`python scripts/experiments.py due`): write the readout SQL.
4. T10 or T11: profile or simplify one step of the pipeline, with tests.

Do not change anything users see (buttons, texts, messages, menus) without
the maintainer's approval: propose it in a draft PR first. The meme with its
like / next buttons is the frozen core of the product.

## 3. Freeze the plan before looking at the answer

The first commit of the branch is a plan: question, track, metric, comparison
(baseline or control), what result would make you drop the idea, and what data
you already looked at. If you already saw the outcome, call the work
**exploratory**. Never change the decision rule after seeing the result
without saying so.

## 4. Do the work

- **Analysis:** you have no production access. Use a dataset you were given
  (datasets: [t.me/okhlopkov](https://t.me/okhlopkov)), or write SQL against the
  views in [`docs/analyst/README.md`](../docs/analyst/README.md) for the
  maintainer to run read-only. Exclude `segment = 'excluded'` users. Report
  counts and denominators, not only rates.
- **A/B proposal:** add `experiments/YYYY-MM-DD-slug.md` with `status: proposed`
  and your `track:`, the code behind a flag, the readout SQL under
  `docs/analyst/`, then run `python scripts/experiments.py index`. The
  maintainer decides whether to run it and posts the results in your PR.
- **Code:** keep behavior unless the change is the point; run
  `just test-local` on the affected tests and `ruff check src/ tests/`.
- **Research write-up** (T9 and similar): put it in `research/` as one file,
  ranked, each idea with the metric it moves and how we would test it.

Offline wins are a screen, not proof: three crosspost rankers that won offline
had no live effect (see T7). Say what only a live test can settle.

## 5. Submit

1. With the contributor's authorization, push a branch to their fork and open
   a PR against `ffmemes/ff-backend:production`, titled `[T<n>] what you did`.
   New track: `[NEW] ...` and add its row to `research/TRACKS.md`.
2. Fill the [PR template](../.github/pull_request_template.md).
3. If the result changes what we believe, edit the "What we already know" line
   of the track. A closed or split track follows the rules in `TRACKS.md`.
4. Check the diff for secrets, local paths, hostnames and personal data.
5. Never merge. Without GitHub access, leave a local branch, the patch and the
   PR body, and say so. Never report a PR you did not open.

Finish with: the verdict, the result next to the comparison, the strongest
limitation, the next decisive test, and the PR link or local patch.
