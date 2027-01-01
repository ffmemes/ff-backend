import asyncio
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import groupby
from time import perf_counter
from typing import Unpack

from src.feed_turn.planner import (
    BlendPlan,
    EngineFallback,
    EngineOptions,
    SingleEnginePlan,
    low_sent_quota,
    plan_candidate_selection_for_user,
)
from src.observability.sentry import sentry_log_extra
from src.recommendations.blender import blend, space_by_source
from src.recommendations.candidates import CandidatesRetriever
from src.redis import QueuedMeme

logger = logging.getLogger(__name__)

SPACING_OVERFETCH = 3
GUARDED_POSITIONS = range(2, 11)


@dataclass(frozen=True, slots=True)
class RecommendationBatchRequest:
    user_id: int
    limit: int
    nmemes_sent: int
    nsessions: int = 0
    cold_start_account_too_old: bool = False
    user_type: str | None = None
    queue: Sequence[QueuedMeme] = ()
    random_seed: int | None = None


@dataclass(slots=True)
class RecommendationBatchDiagnostics:
    request: RecommendationBatchRequest
    batch_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    maturity_stage: str | None = None
    cold_start_candidate_guardrails_applied: bool = False
    selected_count: int = 0
    enqueued_count: int = 0
    duration_ms: int = 0
    engine_runs: list[tuple[str, int | str]] = field(default_factory=list)
    low_sent_count: int = 0
    fallback_used: str | None = None
    last_resort_used: bool = False
    outcome: str = "success"
    error_type: str | None = None

    @property
    def engine_error_count(self) -> int:
        return sum(isinstance(count_or_error, str) for _, count_or_error in self.engine_runs)


@dataclass(frozen=True, slots=True)
class RecommendationBatchResult:
    selected: list[QueuedMeme]
    diagnostics: RecommendationBatchDiagnostics


def record_recommendation_batch_diagnostics(diagnostics: RecommendationBatchDiagnostics) -> None:
    request = diagnostics.request
    fields = {
        "batch_id": diagnostics.batch_id,
        "maturity_stage": diagnostics.maturity_stage,
        "user_type": request.user_type,
        "limit": request.limit,
        "nmemes_sent": request.nmemes_sent,
        "nsessions": request.nsessions,
        "cold_start_account_too_old": request.cold_start_account_too_old,
        "cold_start_candidate_guardrails_applied": (
            diagnostics.cold_start_candidate_guardrails_applied
        ),
        "queue_len_before": len(request.queue),
        "selected_count": diagnostics.selected_count,
        "enqueued_count": diagnostics.enqueued_count,
        "duration_ms": diagnostics.duration_ms,
        "engine_count": len(diagnostics.engine_runs),
        "engine_error_count": diagnostics.engine_error_count,
        "engine_empty_count": sum(count == 0 for _, count in diagnostics.engine_runs),
        "low_sent_count": diagnostics.low_sent_count,
        "fallback_used": diagnostics.fallback_used,
        "last_resort_used": diagnostics.last_resort_used,
        "outcome": diagnostics.outcome,
        "error_type": diagnostics.error_type,
    }
    healthy = diagnostics.outcome == "success" and not diagnostics.engine_error_count
    logger.log(
        logging.INFO if healthy else logging.WARNING,
        "recommendation batch diagnostics",
        extra=sentry_log_extra({"recommendation_batch": fields}),
    )


async def build_batch(
    request: RecommendationBatchRequest, retriever: CandidatesRetriever | None = None
) -> RecommendationBatchResult:
    """Pick the next memes of one user's feed.

    The caller puts them in the queue and records the diagnostics.
    """
    diagnostics = RecommendationBatchDiagnostics(request)
    builder = _BatchBuilder(request, retriever or CandidatesRetriever(), diagnostics)
    started_at = perf_counter()
    try:
        selected = await builder.select()
    except Exception as error:
        diagnostics.duration_ms = int((perf_counter() - started_at) * 1000)
        diagnostics.outcome = "failure"
        diagnostics.error_type = type(error).__name__
        record_recommendation_batch_diagnostics(diagnostics)
        raise
    selected = space_by_source(selected, _sources(request.queue), request.limit)
    diagnostics.duration_ms = int((perf_counter() - started_at) * 1000)
    diagnostics.selected_count = len(selected)
    return RecommendationBatchResult(selected, diagnostics)


