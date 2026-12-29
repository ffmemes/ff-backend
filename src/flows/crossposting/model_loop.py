"""Channel model loop: nightly ridge refit and the daily digest to the owner.

Posting ranks by the active ``crossposting_model`` row (src/crossposting/service.py).
Nightly: refit the active row's spec (features, alpha) on every labeled decision (post older
than 36h, zf_24h from snapshots) and store it as an inactive version. It is promoted only by
PROMOTION_RULE, at most once per PROMOTE_EVERY; otherwise the active row stays.
"""

import logging
import math
import statistics
from datetime import UTC, datetime, timedelta
from html import escape
from typing import Any

from prefect import flow, get_run_logger
from sqlalchemy import func, insert, select, text, update
from telegram.constants import ParseMode

from src.config import settings
from src.crossposting.model import (
    ALPHA,
    FEATURES,
    Model,
    coefs_hash,
    compare,
    features,
    fit_ridge,
    load_model,
    source_prior,
    spec_hash,
    walk_forward,
)
from src.crossposting.scoring import AB_ARMS, AB_SINCE, SCORE_VERSION
from src.crossposting.service import DUEL_FALLBACK_POLICY as FALLBACK
from src.crossposting.service import fetch_labels, fetch_model_static_inputs
from src.database import (
    crossposting_model,
    execute,
    fetch_all,
    fetch_one,
    run_in_transaction,
)
from src.flows.hooks import notify_telegram_on_failure
from src.tgbot.bot import bot
from src.tgbot.constants import TELEGRAM_CHANNEL_EN_LINK, TELEGRAM_CHANNEL_RU_LINK

logger = logging.getLogger(__name__)

CHANNELS = {"tgchannelru": TELEGRAM_CHANNEL_RU_LINK, "tgchannelen": TELEGRAM_CHANNEL_EN_LINK}
MIN_TRAIN = 150
# Default spec when no usable row is active: the 11 behaviour/source features. Rows with the
# content features (OCR text, description, language, format) are registered by hand.
REFIT_FEATURES = FEATURES[: FEATURES.index("log_text")]
PROMOTE_EVERY = timedelta(days=7)
# Promote the nightly version when, on the same out-of-sample posts, its walk-forward Spearman
# beats the active model (frozen, on posts after its training window) or, with no active
# model, the logged live score: better in >= 2 of 3 time segments and not worse overall.
PROMOTION_RULE = "wins>=2/3 and delta>=0"
# Guardrail: deactivate the active model when its posts' raw ln(1+f24) is below the concurrent
# control arm (score_control_v1) by more than ROLLBACK_SE standard errors over the last
# ROLLBACK_WINDOW; then no promotion for ROLLBACK_WINDOW.
ROLLBACK_WINDOW = timedelta(days=14)
ROLLBACK_MIN_POSTS = 10
ROLLBACK_SE = 2.0
# Digest: mean forwards per post by the algorithm that picked it, over ALGO_DAYS.
ALGO_DAYS = timedelta(days=30)
# Off since 2026-12-28: the digest goes out only when something is broken or the duel has a verdict.
# True sends it daily.
SEND_DAILY_NUMBERS = False

# Latest decision per picked meme (a retried flow can log twice) with its picked candidate.
_PICKED_QUERY = """
    SELECT DISTINCT ON (dl.picked_meme_id)
           dl.picked_meme_id AS meme_id, dl.decided_at, dl.policy, dl.top_n, dl.model_version,
           dl.candidate_pool_size,
           c AS cand
    FROM crossposting_decision_log dl
    CROSS JOIN LATERAL jsonb_array_elements(dl.candidates) c
    WHERE dl.channel = :channel
      AND dl.decided_at >= :since
      AND (c->>'meme_id')::int = dl.picked_meme_id
    ORDER BY dl.picked_meme_id, dl.decided_at DESC
"""


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def _picked(channel: str, labels: list[dict[str, Any]], since: datetime) -> list[dict]:
    """Labeled posts joined to the decision that picked them (decided <= 1h before posting)."""
    by_meme = {r["meme_id"]: r for r in labels}
    out = []
    for d in await fetch_all(text(_PICKED_QUERY), {"channel": channel, "since": since}):
        lab = by_meme.get(d["meme_id"])
        if lab and timedelta(0) <= lab["posted_at"] - d["decided_at"] <= timedelta(hours=1):
            out.append({**d, **lab})
    return out


