"""scripts/ff.py: parsing, guards, the rules lifted from the app, and every query
against the migrated schema."""

import datetime as dt
import importlib.util
import os
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "ff", Path(__file__).resolve().parents[2] / "scripts" / "ff.py"
)
ff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ff)


def test_split_and_read_only_guard():
    sql = "-- a; comment\nselect ';' as x; /* ; */ with a as (select 1) select * from a;\n-- end"
    parts = ff.statements(sql)
    assert len(parts) == 2 and "';'" in parts[0]
    for part in parts:
        ff.check_read_only(part)
    for bad in ("delete from meme", "set default_transaction_read_only = off", "\\! ls"):
        with pytest.raises(ff.QueryError):
            ff.check_read_only(bad)


def test_table_is_capped():
    out = ff.table(["a"], [["x" * 100]] * 3, limit=2, width=10)
    assert out.splitlines() == [
        "a",
        "x" * 9 + "…",
        "x" * 9 + "…",
        "(2 of 3 rows; --rows N for more)",
    ]


def test_channel_rules_still_load_from_the_digest():
    rules = ff.channel_rules()
    posts = [
        {
            "meme_id": i,
            "posted_at": rules["AB_SINCE"]["tgchannelru"] + dt.timedelta(hours=i),
            "score_version": rules["SCORE_VERSION"][rules["AB_ARMS"]["tgchannelru"][i % 2]],
            "f24": 5 + i % 2,
            "policy": None,
            "candidate_pool_size": None,
        }
        for i in range(8)
    ]
    assert "n=4" in rules["duel_line"]("tgchannelru", posts)
    assert "::int" in ff.bind("SELECT '1'::int, :since", since="2026-01-01")


def test_placebo_has_the_same_shape_and_ends_before_the_change():
    change, after = dt.date(2026, 12, 21), dt.date(2026, 12, 24)
    spans = ff.windows(change, after, 14, dt.date(2026, 12, 29))
    real, placebo = spans["change"], spans["placebo"]
    assert real == (dt.date(2026, 12, 7), change, after, dt.date(2026, 12, 29))
    assert [b - a for a, b in zip(placebo, real)] == [dt.timedelta(14)] * 4
    assert placebo[3] <= change


def test_like_rate_is_the_mean_of_users_not_pooled():
    def user(n, l0, l1):
        return {"n0": n, "n1": n, "f0": n, "f1": n, "l0": l0, "l1": l1}

    users = [user(1000, 1.0, 1.0), user(40, 0.4, 0.6), user(40, 0.6, 0.6)]
    out = ff.summarize(users, 10, 10, min_taps=30)
    n, before, after, diff, _ = out["like_pct"]
    assert (n, round(before), round(after), round(diff)) == (2, 50, 60, 10)
    assert out["like_pct always-like/skip"][0] == 1
    assert out["still_active_pct"][2] == 100


def test_decision_log_checks():
    text = (
        "# log\n## A\n**Check on 2027-01-06:** x\n**Check on 2027-02-17:** y\n"
        "**Result 2027-01-06:** z\n## B\n**Check.** 2027-01-11: y\n## C\nno check\n"
    )
    assert ff.decision_checks(text) == [
        {"title": "A", "check_on": "2027-01-06", "has_result": True},
        {"title": "A", "check_on": "2027-02-17", "has_result": False},
        {"title": "B", "check_on": "2027-01-11", "has_result": False},
        {"title": "C", "check_on": None, "has_result": False},
    ]


def test_queries_match_the_schema(monkeypatch):
    monkeypatch.setattr(ff, "ffsql", lambda: None)
    monkeypatch.setenv("ANALYST_DATABASE_URL", os.environ["DATABASE_URL"])
    rules = ff.channel_rules()
    values = {"channel": "tgchannelru", "since": "2026-12-01", "until": "2100-01-01"}
    spans = ff.windows(dt.date(2026, 12, 1), dt.date(2026, 12, 2), 7, dt.date(2026, 12, 20))
    queries = [
        *ff.weekly_queries(2).values(),
        *(ff.ab_query(*s) for s in spans.values()),
        ff.bind(rules["_LABELS_QUERY"], **values),
    ]
    for query in queries:
        ff.run(query)
    assert ff.main(["schema", "user_meme_reaction"]) == 0
    assert ff.main(["sql", "-c", "select nope from meme"]) == 1
