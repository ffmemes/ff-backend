"""Daily channel digest to the owner: forwards per post and the running duel."""

import math
import statistics
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import TypedDict

from prefect import flow
from sqlalchemy import text
from telegram.constants import ParseMode

from src.config import settings
from src.crossposting.constants import Channel
from src.crossposting.scoring import AB_ARMS, AB_SINCE, SCORE_VERSION
from src.crossposting.service import DUEL_FALLBACK_POLICY as FALLBACK
from src.crossposting.service import Post, fetch_labels
from src.database import fetch_all_as
from src.flows.hooks import notify_telegram_on_failure
from src.tgbot.bot import bot
from src.tgbot.constants import TELEGRAM_CHANNEL_EN_LINK, TELEGRAM_CHANNEL_RU_LINK

CHANNELS = {
    Channel.TG_CHANNEL_RU.value: ("RU", TELEGRAM_CHANNEL_RU_LINK, "дуэль формула / источник"),
    Channel.TG_CHANNEL_EN.value: ("EN", TELEGRAM_CHANNEL_EN_LINK, "дуэль формула / техно"),
}
ALGO_DAYS = 30

_HEALTH_QUERY = """
    SELECT
        (SELECT MAX(snapshot_at) FROM crossposting_snapshots
         WHERE channel = :channel AND snapshot_at > NOW() - INTERVAL '3 days') AS last_snapshot,
        (SELECT COUNT(*) FROM crossposting
         WHERE channel = :channel AND created_at > NOW() - INTERVAL '24 hours'
           AND score_version NOT IN (0, 1)) AS posts_24h,
        (SELECT COUNT(*) FROM crossposting_decision_log
         WHERE channel = :channel AND decided_at > NOW() - INTERVAL '24 hours') AS decisions_24h,
        (SELECT COUNT(*) FROM crossposting cp JOIN meme m ON m.id = cp.meme_id
         WHERE cp.channel = :channel AND m.type = 'image' AND cp.score_version NOT IN (0, 1)
           AND cp.created_at BETWEEN NOW() - INTERVAL '48 hours' AND NOW() - INTERVAL '24 hours'
        ) AS posts_to_label
"""


class Health(TypedDict):
    last_snapshot: datetime | None
    posts_24h: int
    decisions_24h: int
    posts_to_label: int


class Digest(Health):
    channel: str
    now: datetime
    posts: list[Post]


async def _channel_digest(channel: str) -> Digest:
    now = datetime.now(UTC).replace(tzinfo=None)
    since = min(now - timedelta(days=ALGO_DAYS), AB_SINCE[channel])
    posts = await fetch_labels(channel, since)
    [health] = await fetch_all_as(text(_HEALTH_QUERY), {"channel": channel}, row=Health)
    return {"channel": channel, "now": now, "posts": posts, **health}


DUEL_HORIZON = 100
DUEL_FIRST_LOOK = 30
DUEL_SHIP_Z = 2.8
DUEL_MIN_GAIN = {"tgchannelru": 0.09, "tgchannelen": 0.12}
DUEL_EN_LOOK = 50
DUEL_BROKEN_N = 20
DUEL_MAX_IMBALANCE = 3


def duel_gain(raw_a: list[int], raw_b: list[int]) -> tuple[float, float]:
    """Mean ln(1+f24) of B minus A, and its standard error."""
    a, b = ([math.log1p(f24) for f24 in raw] for raw in (raw_a, raw_b))
    gain = statistics.fmean(b) - statistics.fmean(a)
    return gain, math.sqrt(statistics.variance(b) / len(b) + statistics.variance(a) / len(a))


def duel_status(raw_a: list[int], raw_b: list[int], channel: str) -> str:
    """Pre-registered boundary of the duel, see AB_ARMS (f24 per post, oldest first)."""
    n = min(len(raw_a), len(raw_b))
    if n <= 1:
        return "рано"
    gain, se = duel_gain(raw_a, raw_b)
    z = gain / se if se else 0.0
    raw_ok = statistics.fmean(raw_b) >= statistics.fmean(raw_a)
    if n >= DUEL_BROKEN_N and z <= -DUEL_SHIP_Z:
        return "СТОП: B сильно хуже, откатить AB_ARMS"
    if n >= DUEL_HORIZON:
        ok = gain >= DUEL_MIN_GAIN[channel] and raw_ok
        return "ФИНИШ: B побеждает, выкатить" if ok else "ФИНИШ: B не лучше, закрыть"
    look, first = DUEL_FIRST_LOOK, "первый "
    if channel == "tgchannelen":
        look, first = DUEL_EN_LOOK, ""
    if n < look:
        return f"рано ({first}взгляд на {look}/{look})"
    if look == DUEL_EN_LOOK:
        lost = duel_gain(raw_a[:look], raw_b[:look])[0] <= 0
        return "ГРАНИЦА: B не лучше на 50/50, закрыть" if lost else "продолжаем"
    if z >= DUEL_SHIP_Z and raw_ok:
        return "ГРАНИЦА: B побеждает досрочно, выкатить"
    lost = gain + 1.28 * se < DUEL_MIN_GAIN[channel]
    return "ГРАНИЦА: B не догонит +0.09, закрыть" if lost else "продолжаем"


