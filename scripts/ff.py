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
import tempfile
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
JOBS = 2  # production is live: never more than two queries at once
TIMEOUT_MS = 90_000


class QueryError(Exception):
    pass


# ── connection ──


def env(name: str) -> str | None:
    """Process env, then .env of this checkout, then of the main one (worktrees)."""
    if os.environ.get(name):
        return os.environ[name]
    common = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    for path in [ROOT / ".env", *([Path(common).parent / ".env"] if common else [])]:
        if path.is_file():
            m = re.search(rf"^{name}=(.*)$", path.read_text(), re.M)
            if m:
                return m[1].strip().strip("\"'")
    return None


def ffsql() -> str | None:
    cmd = os.environ.get("FF_SQL_CMD") or shutil.which("ffsql")
    home = Path.home() / "bin" / "ffsql"
    return cmd or (str(home) if home.exists() else None)


_tunnel: subprocess.Popen | None = None


def database_url() -> str:
    url = env("ANALYST_DATABASE_URL")
    if not url:
        raise SystemExit("ANALYST_DATABASE_URL is not set (env or .env) and there is no ffsql")
    return url.replace("+asyncpg", "")


def connect_ready() -> None:
    """Open the SSH tunnel for the length of this run if the local port is closed."""
    global _tunnel
    if ffsql():
        return
    u = urllib.parse.urlsplit(database_url())
    if u.hostname not in ("127.0.0.1", "localhost"):
        return
    address = (u.hostname, u.port or 5432)

    def is_open() -> bool:
        with socket.socket() as s:
            s.settimeout(1)
            return s.connect_ex(address) == 0

    if is_open():
        return
    extra = {k: v for k in ("FF_DB_SSH", "FF_DB_CONTAINER") if (v := env(k))}
    _tunnel = subprocess.Popen(
        ["sh", str(ROOT / "scripts" / "analyst-tunnel.sh")],
        cwd=ROOT,
        env={**os.environ, **extra, "FF_DB_LOCAL_PORT": str(address[1])},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(60):
        if is_open():
            return
        if _tunnel.poll() is not None:
            raise SystemExit(f"tunnel failed: {_tunnel.stderr.read().strip()[-300:]}")
        time.sleep(0.5)
    raise SystemExit("tunnel did not open in 30 s")


def statements(sql: str) -> list[str]:
    """Split on `;` outside quotes and comments, drop comment-only parts."""
    token = r"'(?:[^']|'')*'|\"[^\"]*\"|--[^\n]*|/\*.*?\*/|\$\$.*?\$\$|;|."
    parts, current = [], []
    for t in re.findall(token, sql, re.S):
        if t == ";":
            parts.append("".join(current))
            current = []
        else:
            current.append(t)
    parts.append("".join(current))
    return [p.strip() for p in parts if re.sub(r"--[^\n]*|/\*.*?\*/", "", p, flags=re.S).strip()]


def check_read_only(statement: str) -> None:
    bare = re.sub(r"--[^\n]*|/\*.*?\*/", "", statement, flags=re.S).lstrip(" \n(")
    if not re.match(r"(?i)(select|with|explain|show|table)\b", bare):
        raise QueryError("read-only tool: only SELECT / WITH / EXPLAIN / SHOW")


def run(statement: str) -> tuple[list[str], list[list[str]]]:
    """One read-only statement -> (header, rows of strings; NULL is '')."""
    check_read_only(statement)
    if cmd := ffsql():
        prefix = f"set default_transaction_read_only=on;\nset statement_timeout={TIMEOUT_MS};\n"
        p = subprocess.run([cmd], input=f"{prefix}{statement}\n;\n", capture_output=True, text=True)
        if p.returncode:
            raise QueryError(re.sub(r"(?m)^psql:<stdin>:\d+: (ERROR:\s*)?", "", p.stderr).strip())
        table = list(csv.reader(io.StringIO(p.stdout)))
        return (table[0], table[1:]) if table else ([], [])
    try:
        import psycopg as driver
    except ImportError:
        import psycopg2 as driver
    options = f"-c default_transaction_read_only=on -c statement_timeout={TIMEOUT_MS}"
    conn = driver.connect(database_url(), options=options)
    try:
        cur = conn.cursor()
        cur.execute(statement)
        if not cur.description:
            return [], []
        rows = [["" if v is None else str(v) for v in r] for r in cur.fetchall()]
        return [d[0] for d in cur.description], rows
    except driver.Error as e:
        raise QueryError(str(e).strip()) from e
    finally:
        conn.close()


def many(queries: list[str]) -> list:
    """Results in order, at most JOBS at a time; a failed one is its QueryError."""

    def one(q):
        try:
            return run(q)
        except QueryError as e:
            return e

    connect_ready()
    with ThreadPoolExecutor(JOBS) as pool:
        return list(pool.map(one, queries))


def records(result) -> list[dict[str, str]]:
    if isinstance(result, QueryError):
        raise result
    header, rows = result
    return [dict(zip(header, r)) for r in rows]


# ── output ──


def table(header: list[str], rows: list[list], limit: int = 40, width: int = 80) -> str:
    def cell(v) -> str:
        text = " ".join(str(v).split())
        return text if len(text) <= width else text[: width - 1] + "…"

    out = ["|".join(header)]
    out += ["|".join(cell(v) for v in r) for r in rows[:limit]]
    if len(rows) > limit:
        out.append(f"({limit} of {len(rows)} rows; --rows N for more)")
    elif len(rows) != 1:
        out.append(f"({len(rows)} rows)")
    return "\n".join(out)


def columns_of(tables: list[str]) -> str:
    names = ",".join(f"'{t}'" for t in tables if re.fullmatch(r"\w+", t))
    if not names:
        return ""
    _, rows = run(
        "select table_name, string_agg(column_name, ', ' order by ordinal_position) "
        "from information_schema.columns where table_schema='public' "
        f"and table_name in ({names}) group by 1"
    )
    return "\n".join(f"  {t}: {c}" for t, c in rows)


def hint(error: str, statement: str) -> str:
    """What an agent would look up next, printed with the error."""
    if "does not exist" in error and ("column" in error or "relation" in error):
        used = re.findall(r'(?i)\b(?:from|join)\s+"?(?:public\.)?(\w+)', statement)
        found = columns_of(used)
        tail = "" if "column" in error else '\n  all names: ff.py schema (users are "user")'
        return (f"\nhint:\n{found}" if found else "") + tail
    if "function round(double precision" in error:
        return "\nhint: round((x)::numeric, 1)"
    return ""


def cmd_sql(args) -> int:
    queries = [(f"-c#{i}", q) for i, c in enumerate(args.command or [], 1) for q in statements(c)]
    for f in args.files:
        queries += [(f, q) for q in statements(Path(f).read_text())]
    if not queries:
        queries = [("stdin", q) for q in statements(sys.stdin.read())]
    failed = 0
    for (name, q), result in zip(queries, many([q for _, q in queries])):
        if len(queries) > 1:
            print(f"== {name}")
        if isinstance(result, QueryError):
            failed = 1
            print(f"ERROR: {str(result)[:600]}{hint(str(result), q)}")
        else:
            print(table(*result, limit=args.rows, width=args.width))
    return failed


def cmd_schema(args) -> int:
    connect_ready()
    if not args.tables:
        _, rows = run(
            "select c.relname, c.relkind, c.reltuples::bigint from pg_class c "
            "join pg_namespace n on n.oid = c.relnamespace "
            "where n.nspname = 'public' and c.relkind in ('r','v','m','p') order by 1"
        )
        print(
            "name~rows (v = view):",
            ", ".join(
                f"{n}(v)" if k == "v" else f"{n}~{max(int(r), 0):,}".replace(",", "_")
                for n, k, r in rows
            ),
        )
        return 0
    status = 0
    for name in args.tables:
        if not re.fullmatch(r"\w+", name):
            raise SystemExit(f"bad table name {name!r}")
        _, cols = run(
            "select column_name, data_type from information_schema.columns "
            f"where table_schema='public' and table_name='{name}' order by ordinal_position"
        )
        if not cols:
            print(f"no table {name}; run `ff.py schema` for the list")
            status = 1
            continue
        short = {"timestamp without time zone": "timestamp", "character varying": "varchar"}
        print(f"{name}: " + ", ".join(f"{c} {short.get(t, t)}" for c, t in cols))
        _, indexes = run(f"select indexdef from pg_indexes where tablename='{name}'")
        for (d,) in indexes:
            d = re.sub(r" ON public\.\w+ USING btree", "", d)
            print("  " + d.replace("CREATE ", "").replace("INDEX ", ""))
    return status


# ── metrics ──


def weekly_queries(weeks: int) -> dict[str, str]:
    start = f"(CURRENT_DATE - {7 * weeks})"

    def week(day: str) -> str:
        return f"{start} + 7 * (({day} - {start}) / 7)"

    def window(column: str) -> str:
        return f"{column} >= {start} AND {column} < CURRENT_DATE"

    feed = "recommended_by NOT LIKE 'broadcast%' AND recommended_by <> 'uploaded_meme'"
    return {
        # regular users; wau = reacted to a meme sent that week (as v_user_day, north_star.sql)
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
        # same people by the day of the tap: a tap on an old push counts when it happened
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
        # north_star.sql Q4: everyone but 'excluded'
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
        # blocked_bot_at keeps only the latest block and is cleared on unblock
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
        if isinstance(node, ast.FunctionDef):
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
    scope: dict[str, Any] = {
        "Any": Any,
        "datetime": dt.datetime,
        "timedelta": dt.timedelta,
        "math": math,
        "statistics": statistics,
    }
    lift("src/crossposting/service.py", ["_LABELS_QUERY", "DUEL_FALLBACK_POLICY"], scope)
    lift("src/crossposting/scoring.py", ["SCORE_VERSION", "AB_ARMS", "AB_SINCE"], scope)
    scope["FALLBACK"] = scope["DUEL_FALLBACK_POLICY"]
    names = [
        "_PICKED_QUERY",
        "_diff_se",
        "_posted_at",
        "DUEL_HORIZON",
        "DUEL_FIRST_LOOK",
        "DUEL_SHIP_Z",
        "DUEL_MIN_GAIN",
        "DUEL_BROKEN_N",
        "DUEL_EN_LOOK",
        "duel_status",
        "duel_line",
    ]
    return lift("src/flows/crossposting/model_loop.py", names, scope)


def bind(sql: str, **values) -> str:
    return re.sub(r"(?<!:):(\w+)", lambda m: f"'{values[m[1]]}'", sql)


def channel_report(weeks: int) -> tuple[dict, list[str]]:
    """{(week, channel): (labeled posts, mean f24)} and one duel line per duel channel."""
    rules = channel_rules()
    today = dt.date.today()
    start = today - dt.timedelta(days=7 * weeks)
    since = min(dt.datetime.combine(start, dt.time()), *rules["AB_SINCE"].values())
    channels = ["tgchannelru", "tgchannelen"]
    queries = [
        bind(rules["_LABELS_QUERY"], channel=c, since=since, until="2100-01-01") for c in channels
    ]
    queries += [bind(rules["_PICKED_QUERY"], channel=c, since=since) for c in rules["AB_ARMS"]]
    results = many(queries)
    weekly, posts = {}, {}
    for channel, result in zip(channels, results):
        posts[channel] = [
            {
                "meme_id": r["meme_id"],
                "posted_at": dt.datetime.fromisoformat(r["posted_at"]),
                "score_version": int(r["score_version"]) if r["score_version"] else None,
                "f24": int(r["f24"]),
            }
            for r in records(result)
        ]
        buckets: dict[str, list[int]] = {}
        for p in posts[channel]:
            day = p["posted_at"].date()
            if start <= day < today:
                bucket = start + dt.timedelta(days=(day - start).days // 7 * 7)
                buckets.setdefault(str(bucket), []).append(p["f24"])
        for bucket, values in buckets.items():
            weekly[bucket, channel] = (len(values), statistics.fmean(values))
    duels = []
    for channel, result in zip(rules["AB_ARMS"], results[len(channels) :]):
        picked = {r["meme_id"]: r for r in records(result)}
        for p in posts[channel]:
            d = picked.get(p["meme_id"])
            lag = d and p["posted_at"] - dt.datetime.fromisoformat(d["decided_at"])
            if d and dt.timedelta(0) <= lag <= dt.timedelta(hours=1):
                p["policy"] = d["policy"]
                p["candidate_pool_size"] = d["candidate_pool_size"] or None
        line = rules["duel_line"](channel, sorted(posts[channel], key=rules["_posted_at"]))
        duels.append(f"{channel} since {rules['AB_SINCE'][channel]:%Y-%m-%d}: {line}")
    return weekly, duels


def cmd_metrics(args) -> int:
    queries = weekly_queries(args.weeks)
    results = dict(zip(queries, many(list(queries.values()))))
    data: dict[str, dict[str, dict]] = {}
    for name, result in results.items():
        if isinstance(result, QueryError):
            print(f"{name}: ERROR {str(result)[:200]}")
        elif name != "subs":
            data[name] = {r["week"]: r for r in records(result)}
    today = dt.date.today()
    weeks = [str(today - dt.timedelta(days=7 * i)) for i in range(args.weeks, 0, -1)]

    def rows(columns: list[tuple[str, str]]) -> str:
        body = [
            [w] + [data.get(q, {}).get(w, {}).get(c, "-") or "-" for q, c in columns] for w in weeks
        ]
        return table(["week"] + [c for _, c in columns], body).rsplit("\n(", 1)[0]

    print(f"7-day buckets named by first day; last one ends yesterday ({today}).")
    print("\n## Bot, regular users. wau: by send day (north_star); *_tap: by day of the tap")
    print("like_pct = mean of per-user feed like rates, users with >=10 taps (like_n)")
    bot = [("bot", "wau"), ("tapped", "wau_tap"), ("tapped", "dau_tap")]
    bot += [("bot", c) for c in ("taps_per_active", "like_pct", "like_n")]
    print(rows(bot + [("sessions", "med_session"), ("blocks", "blocked")]))
    print("\n## Growth and newcomers (r5/d1 count only the *_of signups old enough)")
    new = ("signups", "got_meme", "first_tap", "r5", "r5_of", "d1", "d1_of", "blocked_24h")
    print(
        rows(
            [("new", c) for c in new] + [("shares", "share_clicks"), ("invites", "invites")]
        ).replace("|-", "|0")
    )
    weekly, duels = channel_report(args.weeks)
    subs = {}
    if not isinstance(results["subs"], QueryError):
        subs = {(r["week"], r["channel"]): r["subs"] for r in records(results["subs"])}
    print("\n## Channels (f24 = forwards at 24 h, ranked image posts)")
    body = []
    for w in weeks:
        row = [w]
        for channel in ("tgchannelru", "tgchannelen"):
            n, f24 = weekly.get((w, channel), (0, 0.0))
            row += [n, f"{f24:.2f}" if n else "-", subs.get((w, channel), "-")]
        body.append(row)
    print(table("week ru_posts ru_f24 ru_subs en_posts en_f24 en_subs".split(), body)[:-9])
    print("\n" + "\n".join(duels))
    return 0


# ── before / after ──


def windows(change: dt.date, after: dt.date, days: int, today: dt.date) -> dict:
    """[before0, before1) vs [after0, after1), and the same shape moved back before the change."""
    length = dt.timedelta(days=min(days, (today - after).days))
    if length.days < 1:
        raise SystemExit("no complete day after the change yet")
    shift = max(dt.timedelta(days=days), after - change + length)
    real = (change - dt.timedelta(days=days), change, after, after + length)
    return {"change": real, "placebo": tuple(d - shift for d in real)}


def ab_query(before0, before1, after0, after1) -> str:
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


def mean_se(values: list[float]) -> tuple[float, float]:
    if len(values) < 2:
        return (values[0] if values else math.nan), math.nan
    return statistics.fmean(values), statistics.stdev(values) / math.sqrt(len(values))


def summarize(users: list[dict], days0: int, days1: int, min_taps: int) -> dict:
    """metric -> (n users, before, after, mean within-user change, SE)."""
    cohort = [u for u in users if int(u["n0"])]
    out = {}

    def add(name: str, pairs: list[tuple[float, float]]) -> None:
        diff, se = mean_se([b - a for a, b in pairs])
        before = statistics.fmean(a for a, _ in pairs) if pairs else math.nan
        after = statistics.fmean(b for _, b in pairs) if pairs else math.nan
        out[name] = (len(pairs), before, after, diff, se)

    enough = [u for u in users if int(u["f0"]) >= min_taps and int(u["f1"]) >= min_taps]
    for name, keep in (("like_pct", True), ("like_pct always-like/skip", False)):
        add(
            name,
            [
                (100 * float(u["l0"]), 100 * float(u["l1"]))
                for u in enough
                if (0.05 <= float(u["l0"]) <= 0.95) is keep
            ],
        )
    add("taps_per_day", [(int(u["n0"]) / days0, int(u["n1"]) / days1) for u in cohort])
    add("still_active_pct", [(100.0, 100.0 if int(u["n1"]) else 0.0) for u in cohort])
    return out


def cmd_ab(args) -> int:
    change = dt.date.fromisoformat(args.date)
    after = dt.date.fromisoformat(args.after) if args.after else change + dt.timedelta(days=1)
    spans = windows(change, after, args.days, dt.date.today())
    results = many([ab_query(*s) for s in spans.values()])
    stats = {
        name: summarize(records(r), (s[1] - s[0]).days, (s[3] - s[2]).days, args.min_taps)
        for (name, s), r in zip(spans.items(), results)
    }
    for name, s in spans.items():
        print(f"{name}: before [{s[0]}, {s[1]}) after [{s[2]}, {s[3]})")
    print(f"regular users; like_pct: feed, >={args.min_taps} taps in both windows, per-user mean")
    rows = []
    for metric, (n, before, now, diff, se) in stats["change"].items():
        pn, _, _, pdiff, pse = stats["placebo"][metric]
        net = f"{diff - pdiff:+.1f}±{math.hypot(se, pse):.1f}"
        rows.append(
            [metric, n, f"{before:.1f}", f"{now:.1f}", f"{diff:+.1f}±{se:.1f}"]
            + [f"{pdiff:+.1f}±{pse:.1f} (n {pn})", net]
        )
    header = "metric n before after change±SE placebo±SE change-placebo".split()
    print(table(header, rows).rsplit("\n(", 1)[0])
    print("A change under 2 SE is noise. Not randomized: check what else shipped in the window.")
    return 0


# ── memes ──

# Runs inside the app container (it has ADMIN_API_TOKEN); writes a tar of media to stdout.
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


def download(ids: list[int], out: Path) -> str | None:
    """Fetch media through the app container on the Docker host; returns an error or None."""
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
        ["ssh", "-o", "BatchMode=yes", host, remote], input=FETCH.encode(), capture_output=True
    )
    if p.returncode:
        return f"media download failed: {p.stderr.decode()[-300:]}"
    import tarfile

    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tar:
        tar.extractall(out, filter="data")
    return p.stderr.decode().strip() or None


def contact_sheet(ids: list[int], folder: Path, cell: int = 360, cols: int = 4) -> Path | None:
    try:
        from PIL import Image, ImageDraw, ImageOps
    except ImportError:
        return None
    sheet = Image.new("RGB", (cols * cell, math.ceil(len(ids) / cols) * (cell + 18)), "white")
    draw = ImageDraw.Draw(sheet)
    for n, meme_id in enumerate(ids):
        x, y = n % cols * cell, n // cols * (cell + 18)
        path = next((p for p in folder.glob(f"{meme_id}.*") if p.suffix != ".frame"), None)
        label = str(meme_id) if path else f"{meme_id} (no file)"
        if path and path.suffix in (".mp4", ".gif"):
            label += f" {path.suffix[1:]}, first frame"
            if path.suffix == ".mp4":
                frame = folder / f"{meme_id}.frame.png"
                if shutil.which("ffmpeg"):
                    subprocess.run(
                        ["ffmpeg", "-y", "-v", "error", "-i", path, "-frames:v", "1", frame]
                    )
                path = frame if frame.exists() else None
        if path:
            image = ImageOps.contain(Image.open(path).convert("RGB"), (cell, cell))
            sheet.paste(image, (x, y + 18))
        draw.text((x + 4, y + 4), label, fill="black")
    out = folder / "sheet.jpg"
    sheet.save(out, quality=85)
    return out


def cmd_memes(args) -> int:
    ids = args.ids[:40]
    connect_ready()
    header, rows = run(
        f"""
        SELECT m.id, m.type, m.status, m.language_code AS lang, s.url AS source,
            st.nmemes_sent AS sent, st.nlikes AS likes, st.ndislikes AS skips,
            ROUND(st.lr_smoothed::numeric, 2) AS lr_smoothed, m.ocr_result->>'text' AS ocr
        FROM meme m
        LEFT JOIN meme_source s ON s.id = m.meme_source_id
        LEFT JOIN meme_stats st ON st.meme_id = m.id
        WHERE m.id IN ({",".join(map(str, ids))}) ORDER BY m.id"""
    )
    print(table(header, rows, limit=40, width=60))
    out = Path(args.out or tempfile.mkdtemp(prefix="ff-memes-"))
    if error := download(ids, out):
        print(error)
    if not any(out.glob("*")):
        return 1
    sheet = contact_sheet(ids, out)
    print(f"sheet (open with Read): {sheet}" if sheet else f"files (no PIL for a sheet): {out}")
    return 0


# ── checks ──


def decision_checks(text: str) -> list[dict]:
    out = []
    for section in re.split(r"(?m)^## ", text)[1:]:
        title = section.splitlines()[0]
        dates = re.findall(r"\*\*Check(?: on|\.)\W*(\d{4}-\d\d-\d\d)", section)
        done = re.findall(r"\*\*Result (\d{4}-\d\d-\d\d)", section)
        out += [
            {"title": title, "check_on": date, "has_result": date in done}
            for date in dates or [None]
        ]
    return out


def cmd_checks(args) -> int:
    sys.path.insert(0, str(ROOT / "scripts"))
    import experiments

    exps = experiments.load()
    log = decision_checks((ROOT / "docs/product/decision-log.md").read_text())
    if args.tried:
        for e in sorted(exps, key=lambda e: e["decided"] or e["started"], reverse=True):
            if e["status"] not in experiments.OPEN:
                print(f"{e['id']} [{e['status']}] {e['learning'][:150]}")
        print("\ndecision log (docs/product/decision-log.md):")
        print("\n".join(d["title"] for d in log))
        return 0
    today = dt.date.today()
    soon = str(today + dt.timedelta(days=args.days))
    due, upcoming = [], []
    for e in exps:
        date = e["check_on"]
        if e["status"] == "running" and (experiments.overdue(e, str(today)) or date <= soon):
            (due if experiments.overdue(e, str(today)) else upcoming).append(
                (date or "no date", f"experiments/{e['file']}")
            )
    for d in log:
        if d["check_on"] and not d["has_result"] and d["check_on"] <= soon:
            (due if d["check_on"] <= str(today) else upcoming).append(
                (d["check_on"], f"decision-log: {d['title']}")
            )
    for label, items in (("DUE", due), (f"next {args.days} days", upcoming)):
        print(f"{label} ({len(items)}):")
        for date, what in sorted(items):
            print(f"  {date}  {what}")
    print("readout SQL: python scripts/experiments.py readout <id>")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sql", help="read-only SQL from -c, files or stdin")
    s.add_argument("files", nargs="*")
    s.add_argument("-c", dest="command", action="append")
    s.add_argument("--rows", type=int, default=40)
    s.add_argument("--width", type=int, default=80)
    s.set_defaults(func=cmd_sql)
    s = sub.add_parser("schema", help="table list, or columns and indexes")
    s.add_argument("tables", nargs="*")
    s.set_defaults(func=cmd_schema)
    s = sub.add_parser("metrics", help="weekly bot and channel numbers")
    s.add_argument("--weeks", type=int, default=6)
    s.set_defaults(func=cmd_metrics)
    s = sub.add_parser("ab", help="within-user before/after with a placebo period")
    s.add_argument("date", help="day the change shipped (excluded from both windows)")
    s.add_argument("--after", help="first day of the after window (default: date + 1)")
    s.add_argument("--days", type=int, default=14)
    s.add_argument("--min-taps", type=int, default=30)
    s.set_defaults(func=cmd_ab)
    s = sub.add_parser("memes", help="cards and a contact sheet for up to 40 meme ids")
    s.add_argument("ids", nargs="+", type=int)
    s.add_argument("--out")
    s.set_defaults(func=cmd_memes)
    s = sub.add_parser("checks", help="experiment and decision-log checks")
    s.add_argument("--days", type=int, default=14)
    s.add_argument("--tried", action="store_true", help="one line per thing already decided")
    s.set_defaults(func=cmd_checks)
    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except QueryError as e:
        print(f"ERROR: {str(e)[:600]}", file=sys.stderr)
        return 1
    finally:
        if _tunnel:
            _tunnel.terminate()


if __name__ == "__main__":
    sys.exit(main())