async def training_rows(channel: str) -> list[dict[str, Any]]:
    """One row per labeled decision: logged bot stats and static inputs (backfilled for rows
    logged before they existed; OCR text length always as it is now) + the source prior as
    known at the decision."""
    labels = await fetch_labels(channel, until=_now() - timedelta(hours=36))
    picked = await _picked(channel, labels, since=datetime(2000, 1, 1))
    static = await fetch_model_static_inputs([p["meme_id"] for p in picked])
    rows = []
    for p in picked:
        c = p["cand"]
        prior_z, prior_n = source_prior(labels, p["source_id"], p["decided_at"])
        x = features(
            {
                "nlikes": c.get("nlikes"),
                "ndislikes": c.get("ndislikes"),
                "nmemes_sent": c.get("nmemes_sent"),
                "age_days": c.get("age_days"),
                "has_caption": c.get("caption_present"),
                **static.get(p["meme_id"], {}),
                # logged inputs win; is_upload is None when they failed to load at decision
                **(
                    {k: c.get(k) for k in ("is_upload", "src_views_pct")}
                    if c.get("is_upload") is not None
                    else {}
                ),
                "src_prior_z": prior_z,
                "src_prior_n": prior_n,
            }
        )
        if x is not None:
            rows.append(
                {"posted_at": p["posted_at"], "x": x, "zf": p["zf"], "score": c.get("final_score")}
            )
    return rows


def should_promote(
    metrics: dict[str, Any], last_activated: datetime | None, now: datetime
) -> tuple[bool, str]:
    if last_activated is not None and now - last_activated < PROMOTE_EVERY:
        return False, "cooldown"
    thirds = metrics.get("thirds")
    if not thirds:
        return False, "too_few_posts"
    if sum(d > 0 for d in thirds) >= 2 and metrics["delta"] >= 0:
        return True, "promoted"
    return False, "not_better"


def _diff_se(a: list[float], b: list[float]) -> tuple[float, float]:
    diff = statistics.fmean(a) - statistics.fmean(b)
    return diff, math.sqrt(statistics.variance(a) / len(a) + statistics.variance(b) / len(b))


def rollback_check(model_lf: list[float], control_lf: list[float]) -> tuple[bool, dict]:
    guard: dict[str, Any] = {"n_model": len(model_lf), "n_control": len(control_lf)}
    if min(len(model_lf), len(control_lf)) < ROLLBACK_MIN_POSTS:
        return False, guard
    diff, se = _diff_se(model_lf, control_lf)
    guard |= {"diff": round(diff, 4), "se": round(se, 4)}
    return diff < -ROLLBACK_SE * se, guard


async def _arms(channel: str, active_row: dict[str, Any], now: datetime) -> dict[str, list]:
    """f24 of the active model's arm and of the control arm since activation (<= 14 days)."""
    since = max(active_row["activated_at"] or active_row["created_at"], now - ROLLBACK_WINDOW)
    labels = await fetch_labels(channel, since=since, until=now - timedelta(hours=27))
    arms: dict[str, list[float]] = {"model": [], "control": []}
    for p in await _picked(channel, labels, since=since):
        if p["policy"] == "score_control_v1":
            arms["control"].append(p["f24"])
        elif p["policy"] == "model_topN_v1" and p["model_version"] == active_row["version"]:
            arms["model"].append(p["f24"])
    return arms


async def _guard(channel: str, active_row: dict[str, Any], now: datetime) -> tuple[bool, dict]:
    arms = await _arms(channel, active_row, now)
    return rollback_check(*([math.log1p(f) for f in arms[k]] for k in ("model", "control")))


async def _recent_rollback(channel: str, now: datetime) -> bool:
    row = await fetch_one(
        text(
            "SELECT 1 FROM crossposting_model WHERE channel = :channel AND created_at >= :since"
            " AND metrics->>'decision' = 'rolled_back' LIMIT 1"
        ),
        {"channel": channel, "since": now - ROLLBACK_WINDOW},
    )
    return row is not None


async def _active_row(channel: str) -> dict[str, Any] | None:
    return await fetch_one(
        text("SELECT * FROM crossposting_model WHERE channel = :channel AND is_active"),
        {"channel": channel},
    )


