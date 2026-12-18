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
from typing import Literal, TypeVar

from evaluation.round4_verification_fixture import ClaimFixture, EvidenceVerification, VerificationVerdict

from evaluation.round4_pipeline_fixture import (
    FixtureDraft,
    FixtureEvidence,
    FixtureRequest,
    LegacyPlan,
    FixtureControlSignal,
    FixtureResult,
    FixtureTerminalError,
    FixtureTerminalStatus,
    PipelinePlan,
    RetrievalPlan,
)

_T = TypeVar("_T")
_ProviderResult = TypeVar("_ProviderResult", str, FixtureDraft)
_ProviderRoute = Literal["A", "B", "D"]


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
    TOKENS = "token_budget_exhausted"
    TOKEN_RESERVATION = "token_reservation_exceeded"
    TOKEN_CONTRACT = "invalid_fixture_token_contract"


class FixtureProviderError(RuntimeError):
    """An expected terminal fake-provider failure without a public exception payload."""


class RetryableProviderError(FixtureProviderError):
    """The injected generator explicitly classifies its failure as safe to retry."""


@dataclass(frozen=True)
class FixtureTokens:
    """Estimated test units, not provider token counts or billing."""

    input_tokens: int = 0
    output_tokens: int = 0

    def __post_init__(self) -> None:
        for value in (self.input_tokens, self.output_tokens):
            if type(value) is not int or value < 0:
                raise ValueError("estimated token counts must be nonnegative integers")

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens

    def __add__(self, other: FixtureTokens) -> FixtureTokens:
        return FixtureTokens(
            self.input_tokens + other.input_tokens, self.output_tokens + other.output_tokens
        )

    def fits(self, reservation: FixtureTokens) -> bool:
        return (self.input_tokens <= reservation.input_tokens
                and self.output_tokens <= reservation.output_tokens)


@dataclass(frozen=True)
class FixtureProviderInput:
    pipeline_id: _ProviderRoute
    request: FixtureRequest
    context: str | None = None
    evidence: tuple[FixtureEvidence, ...] = ()


@dataclass(frozen=True)
class FixtureTokenContract:
    """Pure, synchronous fake-stage estimates.

    Reserve upper bounds before each attempt. Measure the same units from a returned
    fixture result. If there is no measured result, the attempt is charged its quote.
    The functions must not themselves call retrievers/providers or publish text.
    """

    reserve: Callable[[FixtureProviderInput], FixtureTokens]
    usage: Callable[[FixtureProviderInput, str | FixtureDraft], FixtureTokens]


@dataclass(frozen=True)
class FixtureTokenReport:
    max_tokens: int | None
    reserved: FixtureTokens  # aggregate of admitted quotes; rejected attempts are excluded
    charged: FixtureTokens  # completed usage, plus quotes for unmeasured attempts
    charged_without_measurement: int


