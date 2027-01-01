from dataclasses import dataclass, field
from math import ceil
from typing import TypedDict

COLD_START_1 = "cold_start_1"
COLD_START_2 = "cold_start_2"
COLD_START_3 = "cold_start_3"
GROWING = "growing"
MATURE = "mature"

COLD_START_MEMES = 30
LOW_SENT_SHARE = 0.75
MATURE_BLEND_WEIGHTS = {
    "best_uploaded_memes": 0.3,
    "like_spread_and_recent_memes": 0.25,
    "lr_smoothed": 0.35,
    "recently_liked": 0.3,
    "goat": 0.1,
    "es_ranked": 0.1,
}


class EngineOptions(TypedDict, total=False):
    min_sends: int
    candidate_guardrails_enabled: bool


@dataclass(frozen=True, slots=True)
class EngineFallback:
    engine: str
    kwargs: EngineOptions = field(default_factory=EngineOptions)


COLD_START_FALLBACKS = (
    EngineFallback("text_light_lr_smoothed", {"min_sends": 10}),
    EngineFallback("best_uploaded_memes"),
)


@dataclass(frozen=True, slots=True)
class SingleEnginePlan:
    maturity_stage: str
    primary_engine: str
    fallback_engines: tuple[EngineFallback, ...] = COLD_START_FALLBACKS


@dataclass(frozen=True, slots=True)
class BlendPlan:
    maturity_stage: str
    blend_weights: dict[str, float]
    fixed_pos: dict[int, str]
    fallback_engines: tuple[EngineFallback, ...] = ()


type CandidateSelectionPlan = SingleEnginePlan | BlendPlan

PLANS_BELOW_NMEMES_SENT: dict[float, CandidateSelectionPlan] = {
    6: SingleEnginePlan(COLD_START_1, "cold_start_explore"),
    16: SingleEnginePlan(COLD_START_2, "cold_start_adapt"),
    COLD_START_MEMES: BlendPlan(
        COLD_START_3,
        {"cold_start_adapt": 0.4, "best_uploaded_memes": 0.3, "text_light_lr_smoothed": 0.3},
        {0: "cold_start_adapt"},
        (EngineFallback("cold_start_adapt"), *COLD_START_FALLBACKS),
    ),
    100: BlendPlan(
        GROWING,
        {
            "best_uploaded_memes": 0.1,
            "lr_smoothed": 0.3,
            "recently_liked": 0.2,
            "goat": 0.1,
            "es_ranked": 0.1,
            "like_spread_and_recent_memes": 0.2,
        },
        {0: "lr_smoothed"},
    ),
    float("inf"): BlendPlan(MATURE, MATURE_BLEND_WEIGHTS, {0: "lr_smoothed"}),
}


def plan_candidate_selection(nmemes_sent: int) -> CandidateSelectionPlan:
    return next(plan for below, plan in PLANS_BELOW_NMEMES_SENT.items() if nmemes_sent < below)


def is_cold_start(nmemes_sent: int, nsessions: int, account_too_old: bool) -> bool:
    """Only people new to the bot: whoever came back after a pause gets the growing blend."""
    return nmemes_sent < COLD_START_MEMES and nsessions <= 1 and not account_too_old


def plan_candidate_selection_for_user(
    nmemes_sent: int, nsessions: int, account_too_old: bool
) -> CandidateSelectionPlan:
    if not is_cold_start(nmemes_sent, nsessions, account_too_old):
        nmemes_sent = max(nmemes_sent, COLD_START_MEMES)
    return plan_candidate_selection(nmemes_sent)


def low_sent_quota(limit: int, user_type: str | None) -> int:
    return ceil(limit * LOW_SENT_SHARE) if user_type in {"moderator", "admin"} else 0
