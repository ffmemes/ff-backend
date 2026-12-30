"""Decision log draws, source prior and the channel digest — no DB."""

import math
import random
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.crossposting.service import _build_decision_log, add_zf, source_prior
from src.flows.crossposting import model_loop
from src.flows.crossposting.model_loop import format_digest


def _cand(mid, nlikes, **kw):
    return {
        "id": mid,
        "nlikes": nlikes,
        "ndislikes": 10,
        "nmemes_sent": 40,
        "raw_impr_rank": 1,
        "age_days": 3,
        "invited_count": 0,
        "src_signal": 10.0,
        "median_signal": 10.0,
        "has_caption": False,
        "meme_source_id": 1,
        **kw,
    }


def test_decision_log_draws_uniformly_from_score_top_n():
    cands = [_cand(100 + i, 10 + i, ocr_text_len=i) for i in range(6)]  # 105, 104, ...
    drawn = set()
    for seed in range(60):
        log = _build_decision_log(
            "tgchannelru", cands, 6, "v4", "v4", top_n=3, rng=random.Random(seed)
        )
        drawn.add(log["picked_meme_id"])
    assert drawn == {105, 104, 103}
    by_id = {c["meme_id"]: c for c in log["candidates"]}
    assert [by_id[m]["policy_rank"] for m in (105, 104, 103, 100)] == [1, 2, 3, 6]
    assert [by_id[m]["propensity"] for m in (105, 103, 102)] == [1 / 3, 1 / 3, 0.0]
    assert sum(c["propensity"] for c in log["candidates"]) == pytest.approx(1)
    assert by_id[105]["model_pred"] is None
    assert by_id[105]["ocr_text_len"] == 5
    assert (log["policy"], log["top_n"], log["score_version"]) == ("score_topN_v1", 3, 4)
    # the live score's legacy keys still describe the score, not the draw
    assert by_id[100]["picked_by"] == "v4" and by_id[100]["final_score"] is not None


def test_exploration_propensities_sum_to_one_and_reach_every_candidate():
    pool = [_cand(200, 5, pool_sample=True)]
    cands = [_cand(100 + i, 10 + i) for i in range(5)] + pool  # K = 6, N = 3
    logs = [
        _build_decision_log(
            "tgchannelru",
            cands,
            6,
            "v4",
            "v4",
            top_n=3,
            explore_eps=0.15,
            rng=random.Random(seed),
        )
        for seed in range(800)
    ]
    assert {log["picked_meme_id"] for log in logs} == {100, 101, 102, 103, 104, 200}
    by_id = {c["meme_id"]: c for c in logs[0]["candidates"]}
    assert by_id[104]["propensity"] == pytest.approx(0.85 / 3 + 0.15 / 6)
    assert by_id[100]["propensity"] == pytest.approx(0.15 / 6)
    assert sum(c["propensity"] for c in by_id.values()) == pytest.approx(1)
    assert logs[0]["explore_eps"] == 0.15
    # the pool sample is ranked by the score too, and flagged without a PRESELECT rank
    assert (by_id[200]["pool_sample"], by_id[200]["rank"], by_id[200]["policy_rank"]) == (
        True,
        None,
        6,
    )
    assert by_id[100]["pool_sample"] is False and by_id[100]["rank"] == 1


def test_pool_sample_never_enters_exploit_top_n_and_knobs_are_capped():
    cands = [_cand(100 + i, 10 + i) for i in range(8)]
    cands.append(_cand(200, 99, pool_sample=True))  # the score's favourite
    log = _build_decision_log("tgchannelru", cands, 9, "v4", "v4", top_n=50, explore_eps=1.0)
    by_id = {c["meme_id"]: c for c in log["candidates"]}
    assert by_id[200]["policy_rank"] == 1 and by_id[200]["exploit"] is False
    assert by_id[200]["propensity"] == pytest.approx(0.15 / 9)
    assert (log["top_n"], log["explore_eps"]) == (5, 0.15)
    assert sum(c["exploit"] for c in log["candidates"]) == 5
    assert sum(c["propensity"] for c in log["candidates"]) == pytest.approx(1)


def test_top_n_caps_at_pool_size():
    log = _build_decision_log("tgchannelen", [_cand(101, 10)], 1, "v2", "v2", top_n=3)
    assert log["top_n"] == 1 and log["candidates"][0]["propensity"] == 1.0


