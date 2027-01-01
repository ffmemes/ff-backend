import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from itertools import groupby
from time import perf_counter

from src.feed_turn.planner import (
    COLD_START_FALLBACKS,
    Blend,
    ColdStart,
    low_sent_quota,
    plan_feed,
)
from src.observability.sentry import sentry_log_extra
from src.recommendations.blender import blend, space_by_source
from src.recommendations.candidates import fetch_candidates
from src.redis import QueuedMeme

logger = logging.getLogger(__name__)

SPACING_OVERFETCH = 3
GUARDED_POSITIONS = range(2, 11)

type Memes = list[QueuedMeme]
type Fetch = Callable[[str, int, int, Sequence[int]], Awaitable[Memes]]


@dataclass(slots=True)
class Batch:
    """One refill of one user's feed: the request, then what happened to it."""

    user_id: int
    limit: int
    nmemes_sent: int
    nsessions: int = 0
    account_too_old: bool = False
    user_type: str | None = None
    queue: Sequence[QueuedMeme] = ()
    stage: str = "low_sent"
    runs: list[tuple[str, int | str]] = field(default_factory=list)
    fallback: str | None = None

    def log(self, selected_count: int, seconds: float) -> None:
        errors = sum(isinstance(result, str) for _, result in self.runs)
        fields = {
            "maturity_stage": self.stage,
            "user_type": self.user_type,
            "limit": self.limit,
            "nmemes_sent": self.nmemes_sent,
            "queue_len_before": len(self.queue),
            "selected_count": selected_count,
            "duration_ms": int(seconds * 1000),
            "engine_count": len(self.runs),
            "engine_error_count": errors,
            "engine_empty_count": sum(result == 0 for _, result in self.runs),
            "fallback_used": self.fallback,
        }
        logger.log(
            logging.WARNING if errors else logging.INFO,
            "recommendation batch diagnostics",
            extra=sentry_log_extra({"recommendation_batch": fields}),
        )


async def build_batch(batch: Batch, fetch: Fetch = fetch_candidates) -> Memes:
    """Pick the next memes of one user's feed. The caller puts them in the queue."""
    started_at = perf_counter()
    picked: Memes = []
    try:
        picked = await _Builder(batch, fetch).pick()
    finally:
        batch.log(len(picked), perf_counter() - started_at)
    return picked


@dataclass(frozen=True, slots=True)
class _Builder:
    batch: Batch
    fetch: Fetch

    async def pick(self) -> Memes:
        limit, queue = self.batch.limit, self.batch.queue
        quota = low_sent_quota(limit, self.batch.user_type)
        picked = await self._spaced("low_sent_pool", quota, queue) if quota else []
        if len(picked) < limit:
            picked += await self._pick_by_plan(limit - len(picked), [*queue, *picked])
        if quota and not picked:
            picked = await self._spaced("last_resort", limit, queue)
        return space_by_source(picked, queue, limit)

    async def _pick_by_plan(self, limit: int, ahead: Memes) -> Memes:
        batch = self.batch
        plan = plan_feed(batch.nmemes_sent, batch.nsessions, account_too_old=batch.account_too_old)
        batch.stage = plan.stage
        match plan:
            case Blend():
                return await self._blend(plan, limit, ahead)
            case ColdStart():
                return await self._cold_start(plan.engine, limit, ahead)

    async def _blend(self, plan: Blend, limit: int, ahead: Memes) -> Memes:
        overfetch = limit * SPACING_OVERFETCH
        found = await asyncio.gather(
            *(self._fetch(engine, overfetch, ahead) for engine in plan.weights),
            return_exceptions=True,
        )
        candidates: dict[str, Memes] = {}
        for engine, result in zip(plan.weights, found, strict=True):
            if isinstance(result, BaseException):
                logger.warning("recommendation engine %s failed", engine, exc_info=result)
            else:
                candidates[engine] = result
        picked = space_by_source(
            blend(candidates, plan.weights, plan.first, overfetch), ahead, limit
        )
        return picked or await self._first_found(plan.fallbacks, limit, ahead)

    async def _cold_start(self, engine: str, limit: int, ahead: Memes) -> Memes:
        """Weak sources are left out of memes 2 to 10 of a new user."""
        first = self.batch.nmemes_sent + len(ahead) + 1
        guarded = f"{engine}_guarded"
        names = [
            guarded if position in GUARDED_POSITIONS else engine
            for position in range(first, first + limit)
        ]
        picked: Memes = []
        for name, positions in groupby(names):
            size = len(list(positions))
            found = await self._spaced(name, size, [*ahead, *picked])
            picked += found
            if name == guarded and len(found) < size:
                break
        else:
            if picked:
                return picked
        return picked + await self._first_found(
            COLD_START_FALLBACKS, limit - len(picked), [*ahead, *picked]
        )

    async def _first_found(self, engines: Sequence[str], limit: int, ahead: Memes) -> Memes:
        for engine in engines:
            if found := await self._spaced(engine, limit, ahead):
                self.batch.fallback = engine
                return found
        return []

    async def _spaced(self, engine: str, limit: int, ahead: Sequence[QueuedMeme]) -> Memes:
        candidates = await self._fetch(engine, limit * SPACING_OVERFETCH, ahead)
        return space_by_source(candidates, ahead, limit)

    async def _fetch(self, engine: str, limit: int, ahead: Sequence[QueuedMeme]) -> Memes:
        exclude_ids = [meme["id"] for meme in ahead]
        try:
            found = await self.fetch(engine, self.batch.user_id, limit, exclude_ids)
        except Exception as error:
            self.batch.runs.append((engine, type(error).__name__))
            raise
        self.batch.runs.append((engine, len(found)))
        return found
