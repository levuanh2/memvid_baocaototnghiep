"""Offline tests of the existing composed plans through the budget coordinator."""
from __future__ import annotations

from dataclasses import replace
from threading import Event
from unittest import TestCase

from evaluation.round4_budget import (
    BudgetStop,
    FallbackPolicy,
    FixtureProviderError,
    QueryBudget,
    RetryableProviderError,
    run_budgeted,
)
from evaluation.round4_pipeline_fixture import (
    FixtureEvidence,
    FixtureRequest,
    RetrievalPlan,
    fixture_plans,
)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class BudgetFixtureTests(TestCase):
    def setUp(self) -> None:
        self.plans = fixture_plans(lambda request: f"Legacy: {request.query}")
        self.fast = self.plans["B"]
        self.hierarchy = self.plans["D"]
        assert isinstance(self.fast, RetrievalPlan) and isinstance(self.hierarchy, RetrievalPlan)
        self.request = FixtureRequest("Kế hoạch gồm mấy giai đoạn?", frozenset({"guide"}))
        self.clock = Clock()

    def test_success_reports_module_timing_and_charges_once(self):
        def retrieve(request):
            self.clock.advance(0.125)
            return self.fast.retriever(request)

        def generate(request, context, evidence):
            self.clock.advance(0.25)
            return self.fast.generator(request, context, evidence)

        plan = replace(self.fast, retriever=retrieve, generator=generate)
        report = run_budgeted(plan, self.request, QueryBudget(), clock=self.clock)
        self.assertEqual((report.pipeline.pipeline_id, report.stop), ("B", None))
        self.assertEqual((report.retrieval_calls, report.provider_calls, report.retries), (1, 1, 0))
        self.assertEqual(report.elapsed_ms, 375)
        self.assertEqual(
            [(module.name, module.elapsed_ms) for module in report.timings],
            [("retrieval", 125), ("reranker", 0), ("sufficiency", 0), ("context", 0),
             ("provider", 250), ("verifier", 0)],
        )

    def test_skip_work_when_already_cancelled_or_no_retrieval_capacity(self):
        for expected, budget, cancelled in (
            (BudgetStop.CANCELLED, QueryBudget(), lambda: True),
            (BudgetStop.RETRIEVAL_CALLS, QueryBudget(max_retrieval_calls=0), lambda: False),
            (BudgetStop.RETRIEVAL_TIME, QueryBudget(retrieval_budget_s=0), lambda: False),
        ):
            with self.subTest(expected=expected):
                report = run_budgeted(
                    self.fast, self.request, budget, cancelled=cancelled, clock=self.clock
                )
                self.assertEqual(report.stop, expected)
                self.assertEqual((report.retrieval_calls, report.provider_calls, report.timings), (0, 0, ()))
                self.assertIsNone(report.pipeline.answer)

    def test_deadline_expires_during_generation_and_discards_late_answer(self):
        def late(request, context, evidence):
            self.clock.advance(1)
            return self.fast.generator(request, context, evidence)

        plan = replace(self.fast, generator=late)
        report = run_budgeted(plan, self.request, QueryBudget(deadline_s=1), clock=self.clock)
        self.assertEqual((report.stop, report.pipeline.answer), (BudgetStop.DEADLINE, None))
        self.assertEqual(report.timings[-1].name, "provider")
        self.assertEqual(report.elapsed_ms, 1000)

    def test_cancellation_during_verification_discards_even_a_verified_answer(self):
        cancel = Event()

        def verify(draft, evidence_ids):
            cancel.set()
            return self.fast.verifier(draft, evidence_ids)

        plan = replace(self.fast, verifier=verify)
        report = run_budgeted(
            plan, self.request, QueryBudget(), cancelled=cancel.is_set, clock=self.clock
        )
        self.assertEqual((report.stop, report.pipeline.answer), (BudgetStop.CANCELLED, None))
        self.assertEqual(report.timings[-1].name, "verifier")

    def test_retrieval_time_is_shared_across_opt_in_fallback(self):
        def timed_retrieval(retrieve):
            def wrapper(request):
                self.clock.advance(0.25)
                return retrieve(request)
            return wrapper

        fallback = replace(self.fast, retriever=timed_retrieval(self.fast.retriever))
        plan = replace(self.hierarchy, retriever=timed_retrieval(self.hierarchy.retriever),
                       on_insufficient=fallback)
        request = FixtureRequest("Nhóm họp khi nào?", frozenset({"appendix"}))
        report = run_budgeted(
            plan, request, QueryBudget(
                retrieval_budget_s=0.375,
                fallback=FallbackPolicy.D_TO_B_ON_INSUFFICIENCY,
            ), clock=self.clock,
        )
        self.assertEqual((report.stop, report.pipeline.answer), (BudgetStop.RETRIEVAL_TIME, None))
        self.assertTrue(report.fallback_taken)
        self.assertEqual((report.retrieval_calls, report.provider_calls), (2, 0))
        self.assertEqual([t.pipeline_id for t in report.timings if t.name == "retrieval"], ["D", "B"])

    def test_fallback_requires_opt_in_and_uses_the_same_retrieval_cap(self):
        request = FixtureRequest("Nhóm họp khi nào?", frozenset({"appendix"}))
        explicit = QueryBudget(fallback=FallbackPolicy.D_TO_B_ON_INSUFFICIENCY)
        abstain = run_budgeted(self.hierarchy, request, QueryBudget(), clock=self.clock)
        denied = run_budgeted(
            self.hierarchy, request, replace(explicit, max_retrieval_calls=1), clock=self.clock
        )
        admit = run_budgeted(self.hierarchy, request, explicit, clock=self.clock)
        self.assertEqual(abstain.pipeline.reason, "empty_fixture_retrieval")
        self.assertEqual((denied.stop, denied.fallback_taken), (BudgetStop.RETRIEVAL_CALLS, False))
        self.assertEqual((admit.pipeline.pipeline_id, admit.fallback_taken), ("B", True))
        self.assertEqual((admit.retrieval_calls, admit.provider_calls), (2, 1))

    def test_invalid_fixture_provenance_does_not_fallback(self):
        out_of_fixture = FixtureEvidence("unknown", "guide", "s", "passage", "mock")
        plan = replace(self.hierarchy, retriever=lambda request: (out_of_fixture,))
        report = run_budgeted(
            plan, self.request,
            QueryBudget(fallback=FallbackPolicy.D_TO_B_ON_INSUFFICIENCY), clock=self.clock,
        )
        self.assertEqual(report.pipeline.reason, "invalid_fixture_provenance")
        self.assertEqual((report.retrieval_calls, report.provider_calls, report.fallback_taken), (1, 0, False))

    def test_retries_only_after_explicit_retryable_error_and_charge_provider_calls(self):
        attempts = []

        def retry_once(request, context, evidence):
            attempts.append(1)
            if len(attempts) == 1:
                raise RetryableProviderError("synthetic transient failure")
            return self.fast.generator(request, context, evidence)

        plan = replace(self.fast, generator=retry_once)
        report = run_budgeted(
            plan, self.request, QueryBudget(max_retries=1, max_provider_calls=2), clock=self.clock
        )
        self.assertEqual((len(attempts), report.provider_calls, report.retries), (2, 2, 1))
        self.assertEqual(report.pipeline.pipeline_id, "B")
        self.assertEqual(sum(t.name == "provider" for t in report.timings), 2)

    def test_retry_budget_and_provider_budget_each_block_new_calls(self):
        def always_retry(*args):
            raise RetryableProviderError("synthetic transient failure")

        plan = replace(self.fast, generator=always_retry)
        for expected, limits, retries in (
            (BudgetStop.PROVIDER_CALLS, QueryBudget(max_retries=3, max_provider_calls=1), 0),
            (BudgetStop.RETRIES, QueryBudget(max_retries=1, max_provider_calls=3), 1),
        ):
            with self.subTest(expected=expected):
                report = run_budgeted(plan, self.request, limits, clock=self.clock)
                self.assertEqual((report.stop, report.retries), (expected, retries))
                self.assertEqual(report.provider_calls, retries + 1)
                self.assertIsNone(report.pipeline.answer)

    def test_terminal_provider_error_is_not_retried_or_published(self):
        def fail(*args):
            raise FixtureProviderError("fake private-provider diagnostic")

        plan = replace(self.fast, generator=fail)
        report = run_budgeted(
            plan, self.request, QueryBudget(max_retries=2, max_provider_calls=3), clock=self.clock
        )
        self.assertEqual((report.stop, report.provider_calls, report.retries), (BudgetStop.PROVIDER_FAILURE, 1, 0))
        self.assertNotIn("diagnostic", repr(report))
        self.assertIsNone(report.pipeline.answer)

    def test_legacy_callback_consumes_one_provider_boundary_and_abstention_consumes_none(self):
        none = QueryBudget(max_provider_calls=0, max_retrieval_calls=0)
        legacy = run_budgeted(self.plans["A"], self.request, none, clock=self.clock)
        self.assertEqual((legacy.stop, legacy.provider_calls), (BudgetStop.PROVIDER_CALLS, 0))
        enough = run_budgeted(self.plans["A"], self.request, QueryBudget(), clock=self.clock)
        self.assertEqual((enough.pipeline.pipeline_id, enough.provider_calls), ("A", 1))
        empty = replace(self.fast, retriever=lambda request: ())
        abstain = run_budgeted(empty, self.request, QueryBudget(max_provider_calls=0), clock=self.clock)
        self.assertEqual((abstain.pipeline.reason, abstain.stop), ("empty_fixture_retrieval", None))
        self.assertEqual((abstain.retrieval_calls, abstain.provider_calls), (1, 0))
