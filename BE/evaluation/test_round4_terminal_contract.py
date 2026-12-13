"""Offline lifecycle checks using only synthetic scope/retrieval outcomes."""
from dataclasses import asdict, replace
import unittest
from unittest.mock import Mock, patch

from evaluation.round4_budget import BudgetStop, QueryBudget, run_budgeted
from evaluation.round4_pipeline_fixture import (
    FixtureDraft,
    FixtureRequest,
    FixtureTerminalError,
    FixtureTerminalStatus,
    FixtureVerificationWithheld,
    PipelineOutcome,
    fixture_registry,
)
from evaluation.round4_shadow import EvidenceState, choose_route, extract_features, run_shadow
from evaluation.round4_verification_fixture import (
    ClaimAssessment,
    ClaimFixture,
    ContradictionVerdict,
    EvidenceVerification,
    ProvenanceVerdict,
    ScopeVerdict,
    SufficiencyVerdict,
)


class FixtureTerminalContractTests(unittest.TestCase):
    def setUp(self):
        self.request = FixtureRequest("AI là gì?", frozenset({"guide"}))
        self.plan = fixture_registry(lambda _: "legacy", use_shared_verification=True).fast

    def test_scope_verdict_is_typed_403_and_not_abstention(self):
        bad_scope = EvidenceVerification(
            ScopeVerdict.INVALID, ProvenanceVerdict.UNKNOWN, SufficiencyVerdict.UNKNOWN, frozenset(),
        )
        generator = Mock()
        reranker = Mock()
        plan = replace(self.plan, retriever=Mock(return_value=()), reranker=reranker, generator=generator)
        with patch("evaluation.round4_pipeline_fixture.verify_evidence", return_value=bad_scope):
            result = run_budgeted(plan, self.request, QueryBudget(), clock=lambda: 0.0)
        self.assertIsInstance(result.pipeline, FixtureTerminalError)
        self.assertIs(result.pipeline.status, FixtureTerminalStatus.INVALID_SCOPE)
        self.assertEqual(result.pipeline.status_code, 403)
        self.assertIsNone(result.pipeline.pipeline_id)
        self.assertIsNone(result.pipeline.answer)
        self.assertEqual(asdict(result.pipeline), {"status": "invalid_scope"})
        self.assertFalse(result.fallback_taken)
        reranker.assert_not_called()
        generator.assert_not_called()

    def test_empty_or_missing_selection_is_rejected_before_retrieval(self):
        retrieve = Mock(return_value=())
        plan = replace(self.plan, retriever=retrieve)
        for selected in (frozenset(), None):
            with self.subTest(selected=selected):
                outcome = plan.run(replace(self.request, source_ids=selected))
                self.assertIsInstance(outcome, FixtureTerminalError)
                self.assertIs(outcome.status, FixtureTerminalStatus.INVALID_SCOPE)
                self.assertEqual(outcome.status_code, 403)
                self.assertIsNone(outcome.pipeline_id)
        retrieve.assert_not_called()

    def test_unknown_shared_scope_proof_is_rejected_before_any_terminal_release(self):
        def unknown(claims, *, evidence):
            checked = self.plan.shared_verifier(claims, evidence=evidence)
            return replace(checked, scope=ScopeVerdict.UNKNOWN)

        for plan in (self.plan, replace(self.plan, retriever=lambda _request: ())):
            with self.subTest(plan=plan):
                outcome = replace(plan, shared_verifier=unknown).run(self.request)
                self.assertIs(outcome.status, FixtureTerminalStatus.INVALID_SCOPE)
                self.assertEqual(outcome.status_code, 403)
                self.assertIsNone(outcome.pipeline_id)
                self.assertIsNone(outcome.answer)

    def test_only_completed_authorized_empty_retrieval_can_report_empty(self):
        generator = Mock()
        for terminal, failure in (
            (FixtureTerminalStatus.TIMEOUT, TimeoutError("fixture diagnostic")),
            (FixtureTerminalStatus.RETRIEVAL_ERROR, RuntimeError("fixture diagnostic")),
        ):
            with self.subTest(terminal=terminal):
                failed = replace(self.plan, retriever=Mock(side_effect=failure), generator=generator)
                outcome = failed.run(self.request)
                self.assertIsInstance(outcome, FixtureTerminalError)
                self.assertIs(outcome.status, terminal)
                self.assertIsNone(outcome.pipeline_id)
                self.assertIsNone(outcome.answer)
                self.assertEqual(set(asdict(outcome)), {"status"})
        empty = replace(self.plan, retriever=Mock(return_value=()), generator=generator, enough=lambda _: True)
        result = run_budgeted(empty, self.request, QueryBudget(), clock=lambda: 0.0)
        self.assertIsInstance(result.pipeline, PipelineOutcome)
        self.assertEqual((result.pipeline.pipeline_id, result.pipeline.reason), ("G", "empty_fixture_retrieval"))
        self.assertIsNone(result.stop)
        self.assertEqual((result.retrieval_calls, result.provider_calls), (1, 0))
        generator.assert_not_called()

    def test_invalid_rerank_shape_is_contentless_and_does_not_enter_other_stages(self):
        ordinary_evidence = self.plan.retriever(self.request)
        hierarchy = fixture_registry(lambda _: "legacy", use_shared_verification=True).hierarchical
        for wrong_result in (None, [], (object(),), (replace(ordinary_evidence[0], text=[]),)):
            with self.subTest(result=type(wrong_result)):
                context, generator, verifier, fallback_retriever = (Mock() for _ in range(4))
                fallback = replace(self.plan, retriever=fallback_retriever)
                plan = replace(
                    hierarchy, retriever=Mock(return_value=ordinary_evidence),
                    reranker=Mock(return_value=wrong_result), context_builder=context,
                    generator=generator, shared_verifier=verifier, on_insufficient=fallback,
                )
                result = run_budgeted(plan, self.request, QueryBudget(), clock=lambda: 0.0)
                self.assertIsInstance(result.pipeline, FixtureTerminalError)
                self.assertIs(result.pipeline.status, FixtureTerminalStatus.INVALID_RERANK)
                self.assertEqual(asdict(result.pipeline), {"status": "invalid_reranker_output"})
                self.assertIsNone(result.pipeline.pipeline_id)
                self.assertIsNone(result.pipeline.answer)
                self.assertIsNone(result.stop)
                self.assertFalse(result.fallback_taken)
                self.assertEqual((result.retrieval_calls, result.provider_calls), (1, 0))
                for callback in (context, generator, verifier, fallback_retriever):
                    callback.assert_not_called()

    def test_late_empty_tuple_is_timeout_not_abstention(self):
        seconds = 0.0

        def late_empty(_request):
            nonlocal seconds
            seconds = 2.0
            return ()

        result = run_budgeted(
            replace(self.plan, retriever=late_empty), self.request, QueryBudget(deadline_s=1),
            clock=lambda: seconds,
        )
        self.assertEqual(result.stop, BudgetStop.DEADLINE)
        self.assertIs(result.pipeline.status, FixtureTerminalStatus.TIMEOUT)
        self.assertIsNone(result.pipeline.pipeline_id)
        self.assertIsNone(result.pipeline.answer)

    def test_post_generation_policy_withholds_in_both_fixture_verifiers(self):
        concealed = "not-published-offline-fixture"
        for strict in (False, True):
            with self.subTest(strict=strict):
                plan = fixture_registry(lambda _: "legacy", use_shared_verification=strict).fast
                draft = lambda _req, _ctx, items: FixtureDraft(concealed, (
                    ClaimFixture(ClaimAssessment.UNSUPPORTED, (items[0].evidence_id,), ContradictionVerdict.ABSENT),
                ))
                result = replace(plan, generator=draft).run(self.request)
                self.assertIsInstance(result, FixtureVerificationWithheld)
                self.assertIs(result.status, FixtureTerminalStatus.VERIFICATION_WITHHELD)
                self.assertIsNone(result.pipeline_id)
                self.assertIsNone(result.answer)
                self.assertNotIn(concealed, str(asdict(result)))
                if strict:
                    self.assertIsNone(result.verification.abstention)

    def test_router_has_no_empty_input_or_g_dispatch(self):
        registry = fixture_registry(lambda _: "legacy")
        self.assertEqual(set(registry.as_dict()), {"A", "B", "D"})
        self.assertNotIn("empty", {state.value for state in EvidenceState})
        with self.assertRaises(TypeError):
            choose_route(extract_features(self.request.query), selected_source_count=1, evidence_state="empty")
        callback = Mock(return_value="unchanged")
        result, observation = run_shadow(callback, query=self.request.query, selected_source_count=1)
        callback.assert_called_once_with()
        self.assertEqual((result, observation.would_route, observation.actual_route), ("unchanged", "B", "A"))


if __name__ == "__main__":
    unittest.main()
