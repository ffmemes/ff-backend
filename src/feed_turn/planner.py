from dataclasses import dataclass
from math import ceil

COLD_START_MEMES = 30
LOW_SENT_SHARE = 0.75


@dataclass(frozen=True, slots=True)
class ColdStart:
    stage: str
    engine: str


@dataclass(frozen=True, slots=True)
class Blend:
    stage: str
    weights: dict[str, float]
    first: str
    fallbacks: tuple[str, ...] = ()


COLD_START_FALLBACKS = ("text_light_lr_smoothed_sent_10", "best_uploaded_memes")
PLANS_BELOW_NMEMES_SENT: dict[float, ColdStart | Blend] = {
    6: ColdStart("cold_start_1", "cold_start_explore"),
    16: ColdStart("cold_start_2", "cold_start_adapt"),
    COLD_START_MEMES: Blend(
        "cold_start_3",
        {"cold_start_adapt": 0.4, "best_uploaded_memes": 0.3, "text_light_lr_smoothed": 0.3},
        first="cold_start_adapt",
        fallbacks=("cold_start_adapt", *COLD_START_FALLBACKS),
    ),
    100: Blend(
        "growing",
        {
            "best_uploaded_memes": 0.1,
            "lr_smoothed": 0.3,
            "recently_liked": 0.2,
            "goat": 0.1,
            "es_ranked": 0.1,
            "like_spread_and_recent_memes": 0.2,
        },
        first="lr_smoothed",
    ),
    float("inf"): Blend(
        "mature",
        {
            "best_uploaded_memes": 0.3,
            "like_spread_and_recent_memes": 0.25,
            "lr_smoothed": 0.35,
            "recently_liked": 0.3,
            "goat": 0.1,
            "es_ranked": 0.1,
        },
        first="lr_smoothed",
    ),
}


def is_cold_start(nmemes_sent: int, nsessions: int, account_too_old: bool) -> bool:
    """Only people new to the bot: whoever came back after a pause gets the growing blend."""
    return nmemes_sent < COLD_START_MEMES and nsessions <= 1 and not account_too_old


def plan_feed(nmemes_sent: int, nsessions: int, *, account_too_old: bool) -> ColdStart | Blend:
    if not is_cold_start(nmemes_sent, nsessions, account_too_old):
        nmemes_sent = max(nmemes_sent, COLD_START_MEMES)
    return next(plan for below, plan in PLANS_BELOW_NMEMES_SENT.items() if nmemes_sent < below)


def low_sent_quota(limit: int, user_type: str | None) -> int:
    return ceil(limit * LOW_SENT_SHARE) if user_type in {"moderator", "admin"} else 0
