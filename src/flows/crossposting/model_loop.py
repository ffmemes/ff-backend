"""Daily channel digest to the owner: forwards per post and the running duel."""

import math
import statistics
from datetime import UTC, datetime, timedelta
from html import escape
from typing import TypedDict

from prefect import flow
from pydantic import TypeAdapter
from sqlalchemy import text
from telegram.constants import ParseMode

from src.config import settings
from src.crossposting.scoring import AB_ARMS, AB_SINCE, SCORE_VERSION
from src.crossposting.service import DUEL_FALLBACK_POLICY as FALLBACK
from src.crossposting.service import Post, fetch_labels
from src.database import fetch_all, fetch_one
from src.flows.hooks import notify_telegram_on_failure
from src.tgbot.bot import bot
from src.tgbot.constants import TELEGRAM_CHANNEL_EN_LINK, TELEGRAM_CHANNEL_RU_LINK

CHANNELS = {"tgchannelru": TELEGRAM_CHANNEL_RU_LINK, "tgchannelen": TELEGRAM_CHANNEL_EN_LINK}
ALGO_DAYS = timedelta(days=30)

_PICKED_QUERY = """
    SELECT DISTINCT ON (dl.picked_meme_id)
           dl.picked_meme_id AS meme_id, dl.decided_at, dl.policy, dl.model_version,
           dl.candidate_pool_size
    FROM crossposting_decision_log dl
    CROSS JOIN LATERAL jsonb_array_elements(dl.candidates) c
    WHERE dl.channel = :channel
      AND dl.decided_at >= :since
      AND (c->>'meme_id')::int = dl.picked_meme_id
    ORDER BY dl.picked_meme_id, dl.decided_at DESC
"""


class Health(TypedDict):
    last_snapshot: datetime | None
    posts_24h: int
    decisions_24h: int
    posts_to_label: int


_HEALTH = TypeAdapter(Health)


class Digest(TypedDict):
    channel: str
    now: datetime
    posts: list[Post]
    health: Health


async def _picked(channel: str, labels: list[Post], since: datetime) -> list[Post]:
    """Labeled posts joined to the decision that picked them (decided <= 1h before posting)."""
    by_meme = {r["meme_id"]: r for r in labels}
    out = []
    for d in await fetch_all(text(_PICKED_QUERY), {"channel": channel, "since": since}):
        lab = by_meme.get(d["meme_id"])
        if lab and timedelta(0) <= lab["posted_at"] - d["decided_at"] <= timedelta(hours=1):
            decision: Post = {
                **lab,
                "policy": d["policy"],
                "model_version": d["model_version"],
                "candidate_pool_size": d["candidate_pool_size"],
            }
            out.append(decision)
    return out


def _diff_se(a: list[float], b: list[float]) -> tuple[float, float]:
    diff = statistics.fmean(a) - statistics.fmean(b)
    return diff, math.sqrt(statistics.variance(a) / len(a) + statistics.variance(b) / len(b))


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


async def _channel_digest(channel: str) -> Digest:
    now = datetime.now(UTC).replace(tzinfo=None)
    since = min(now - ALGO_DAYS, AB_SINCE[channel])
    labels = await fetch_labels(channel, since=since)
    picked = {p["meme_id"]: p for p in await _picked(channel, labels, since=since)}
    return {
        "channel": channel,
        "now": now,
        "posts": [picked.get(r["meme_id"], r) for r in sorted(labels, key=_posted_at)],
        "health": _HEALTH.validate_python(
            await fetch_one(text(_HEALTH_QUERY), {"channel": channel})
        ),
    }


_DUEL_NAMES = {
    "tgchannelru": "дуэль формула / источник",
    "tgchannelen": "дуэль формула / техно",
}


def _posted_at(r: Post) -> datetime:
    return r["posted_at"]


def _algo(p: Post) -> str:
    if p.get("model_version"):
        return f"модель v{p['model_version']}"
    names = {SCORE_VERSION["v4qf"]: "источник", SCORE_VERSION["v2t"]: "техно"}
    return names.get(p.get("score_version"), "формула")


DUEL_HORIZON = 100
DUEL_FIRST_LOOK = 30
DUEL_SHIP_Z = 2.8
DUEL_MIN_GAIN = {"tgchannelru": 0.09, "tgchannelen": 0.12}
DUEL_EN_LOOK = 50
DUEL_BROKEN_N = 20


def duel_status(
    a: list[float],
    b: list[float],
    raw_a: list[int],
    raw_b: list[int],
    channel: str = "tgchannelru",
) -> str:
    """Pre-registered boundary of the duel, see AB_ARMS (a, b: ln(1+f24), oldest first)."""
    n = min(len(a), len(b))
    if n < 2:
        return "рано"
    diff, se = _diff_se(b, a)
    z = diff / se if se else 0.0
    raw_ok = statistics.fmean(raw_b) >= statistics.fmean(raw_a)
    if n >= DUEL_BROKEN_N and z <= -DUEL_SHIP_Z:
        return "СТОП: B сильно хуже, откатить AB_ARMS"
    if n >= DUEL_HORIZON:
        ok = diff >= DUEL_MIN_GAIN[channel] and raw_ok
        return "ФИНИШ: B побеждает, выкатить" if ok else "ФИНИШ: B не лучше, закрыть"
    if channel == "tgchannelen":
        if n >= DUEL_EN_LOOK and _diff_se(b[:DUEL_EN_LOOK], a[:DUEL_EN_LOOK])[0] <= 0:
            return "ГРАНИЦА: B не лучше на 50/50, закрыть"
        return (
            "продолжаем" if n >= DUEL_EN_LOOK else f"рано (взгляд на {DUEL_EN_LOOK}/{DUEL_EN_LOOK})"
        )
    if n >= DUEL_FIRST_LOOK:
        if z >= DUEL_SHIP_Z and raw_ok:
            return "ГРАНИЦА: B побеждает досрочно, выкатить"
        if diff + 1.28 * se < DUEL_MIN_GAIN[channel]:
            return "ГРАНИЦА: B не догонит +0.09, закрыть"
        return "продолжаем"
    return f"рано (первый взгляд на {DUEL_FIRST_LOOK}/{DUEL_FIRST_LOOK})"