def duel_line(channel: str, posts: list[Post], now: datetime | None = None) -> str | None:
    """Per-arm readout of the running duel and its boundary; fallback slots are excluded."""
    if channel not in AB_ARMS:
        return None
    duel = [p for p in posts if p["posted_at"] >= AB_SINCE[channel]]
    fallbacks = [p for p in duel if p["policy"] == FALLBACK]
    arm_posts = [
        [p for p in duel if p["score_version"] == SCORE_VERSION[arm] and p["policy"] != FALLBACK]
        for arm in AB_ARMS[channel]
    ]
    raw_a, raw_b = ([p["f24"] for p in arm] for arm in arm_posts)
    line = "Дуэль: " + " · ".join(
        f"{name} n={len(raw)}" + (f" {statistics.fmean(raw):.1f}" if raw else "")
        for name, raw in zip(AB_ARMS[channel], (raw_a, raw_b), strict=True)
    )
    if min(len(raw_a), len(raw_b)) > 1:
        gain, se = duel_gain(raw_a, raw_b)
        line += f"; Δln {gain:+.3f}" + (f", z {gain / se:+.1f}" if se else "")
    line += f" → {duel_status(raw_a, raw_b, channel)}"
    if arm_posts[1] and arm_posts[1][-1]["candidate_pool_size"] is not None:
        line += f"\nПул B: {arm_posts[1][-1]['candidate_pool_size']} мемов"
    alarms = []
    week = [p for p in fallbacks if now is None or p["posted_at"] >= now - timedelta(days=7)]
    if week:
        alarms.append(f"слотов B без пула за 7 дней: {len(week)}")
    if abs(len(raw_a) - len(raw_b)) > DUEL_MAX_IMBALANCE:
        alarms.append(f"дисбаланс веток {len(raw_a)}/{len(raw_b)}")
    return line + ("\n⚠️ " + "; ".join(alarms) if alarms else "")


def _new_posts(d: Digest) -> list[Post]:
    day = timedelta(days=1)
    return [p for p in d["posts"] if 2 * day >= d["now"] - p["posted_at"] > day]


def pipeline_problems(d: Digest) -> list[str]:
    """What is broken in one channel's posting or labeling, as digest lines."""
    labeled = len(_new_posts(d))
    fallbacks = sum(p["policy"] == FALLBACK for p in _new_posts(d))
    stale = d["last_snapshot"] is None or d["now"] - d["last_snapshot"] >= timedelta(hours=2)
    checks = (
        (stale, "снапшоты не обновляются"),
        (d["posts_24h"] == 0, "за 24 ч ни одного поста"),
        (
            d["decisions_24h"] < d["posts_24h"],
            f"решений {d['decisions_24h']} на {d['posts_24h']} постов",
        ),
        (fallbacks > 1, f"ветка B без мемов: {fallbacks} слота за сутки"),
        (labeled < d["posts_to_label"], f"метки {labeled}/{d['posts_to_label']}"),
    )
    return [problem for broken, problem in checks if broken]


_ALGO_NAMES = {SCORE_VERSION["v4qf"]: "источник", SCORE_VERSION["v2t"]: "техно"}


def _algo(p: Post) -> str:
    if p["model_version"]:
        return f"модель v{p['model_version']}"
    return _ALGO_NAMES.get(p["score_version"], "формула")


def format_digest(digests: list[Digest]) -> str:
    lines = ["📈 <b>Репосты на пост</b> за первые 24 ч"]
    for d in digests:
        channel = d["channel"]
        title, link, duel_name = CHANNELS[channel]
        algo = duel_name if channel in AB_ARMS else "формула"
        lines += ["", f"<b>{title}</b> · сейчас выбирает {algo}"]
        links = [
            f'<a href="{link}/{p["telegram_message_id"]}">{p["f24"]}</a>'
            + ("" if _algo(p) == algo else f" ({_algo(p)})")
            for p in _new_posts(d)
        ]
        if links:
            lines.append(f"Вчера: {' · '.join(links)}")
        by_algo: dict[str, list[int]] = defaultdict(list)
        for p in d["posts"]:
            if p["posted_at"] >= d["now"] - timedelta(days=ALGO_DAYS):
                by_algo[_algo(p)].append(p["f24"])
        means = [f"{a} {statistics.fmean(fs):.1f} (n={len(fs)})" for a, fs in by_algo.items()]
        lines.append(f"За {ALGO_DAYS} дней: {' · '.join(means)}")
        if duel := duel_line(channel, d["posts"], d["now"]):
            lines.append(duel)
        if problems := pipeline_problems(d):
            lines.append("⚠️ " + "; ".join(problems))
    return "\n".join(lines)


@flow(
    retries=1, retry_delay_seconds=60, timeout_seconds=300, on_failure=[notify_telegram_on_failure]
)
async def send_channel_digest() -> None:
    """Silent while the duel goes on and nothing is broken."""
    digests = [await _channel_digest(channel) for channel in CHANNELS]
    message = format_digest(digests)
    verdict = any(f"→ {word}:" in message for word in ("СТОП", "ФИНИШ", "ГРАНИЦА"))
    if verdict or any(pipeline_problems(d) for d in digests):
        await bot.send_message(
            chat_id=settings.CHANNEL_DIGEST_CHAT_ID or settings.ADMIN_LOGS_CHAT_ID,
            text=message,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
