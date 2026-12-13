"""Cooperative budget orchestration for Round 4 fixtures, never serving code.

The coordinator controls admission and discards late stage results. It does not
interrupt synchronous callbacks, cancel remote work, or govern hidden stage I/O.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from time import monotonic
from typing import TypeVar

from evaluation.round4_verification_fixture import ClaimFixture, EvidenceVerification, VerificationVerdict

from evaluation.round4_pipeline_fixture import (
    FixtureEvidence,
    FixtureRequest,
    LegacyPlan,
    PipelineOutcome,
    PipelinePlan,
    RetrievalPlan,
)

_T = TypeVar("_T")


class FallbackPolicy(StrEnum):
    ABSTAIN = "abstain"
    D_TO_B_ON_INSUFFICIENCY = "d_to_b_on_insufficiency"


class BudgetStop(StrEnum):
    CANCELLED = "cancelled"
    DEADLINE = "deadline_exhausted"
    RETRIEVAL_CALLS = "retrieval_calls_exhausted"
    RETRIEVAL_TIME = "retrieval_time_exhausted"
    PROVIDER_CALLS = "provider_calls_exhausted"
    RETRIES = "provider_retries_exhausted"
    PROVIDER_FAILURE = "provider_failed"


class FixtureProviderError(RuntimeError):
    """An expected terminal fake-provider failure without a public exception payload."""


class RetryableProviderError(FixtureProviderError):
    """The injected generator explicitly classifies its failure as safe to retry."""


@dataclass(frozen=True)
class QueryBudget:
    deadline_s: float = 2.0
    retrieval_budget_s: float = 1.0
    max_retrieval_calls: int = 2
    max_retries: int = 0
    max_provider_calls: int = 1
    fallback: FallbackPolicy = FallbackPolicy.ABSTAIN

    def __post_init__(self) -> None:
        if not math.isfinite(self.deadline_s) or self.deadline_s <= 0:
            raise ValueError("deadline_s must be positive and finite")
        if not math.isfinite(self.retrieval_budget_s) or self.retrieval_budget_s < 0:
            raise ValueError("retrieval_budget_s must be nonnegative and finite")
        for name in ("max_retrieval_calls", "max_retries", "max_provider_calls"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        if not isinstance(self.fallback, FallbackPolicy):
            raise ValueError("fallback must be a FallbackPolicy")


@dataclass(frozen=True)
class ModuleTiming:
    name: str
    pipeline_id: str
    elapsed_ms: float


@dataclass(frozen=True)
class BudgetedOutcome:
    pipeline: PipelineOutcome
    stop: BudgetStop | None
    retrieval_calls: int
    provider_calls: int
    retries: int
    fallback_taken: bool
    elapsed_ms: float
    timings: tuple[ModuleTiming, ...]


class _Stopped(Exception):
    def __init__(self, reason: BudgetStop):
        super().__init__(reason.value)
        self.reason = reason


def _not_cancelled() -> bool:
    return False


class _Execution:
    def __init__(
        self, budget: QueryBudget, clock: Callable[[], float], cancelled: Callable[[], bool]
    ) -> None:
        self.budget = budget
        self.clock = clock
        self.cancelled = cancelled
        self.start = clock()
        self.deadline = self.start + budget.deadline_s
        self.retrieval_calls = self.provider_calls = self.retries = 0
        self.retrieval_s = 0.0
        self.fallback_taken = False
        self.timings: list[ModuleTiming] = []

    def checkpoint(self) -> None:
        if self.cancelled():
            raise _Stopped(BudgetStop.CANCELLED)
        if self.clock() >= self.deadline:
            raise _Stopped(BudgetStop.DEADLINE)

    def call(self, name: str, route: str, invoke: Callable[[], _T]) -> _T:
        self.checkpoint()
        started = self.clock()
        try:
            result = invoke()
        finally:
            self.timings.append(ModuleTiming(name, route, (self.clock() - started) * 1000))
        self.checkpoint()
        return result

    def retrieve(
        self, plan: RetrievalPlan, request: FixtureRequest, fallback: bool
    ) -> tuple[FixtureEvidence, ...]:
        self.checkpoint()
        if self.retrieval_calls >= self.budget.max_retrieval_calls:
            raise _Stopped(BudgetStop.RETRIEVAL_CALLS)
        if self.retrieval_s >= self.budget.retrieval_budget_s:
            raise _Stopped(BudgetStop.RETRIEVAL_TIME)

        def invoke() -> tuple[FixtureEvidence, ...]:
            self.retrieval_calls += 1
            if fallback:
                self.fallback_taken = True
            started = self.clock()
            try:
                return plan.retriever(request)
            finally:
                self.retrieval_s += self.clock() - started

        result = self.call("retrieval", plan.pipeline_id, invoke)
        if self.retrieval_s > self.budget.retrieval_budget_s:
            raise _Stopped(BudgetStop.RETRIEVAL_TIME)
        return result

    def provider(
        self, route: str, invoke: Callable[[], _T], *, permit_retry: bool
    ) -> _T:
        retry = False
        while True:
            self.checkpoint()
            if retry and (not permit_retry or self.retries >= self.budget.max_retries):
                raise _Stopped(BudgetStop.RETRIES)
            if self.provider_calls >= self.budget.max_provider_calls:
                raise _Stopped(BudgetStop.PROVIDER_CALLS)

            def attempt() -> _T:
                self.provider_calls += 1
                if retry:
                    self.retries += 1
                return invoke()

            try:
                return self.call("provider", route, attempt)
            except RetryableProviderError:
                # Cancellation/deadline after a failed stage takes precedence over retry.
                self.checkpoint()
                retry = True
            except FixtureProviderError:
                self.checkpoint()
                raise _Stopped(BudgetStop.PROVIDER_FAILURE) from None

    def wrap(self, plan: PipelinePlan) -> PipelinePlan:
        if isinstance(plan, LegacyPlan):
            return replace(
                plan,
                callback=lambda request: self.provider(
                    "A", lambda: plan.callback(request), permit_retry=False
                ),
            )
        return self.wrap_retrieval(plan) if isinstance(plan, RetrievalPlan) else plan

    def wrap_retrieval(self, plan: RetrievalPlan, *, is_fallback: bool = False) -> RetrievalPlan:
        route = plan.pipeline_id
        fallback_plan = plan.on_insufficient
        fallback = None
        if (
            not is_fallback
            and self.budget.fallback is FallbackPolicy.D_TO_B_ON_INSUFFICIENCY
            and route == "D"
            and isinstance(fallback_plan, RetrievalPlan)
            and fallback_plan.pipeline_id == "B"
        ):
            fallback = self.wrap_retrieval(fallback_plan, is_fallback=True)
        shared = plan.shared_verifier

        def verify_shared(
            claims: tuple[ClaimFixture, ...] | None, *, evidence: EvidenceVerification,
        ) -> VerificationVerdict:
            assert shared is not None
            return self.call("verifier", route, lambda: shared(claims, evidence=evidence))

        return replace(
            plan,
            retriever=lambda request: self.retrieve(plan, request, is_fallback),
            reranker=lambda request, evidence: self.call(
                "reranker", route, lambda: plan.reranker(request, evidence)
            ),
            context_builder=lambda evidence: self.call(
                "context", route, lambda: plan.context_builder(evidence)
            ),
            enough=lambda evidence: self.call("sufficiency", route, lambda: plan.enough(evidence)),
            generator=lambda request, context, evidence: self.provider(
                route, lambda: plan.generator(request, context, evidence), permit_retry=True
            ),
            verifier=lambda draft, ids: self.call("verifier", route, lambda: plan.verifier(draft, ids)),
            on_insufficient=fallback,
            shared_verifier=verify_shared if shared is not None else None,
        )


def run_budgeted(
    plan: PipelinePlan,
    request: FixtureRequest,
    budget: QueryBudget,
    *,
    cancelled: Callable[[], bool] = _not_cancelled,
    clock: Callable[[], float] = monotonic,
) -> BudgetedOutcome:
    """Run an existing plan through query-scoped module admission and timing.

    Limits and cancellation are evaluated before and immediately after module
    calls. A hanging synchronous fixture cannot be stopped here. Only explicitly
    retry-safe generator failures are retried, not programming/configuration errors.
    """
    run = _Execution(budget, clock, cancelled)
    stop = None
    try:
        run.checkpoint()
        result = run.wrap(plan).run(request)
        run.checkpoint()
    except _Stopped as exc:
        stop = exc.reason
        result = PipelineOutcome("G", stop.value)
    return BudgetedOutcome(
        result, stop, run.retrieval_calls, run.provider_calls, run.retries,
        run.fallback_taken, (clock() - run.start) * 1000, tuple(run.timings),
    )
