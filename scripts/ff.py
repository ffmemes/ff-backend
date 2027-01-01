"""Read-only answers about production, in one call each.

python scripts/ff.py sql -c "SELECT ..." [q1.sql q2.sql]   # capped, compact output
python scripts/ff.py schema [table ...]                    # tables, or columns + indexes
python scripts/ff.py metrics [--weeks 6]                   # bot, newcomers, channels, duel
python scripts/ff.py ab 2026-12-21 [--after 2026-12-24]    # within-user change + placebo
python scripts/ff.py memes 123 456                         # cards + contact sheet
python scripts/ff.py checks [--tried]                      # what is due / already tried

Access: `ffsql` if present (agent server: ~/bin/ffsql or $FF_SQL_CMD), else
ANALYST_DATABASE_URL through scripts/analyst-tunnel.sh, opened when needed.
"""

import argparse
import ast
import csv
import datetime as dt
import io
import math
import os
import re
import shutil
import socket
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
import typing
import urllib.parse
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path

import experiments

ROOT = Path(__file__).resolve().parent.parent
MAX_PARALLEL_QUERIES = 2
TIMEOUT_MS = 90_000
LOW_LIKE_RATE, HIGH_LIKE_RATE = 0.05, 0.95
CHANNELS = ("tgchannelru", "tgchannelen")
COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
SQL_PIECE = re.compile(r"'(?:[^']|'')*'|\"[^\"]*\"|--[^\n]*|/\*.*?\*/|\$\$.*?\$\$|;|.", re.DOTALL)


class QueryError(Exception):
    pass


class Result(typing.NamedTuple):
    header: list[str]
    rows: list[list[str]]

    def records(self) -> list[dict[str, str]]:
        return [dict(zip(self.header, row, strict=True)) for row in self.rows]


def env(name: str) -> str | None:
    """Process env, then .env of this checkout, then of the main one (worktrees)."""
    if os.environ.get(name):
        return os.environ[name]
    command = ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]
    git_dir = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()
    for path in (ROOT / ".env", Path(git_dir).parent / ".env"):
        found = path.is_file() and re.search(rf"^{name}=(.*)$", path.read_text(), re.MULTILINE)
        if found:
            return found[1].strip().strip("\"'")
    return None


def ffsql() -> str | None:
    cmd = os.environ.get("FF_SQL_CMD") or shutil.which("ffsql")
    return cmd or shutil.which(Path.home() / "bin" / "ffsql")


def database_url() -> str:
    url = env("ANALYST_DATABASE_URL")
    if not url:
        raise SystemExit("ANALYST_DATABASE_URL is not set (env or .env) and there is no ffsql")
    return url.replace("+asyncpg", "")


def is_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


