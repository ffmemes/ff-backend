"""Crosspost scoring: the formulas that pick channel posts. See docs/adr/0015."""

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, TypedDict

from src.crossposting.constants import Channel

type Score = Literal["v2", "v2t", "v4q", "v4qf"]


class PoolRow(TypedDict):
    meme_id: int
    source_id: int
    caption_present: bool
    nlikes: int
    ndislikes: int
    raw_impr_rank: int
    age_days: int
    nmemes_sent: int
    invited_count: int
    src_signal: float | None
    median_signal: float | None


@dataclass(frozen=True, slots=True)
class ChannelParams:
    language_code: str
    age_threshold: int
    impr_penalty: float


CHANNEL_PARAMS = {
    Channel.TG_CHANNEL_RU.value: ChannelParams("ru", age_threshold=7, impr_penalty=0.8),
    Channel.TG_CHANNEL_EN.value: ChannelParams("en", age_threshold=90, impr_penalty=0.5),
}

TECH_REGEX = (
    r"\y(programmers?|programming|developers?|coding|coders?"
    r"|software (engineers?|developers?|development|updates?|librar(y|ies))"
    r"|debug(ging|ger)?|github|stack ?overflow|linux|ubuntu|python|javascript|typescript"
    r"|compilers?|devops|front-?end|back-?end|chatgpt|openai|gpt-?[0-9]o?|llms?"
    r"|AI(?![- ](generated|created|enhanced|rendered))|artificial intelligence"
    r"|machine learning|neural networks?|sudo|git (commit|push|pull|merge)|sql|databases?"
    r"|API|source code|sysadmin|tech support|IT department|computer science)\y"
)

SCORE_VERSION = {"v2": 2, "v4q": 9, "v4qf": 11, "v2t": 12}

LIVE: dict[str, Score] = {Channel.TG_CHANNEL_RU.value: "v4q", Channel.TG_CHANNEL_EN.value: "v2"}
AB_ARMS: dict[str, tuple[Score, Score]] = {
    "tgchannelru": ("v4q", "v4qf"),
    "tgchannelen": ("v2", "v2t"),
}
SRC_PROVEN_BASE: Score = "v4q"
SRC_PROVEN_DEPTH = 1000
AB_SINCE = {"tgchannelru": datetime(2026, 12, 13), "tgchannelen": datetime(2026, 12, 31)}


def _src_quality(row: PoolRow, no_history: float) -> float:
    signal, median = row["src_signal"], row["median_signal"]
    if signal is None or not median:
        return no_history
    return max(0.5, min(2.0, signal / median))


def factors(
    row: PoolRow, channel: str, name: Score, src_proven_pct: float | None
) -> dict[str, float]:
    """The named multipliers of score ``name``, in the order they are multiplied."""
    params = CHANNEL_PARAMS[channel]
    quirk_fix = name in ("v4q", "v4qf")
    impr_key, src_key = (
        ("impr_factor_q", "src_quality_q") if quirk_fix else ("impr_factor", "src_quality_mult")
    )
    penalty = params.impr_penalty if quirk_fix else 0.0
    likes, reactions = row["nlikes"], row["nlikes"] + row["ndislikes"]
    found = {
        "lr_factor": (likes + 1.0) / (reactions + 1),
        impr_key: 1.0 if row["raw_impr_rank"] <= 1 else penalty,
        "age_factor": 1.0 if row["age_days"] < params.age_threshold else 0.8,
        "caption_factor": 0.8 if row["caption_present"] else 1.0,
        "sent_factor": 1.0 if row["nmemes_sent"] <= 1 else reactions / row["nmemes_sent"],
        src_key: _src_quality(row, no_history=1.0 if quirk_fix else 0.5),
        "invited_boost": 1.0 + min(row["invited_count"], 10) * 0.1,
    }
    if quirk_fix:
        found["like_volume_factor"] = math.log(likes + 1.0)
    if name == "v4qf":
        found["src_proven_mult"] = 1.0 if src_proven_pct is None else (0.5 + src_proven_pct) ** 2
    return found


def score(row: PoolRow, channel: str, name: Score, src_proven_pct: float | None) -> float:
    return math.prod(factors(row, channel, name, src_proven_pct).values())