async def _save_model(
    channel: str, fit: dict, alpha: float, rows: list[dict], metrics: dict, promote: bool
) -> int:
    """Store a new version; when promoted it replaces the active one in the same transaction."""
    m = crossposting_model.c
    version = select(func.coalesce(func.max(m.version), 0) + 1).where(m.channel == channel)

    async def tx(conn):
        if promote:
            await conn.execute(
                update(crossposting_model)
                .where(m.channel == channel, m.is_active)
                .values(is_active=False)
            )
        res = await conn.execute(
            insert(crossposting_model)
            .values(
                channel=channel,
                version=version.scalar_subquery(),
                **fit,
                alpha=alpha,
                train_from=min(r["posted_at"] for r in rows),
                train_to=max(r["posted_at"] for r in rows),
                n_train=len(rows),
                metrics=metrics,
                spec_hash=spec_hash(fit["features"], alpha),
                coefs_hash=coefs_hash(fit),
                is_active=promote,
                activated_at=_now() if promote else None,
            )
            .returning(m.version)
        )
        return res.scalar_one()

    return await run_in_transaction(tx)


async def retrain_channel(channel: str) -> str:
    now = _now()
    active_row = await _active_row(channel)
    active: Model | None = None
    feats, alpha = list(REFIT_FEATURES), ALPHA
    if active_row is not None:
        try:
            active = load_model(active_row)
            feats, alpha = active.features, float(active_row["alpha"])
        except (ValueError, TypeError):
            logger.warning(f"{channel}: active model unusable, refitting the default spec")
    guard: dict[str, Any] = {}
    rolled_back = False
    if active_row is not None:
        rolled_back, guard = await _guard(channel, active_row, now)
        if rolled_back:
            await execute(
                text(
                    "UPDATE crossposting_model SET is_active = false"
                    " WHERE channel = :channel AND is_active"
                ),
                {"channel": channel},
            )
            logger.warning(f"{channel}: model v{active_row['version']} rolled back {guard}")
            active, active_row = None, None
    rows = await training_rows(channel)
    if len(rows) < MIN_TRAIN:
        return f"{channel}: {len(rows)} labeled decisions < {MIN_TRAIN}, no refit"
    fit = fit_ridge([r["x"] for r in rows], [r["zf"] for r in rows], feats, alpha)
    load_model({**fit, "version": 0})  # refuse to store what posting would reject
    test = walk_forward(rows, feats, alpha)
    if active is not None:
        # frozen coefficients are out of sample only after their training window
        test = [{**r, "base": active.predict(r["x"])} for r in test]
        trained_to = active_row["train_to"] or active_row["created_at"]
        test = [r for r in test if r["posted_at"] > trained_to]
        baseline = f"v{active.version}"
    else:
        test = [{**r, "base": r["score"]} for r in test]
        baseline = "score"
    metrics = {**compare(test), "baseline": baseline, "rule": PROMOTION_RULE, "guard": guard}
    last = (active_row["activated_at"] or active_row["created_at"]) if active else None
    promote, metrics["decision"] = should_promote(metrics, last, now)
    if rolled_back:
        promote, metrics["decision"] = False, "rolled_back"
    elif promote and await _recent_rollback(channel, now):
        promote, metrics["decision"] = False, "rollback_cooldown"
    version = await _save_model(channel, fit, alpha, rows, metrics, promote)
    return f"{channel}: v{version} n={len(rows)} {metrics}"


@flow(timeout_seconds=900, on_failure=[notify_telegram_on_failure])
async def retrain_channel_models():
    log = get_run_logger()
    failed = []
    for channel in CHANNELS:
        try:
            log.info(await retrain_channel(channel))
        except Exception:
            log.exception(f"{channel}: refit failed")
            failed.append(channel)
    if failed:
        raise RuntimeError(f"channel model refit failed: {failed}")


# ── Daily digest ──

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
# The active row and the latest nightly version (often the same row).
_MODELS_QUERY = """
    SELECT version, created_at, activated_at, n_train, metrics, is_active
    FROM crossposting_model
    WHERE channel = :channel
      AND (is_active OR version = (SELECT MAX(version) FROM crossposting_model
                                   WHERE channel = :channel))
"""


