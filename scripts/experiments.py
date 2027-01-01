"""Experiment ledger CLI. One file per experiment in experiments/, front matter on top.

python scripts/experiments.py list [--status running]
python scripts/experiments.py due
python scripts/experiments.py index        # regenerates experiments/README.md
python scripts/experiments.py readout <id>
"""

import argparse
import datetime as dt
import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "experiments"
README = DIR / "README.md"
KEYS = (
    "id status track hypothesis primary_metric guardrails unit variants started "
    "check_on decided result learning code readout"
).split()
STATUSES = ("proposed", "running", "shipped", "killed", "inconclusive")
OPEN = ("proposed", "running")


def parse(path: Path) -> dict[str, str]:
    """Flat `key: value` front matter between the first two `---` lines."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"{path.name}: no front matter")
    meta = {}
    for line in lines[1:]:
        if line.strip() == "---":
            meta["file"] = path.name
            return meta
        key, sep, value = line.partition(":")
        if not sep:
            raise ValueError(f"{path.name}: bad front matter line {line!r}")
        meta[key.strip()] = value.strip()
    raise ValueError(f"{path.name}: front matter not closed")


def load() -> list[dict[str, str]]:
    return [parse(p) for p in sorted(DIR.glob("*.md")) if p != README]


TEMPLATE = """\
---
id: my_experiment_v1
status: proposed
track: T3
hypothesis: one line, falsifiable
primary_metric: likes per active user per week
guardrails: LR not down >3 pp, block rate, empty queue
unit: user
variants: control:50,treatment:50
started:
check_on: YYYY-MM-DD
decided:
result: unknown
learning:
code: FLAG_NAME, src/path.py
readout: docs/analyst/my-experiment-v1.sql
---

# Experiment: my_experiment_v1

Design, assignment, frozen decision rules, confounds.

## Log
- YYYY-MM-DD: started (deploy sha / PR).
"""

HEADER = f"""\
# Experiments

One file per experiment: `experiments/YYYY-MM-DD-slug.md` (date = when it was
designed or started). Status lives in the front matter, so files never move.
This README is generated: `python scripts/experiments.py index`.
**Read it before designing a new experiment:** the Decided table is everything
we tried and what we now believe. `track` is the research direction in
[`research/TRACKS.md`](../research/TRACKS.md).

Growth bar for new experiments: ship only if the funnel gets less leaky
(first tap / first like / reached-5) and/or the k-factor moves (unique non-self
share clicks, new-user invites). Session length and block rate are guardrails.
North star: [`SPEC.md`](../SPEC.md). Growth thesis:
[`docs/growth/virality-loop.md`](../docs/growth/virality-loop.md).

## Add, check, close

1. **Add:** copy the template into `experiments/YYYY-MM-DD-slug.md`, freeze the
   decision rule in the body, commit the readout SQL under `docs/analyst/`.
   Set `status: running` and `started:` when it deploys.
2. **Check:** `python scripts/experiments.py due` lists running experiments
   whose `check_on` has passed; `python scripts/experiments.py readout <id>`
   prints the command to run against `$ANALYST_DATABASE_URL` (read-only).
   Append dated numbers to the file's log.
3. **Close:** set `status` (shipped / killed / inconclusive), `decided`,
   `result` (numbers + CI or n) and `learning` (one line: what we now believe).
   Never delete the file. Readouts stay in `docs/analyst/readouts/`; link them.
4. Run `python scripts/experiments.py index` and commit the README with it.

Front matter is flat `key: value`; lists are comma-separated; unknown is `unknown`.
Status: {" | ".join(STATUSES)}.

```markdown
{TEMPLATE}```
"""


def _table(columns: tuple[str, ...], exps: list[dict[str, str]]) -> list[str]:
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for e in exps:
        cells = {
            **e,
            "experiment": f"[{e['id']}]({e['file']})",
            "primary metric": e["primary_metric"],
            "check_on": e["check_on"] or "-",
            "decided": e["decided"] or "-",
        }
        lines.append("| " + " | ".join(cells[c].replace("|", "\\|") for c in columns) + " |")
    return lines


def decided_on(e: dict[str, str]) -> str:
    return e["decided"] or e["started"]


def render(exps: list[dict[str, str]]) -> str:
    pending = [e for e in exps if e["status"] in OPEN]
    pending.sort(key=lambda e: (e["check_on"] or "9999", e["id"]))
    done = [e for e in exps if e["status"] not in OPEN]
    done.sort(key=lambda e: (decided_on(e), e["id"]), reverse=True)
    lines = [
        HEADER,
        f"## Open ({len(pending)})",
        "",
        *_table(
            ("check_on", "track", "experiment", "status", "primary metric", "hypothesis"), pending
        ),
        "",
        f"## Decided ({len(done)}, newest first)",
        "",
        *_table(("decided", "track", "experiment", "status", "result", "learning"), done),
    ]
    return "\n".join(lines) + "\n"


def today() -> dt.date:
    return dt.datetime.now().astimezone().date()


def overdue(e: dict[str, str]) -> bool:
    return e["status"] == "running" and e["check_on"] <= str(today())


def print_list(exps: list[dict[str, str]]) -> None:
    for e in exps:
        late = "OVERDUE" if e["check_on"] else "NO DATE"
        print(
            f"{e['id']:<38} {e['status']:<12} {e['check_on'] or '-':<10} "
            f"{late if overdue(e) else '':<7} {e['primary_metric'][:40]:<40} {e['result'][:70]}"
        )


def print_readout(e: dict[str, str]) -> None:
    print(f"file: experiments/{e['file']}")
    commands = {".sql": 'psql "$ANALYST_DATABASE_URL" -f', ".py": "python"}
    for path in e["readout"].split(","):
        if path.strip():
            print(commands.get(Path(path.strip()).suffix, "read:"), path.strip())
    if not e["readout"]:
        print("no readout recorded")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Experiment ledger CLI.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").add_argument("--status", choices=STATUSES)
    sub.add_parser("due")
    sub.add_parser("index")
    sub.add_parser("readout").add_argument("id")
    args = ap.parse_args(argv)
    exps = load()
    match args.cmd:
        case "list":
            print_list([e for e in exps if args.status in {None, e["status"]}])
        case "due":
            print_list([e for e in exps if overdue(e)])
        case "index":
            README.write_text(render(exps), encoding="utf-8")
            print(f"wrote {README.relative_to(DIR.parent)} ({len(exps)} experiments)")
        case "readout":
            found = next((e for e in exps if e["id"] == args.id), None)
            if found is None:
                print(f"no experiment with id {args.id}", file=sys.stderr)
                return 1
            print_readout(found)
    return 0


if __name__ == "__main__":
    sys.exit(main())
