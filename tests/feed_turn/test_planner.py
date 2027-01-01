import pytest

from src.feed_turn.planner import Blend, ColdStart, is_cold_start, low_sent_quota, plan_feed


def _plan(nmemes_sent: int) -> ColdStart | Blend:
    return plan_feed(nmemes_sent, 1, account_too_old=False)


@pytest.mark.parametrize(
    ("nmemes_sent", "stage", "primary_engine"),
    [
        (5, "cold_start_1", "cold_start_explore"),
        (6, "cold_start_2", "cold_start_adapt"),
        (15, "cold_start_2", "cold_start_adapt"),
        (16, "cold_start_3", None),
        (29, "cold_start_3", None),
        (30, "growing", None),
        (99, "growing", None),
        (100, "mature", None),
    ],
)
def test_stage_boundaries(nmemes_sent, stage, primary_engine):
    plan = _plan(nmemes_sent)

    assert plan.stage == stage
    assert getattr(plan, "engine", None) == primary_engine


def test_transition_blend_and_empty_blend_fallback_order():
    plan = _plan(16)

    # CS3 prefers proven social proof over like_spread for early personalization.
    assert dict(plan.weights) == {
        "cold_start_adapt": 0.4,
        "best_uploaded_memes": 0.3,
        "text_light_lr_smoothed": 0.3,
    }
    assert plan.first == "cold_start_adapt"
    assert plan.fallbacks == (
        "cold_start_adapt",
        "text_light_lr_smoothed_sent_10",
        "best_uploaded_memes",
    )


def test_growing_blend_plan():
    plan = _plan(30)

    assert dict(plan.weights) == {
        "best_uploaded_memes": 0.1,
        "lr_smoothed": 0.3,
        "recently_liked": 0.2,
        "goat": 0.1,
        "es_ranked": 0.1,
        "like_spread_and_recent_memes": 0.2,
    }
    assert plan.first == "lr_smoothed"
    assert plan.fallbacks == ()


def test_mature_blend_plan():
    plan = _plan(100)

    # Shipped recently_liked_blender_v2 treatment as default (2026-08-09).
    assert dict(plan.weights) == {
        "best_uploaded_memes": 0.3,
        "like_spread_and_recent_memes": 0.25,
        "lr_smoothed": 0.35,
        "recently_liked": 0.3,
        "goat": 0.1,
        "es_ranked": 0.1,
    }
    assert plan.first == "lr_smoothed"
    assert plan.fallbacks == ()


@pytest.mark.parametrize(
    ("nmemes_sent", "nsessions", "account_too_old", "stage"),
    [
        (8, 0, False, "cold_start_2"),
        (8, 1, False, "cold_start_2"),
        (29, 1, False, "cold_start_3"),
        (30, 1, False, "growing"),
        (8, 2, False, "growing"),  # came back after a pause
        (8, 1, True, "growing"),  # old account
        (100, 2, False, "mature"),
    ],
)
def test_cold_start_is_only_for_people_new_to_the_bot(
    nmemes_sent, nsessions, account_too_old, stage
):
    plan = plan_feed(nmemes_sent, nsessions, account_too_old=account_too_old)

    assert plan.stage == stage
    assert is_cold_start(nmemes_sent, nsessions, account_too_old) is stage.startswith("cold_start")


@pytest.mark.parametrize(
    ("limit", "user_type", "quota"),
    [
        (4, "moderator", 3),
        (15, "admin", 12),
        (1, "moderator", 1),
        (0, "admin", 0),
    ],
)
def test_low_sent_quota_for_moderators_and_admins(limit, user_type, quota):
    assert low_sent_quota(limit, user_type) == quota


@pytest.mark.parametrize("user_type", ["user", "active_user", "blocked_bot", "unknown", None])
def test_low_sent_quota_for_regular_or_unknown_user_types(user_type):
    assert low_sent_quota(15, user_type) == 0
