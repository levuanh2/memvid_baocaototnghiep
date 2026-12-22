"""The query token envelope is enforced only at fake provider boundaries."""
from __future__ import annotations

from dataclasses import replace
from threading import Event
from unittest import TestCase

from evaluation.round4_budget import (
    BudgetStop,
    FallbackPolicy,
    FixtureTokenContract,
    FixtureTokenReport,
    FixtureTokens,
    QueryBudget,
    RetryableProviderError,
    run_budgeted,
)
from evaluation.round4_pipeline_fixture import FixtureRequest, RetrievalPlan, fixture_plans


def _clock() -> float:
    return 0.0


class TokenBudgetTests(TestCase):
    def setUp(self) -> None:
        self.plans = fixture_plans(lambda request: "fixture legacy")
        self.fast = self.plans["B"]
        assert isinstance(self.fast, RetrievalPlan)
        self.request = FixtureRequest("Kế hoạch gồm mấy giai đoạn?", frozenset({"guide"}))
        self.quote = FixtureTokens(4, 6)
        self.usage = FixtureTokens(3, 2)
        self.contract = FixtureTokenContract(lambda inputs: self.quote, lambda inputs, result: self.usage)

    def test_reservation_exceedance_blocks_before_provider_and_exact_budget_succeeds(self):
        calls = []

        def generate(*args):
            calls.append(True)
            return self.fast.generator(*args)

        plan = replace(self.fast, generator=generate)
        denied = run_budgeted(
            plan, self.request, QueryBudget(max_tokens=9), token_contract=self.contract, clock=_clock,
        )
        self.assertEqual((denied.stop, denied.provider_calls, denied.pipeline.answer), (BudgetStop.TOKENS, 0, None))
        self.assertNotIn("provider", [timing.name for timing in denied.timings])
        self.assertEqual(denied.tokens, FixtureTokenReport(9, FixtureTokens(), FixtureTokens(), 0))
        self.assertEqual(calls, [])

        allowed = run_budgeted(
            plan, self.request, QueryBudget(max_tokens=10), token_contract=self.contract, clock=_clock,
        )
        self.assertEqual((allowed.stop, allowed.pipeline.pipeline_id, allowed.provider_calls), (None, "B", 1))
        self.assertIsNotNone(allowed.pipeline.answer)
        self.assertEqual(allowed.tokens, FixtureTokenReport(10, self.quote, self.usage, 0))
        self.assertEqual(calls, [True])

    def test_over_reservation_result_is_neither_verified_nor_published(self):
        verified = []
        plan = replace(
            self.fast, shared_verifier=lambda *args, **kwargs: verified.append(True),
            verifier=lambda *args: verified.append(True),
        )
        # Output exceeds its reservation even when the aggregate stays inside the cap.
        excess = FixtureTokens(2, 7)
        contract = replace(self.contract, usage=lambda inputs, result: excess)
        report = run_budgeted(
            plan, self.request, QueryBudget(max_tokens=10), token_contract=contract, clock=_clock,
        )
        self.assertEqual((report.stop, report.pipeline.answer), (BudgetStop.TOKEN_RESERVATION, None))
        self.assertEqual(report.tokens, FixtureTokenReport(10, self.quote, excess, 0))
        self.assertEqual(verified, [])

    def test_retry_reservations_share_budget_and_charge_unmeasured_attempt(self):
        attempts = []

        def retry_once(*args):
            attempts.append(True)
            if len(attempts) == 1:
                raise RetryableProviderError("synthetic transient failure")
            return self.fast.generator(*args)

        plan = replace(self.fast, generator=retry_once)
        budget = QueryBudget(max_tokens=19, max_retries=1, max_provider_calls=2)
        denied = run_budgeted(plan, self.request, budget, token_contract=self.contract, clock=_clock)
        self.assertEqual((denied.stop, denied.provider_calls, denied.retries), (BudgetStop.TOKENS, 1, 0))
        self.assertEqual(denied.tokens, FixtureTokenReport(19, self.quote, self.quote, 1))

        attempts.clear()
        allowed = run_budgeted(
            plan, self.request, replace(budget, max_tokens=20), token_contract=self.contract, clock=_clock,
        )
        self.assertEqual((allowed.stop, allowed.provider_calls, allowed.retries), (None, 2, 1))
        self.assertEqual(allowed.tokens, FixtureTokenReport(20, self.quote + self.quote, self.quote + self.usage, 1))

    def test_fallback_and_legacy_cannot_bypass_query_token_envelope(self):
        routes = []

        def quote(inputs):
            routes.append(inputs.pipeline_id)
            if inputs.pipeline_id == "A":
                self.assertIsNone(inputs.context)
                self.assertEqual(inputs.evidence, ())
            else:
                self.assertTrue(inputs.context)
                self.assertTrue(inputs.evidence)
            return self.quote

        contract = replace(self.contract, reserve=quote)
        budget = QueryBudget(max_tokens=9, fallback=FallbackPolicy.D_TO_B_ON_INSUFFICIENCY)
        request = FixtureRequest("Nhóm họp khi nào?", frozenset({"appendix"}))
        fallback = run_budgeted(self.plans["D"], request, budget, token_contract=contract, clock=_clock)
        legacy = run_budgeted(self.plans["A"], request, budget, token_contract=contract, clock=_clock)
        self.assertTrue(fallback.fallback_taken)
        self.assertEqual(fallback.retrieval_calls, 2)
        self.assertEqual((fallback.stop, fallback.provider_calls), (BudgetStop.TOKENS, 0))
        self.assertEqual((legacy.stop, legacy.provider_calls), (BudgetStop.TOKENS, 0))
        self.assertEqual(routes, ["B", "A"])

    def test_cancelled_callback_keeps_reservation_without_measurement_or_retry(self):
        cancel = Event()

        def generate(*args):
            cancel.set()
            return self.fast.generator(*args)

        def unexpected_usage(*args):
            self.fail("do not measure a cancelled result")

        contract = replace(self.contract, usage=unexpected_usage)
        report = run_budgeted(
            replace(self.fast, generator=generate), self.request, QueryBudget(max_tokens=10),
            token_contract=contract, cancelled=cancel.is_set, clock=_clock,
        )
        self.assertEqual((report.stop, report.pipeline.answer, report.retries), (BudgetStop.CANCELLED, None, 0))
        self.assertEqual(report.tokens, FixtureTokenReport(10, self.quote, self.quote, 1))

    def test_call_cap_precedes_reservation_and_opt_out_does_not_require_accounting(self):
        def unexpected_estimate(*args):
            self.fail("no token estimate when provider admission is already denied")

        contract = replace(self.contract, reserve=unexpected_estimate)
        stopped = run_budgeted(
            self.fast, self.request, QueryBudget(max_tokens=10, max_provider_calls=0),
            token_contract=contract, clock=_clock,
        )
        old = run_budgeted(self.fast, self.request, QueryBudget(), clock=_clock)
        self.assertEqual(stopped.stop, BudgetStop.PROVIDER_CALLS)
        self.assertEqual((old.stop, old.tokens, old.pipeline.pipeline_id), (None, None, "B"))
        with self.assertRaisesRegex(ValueError, "requires a fixture token contract"):
            run_budgeted(self.fast, self.request, QueryBudget(max_tokens=0), clock=_clock)

    def test_malformed_measurement_is_a_fixed_stop_and_never_a_success(self):
        def malformed(*args):
            return FixtureTokens(-1, 0)

        report = run_budgeted(
            self.fast, self.request, QueryBudget(max_tokens=10),
            token_contract=replace(self.contract, usage=malformed), clock=_clock,
        )
        self.assertEqual((report.stop, report.pipeline.answer), (BudgetStop.TOKEN_CONTRACT, None))
        self.assertEqual(report.tokens, FixtureTokenReport(10, self.quote, self.quote, 1))


    def test_retryable_estimator_exception_is_not_a_provider_retry(self):
        def measure(*args):
            raise RetryableProviderError("estimator-only diagnostic")

        report = run_budgeted(
            self.fast, self.request, QueryBudget(max_tokens=20, max_provider_calls=2, max_retries=1),
            token_contract=replace(self.contract, usage=measure), clock=_clock,
        )
        self.assertEqual(
            (report.stop, report.provider_calls, report.retries), (BudgetStop.TOKEN_CONTRACT, 1, 0),
        )
        self.assertEqual(report.tokens, FixtureTokenReport(20, self.quote, self.quote, 1))
