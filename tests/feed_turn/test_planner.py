import pytest

from src.feed_turn.planner import (
    COLD_START_1,
    COLD_START_2,
    COLD_START_3,
    GROWING,
    MATURE,
    is_cold_start,
    low_sent_quota,
    plan_candidate_selection,
    plan_candidate_selection_for_user,
)


def _fallbacks(nmemes_sent: int) -> tuple[tuple[str, dict], ...]:
    plan = plan_candidate_selection(nmemes_sent)
    return tuple((fallback.engine, dict(fallback.kwargs)) for fallback in plan.fallback_engines)


@pytest.mark.parametrize(
    ("nmemes_sent", "stage", "primary_engine"),
    [
        (5, COLD_START_1, "cold_start_explore"),
        (6, COLD_START_2, "cold_start_adapt"),
        (15, COLD_START_2, "cold_start_adapt"),
        (16, COLD_START_3, None),
        (29, COLD_START_3, None),
        (30, GROWING, None),
        (99, GROWING, None),
        (100, MATURE, None),
    ],
)
def test_stage_boundaries(nmemes_sent, stage, primary_engine):
    plan = plan_candidate_selection(nmemes_sent)

    assert plan.maturity_stage == stage
    assert getattr(plan, "primary_engine", None) == primary_engine


@pytest.mark.parametrize("nmemes_sent", [0, 5, 6, 15])
def test_cold_start_fallback_order_and_min_sends(nmemes_sent):
    assert _fallbacks(nmemes_sent) == (
        ("text_light_lr_smoothed", {"min_sends": 10}),
        ("best_uploaded_memes", {}),
    )


def test_transition_blend_and_empty_blend_fallback_order():
    plan = plan_candidate_selection(16)

    # CS3 prefers proven social proof over like_spread for early personalization.
    assert dict(plan.blend_weights) == {
        "cold_start_adapt": 0.4,
        "best_uploaded_memes": 0.3,
        "text_light_lr_smoothed": 0.3,
    }
    assert dict(plan.fixed_pos) == {0: "cold_start_adapt"}
    assert _fallbacks(16) == (
        ("cold_start_adapt", {}),
        ("text_light_lr_smoothed", {"min_sends": 10}),
        ("best_uploaded_memes", {}),
    )


def test_growing_blend_plan():
    plan = plan_candidate_selection(30)

    assert dict(plan.blend_weights) == {
        "best_uploaded_memes": 0.1,
        "lr_smoothed": 0.3,
        "recently_liked": 0.2,
        "goat": 0.1,
        "es_ranked": 0.1,
        "like_spread_and_recent_memes": 0.2,
    }
    assert dict(plan.fixed_pos) == {0: "lr_smoothed"}
    assert plan.fallback_engines == ()


def test_mature_blend_plan():
    plan = plan_candidate_selection(100)

    # Shipped recently_liked_blender_v2 treatment as default (2026-08-09).
    assert dict(plan.blend_weights) == {
        "best_uploaded_memes": 0.3,
        "like_spread_and_recent_memes": 0.25,
        "lr_smoothed": 0.35,
        "recently_liked": 0.3,
        "goat": 0.1,
        "es_ranked": 0.1,
    }
    assert dict(plan.fixed_pos) == {0: "lr_smoothed"}
    assert plan.fallback_engines == ()


@pytest.mark.parametrize(
    ("nmemes_sent", "nsessions", "account_too_old", "stage"),
    [
        (8, 0, False, COLD_START_2),
        (8, 1, False, COLD_START_2),
        (29, 1, False, COLD_START_3),
        (30, 1, False, GROWING),
        (8, 2, False, GROWING),  # came back after a pause
        (8, 1, True, GROWING),  # old account
        (100, 2, False, MATURE),
    ],
)
def test_cold_start_is_only_for_people_new_to_the_bot(
    nmemes_sent, nsessions, account_too_old, stage
):
    plan = plan_candidate_selection_for_user(nmemes_sent, nsessions, account_too_old)

    assert plan.maturity_stage == stage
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
