"""Crosspost scoring — pure functions, no DB."""

import math

import pytest

from src.crossposting.scoring import FACTORS, score
from src.crossposting.service import _build_decision_log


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


def test_v5_ru_and_en():
    r = _cand(1, 10, theta_src=1.5, user_taste_z=0.4)
    assert math.isclose(score(r, "tgchannelru", "v5"), math.log(11) * 1.5 * math.exp(0.2))
    # EN ignores like volume, full-strength taste
    assert math.isclose(score(r, "tgchannelen", "v5"), 1.5 * math.exp(0.4))
    assert score(_cand(1, 999, theta_src=2.0), "tgchannelen", "v5") == 2.0
    assert score(_cand(1, 10), "tgchannelru", "v5") is None  # no shadow inputs


def test_content_and_src_fwd_mults():
    content, fwd = FACTORS["content_mult_v1"], FACTORS["src_fwd_mult"]
    assert content(_cand(1, 5), "tgchannelru") == 1.0
    assert math.isclose(content(_cand(1, 5, content_format="tweet_screenshot"), ""), 0.85)
    assert math.isclose(
        content(_cand(1, 5, content_format="tweet_screenshot", relatable=True), ""), 0.85**2
    )
    assert fwd(_cand(1, 5), "") == 1.0
    assert fwd(_cand(1, 5, src_fwd_pct=0.0), "") == 0.5
    assert fwd(_cand(1, 5, src_fwd_pct=1.0), "") == 1.5


def test_factors_mirror_old_sql_quirks():
    # int-typed CASE bind: the "0.8/0.5" impression penalty was always 0 in prod
    assert FACTORS["impr_factor"](_cand(1, 5, raw_impr_rank=2), "tgchannelru") == 0.0
    assert FACTORS["impr_factor"](_cand(1, 5, raw_impr_rank=1), "tgchannelen") == 1.0
    f = FACTORS["src_quality_mult"]
    assert f(_cand(1, 5, src_signal=None), "") == 0.5  # GREATEST(0.5, NULL) = 0.5
    assert f(_cand(1, 5, median_signal=0), "") == 0.5  # NULLIF(median, 0)
    assert f(_cand(1, 5, src_signal=0.0), "") == 0.5
    assert f(_cand(1, 5, src_signal=100.0), "") == 2.0
    assert f(_cand(1, 5, src_signal=15.0), "") == 1.5


def test_decision_log_ranks_picks_and_legacy_keys():
    tags = {"content_format": "tweet_screenshot", "relatable": True}
    cands = [
        _cand(101, 100, theta_src=1.0, user_taste_z=0.0, src_fwd_pct=0.1, **tags),
        _cand(102, 100, theta_src=0.9, user_taste_z=0.0, src_fwd_pct=0.9),
        _cand(103, 100, theta_src=0.8, user_taste_z=0.0),
    ]
    log = _build_decision_log("tgchannelru", cands, pool_size=50, live="v4", pre="v4")
    a, b, c = log["candidates"]
    assert log["picked_meme_id"] == 101 and log["score_version"] == 4  # live = v4, ties → id
    assert a["picked_by"] == "v4" and a["picks"]["v5"] == 101
    assert a["picks"] == {
        "v2": 101,
        "v4": 101,
        "v5": 101,
        "v5c": 102,
        "v5f": 102,
        "v2q": 101,
        "v4q": 101,
        "v4qf": 101,
    }
    assert (a["ranks"]["v5f"], b["ranks"]["v5f"], c["ranks"]["v5f"]) == (3, 1, 2)
    # legacy flat keys used by docs/analyst readouts
    assert a["score_v5c"] == a["scores"]["v5c"] and a["final_score"] == a["scores"]["v4"]
    assert a["shadow_v5f_rank"] == 3 and a["shadow_v5c_pick_meme_id"] == 102
    assert a["lr_factor"] == a["factors"]["lr_factor"] and a["like_volume_enabled"] is True
    assert c["src_fwd_pct"] is None and c["score_v5f"] == c["score_v5"]


def test_live_shadow_falls_back_to_preselect_without_inputs():
    log = _build_decision_log("tgchannelen", [_cand(101, 100)], pool_size=1, live="v5", pre="v2")
    top = log["candidates"][0]
    assert top["picked_by"] == "v2" and log["score_version"] == 2
    assert top["score_v5"] is None and "shadow_v5_rank" not in top


def test_live_shadow_picks_when_promoted():
    cands = [_cand(101, 100, theta_src=0.5), _cand(102, 20, theta_src=2.0)]
    log = _build_decision_log("tgchannelen", cands, pool_size=2, live="v5", pre="v2")
    assert log["picked_meme_id"] == 102 and log["score_version"] == 5
    assert log["candidates"][0]["final_score"] == log["candidates"][0]["score_v5"]


