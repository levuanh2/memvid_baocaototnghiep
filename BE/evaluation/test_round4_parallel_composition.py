"""Exercise registry, bounded orchestration and shared verification together."""
from dataclasses import replace
import unittest
from unittest.mock import Mock

from evaluation.round4_budget import BudgetStop, FallbackPolicy, QueryBudget, run_budgeted
from evaluation.round4_pipeline_fixture import FixtureDraft, FixtureRequest, fixture_registry
from evaluation.round4_verification_fixture import (
    AbstentionVerdict,
    CitationVerdict,
    ClaimAssessment,
    ClaimFixture,
    ContradictionVerdict,
)


class CombinedFixtureTests(unittest.TestCase):
    request = FixtureRequest("Kế hoạch gồm mấy giai đoạn?", frozenset({"guide"}))

    def setUp(self):
        self.legacy = Mock(return_value="fixture")
        self.plans = fixture_registry(self.legacy, use_shared_verification=True)

    def test_fast_and_summary_use_verified_typed_outcomes_and_timings(self):
        for plan in (self.plans.fast, self.plans.hierarchical):
            with self.subTest(route=plan.pipeline_id):
                result = run_budgeted(plan, self.request, QueryBudget())
                self.assertEqual(result.pipeline.pipeline_id, plan.pipeline_id)
                self.assertEqual(result.pipeline.verification.abstention, AbstentionVerdict.NOT_REQUIRED)
                self.assertEqual((result.retrieval_calls, result.provider_calls), (1, 1))
                self.assertIn("verifier", [point.name for point in result.timings])
        self.legacy.assert_not_called()

    def test_invalid_scope_stops_before_reranking_or_generation(self):
        plan = self.plans.fast
        other = plan.retriever(FixtureRequest("Khi nào họp?", frozenset({"appendix"})))
        bad = replace(plan, retriever=lambda _: other, reranker=Mock(), generator=Mock())
        result = run_budgeted(bad, self.request, QueryBudget())
        self.assertEqual(result.pipeline.reason, "invalid_scope")
        self.assertEqual(result.pipeline.status_code, 403)
        self.assertIsNone(result.pipeline.pipeline_id)
        self.assertIsNone(result.pipeline.answer)
        self.assertEqual(result.provider_calls, 0)
        bad.reranker.assert_not_called()
        bad.generator.assert_not_called()

    def test_fallback_cannot_lose_strict_citation_check(self):
        request = FixtureRequest("Khi nào họp?", frozenset({"appendix"}))
        fast = replace(self.plans.fast, generator=lambda *_: FixtureDraft(
            "fixture draft",
            (ClaimFixture(ClaimAssessment.SUPPORTED, ("fixture-outside-selected",),
                          ContradictionVerdict.ABSENT),),
        ))
        result = run_budgeted(replace(self.plans, fast=fast).hierarchical, request, QueryBudget(
            fallback=FallbackPolicy.D_TO_B_ON_INSUFFICIENCY,
        ))
        self.assertTrue(result.fallback_taken)
        self.assertEqual((result.retrieval_calls, result.provider_calls), (2, 1))
        self.assertIsNone(result.pipeline.pipeline_id)
        self.assertEqual(result.pipeline.reason, "verification_withheld")
        self.assertEqual(result.pipeline.verification.citations, CitationVerdict.INVALID)
        self.assertIsNone(result.pipeline.answer)

    def test_cancellation_blocks_even_a_verified_late_result(self):
        plan = self.plans.fast
        cancelled = False

        def verifier(claims, *, evidence):
            nonlocal cancelled
            cancelled = True
            return plan.shared_verifier(claims, evidence=evidence)

        result = run_budgeted(replace(plan, shared_verifier=verifier), self.request, QueryBudget(),
                              cancelled=lambda: cancelled)
        self.assertEqual(result.stop, BudgetStop.CANCELLED)
        self.assertEqual(result.pipeline.reason, "fixture_cancelled")
        self.assertIsNone(result.pipeline.pipeline_id)
        self.assertIsNone(result.pipeline.answer)