def test_zf_is_log_forwards_minus_msk_week_mean():
    mon = datetime(2026, 11, 23, 12)  # Monday
    labels = add_zf(
        [
            {"posted_at": mon, "f24": 9},
            {"posted_at": mon + timedelta(days=2), "f24": 0},
            # Sunday 22:00 UTC is Monday 01:00 MSK: next week, alone → zf 0
            {"posted_at": mon + timedelta(days=6, hours=10), "f24": 30},
        ]
    )
    mu = (math.log(10) + 0) / 2
    assert [r["zf"] for r in labels] == pytest.approx([math.log(10) - mu, -mu, 0.0])


def test_source_prior_uses_mature_posts_and_shrinks():
    at = datetime(2026, 11, 27)  # Friday
    labels = add_zf(
        [
            {"source_id": 1, "posted_at": at - timedelta(days=3), "f24": 9},
            {"source_id": 2, "posted_at": at - timedelta(days=3), "f24": 0},
            {"source_id": 1, "posted_at": at - timedelta(days=100), "f24": 4},
            {"source_id": 1, "posted_at": at - timedelta(days=181), "f24": 99},  # too old
            # after the cutoff: neither counted nor part of the week means (no look-ahead)
            {"source_id": 1, "posted_at": at - timedelta(hours=47), "f24": 99},
            {"source_id": 3, "posted_at": at + timedelta(hours=1), "f24": 99},  # the target
        ]
    )
    z_recent = math.log(10) - (math.log(10) + 0) / 2  # vs its week's posts matured by `at`
    z, n = source_prior(labels, 1, at)
    assert (z, n) == (pytest.approx((z_recent + 0.0) / 7), 2)
    assert source_prior(labels, 3, at) == (0.0, 0)


def test_digest_shows_yesterdays_posts_and_forwards_by_algorithm():
    now = datetime(2026, 11, 30, 6)

    def post(hours, f24, msg, version=None):
        return {
            "posted_at": now - timedelta(hours=hours),
            "f24": f24,
            "telegram_message_id": msg,
            "model_version": version,
        }

    ru = [post(200, 9, 1), post(190, 11, 2), post(30, 12, 3, 1), post(28, 7, 4)]
    health = {"last_snapshot": now - timedelta(minutes=14), "posts_24h": 5, "decisions_24h": 5}
    text = format_digest(
        [
            {
                "channel": "tgchannelru",
                "now": now,
                "posts": ru,
                "health": {**health, "posts_to_label": 2},
            },
            {
                "channel": "tgchannelen",
                "now": now,
                "posts": [],
                "health": {**health, "last_snapshot": None, "posts_to_label": 0},
            },
        ]
    )
    assert "<b>RU</b> · сейчас выбирает дуэль формула / источник" in text
    assert '/3">12</a> (модель v1) · <a href="https://t.me/fastfoodmemes/4">7</a> (формула)' in text
    assert "За 30 дней: формула 9.0 (n=3) · модель v1 12.0 (n=1)" in text
    assert "<b>EN</b> · сейчас выбирает дуэль формула / техно" in text
    assert text.count("⚠️") == 1 and "⚠️ снапшоты не обновляются" in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "snapshot_age_hours,posts,fallbacks,verdict,sent",
    [
        (0, 5, 0, "", 0),
        (0, 5, 1, "", 0),
        (0, 5, 2, "", 1),
        (3, 5, 0, "", 1),
        (0, 0, 0, "", 1),
        (0, 5, 0, "Дуэль: → ФИНИШ: B не лучше, закрыть", 1),
    ],
)
async def test_digest_is_sent_only_when_something_is_broken(
    monkeypatch, snapshot_age_hours, posts, fallbacks, verdict, sent
):
    now = datetime(2026, 12, 28, 6)

    async def digest(channel):
        health = {
            "last_snapshot": now - timedelta(hours=snapshot_age_hours),
            "posts_24h": posts,
            "decisions_24h": posts,
            "posts_to_label": 0,
        }
        slot = {
            "posted_at": now - timedelta(hours=30),
            "policy": model_loop.FALLBACK,
            "f24": 1,
            "telegram_message_id": 1,
            "model_version": None,
        }
        posts_ = [slot] * fallbacks if channel == "tgchannelen" else []
        return {"channel": channel, "now": now, "posts": posts_, "health": health}

    send = AsyncMock()
    monkeypatch.setattr(model_loop, "_channel_digest", digest)
    monkeypatch.setattr(model_loop, "duel_line", lambda *_: verdict or None)
    monkeypatch.setattr(model_loop, "bot", SimpleNamespace(send_message=send))
    await model_loop.send_channel_digest.fn()
    assert send.await_count == sent