@dataclass(frozen=True)
class QueryBudget:
    deadline_s: float = 2.0
    retrieval_budget_s: float = 1.0
    max_retrieval_calls: int = 2
    max_retries: int = 0
    max_provider_calls: int = 1
    fallback: FallbackPolicy = FallbackPolicy.ABSTAIN
    max_tokens: int | None = None

    def __post_init__(self) -> None:
        if not math.isfinite(self.deadline_s) or self.deadline_s <= 0:
            raise ValueError("deadline_s must be positive and finite")
        if not math.isfinite(self.retrieval_budget_s) or self.retrieval_budget_s < 0:
            raise ValueError("retrieval_budget_s must be nonnegative and finite")
        for name in ("max_retrieval_calls", "max_retries", "max_provider_calls"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        if self.max_tokens is not None and (type(self.max_tokens) is not int or self.max_tokens < 0):
            raise ValueError("max_tokens must be a nonnegative integer or None")
        if not isinstance(self.fallback, FallbackPolicy):
            raise ValueError("fallback must be a FallbackPolicy")


@dataclass(frozen=True)
class ModuleTiming:
    name: str
    pipeline_id: str
    elapsed_ms: float


@dataclass(frozen=True)
class BudgetedOutcome:
    pipeline: FixtureResult
    stop: BudgetStop | None
    retrieval_calls: int
    provider_calls: int
    retries: int
    fallback_taken: bool
    elapsed_ms: float
    timings: tuple[ModuleTiming, ...]
    tokens: FixtureTokenReport | None = None


class _Stopped(FixtureControlSignal):
    def __init__(self, reason: BudgetStop):
        super().__init__(reason.value)
        self.reason = reason


def _not_cancelled() -> bool:
    return False


class _Execution:
    def __init__(
        self, budget: QueryBudget, clock: Callable[[], float], cancelled: Callable[[], bool],
        token_contract: FixtureTokenContract | None,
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
        self.token_contract = token_contract
        self.tokens_reserved = FixtureTokens()
        self.tokens_charged = FixtureTokens()
        self.tokens_unmeasured = 0

    def token_report(self) -> FixtureTokenReport | None:
        if self.token_contract is None:
            return None
        return FixtureTokenReport(
            self.budget.max_tokens, self.tokens_reserved, self.tokens_charged, self.tokens_unmeasured,
        )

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

    def _estimate_tokens(self, source: Callable[[], FixtureTokens]) -> FixtureTokens:
        try:
            value = source()
        except Exception:
            # An estimator is not a provider. Its failures cannot authorize a
            # new provider attempt or disclose its raw diagnostic.
            self.checkpoint()
            raise _Stopped(BudgetStop.TOKEN_CONTRACT) from None
        self.checkpoint()
        if not isinstance(value, FixtureTokens):
            raise _Stopped(BudgetStop.TOKEN_CONTRACT)
        return value

    def provider(
        self, inputs: FixtureProviderInput, invoke: Callable[[], _ProviderResult], *, permit_retry: bool
    ) -> _ProviderResult:
        retry = False
        contract = self.token_contract
        while True:
            self.checkpoint()
            if retry and (not permit_retry or self.retries >= self.budget.max_retries):
                raise _Stopped(BudgetStop.RETRIES)
            if self.provider_calls >= self.budget.max_provider_calls:
                raise _Stopped(BudgetStop.PROVIDER_CALLS)

            quote = None
            if contract is not None:
                quote = self._estimate_tokens(lambda: contract.reserve(inputs))
                cap = self.budget.max_tokens
                if cap is not None and self.tokens_charged.total + quote.total > cap:
                    raise _Stopped(BudgetStop.TOKENS)

            def attempt() -> _ProviderResult:
                self.provider_calls += 1
                if retry:
                    self.retries += 1
                if quote is None or contract is None:
                    return invoke()

                self.tokens_reserved += quote
                try:
                    result = invoke()
                    self.checkpoint()
                    usage = self._estimate_tokens(lambda: contract.usage(inputs, result))
                except BaseException:
                    # No trustworthy measurement: retain the reservation, including on
                    # retryable provider failure or cooperative cancellation/deadline.
                    self.tokens_charged += quote
                    self.tokens_unmeasured += 1
                    raise
                self.tokens_charged += usage
                if not usage.fits(quote):
                    # Never send an over-reservation result to verifier or publication.
                    raise _Stopped(BudgetStop.TOKEN_RESERVATION)
                return result

            try:
                return self.call("provider", inputs.pipeline_id, attempt)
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
                    FixtureProviderInput("A", request), lambda: plan.callback(request), permit_retry=False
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
                FixtureProviderInput(route, request, context, evidence),
                lambda: plan.generator(request, context, evidence), permit_retry=True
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
    token_contract: FixtureTokenContract | None = None,
) -> BudgetedOutcome:
    """Run an existing plan through query-scoped module admission and timing.

    Limits and cancellation are evaluated before and immediately after module
    calls. A hanging synchronous fixture cannot be stopped here. Only explicitly
    retry-safe generator failures are retried, not programming/configuration errors.
    A capped token budget requires an explicit fake-token contract; omitting both
    preserves the existing behavior. All attempts in the query use one ledger.
    """
    if budget.max_tokens is not None and token_contract is None:
        raise ValueError("max_tokens requires a fixture token contract")
    run = _Execution(budget, clock, cancelled, token_contract)
    stop = None
    try:
        run.checkpoint()
        result = run.wrap(plan).run(request)
        if not isinstance(result, FixtureTerminalError) or result.status is not FixtureTerminalStatus.INVALID_SCOPE:
            run.checkpoint()
    except _Stopped as exc:
        stop = exc.reason
        status = (
            FixtureTerminalStatus.CANCELLED if stop is BudgetStop.CANCELLED
            else FixtureTerminalStatus.TIMEOUT if stop in {BudgetStop.DEADLINE, BudgetStop.RETRIEVAL_TIME}
            else FixtureTerminalStatus.EXECUTION_STOPPED
        )
        result = FixtureTerminalError(status)
    return BudgetedOutcome(
        result, stop, run.retrieval_calls, run.provider_calls, run.retries,
        run.fallback_taken, (clock() - run.start) * 1000, tuple(run.timings), run.token_report(),
    )