@dataclass(frozen=True, slots=True)
class _BatchBuilder:
    request: RecommendationBatchRequest
    retriever: CandidatesRetriever
    diagnostics: RecommendationBatchDiagnostics

    async def select(self) -> list[QueuedMeme]:
        limit, queue = self.request.limit, self.request.queue
        quota = low_sent_quota(limit, self.request.user_type)
        if not quota:
            return await self._select_by_plan(limit, queue)

        selected = await self._fetch_spaced("low_sent_pool", quota, queue)
        self.diagnostics.low_sent_count = len(selected)
        if len(selected) < limit:
            selected += await self._select_by_plan(limit - len(selected), [*queue, *selected])
        if not selected:
            selected = await self._fetch_spaced("last_resort", limit, queue)
            self.diagnostics.last_resort_used = bool(selected)
        return selected

    async def _select_by_plan(self, limit: int, ahead: Sequence[QueuedMeme]) -> list[QueuedMeme]:
        plan = plan_candidate_selection_for_user(
            self.request.nmemes_sent,
            self.request.nsessions,
            self.request.cold_start_account_too_old,
        )
        self.diagnostics.maturity_stage = plan.maturity_stage
        if isinstance(plan, BlendPlan):
            selected = await self._select_blend(plan, limit, ahead)
        else:
            selected = await self._select_cold_start(plan, limit, ahead)
        return selected or await self._select_fallback(plan.fallback_engines, limit, ahead)

    async def _select_blend(
        self, plan: BlendPlan, limit: int, ahead: Sequence[QueuedMeme]
    ) -> list[QueuedMeme]:
        weights = plan.blend_weights
        overfetch = limit * SPACING_OVERFETCH
        results = await asyncio.gather(
            *(self._fetch(engine, overfetch, ahead) for engine in weights), return_exceptions=True
        )
        candidates: dict[str, list[QueuedMeme]] = {engine: [] for engine in weights}
        for engine, result in zip(weights, results, strict=True):
            if isinstance(result, BaseException):
                logger.warning(
                    "recommendation engine %s failed for user %d",
                    engine,
                    self.request.user_id,
                    exc_info=result,
                )
            else:
                candidates[engine] = result
        blended = blend(candidates, weights, plan.fixed_pos, overfetch, self.request.random_seed)
        return space_by_source(blended, _sources(ahead), limit)

    async def _select_cold_start(
        self, plan: SingleEnginePlan, limit: int, ahead: Sequence[QueuedMeme]
    ) -> list[QueuedMeme]:
        """Weak sources are left out of memes 2 to 10 of a new user."""
        first = self.request.nmemes_sent + len(ahead) + 1
        guards = [position in GUARDED_POSITIONS for position in range(first, first + limit)]
        self.diagnostics.cold_start_candidate_guardrails_applied = any(guards)
        selected: list[QueuedMeme] = []
        for guarded, positions in groupby(guards):
            size = len(list(positions))
            kwargs: EngineOptions = {"candidate_guardrails_enabled": True} if guarded else {}
            candidates = await self._fetch_spaced(
                plan.primary_engine, size, [*ahead, *selected], **kwargs
            )
            selected += candidates
            if guarded and len(candidates) < size:
                return selected + await self._select_fallback(
                    plan.fallback_engines, limit - len(selected), [*ahead, *selected]
                )
        return selected

    async def _select_fallback(
        self, fallbacks: tuple[EngineFallback, ...], limit: int, ahead: Sequence[QueuedMeme]
    ) -> list[QueuedMeme]:
        for fallback in fallbacks:
            candidates = await self._fetch_spaced(fallback.engine, limit, ahead, **fallback.kwargs)
            if candidates:
                self.diagnostics.fallback_used = fallback.engine
                return candidates
        return []

    async def _fetch_spaced(
        self, engine: str, limit: int, ahead: Sequence[QueuedMeme], **kwargs: Unpack[EngineOptions]
    ) -> list[QueuedMeme]:
        candidates = await self._fetch(engine, limit * SPACING_OVERFETCH, ahead, **kwargs)
        return space_by_source(candidates, _sources(ahead), limit)

    async def _fetch(
        self, engine: str, limit: int, ahead: Sequence[QueuedMeme], **kwargs: Unpack[EngineOptions]
    ) -> list[QueuedMeme]:
        exclude_ids = [meme["id"] for meme in ahead]
        try:
            candidates = await self.retriever.get_candidates(
                engine, self.request.user_id, limit, exclude_mem_ids=exclude_ids, **kwargs
            )
        except Exception as error:
            self.diagnostics.engine_runs.append((engine, type(error).__name__))
            raise
        self.diagnostics.engine_runs.append((engine, len(candidates)))
        return candidates


def _sources(memes: Sequence[QueuedMeme]) -> list[int | None]:
    return [meme.get("meme_source_id") for meme in memes]
