from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from src.feed_turn.planner import (
    CandidateSelectionPlan,
    low_sent_quota,
    plan_candidate_selection_for_user,
)
from src.observability.sentry import sentry_log_extra
from src.recommendations.blender import blend, space_by_source
from src.recommendations.candidates import CandidatesRetriever

logger = logging.getLogger(__name__)

# Take this many times more candidates than needed, so spacing has other sources to use.
SPACING_OVERFETCH = 3

Candidate = dict[str, Any]


@dataclass(frozen=True)
class RecommendationBatchRequest:
    user_id: int
    limit: int
    nmemes_sent: int
    nsessions: int = 0
    cold_start_account_too_old: bool = False
    user_type: str | None = None
    # Memes the user will see before this batch, in order.
    queue: Sequence[Mapping[str, Any]] = ()
    random_seed: int | None = None


@dataclass(frozen=True)
class EngineRun:
    engine: str
    candidate_count: int
    error_type: str | None = None


@dataclass
class RecommendationBatchDiagnostics:
    request: RecommendationBatchRequest
    batch_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    cold_start_candidate_guardrails_applied: bool = False
    maturity_stage: str | None = None
    duration_ms: int = 0
    selected_count: int = 0
    enqueued_count: int = 0
    low_sent_count: int = 0
    fallback_used: str | None = None
    last_resort_used: bool = False
    outcome: str = "success"
    error_type: str | None = None
    engine_runs: list[EngineRun] = field(default_factory=list)

    @property
    def engine_error_count(self) -> int:
        return sum(1 for run in self.engine_runs if run.error_type)

    def compact(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "maturity_stage": self.maturity_stage,
            "user_type": self.request.user_type,
            "limit": self.request.limit,
            "nmemes_sent": self.request.nmemes_sent,
            "nsessions": self.request.nsessions,
            "cold_start_account_too_old": self.request.cold_start_account_too_old,
            "cold_start_candidate_guardrails_applied": (
                self.cold_start_candidate_guardrails_applied
            ),
            "queue_len_before": len(self.request.queue),
            "selected_count": self.selected_count,
            "enqueued_count": self.enqueued_count,
            "duration_ms": self.duration_ms,
            "engine_count": len(self.engine_runs),
            "engine_error_count": self.engine_error_count,
            "engine_empty_count": sum(
                1 for run in self.engine_runs if not run.error_type and not run.candidate_count
            ),
            "low_sent_count": self.low_sent_count,
            "fallback_used": self.fallback_used,
            "last_resort_used": self.last_resort_used,
            "outcome": self.outcome,
            "error_type": self.error_type,
        }


@dataclass(frozen=True)
class RecommendationBatchResult:
    selected: list[Candidate]
    diagnostics: RecommendationBatchDiagnostics


def record_recommendation_batch_diagnostics(diagnostics: RecommendationBatchDiagnostics) -> None:
    extra = sentry_log_extra({"recommendation_batch": diagnostics.compact()})
    level = (
        logging.WARNING
        if diagnostics.outcome != "success" or diagnostics.engine_error_count
        else logging.INFO
    )
    logger.log(level, "recommendation batch diagnostics", extra=extra)


async def build_batch(
    request: RecommendationBatchRequest, retriever: CandidatesRetriever | None = None
) -> RecommendationBatchResult:
    """Pick the next memes of one user's feed.

    No meme of the queue comes back, and a source returns only after SOURCE_GAP others,
    counting the queue. A blended engine that fails is skipped; other failures are logged
    and raised. The caller puts the memes in the queue and records the diagnostics.
    """
    diagnostics = RecommendationBatchDiagnostics(request)
    started_at = perf_counter()
    try:
        selected = await _BatchBuilder(
            request, retriever or CandidatesRetriever(), diagnostics
        ).select()
    except Exception as error:
        diagnostics.duration_ms = _elapsed_ms(started_at)
        diagnostics.outcome = "failure"
        diagnostics.error_type = type(error).__name__
        record_recommendation_batch_diagnostics(diagnostics)
        raise
    # The parts are spaced one by one; together they may have more sources to choose from.
    selected = space_by_source(selected, _sources(request.queue), request.limit)
    diagnostics.duration_ms = _elapsed_ms(started_at)
    diagnostics.selected_count = len(selected)
    return RecommendationBatchResult(selected=selected, diagnostics=diagnostics)