async def _channel_digest(channel: str) -> dict[str, Any]:
    now = _now()
    since = min(now - ALGO_DAYS, AB_SINCE[channel])
    labels = await fetch_labels(channel, since=since)
    picked = {p["meme_id"]: p for p in await _picked(channel, labels, since=since)}
    return {
        "channel": channel,
        "now": now,
        "posts": [picked.get(r["meme_id"], r) for r in sorted(labels, key=_posted_at)],
        "models": await fetch_all(text(_MODELS_QUERY), {"channel": channel}),
        "health": await fetch_one(text(_HEALTH_QUERY), {"channel": channel}),
    }


_DECISIONS = {
    "promoted": "продвинута",
    "cooldown": "не продвинута: активной меньше 7 дней",
    "too_few_posts": "не продвинута: мало постов для сравнения",
    "not_better": "не продвинута: не лучше",
    "rolled_back": "ОТКАТ: активная модель хуже контроля, ранжирует скор",
    "rollback_cooldown": "не продвинута: откат меньше 14 дней назад",
}


_DUEL_NAMES = {
    "tgchannelru": "дуэль формула / источник",
    "tgchannelen": "дуэль формула / техно",
}


def _posted_at(r: dict[str, Any]) -> datetime:
    return r["posted_at"]


def _algo(p: dict[str, Any]) -> str:
    if p.get("model_version"):
        return f"модель v{p['model_version']}"
    names = {SCORE_VERSION["v4qf"]: "источник", SCORE_VERSION["v2t"]: "техно"}
    return names.get(p.get("score_version"), "формула")


# Duel boundaries (experiments/2026-12-11-crosspost-source-proven-duel.md, pre-registered
# 2026-12-11): weekly looks once both arms have DUEL_FIRST_LOOK labeled posts, hard stop at
# DUEL_HORIZON. Δ = mean ln(1+f24) of B minus A.
# EN (experiments/2026-12-31-crosspost-en-tech-duel.md) has no early ship and one futility
# look, on the first DUEL_EN_LOOK posts of each arm.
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
    """Which pre-registered boundary the duel is at (a, b: ln(1+f24) per post, oldest first)."""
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


def duel_line(channel: str, posts: list[dict[str, Any]], now: datetime | None = None) -> str | None:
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


def _new_posts(d: dict[str, Any]) -> list[dict[str, Any]]:
    lo, hi = d["now"] - timedelta(hours=48), d["now"] - timedelta(hours=24)
    return [p for p in d["posts"] if lo <= p["posted_at"] < hi]


def pipeline_problems(d: dict[str, Any]) -> list[str]:
    """What is broken in one channel's posting or labeling, as digest lines."""
    h, problems = d["health"], []
    snap = h["last_snapshot"]
    if snap is None or d["now"] - snap >= timedelta(hours=2):
        problems.append("снапшоты не обновляются")
    if h["posts_24h"] == 0:
        problems.append("за 24 ч ни одного поста")
    if h["decisions_24h"] < h["posts_24h"]:
        problems.append(f"решений {h['decisions_24h']} на {h['posts_24h']} постов")
    # Both B slots of a day fell back to the formula: the duel is not collecting data.
    fallbacks = sum(p.get("policy") == FALLBACK for p in _new_posts(d))
    if fallbacks >= 2:
        problems.append(f"ветка B без мемов: {fallbacks} слота за сутки")
    if len(_new_posts(d)) < h["posts_to_label"]:
        problems.append(f"метки {len(_new_posts(d))}/{h['posts_to_label']}")
    return problems


def format_digest(digests: list[dict[str, Any]]) -> str:
    lines = ["📈 <b>Репосты на пост</b> за первые 24 ч"]
    for d in digests:
        ch, now = d["channel"], d["now"]
        active = next((m for m in d["models"] if m["is_active"]), None)
        algo = (
            f"модель v{active['version']}"
            if active
            else (_DUEL_NAMES[ch] if ch in AB_ARMS else "формула")
        )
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
        latest = max(d["models"], key=lambda m: m["version"], default=None)
        decision = ((latest or {}).get("metrics") or {}).get("decision")
        if decision in ("promoted", "rolled_back") and now - latest["created_at"] < timedelta(
            days=1
        ):
            lines.append(f"Ночью: {_DECISIONS[decision]}")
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
    if not (verdict or broken or SEND_DAILY_NUMBERS):
        return
    await bot.send_message(
        chat_id=settings.CHANNEL_DIGEST_CHAT_ID or settings.ADMIN_LOGS_CHAT_ID,
        text=text_,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