@contextmanager
def tunnel() -> Iterator[None]:
    """Open the SSH tunnel for the length of this run if the local port is closed."""
    url = urllib.parse.urlsplit("" if ffsql() else database_url())
    port = url.port or 5432
    if url.hostname not in {"127.0.0.1", "localhost"} or is_open(port):
        yield
        return
    names = ("FF_DB_SSH", "FF_DB_CONTAINER")
    settings = [f"{name}={value}" for name in names if (value := env(name))]
    process = subprocess.Popen(
        ["env", *settings, f"FF_DB_LOCAL_PORT={port}", "sh", "scripts/analyst-tunnel.sh"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 30
        while not is_open(port):
            if process.poll() is not None:
                raise SystemExit(f"tunnel failed: {process.communicate()[1].strip()[-300:]}")
            if time.monotonic() > deadline:
                raise SystemExit("tunnel did not open in 30 s")
            time.sleep(0.5)
        yield
    finally:
        process.terminate()


def statements(sql: str) -> list[str]:
    """Split on `;` outside quotes and comments, drop comment-only parts."""
    parts = [""]
    for piece in SQL_PIECE.findall(sql):
        if piece == ";":
            parts.append("")
        else:
            parts[-1] += piece
    return [part.strip() for part in parts if COMMENT.sub("", part).strip()]


def check_read_only(statement: str) -> None:
    bare = COMMENT.sub("", statement).lstrip(" \n(")
    if not re.match(r"(?i)(select|with|explain|show|table)\b", bare):
        raise QueryError("read-only tool: only SELECT / WITH / EXPLAIN / SHOW")


def run(statement: str) -> Result:
    """One read-only statement. Every value is text, NULL is ''."""
    check_read_only(statement)
    if cmd := ffsql():
        prefix = f"set default_transaction_read_only=on;\nset statement_timeout={TIMEOUT_MS};\n"
        p = subprocess.run([cmd], input=f"{prefix}{statement}\n;\n", capture_output=True, text=True)
        if p.returncode:
            raise QueryError(re.sub(r"(?m)^psql:<stdin>:\d+: (ERROR:\s*)?", "", p.stderr).strip())
        header, *rows = csv.reader(io.StringIO(p.stdout))
        return Result(header, rows)
    import psycopg2 as driver

    options = f"-c default_transaction_read_only=on -c statement_timeout={TIMEOUT_MS}"
    try:
        with closing(driver.connect(database_url(), options=options)) as conn:
            cur = conn.cursor()
            cur.execute(statement)
            rows = [["" if v is None else str(v) for v in row] for row in cur.fetchall()]
            return Result([column[0] for column in cur.description], rows)
    except driver.Error as e:
        raise QueryError(str(e).strip()) from e


def try_run(statement: str) -> Result | QueryError:
    try:
        return run(statement)
    except QueryError as e:
        return e


def many(queries: Sequence[str]) -> list[Result | QueryError]:
    with ThreadPoolExecutor(MAX_PARALLEL_QUERIES) as pool:
        return list(pool.map(try_run, queries))


def records(result: Result | QueryError) -> list[dict[str, str]]:
    if isinstance(result, QueryError):
        raise result
    return result.records()


def grid(header: Sequence[str], rows: Sequence[Sequence[object]], width: int = 80) -> str:
    lines = ["|".join(header)]
    for row in rows:
        cells = [" ".join(str(value).split()) for value in row]
        lines.append("|".join(c if len(c) <= width else c[: width - 1] + "…" for c in cells))
    return "\n".join(lines)


def table(header: list[str], rows: list[list[str]], limit: int = 40, width: int = 80) -> str:
    out = grid(header, rows[:limit], width)
    if len(rows) > limit:
        return f"{out}\n({limit} of {len(rows)} rows; --rows N for more)"
    return out if len(rows) == 1 else f"{out}\n({len(rows)} rows)"


def hint(error: str, statement: str) -> str:
    """What an agent would look up next, printed with the error."""
    if "function round(double precision" in error:
        return "\nhint: round((x)::numeric, 1)"
    if "does not exist" not in error or not re.search("column|relation", error):
        return ""
    used = re.findall(r'(?i)\b(?:from|join)\s+"?(?:public\.)?(\w+)', statement)
    query = (
        "select table_name, string_agg(column_name, ', ' order by ordinal_position) "
        "from information_schema.columns where table_schema='public' "
        "and table_name = any(string_to_array(:tables, ',')) group by 1"
    )
    columns = run(bind(query, tables=",".join(used)))
    found = "".join(f"\n  {name}: {names}" for name, names in columns.rows)
    tail = "" if "column" in error else '\n  all names: ff.py schema (users are "user")'
    return (f"\nhint:{found}" if found else "") + tail


def cmd_sql(args: argparse.Namespace) -> int:
    sources = [(f"-c#{i}", command) for i, command in enumerate(args.command or [], 1)]
    sources += [(name, Path(name).read_text()) for name in args.files]
    sources = sources or [("stdin", sys.stdin.read())]
    queries = [(name, query) for name, sql in sources for query in statements(sql)]
    failed = 0
    for (name, query), result in zip(queries, many([q for _, q in queries]), strict=True):
        if len(queries) > 1:
            print(f"== {name}")
        if isinstance(result, QueryError):
            failed = 1
            print(f"ERROR: {str(result)[:600]}{hint(str(result), query)}")
        else:
            print(table(*result, limit=args.rows, width=args.width))
    return failed


def cmd_schema(args: argparse.Namespace) -> int:
    if not args.tables:
        found = run(
            "select case c.relkind when 'v' then c.relname || '(v)' "
            "else c.relname || '~' || replace("
            "to_char(greatest(c.reltuples::bigint, 0), 'FM999,999,999,999'), ',', '_') end "
            "from pg_class c join pg_namespace n on n.oid = c.relnamespace "
            "where n.nspname = 'public' and c.relkind in ('r','v','m','p') order by c.relname"
        )
        print("name~rows (v = view):", ", ".join(name for (name,) in found.rows))
        return 0
    short = {"timestamp without time zone": "timestamp", "character varying": "varchar"}
    status = 0
    for name in args.tables:
        if not re.fullmatch(r"\w+", name):
            raise SystemExit(f"bad table name {name!r}")
        columns = run(
            "select column_name, data_type from information_schema.columns "
            f"where table_schema='public' and table_name='{name}' order by ordinal_position"
        )
        if not columns.rows:
            print(f"no table {name}; run `ff.py schema` for the list")
            status = 1
            continue
        print(f"{name}: " + ", ".join(f"{c} {short.get(kind, kind)}" for c, kind in columns.rows))
        indexes = run(bind("select indexdef from pg_indexes where tablename = :name", name=name))
        for (definition,) in indexes.rows:
            short_form = re.sub(r" ON public\.\w+ USING btree", "", definition)
            print("  " + short_form.replace("CREATE ", "").replace("INDEX ", ""))
    return status


def weekly_queries(weeks: int) -> dict[str, str]:
    """wau counts taps on memes sent that week, like v_user_day; `tapped` goes by the tap's day."""
    start = f"(CURRENT_DATE - {7 * weeks})"

    def week(day: str) -> str:
        return f"{start} + 7 * (({day} - {start}) / 7)"

    def window(column: str) -> str:
        return f"{column} >= {start} AND {column} < CURRENT_DATE"

    feed = "recommended_by NOT LIKE 'broadcast%' AND recommended_by <> 'uploaded_meme'"
    return {
        "bot": f"""
            WITH u AS (
                SELECT {week("r.sent_at::date")} AS week, r.user_id, COUNT(*) AS n,
                    COUNT(*) FILTER (WHERE {feed}) AS feed_n,
                    AVG((r.reaction_id = 1)::int) FILTER (WHERE {feed}) AS lr
                FROM user_meme_reaction r
                JOIN v_metric_user m ON m.user_id = r.user_id AND m.segment = 'user'
                WHERE {window("r.sent_at")} AND r.reaction_id IS NOT NULL
                GROUP BY 1, 2
            )
            SELECT week, COUNT(*) AS wau,
                ROUND(SUM(n) / COUNT(*)::numeric) AS taps_per_active,
                ROUND(100 * AVG(lr) FILTER (WHERE feed_n >= 10), 1) AS like_pct,
                COUNT(*) FILTER (WHERE feed_n >= 10) AS like_n
            FROM u GROUP BY 1""",
        "tapped": f"""
            SELECT week, COUNT(DISTINCT user_id) AS wau_tap,
                ROUND(COUNT(DISTINCT (user_id, day)) / 7.0) AS dau_tap
            FROM (
                SELECT {week("r.reacted_at::date")} AS week, r.reacted_at::date AS day, r.user_id
                FROM user_meme_reaction r
                JOIN v_metric_user m ON m.user_id = r.user_id AND m.segment = 'user'
                WHERE {window("r.reacted_at")} AND r.reaction_id IS NOT NULL
                    AND r.recommended_by <> 'uploaded_meme'
            ) t
            GROUP BY 1""",
        "sessions": f"""
            SELECT {week("s.session_start::date")} AS week,
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY s.memes_sent) AS med_session
            FROM v_feed_session s
            JOIN v_metric_user m ON m.user_id = s.user_id AND m.segment = 'user'
            WHERE {window("s.session_start")} GROUP BY 1""",
        "shares": f"""
            SELECT {week("d.day")} AS week, SUM(d.shares) AS share_clicks
            FROM v_user_day d
            JOIN v_metric_user m ON m.user_id = d.user_id AND m.segment <> 'excluded'
            WHERE {window("d.day")} GROUP BY 1""",
        "invites": f"""
            SELECT {week("signup_at::date")} AS week, COUNT(*) AS invites
            FROM v_metric_user
            WHERE {window("signup_at")} AND segment <> 'excluded'
                AND acquisition_channel = 'share'
            GROUP BY 1""",
        "blocks": f"""
            SELECT {week("u.blocked_bot_at::date")} AS week, COUNT(*) AS blocked
            FROM "user" u
            JOIN v_metric_user m ON m.user_id = u.id AND m.segment = 'user'
            WHERE {window("u.blocked_bot_at")} GROUP BY 1""",
        "new": f"""
            SELECT {week("signup_at::date")} AS week, COUNT(*) AS signups,
                COUNT(*) FILTER (WHERE got_first_meme) AS got_meme,
                COUNT(*) FILTER (WHERE first_tap) AS first_tap,
                COUNT(*) FILTER (WHERE reached_5_reactions) AS r5,
                COUNT(reached_5_reactions) AS r5_of,
                COUNT(*) FILTER (WHERE d1_return) AS d1,
                COUNT(d1_return) AS d1_of,
                COUNT(*) FILTER (WHERE blocked_within_24h) AS blocked_24h
            FROM v_new_user
            WHERE {window("signup_at")} AND segment <> 'excluded' GROUP BY 1""",
        "subs": f"""
            SELECT {week("date::date")} AS week, channel,
                ROUND(AVG(subscriber_count)) AS subs
            FROM channel_daily_stats WHERE {window("date")} GROUP BY 1, 2""",
    }


def lift(path: str, names: list[str], scope: dict) -> dict:
    """Run only these top-level definitions of a source file, without importing the app."""
    tree = ast.parse((ROOT / path).read_text())

    def name_of(node) -> str | None:
        if isinstance(node, ast.FunctionDef | ast.ClassDef):
            return node.name
        target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
        return getattr(target, "id", None)

    nodes = [n for n in tree.body if name_of(n) in names]
    if missing := set(names) - {name_of(n) for n in nodes}:
        raise SystemExit(f"ff.py is stale: {path} no longer defines {sorted(missing)}")
    exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec"), scope)
    return scope


def channel_rules() -> dict:
    """f24 label SQL and duel boundaries exactly as the daily channel digest uses them."""
    scope = vars(typing) | {"datetime": dt.datetime, "timedelta": dt.timedelta}
    scope |= {"math": math, "statistics": statistics, "Score": str}
    lift("src/crossposting/service.py", ["Post", "_LABELS_QUERY", "DUEL_FALLBACK_POLICY"], scope)
    lift("src/crossposting/scoring.py", ["SCORE_VERSION", "AB_ARMS", "AB_SINCE"], scope)
    scope["FALLBACK"] = scope["DUEL_FALLBACK_POLICY"]
    names = ["_PICKED_QUERY", "_diff_se", "_posted_at", "duel_status", "duel_line"]
    limits = ("HORIZON", "FIRST_LOOK", "SHIP_Z", "MIN_GAIN", "BROKEN_N", "EN_LOOK")
    names += [f"DUEL_{name}" for name in limits]
    return lift("src/flows/crossposting/model_loop.py", names, scope)


def bind(sql: str, **values: object) -> str:
    return re.sub(r"(?<!:):(\w+)", lambda m: f"'{values[m[1]]}'", sql)


def channel_report(weeks: int) -> tuple[dict[tuple[str, str], list[int]], list[str]]:
    """{(week, channel): f24 of its labeled posts} and one duel line per duel channel."""
    rules = channel_rules()
    start = experiments.today() - dt.timedelta(days=7 * weeks)
    since = min(dt.datetime.combine(start, dt.time()), *rules["AB_SINCE"].values())
    queries = [bind(rules["_LABELS_QUERY"], channel=c, since=since) for c in CHANNELS]
    queries += [bind(rules["_PICKED_QUERY"], channel=c, since=since) for c in rules["AB_ARMS"]]
    found = [records(result) for result in many(queries)]
    weekly = defaultdict(list)
    posts = {}
    for channel, rows in zip(CHANNELS, found, strict=False):
        posts[channel] = [
            {
                "meme_id": row["meme_id"],
                "posted_at": dt.datetime.fromisoformat(row["posted_at"]),
                "score_version": int(row["score_version"]) if row["score_version"] else None,
                "f24": int(row["f24"]),
            }
            for row in rows
        ]
        for post in posts[channel]:
            week = (post["posted_at"].date() - start).days // 7
            if 0 <= week < weeks:
                day = start + dt.timedelta(days=7 * week)
                weekly[str(day), channel].append(post["f24"])
    duels = []
    for channel, rows in zip(rules["AB_ARMS"], found[len(CHANNELS) :], strict=True):
        picked = {row["meme_id"]: row for row in rows}
        for post in posts[channel]:
            pick = picked.get(post["meme_id"])
            if pick is None:
                continue
            lag = post["posted_at"] - dt.datetime.fromisoformat(pick["decided_at"])
            if dt.timedelta(0) <= lag <= dt.timedelta(hours=1):
                post["policy"] = pick["policy"]
                post["candidate_pool_size"] = pick["candidate_pool_size"] or None
        line = rules["duel_line"](channel, sorted(posts[channel], key=rules["_posted_at"]))
        duels.append(f"{channel} since {rules['AB_SINCE'][channel]:%Y-%m-%d}: {line}")
    return weekly, duels


def cmd_metrics(args: argparse.Namespace) -> int:
    queries = weekly_queries(args.weeks)
    values: dict[tuple[str, str], str] = {}
    for name, result in zip(queries, many(list(queries.values())), strict=True):
        if isinstance(result, QueryError):
            print(f"{name}: ERROR {str(result)[:200]}")
            continue
        for row in result.records():
            channel = row.pop("channel", "")
            values |= {(row["week"], channel + column): value for column, value in row.items()}
    today = experiments.today()
    weeks = [str(today - dt.timedelta(days=7 * i)) for i in range(args.weeks, 0, -1)]

    def weekly_grid(columns: list[str], empty: str = "-") -> str:
        rows = [[week, *(values.get((week, c)) or empty for c in columns)] for week in weeks]
        return grid(["week", *columns], rows)

    print(f"7-day buckets named by first day; last one ends yesterday ({today}).")
    print("\n## Bot, regular users. wau: by send day (north_star); *_tap: by day of the tap")
    print("like_pct = mean of per-user feed like rates, users with >=10 taps (like_n)")
    bot = ["wau", "wau_tap", "dau_tap", "taps_per_active", "like_pct", "like_n", "med_session"]
    print(weekly_grid([*bot, "blocked"]))
    print("\n## Growth and newcomers (r5/d1 count only the *_of signups old enough)")
    new = ["signups", "got_meme", "first_tap", "r5", "r5_of", "d1", "d1_of", "blocked_24h"]
    print(weekly_grid([*new, "share_clicks", "invites"], empty="0"))
    f24, duels = channel_report(args.weeks)
    print("\n## Channels (f24 = forwards at 24 h, ranked image posts)")
    rows = []
    for week in weeks:
        rows.append([week])
        for channel in CHANNELS:
            posts = f24.get((week, channel), [])
            mean = f"{statistics.fmean(posts):.2f}" if posts else "-"
            rows[-1] += [str(len(posts)), mean, values.get((week, f"{channel}subs"), "-")]
    print(grid(["week", "ru_posts", "ru_f24", "ru_subs", "en_posts", "en_f24", "en_subs"], rows))
    print("\n" + "\n".join(duels))
    return 0


Window = tuple[dt.date, dt.date, dt.date, dt.date]


def windows(change: dt.date, after: dt.date, days: int, today: dt.date) -> dict[str, Window]:
    """[before0, before1) vs [after0, after1), and the same shape moved back before the change."""
    length = dt.timedelta(days=min(days, (today - after).days))
    if length.days < 1:
        raise SystemExit("no complete day after the change yet")
    before = change - dt.timedelta(days=days)
    shift = max(dt.timedelta(days=days), after - change + length)
    return {
        "change": (before, change, after, after + length),
        "placebo": (before - shift, change - shift, after - shift, after + length - shift),
    }


def ab_query(before0: dt.date, before1: dt.date, after0: dt.date, after1: dt.date) -> str:
    feed = "r.recommended_by NOT LIKE 'broadcast%' AND r.recommended_by <> 'uploaded_meme'"
    b, a = f"r.sent_at < '{before1}'", f"r.sent_at >= '{after0}'"
    return f"""
        SELECT COUNT(*) FILTER (WHERE {b}) AS n0, COUNT(*) FILTER (WHERE {a}) AS n1,
            COUNT(*) FILTER (WHERE {b} AND {feed}) AS f0,
            COUNT(*) FILTER (WHERE {a} AND {feed}) AS f1,
            AVG((r.reaction_id = 1)::int) FILTER (WHERE {b} AND {feed}) AS l0,
            AVG((r.reaction_id = 1)::int) FILTER (WHERE {a} AND {feed}) AS l1
        FROM user_meme_reaction r
        JOIN v_metric_user m ON m.user_id = r.user_id AND m.segment = 'user'
        WHERE r.sent_at >= '{before0}' AND r.sent_at < '{after1}' AND ({b} OR {a})
            AND r.reaction_id IS NOT NULL
        GROUP BY r.user_id"""


class Change(typing.NamedTuple):
    n: int
    before: float
    after: float
    diff: float
    se: float


def compare(pairs: list[tuple[float, float]]) -> Change:
    if not pairs:
        return Change(0, math.nan, math.nan, math.nan, math.nan)
    before, after = (statistics.fmean(side) for side in zip(*pairs, strict=True))
    diffs = [b - a for a, b in pairs]
    se = statistics.stdev(diffs) / math.sqrt(len(diffs)) if len(diffs) > 1 else math.nan
    return Change(len(pairs), before, after, statistics.fmean(diffs), se)


def summarize(
    rows: list[dict[str, str]], days0: int, days1: int, min_taps: int
) -> dict[str, Change]:
    """Per metric: users, before, after, mean within-user change and its standard error."""
    users = [{key: float(value or 0) for key, value in row.items()} for row in rows]
    cohort = [u for u in users if u["n0"]]
    rated = [u for u in users if min(u["f0"], u["f1"]) >= min_taps]
    rates: dict[bool, list[tuple[float, float]]] = {True: [], False: []}
    for u in rated:
        is_mixed = LOW_LIKE_RATE <= u["l0"] <= HIGH_LIKE_RATE
        rates[is_mixed].append((100 * u["l0"], 100 * u["l1"]))
    return {
        "like_pct": compare(rates[True]),
        "like_pct always-like/skip": compare(rates[False]),
        "taps_per_day": compare([(u["n0"] / days0, u["n1"] / days1) for u in cohort]),
        "still_active_pct": compare([(100.0, 100.0 if u["n1"] else 0.0) for u in cohort]),
    }


def cmd_ab(args: argparse.Namespace) -> int:
    change = dt.date.fromisoformat(args.date)
    after = dt.date.fromisoformat(args.after) if args.after else change + dt.timedelta(days=1)
    spans = windows(change, after, args.days, experiments.today())
    results = many([ab_query(*s) for s in spans.values()])
    real, placebo = (
        summarize(records(result), (b1 - b0).days, (a1 - a0).days, args.min_taps)
        for (b0, b1, a0, a1), result in zip(spans.values(), results, strict=True)
    )
    for name, s in spans.items():
        print(f"{name}: before [{s[0]}, {s[1]}) after [{s[2]}, {s[3]})")
    print(f"regular users; like_pct: feed, >={args.min_taps} taps in both windows, per-user mean")
    rows = []
    for metric, r in real.items():
        p = placebo[metric]
        row = f"{r.n}|{r.before:.1f}|{r.after:.1f}|{r.diff:+.1f}±{r.se:.1f}"
        net = f"{r.diff - p.diff:+.1f}±{math.hypot(r.se, p.se):.1f}"
        rows.append([metric, row, f"{p.diff:+.1f}±{p.se:.1f} (n {p.n})", net])
    print(grid(["metric|n|before|after|change±SE|placebo±SE|change-placebo"], rows))
    print("A change under 2 SE is noise. Not randomized: check what else shipped in the window.")
    return 0


FETCH = """
import io, os, sys, tarfile, urllib.request
token = os.environ["ADMIN_API_TOKEN"]; tar = tarfile.open(fileobj=sys.stdout.buffer, mode="w|")
for i in sys.argv[1:]:
    req = urllib.request.Request(f"http://127.0.0.1:9000/admin/memes/{i}/media",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        r = urllib.request.urlopen(req, timeout=30); body = r.read()
    except OSError as e:
        print(i, repr(e)[:80], file=sys.stderr); continue
    kind = r.headers.get_content_type()
    info = tarfile.TarInfo(i + {"video/mp4": ".mp4", "image/gif": ".gif"}.get(kind, ".jpg"))
    info.size = len(body); tar.addfile(info, io.BytesIO(body))
tar.close()
"""


def download(ids: list[int], out: Path) -> str:
    """Media through the app container on the Docker host; returns what went wrong."""
    host = env("FF_DB_SSH")
    if not host:
        return "no media here: FF_DB_SSH is not set (agent server has no access to files)"
    name = env("FF_APP_CONTAINER") or ""
    remote = (
        "for c in $(docker ps --no-trunc --format '{{.Names}} {{.Command}}' | grep start-prod.sh "
        f"| grep '^{name}' | cut -d' ' -f1); do "
        'docker exec $c sh -c \'test -n "$ADMIN_API_TOKEN" && python3 -c '
        '"import socket; socket.create_connection((\\"127.0.0.1\\", 9000), 2)"\' 2>/dev/null && '
        f"exec docker exec -i $c python3 - {' '.join(map(str, ids))}; done; exit 3"
    )
    p = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", host, remote],
        input=FETCH.encode(),
        capture_output=True,
        check=False,
    )
    if p.returncode:
        return f"media download failed: {p.stderr.decode()[-300:]}"
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tar:
        tar.extractall(out, filter="data")
    return p.stderr.decode().strip()


def contact_sheet(ids: list[int], folder: Path, cell: int = 360, cols: int = 4) -> Path | None:
    """One picture with the first frame of every meme under its id."""
    try:
        from PIL import Image, ImageDraw, ImageOps
    except ImportError:
        return None
    for video in folder.glob("*.mp4"):
        if shutil.which("ffmpeg"):
            frame = video.with_suffix(".mp4.png")
            command = ["ffmpeg", "-y", "-v", "error", "-i", video, "-frames:v", "1", frame]
            subprocess.run(command, check=False)
    sheet = Image.new("RGB", (cols * cell, math.ceil(len(ids) / cols) * (cell + 18)), "white")
    draw = ImageDraw.Draw(sheet)
    for n, meme_id in enumerate(ids):
        x, y = n % cols * cell, n // cols * (cell + 18)
        files = sorted(folder.glob(f"{meme_id}.*"))
        pictures = [path for path in files if path.suffix != ".mp4"]
        draw.text((x + 4, y + 4), files[0].name if files else f"{meme_id} (no file)", fill="black")
        if pictures:
            image = ImageOps.contain(Image.open(pictures[0]).convert("RGB"), (cell, cell))
            sheet.paste(image, (x, y + 18))
    out = folder / "sheet.jpg"
    sheet.save(out, quality=85)
    return out


def cmd_memes(args: argparse.Namespace) -> int:
    ids = args.ids[:40]
    cards = run(
        f"""
        SELECT m.id, m.type, m.status, m.language_code AS lang, s.url AS source,
            st.nmemes_sent AS sent, st.nlikes AS likes, st.ndislikes AS skips,
            ROUND(st.lr_smoothed::numeric, 2) AS lr_smoothed, m.ocr_result->>'text' AS ocr
        FROM meme m
        LEFT JOIN meme_source s ON s.id = m.meme_source_id
        LEFT JOIN meme_stats st ON st.meme_id = m.id
        WHERE m.id IN ({",".join(map(str, ids))}) ORDER BY m.id"""
    )
    print(table(*cards, width=60))
    out = Path(args.out or tempfile.mkdtemp(prefix="ff-memes-"))
    if error := download(ids, out):
        print(error)
    if not any(out.glob("*")):
        return 1
    sheet = contact_sheet(ids, out)
    print(f"sheet (open with Read): {sheet}" if sheet else f"files (no PIL for a sheet): {out}")
    return 0


class Check(typing.NamedTuple):
    title: str
    check_on: str
    has_result: bool


def decision_checks(text: str) -> list[Check]:
    checks = []
    for section in re.split(r"(?m)^## ", text)[1:]:
        dates = re.findall(r"\*\*Check(?: on|\.)\W*(\d{4}-\d\d-\d\d)", section)
        done = re.findall(r"\*\*Result (\d{4}-\d\d-\d\d)", section)
        title = section.splitlines()[0]
        checks += [Check(title, date, date in done) for date in dates or [""]]
    return checks


def cmd_checks(args: argparse.Namespace) -> int:
    log = decision_checks((ROOT / "docs/product/decision-log.md").read_text())
    if args.tried:
        for e in sorted(experiments.load(), key=experiments.decided_on, reverse=True):
            if e["status"] not in experiments.OPEN:
                print(f"{e['id']} [{e['status']}] {e['learning'][:150]}")
        print("\ndecision log (docs/product/decision-log.md):")
        print("\n".join(check.title for check in log))
        return 0
    checks = [
        (e["check_on"] or "no date", f"experiments/{e['file']}")
        for e in experiments.load()
        if e["status"] == "running"
    ]
    checks += [
        (c.check_on, f"decision-log: {c.title}") for c in log if c.check_on and not c.has_result
    ]
    today = str(experiments.today())
    soon = str(experiments.today() + dt.timedelta(days=args.days))
    due = [c for c in checks if c[0] <= today or c[0] == "no date"]
    upcoming = [c for c in checks if today < c[0] <= soon]
    for label, items in (("DUE", due), (f"next {args.days} days", upcoming)):
        print(f"{label} ({len(items)}):")
        for date, what in sorted(items):
            print(f"  {date}  {what}")
    print("readout SQL: python scripts/experiments.py readout <id>")
    return 0


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "sql": cmd_sql,
    "schema": cmd_schema,
    "metrics": cmd_metrics,
    "ab": cmd_ab,
    "memes": cmd_memes,
}


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sql", help="read-only SQL from -c, files or stdin")
    s.add_argument("files", nargs="*")
    s.add_argument("-c", dest="command", action="append")
    s.add_argument("--rows", type=int, default=40)
    s.add_argument("--width", type=int, default=80)
    s = sub.add_parser("schema", help="table list, or columns and indexes")
    s.add_argument("tables", nargs="*")
    s = sub.add_parser("metrics", help="weekly bot and channel numbers")
    s.add_argument("--weeks", type=int, default=6)
    s = sub.add_parser("ab", help="within-user before/after with a placebo period")
    s.add_argument("date", help="day the change shipped (excluded from both windows)")
    s.add_argument("--after", help="first day of the after window (default: date + 1)")
    s.add_argument("--days", type=int, default=14)
    s.add_argument("--min-taps", type=int, default=30)
    s = sub.add_parser("memes", help="cards and a contact sheet for up to 40 meme ids")
    s.add_argument("ids", nargs="+", type=int)
    s.add_argument("--out")
    s = sub.add_parser("checks", help="experiment and decision-log checks")
    s.add_argument("--days", type=int, default=14)
    s.add_argument("--tried", action="store_true", help="one line per thing already decided")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.cmd == "checks":
        return cmd_checks(args)
    try:
        with tunnel():
            return COMMANDS[args.cmd](args)
    except QueryError as e:
        print(f"ERROR: {str(e)[:600]}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