@dataclass
class _BatchBuilder:
    request: RecommendationBatchRequest
    retriever: CandidatesRetriever
    diagnostics: RecommendationBatchDiagnostics

    async def select(self) -> list[Candidate]:
        limit = self.request.limit
        if limit <= 0:
            return []

        ahead = list(self.request.queue)
        quota = low_sent_quota(limit, self.request.user_type)
        if quota <= 0:
            return await self._select_by_plan(limit, ahead)

        selected = await self._fetch_spaced("low_sent_pool", quota, ahead)
        self.diagnostics.low_sent_count = len(selected)
        if len(selected) < limit:
            selected += await self._select_by_plan(limit - len(selected), ahead + selected)
        if not selected:
            selected = await self._fetch_spaced("last_resort", limit, ahead)
            self.diagnostics.last_resort_used = bool(selected)
        return selected

    async def _select_by_plan(
        self, limit: int, ahead: Sequence[Mapping[str, Any]]
    ) -> list[Candidate]:
        plan = plan_candidate_selection_for_user(
            self.request.nmemes_sent,
            self.request.nsessions,
            self.request.cold_start_account_too_old,
        )
        self.diagnostics.maturity_stage = plan.maturity_stage
        if plan.primary_engine:
            selected = await self._select_cold_start(plan, limit, ahead)
        else:
            selected = await self._select_blend(plan, limit, ahead)
        return selected or await self._select_fallback(plan, limit, ahead)

    async def _select_blend(
        self, plan: CandidateSelectionPlan, limit: int, ahead: Sequence[Mapping[str, Any]]
    ) -> list[Candidate]:
        weights = dict(plan.blend_weights)
        overfetch = limit * SPACING_OVERFETCH
        results = await asyncio.gather(
            *(self._fetch(engine, overfetch, ahead, swallow_errors=True) for engine in weights)
        )
        blended = blend(
            dict(zip(weights, results)),
            weights,
            dict(plan.fixed_pos),
            overfetch,
            self.request.random_seed,
        )
        return space_by_source(blended, _sources(ahead), limit)

    async def _select_cold_start(
        self, plan: CandidateSelectionPlan, limit: int, ahead: Sequence[Mapping[str, Any]]
    ) -> list[Candidate]:
        selected: list[Candidate] = []
        for segment_limit, guarded in self._cold_start_segments(limit, len(ahead)):
            kwargs = {"candidate_guardrails_enabled": True} if guarded else {}
            candidates = await self._fetch_spaced(
                plan.primary_engine, segment_limit, [*ahead, *selected], **kwargs
            )
            selected += candidates
            if guarded and len(candidates) < segment_limit:
                return selected + await self._select_fallback(
                    plan, limit - len(selected), [*ahead, *selected]
                )
        return selected

    def _cold_start_segments(self, limit: int, nahead: int) -> list[tuple[int, bool]]:
        """Split the batch into (size, guarded): weak sources are left out of memes 2 to 10."""
        first = self.request.nmemes_sent + nahead + 1
        last = first + limit - 1
        guarded_first, guarded_last = max(first, 2), min(last, 10)
        if guarded_first > guarded_last:
            return [(limit, False)]
        self.diagnostics.cold_start_candidate_guardrails_applied = True
        segments = [
            (guarded_first - first, False),
            (guarded_last - guarded_first + 1, True),
            (last - guarded_last, False),
        ]
        return [segment for segment in segments if segment[0] > 0]

    async def _select_fallback(
        self, plan: CandidateSelectionPlan, limit: int, ahead: Sequence[Mapping[str, Any]]
    ) -> list[Candidate]:
        for fallback in plan.fallback_engines:
            candidates = await self._fetch_spaced(fallback.engine, limit, ahead, **fallback.kwargs)
            if candidates:
                self.diagnostics.fallback_used = fallback.engine
                return candidates
        return []

    async def _fetch_spaced(
        self, engine: str, limit: int, ahead: Sequence[Mapping[str, Any]], **kwargs: Any
    ) -> list[Candidate]:
        candidates = await self._fetch(engine, limit * SPACING_OVERFETCH, ahead, **kwargs)
        return space_by_source(candidates, _sources(ahead), limit)

    async def _fetch(
        self,
        engine: str,
        limit: int,
        ahead: Sequence[Mapping[str, Any]],
        *,
        swallow_errors: bool = False,
        **kwargs: Any,
    ) -> list[Candidate]:
        exclude_ids = [meme["id"] for meme in ahead]
        try:
            candidates = await self.retriever.get_candidates(
                engine,
                self.request.user_id,
                limit,
                exclude_mem_ids=exclude_ids,
                **kwargs,
            )
        except Exception as error:
            self.diagnostics.engine_runs.append(EngineRun(engine, 0, type(error).__name__))
            if not swallow_errors:
                raise
            logger.warning(
                "recommendation engine %s failed for user %d",
                engine,
                self.request.user_id,
                exc_info=True,
            )
            return []
        self.diagnostics.engine_runs.append(EngineRun(engine, len(candidates)))
        return candidates


def _elapsed_ms(started_at: float) -> int:
    return int((perf_counter() - started_at) * 1000)


def _sources(memes: Sequence[Mapping[str, Any]]) -> list[int | None]:
    return [meme.get("meme_source_id") for meme in memes]