def duel_line(channel: str, posts: list[Post], now: datetime | None = None) -> str | None:
    """Per-arm readout of the running duel and its boundary; fallback slots are excluded."""
    if channel not in AB_ARMS:
        return None
    arms = [SCORE_VERSION[a] for a in AB_ARMS[channel]]
    duel = [p for p in posts if p["posted_at"] >= AB_SINCE[channel]]
    by = {
        v: [p for p in duel if p.get("score_version") == v and p.get("policy") != FALLBACK]
        for v in arms
    }
    a, b = ([math.log1p(p["f24"]) for p in by[v]] for v in arms)
    raw_a, raw_b = ([p["f24"] for p in by[v]] for v in arms)
    parts = [
        f"{name} n={len(raw)}" + (f" {statistics.fmean(raw):.1f}" if raw else "")
        for name, raw in zip(AB_ARMS[channel], (raw_a, raw_b))
    ]
    line = "Дуэль: " + " · ".join(parts)
    if min(len(a), len(b)) >= 2:
        diff, se = _diff_se(b, a)
        line += f"; Δln {diff:+.3f}" + (f", z {diff / se:+.1f}" if se else "")
    line += f" → {duel_status(a, b, raw_a, raw_b, channel)}"
    b_posts = sorted(by[arms[1]], key=_posted_at)
    if b_posts and b_posts[-1].get("candidate_pool_size") is not None:
        line += f"\nПул B: {b_posts[-1]['candidate_pool_size']} мемов"
    alarms = []
    week = [p for p in duel if now is None or p["posted_at"] >= now - timedelta(days=7)]
    fb = sum(p.get("policy") == FALLBACK for p in week)
    if fb:
        alarms.append(f"слотов B без пула за 7 дней: {fb}")
    if abs(len(a) - len(b)) > 3:
        alarms.append(f"дисбаланс веток {len(a)}/{len(b)}")
    if alarms:
        line += "\n⚠️ " + "; ".join(alarms)
    return line


def _new_posts(d: Digest) -> list[Post]:
    lo, hi = d["now"] - timedelta(hours=48), d["now"] - timedelta(hours=24)
    return [p for p in d["posts"] if lo <= p["posted_at"] < hi]


def pipeline_problems(d: Digest) -> list[str]:
    """What is broken in one channel's posting or labeling, as digest lines."""
    h, problems = d["health"], []
    snap = h["last_snapshot"]
    if snap is None or d["now"] - snap >= timedelta(hours=2):
        problems.append("снапшоты не обновляются")
    if h["posts_24h"] == 0:
        problems.append("за 24 ч ни одного поста")
    if h["decisions_24h"] < h["posts_24h"]:
        problems.append(f"решений {h['decisions_24h']} на {h['posts_24h']} постов")
    fallbacks = sum(p.get("policy") == FALLBACK for p in _new_posts(d))
    if fallbacks >= 2:
        problems.append(f"ветка B без мемов: {fallbacks} слота за сутки")
    if len(_new_posts(d)) < h["posts_to_label"]:
        problems.append(f"метки {len(_new_posts(d))}/{h['posts_to_label']}")
    return problems


def format_digest(digests: list[Digest]) -> str:
    lines = ["📈 <b>Репосты на пост</b> за первые 24 ч"]
    for d in digests:
        ch, now = d["channel"], d["now"]
        algo = _DUEL_NAMES[ch] if ch in AB_ARMS else "формула"
        lines += ["", f"<b>{'RU' if ch == 'tgchannelru' else 'EN'}</b> · сейчас выбирает {algo}"]
        new = _new_posts(d)
        if new:
            links = " · ".join(
                f'<a href="{escape(CHANNELS[ch])}/{p["telegram_message_id"]}">{p["f24"]}</a>'
                + ("" if _algo(p) == algo else f" ({_algo(p)})")
                for p in new
            )
            lines.append(f"Вчера: {links}")
        by_algo: dict[str, list[int]] = {}
        for p in d["posts"]:
            if p["posted_at"] >= now - ALGO_DAYS:
                by_algo.setdefault(_algo(p), []).append(p["f24"])
        lines.append(
            f"За {ALGO_DAYS.days} дней: "
            + " · ".join(
                f"{a} {statistics.fmean(fs):.1f} (n={len(fs)})" for a, fs in by_algo.items()
            )
        )
        if duel := duel_line(ch, d["posts"], now):
            lines.append(duel)
        if problems := pipeline_problems(d):
            lines.append("⚠️ " + "; ".join(problems))
    return "\n".join(lines)


@flow(
    retries=1, retry_delay_seconds=60, timeout_seconds=300, on_failure=[notify_telegram_on_failure]
)
async def send_channel_digest():
    digests = [await _channel_digest(ch) for ch in CHANNELS]
    text_ = format_digest(digests)
    verdict = any(f"→ {word}:" in text_ for word in ("СТОП", "ФИНИШ", "ГРАНИЦА"))
    broken = any(pipeline_problems(d) for d in digests)
    if not (verdict or broken):
        return
    await bot.send_message(
        chat_id=settings.CHANNEL_DIGEST_CHAT_ID or settings.ADMIN_LOGS_CHAT_ID,
        text=text_,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