def test_quirk_fix_factors():
    f = FACTORS
    low = _cand(1, 5, raw_impr_rank=2)
    assert f["impr_factor"](low, "tgchannelru") == 0.0
    assert f["impr_factor_q"](low, "tgchannelru") == 0.8
    assert f["impr_factor_q"](low, "tgchannelen") == 0.5
    assert f["src_quality_mult"](_cand(1, 5, src_signal=None), "") == 0.5
    assert f["src_quality_q"](_cand(1, 5, src_signal=None), "") == 1.0
    assert f["src_quality_q"](_cand(1, 5, src_signal=100.0), "") == 2.0
    assert score(low, "tgchannelru", "v4") == 0.0 and score(low, "tgchannelru", "v4q") > 0


def test_src_proven_mult_reranks_only_with_a_read():
    from src.crossposting.scoring import score

    row = {
        "nlikes": 50,
        "ndislikes": 10,
        "raw_impr_rank": 0,
        "age_days": 400,
        "has_caption": False,
        "nmemes_sent": 60,
        "src_signal": None,
        "median_signal": None,
        "invited_count": 0,
    }
    base = score(row, "tgchannelru", "v4q")
    assert score(row, "tgchannelru", "v4qf") == base
    hi, lo = ({**row, "src_proven_pct": p} for p in (1.0, 0.0))
    assert score(hi, "tgchannelru", "v4qf") == pytest.approx(2.25 * base)
    assert score(lo, "tgchannelru", "v4qf") == pytest.approx(0.25 * base)


@pytest.mark.asyncio
async def test_duel_arm_alternates_by_posts_today(monkeypatch):
    from unittest.mock import AsyncMock

    from src.crossposting import service

    arms = []
    for n in (0, 1, 2):
        monkeypatch.setattr(service, "fetch_one", AsyncMock(return_value={"n": n}))
        arms.append(await service._duel_arm("tgchannelru"))
    assert arms[0] != arms[1] and arms[0] == arms[2]
    assert set(arms) == {"v4q", "v4qf"}


def test_duel_line_reads_both_arms():
    from datetime import datetime

    from src.flows.crossposting.model_loop import duel_line

    t = datetime(2026, 12, 20)
    posts = [
        {"posted_at": t, "f24": f, "score_version": v}
        for f, v in [(8, 9), (10, 9), (12, 11), (14, 11), (5, 2)]
    ]
    line = duel_line("tgchannelru", posts)
    assert line.startswith("Дуэль: v4q n=2 9.0 · v4qf n=2 13.0; Δln +")
    assert "n=0" in duel_line("tgchannelen", posts)  # RU labels are not EN arms


def test_duel_status_boundaries():
    import math

    from src.flows.crossposting.model_loop import duel_status

    def arm(fs):
        return [math.log1p(f) for f in fs], fs

    def status(fa, fb):
        (a, ra), (b, rb) = arm(fa), arm(fb)
        return duel_status(a, b, ra, rb)

    assert status([8, 9], [9, 10]).startswith("рано")
    assert status([8, 10] * 15, [8, 10] * 15) == "ГРАНИЦА: B не догонит +0.09, закрыть"
    assert status([8, 10] * 15, [20, 22] * 15) == "ГРАНИЦА: B побеждает досрочно, выкатить"
    assert status([8, 10] * 10, [1, 2] * 10) == "СТОП: B сильно хуже, откатить AB_ARMS"
    assert status([8, 10, 6, 12] * 10, [9, 11, 7, 13] * 10) == "продолжаем"
    assert status([8, 10] * 50, [9, 12] * 50).startswith("ФИНИШ: B побеждает")


def test_duel_line_excludes_fallback_and_flags_it():
    from datetime import datetime

    from src.flows.crossposting.model_loop import duel_line

    t = datetime(2026, 12, 20)
    posts = [
        {"posted_at": t, "f24": f, "score_version": v, "policy": pol, "candidate_pool_size": n}
        for f, v, pol, n in [
            (8, 9, None, 1),
            (10, 9, None, 1),
            (30, 9, "duel_fallback_v1", 1),
            (12, 11, None, 140),
            (14, 11, None, 150),
        ]
    ]
    line = duel_line("tgchannelru", posts, now=t)
    assert "v4q n=2 9.0" in line and "Пул B: 150" in line
    assert "слотов B без пула за 7 дней: 1" in line


def test_en_duel_rule_and_start_date():
    from datetime import datetime

    from src.flows.crossposting.model_loop import duel_line, duel_status

    def status(fa, fb):
        return duel_status(
            [math.log1p(f) for f in fa], [math.log1p(f) for f in fb], fa, fb, "tgchannelen"
        )

    assert status([2, 3] * 20, [2, 3] * 20).startswith("рано")  # no futility look before 50
    assert status([2, 3] * 25, [2, 3] * 25) == "ГРАНИЦА: B не лучше на 50/50, закрыть"
    assert status([2, 3] * 25, [3, 4] * 25) == "продолжаем"
    assert status([9, 10] * 50, [10, 11] * 50).startswith("ФИНИШ: B не лучше")  # Δln < 0.12
    assert status([2, 3] * 50, [3, 4] * 50).startswith("ФИНИШ: B побеждает")

    before = datetime(2026, 12, 30, 23)
    posts = [{"posted_at": before, "f24": 5, "score_version": v} for v in (2, 12)]
    assert duel_line("tgchannelen", posts).startswith("Дуэль: v2 n=0 · v2t n=0")
