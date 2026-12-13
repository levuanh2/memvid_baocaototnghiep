"""Fixture-only evidence for the paired verification-policy comparison."""
from dataclasses import replace
import unittest

from evaluation.round4_budget import (
    BudgetStop,
    FallbackPolicy,
    FixtureProviderError,
    QueryBudget,
    run_budgeted,
)
from evaluation.round4_pipeline_fixture import FixtureRequest, fixture_registry
from evaluation.round4_shadow import EvidenceState, choose_route, extract_features


_FAKE_GENERATOR = ("fixed_fixture_excerpt_v1", "no_model", "no_sampling")
_BUDGET = QueryBudget(fallback=FallbackPolicy.D_TO_B_ON_INSUFFICIENCY)


def _observe(request, *, shared, evidence_state=EvidenceState.NOT_ASSESSED,
             budget=_BUDGET, provider_failure=False, empty_retrieval=False):
    """Instrument the same fake callbacks in both adaptive registry variants."""
    contexts = []
    admission = []
    legacy_calls = []

    def legacy(req):
        legacy_calls.append(req)
        return "fixture legacy"

    registry = fixture_registry(legacy, use_shared_verification=shared)

    def instrument(plan):
        def context_builder(evidence):
            context = plan.context_builder(evidence)
            contexts.append((plan.pipeline_id, tuple(row.evidence_id for row in evidence), context))
            return context

        def generator(req, context, evidence):
            admission.append((plan.pipeline_id, _FAKE_GENERATOR, plan.generator, req, context, evidence))
            if provider_failure:
                raise FixtureProviderError("fixture provider unavailable")
            return plan.generator(req, context, evidence)

        return replace(plan, context_builder=context_builder, generator=generator,
                       retriever=(lambda _request: ()) if empty_retrieval else plan.retriever)

    registry = replace(registry, fast=instrument(registry.fast),
                       hierarchical=instrument(registry.hierarchical))
    route = choose_route(extract_features(request.query), selected_source_count=len(request.source_ids),
                         evidence_state=evidence_state).pipeline_id
    result = run_budgeted(registry.as_dict()[route], request, budget, clock=lambda: 0.0)
    # Retrieval sequence plus admitted callback route exposes a D→B fallback.
    # Do not infer realized routing from the published outcome (which can be G).
    pregen_observation = (
        route,
        tuple(point.pipeline_id for point in result.timings if point.name == "retrieval"),
        tuple(contexts),
        tuple(admission),
        tuple(legacy_calls),
        result.fallback_taken,
    )
    return pregen_observation, result


class FixtureParityTests(unittest.TestCase):
    def _pair(self, request, **kwargs):
        lhs, control = _observe(request, shared=False, **kwargs)
        rhs, treatment = _observe(request, shared=True, **kwargs)
        self.assertEqual(lhs, rhs)
        return lhs, control, treatment

    def test_b_and_d_have_realized_route_context_and_generator_parity(self):
        cases = (
            ("B", "Kế hoạch có bao nhiêu giai đoạn?"),
            ("D", "Tóm tắt tài liệu này"),
        )
        for route, query in cases:
            with self.subTest(route=route):
                trace, control, treatment = self._pair(FixtureRequest(query, frozenset({"guide"})))
                self.assertEqual(trace[:2], (route, (route,)))
                self.assertEqual(len(trace[2]), 1)
                self.assertTrue(trace[2][0][2])
                self.assertEqual(trace[3][0][:2], (route, _FAKE_GENERATOR))
                self.assertFalse(trace[5])
                self.assertEqual((control.provider_calls, treatment.provider_calls), (1, 1))

    def test_d_fallback_admits_b_with_the_same_ordered_context(self):
        trace, control, treatment = self._pair(
            FixtureRequest("Tóm tắt tài liệu này", frozenset({"appendix"}))
        )
        self.assertEqual(trace[:2], ("D", ("D", "B")))
        self.assertEqual(trace[2][0][:2], ("B", ("appendix-p1",)))
        self.assertEqual(trace[3][0][:2], ("B", _FAKE_GENERATOR))
        self.assertTrue(trace[5])
        self.assertEqual((control.provider_calls, treatment.provider_calls), (1, 1))

    def test_a_negative_control_is_unchanged_and_never_invokes_extra_verifier(self):
        request = FixtureRequest("?", frozenset({"guide"}))
        trace, control, treatment = self._pair(request)
        self.assertEqual(trace, ("A", (), (), (), (request,), False))
        self.assertEqual(control.pipeline, treatment.pipeline)
        self.assertFalse(any(point.name == "verifier"
                             for result in (control, treatment) for point in result.timings))

    def test_g_budget_skip_and_provider_failure_remain_paired(self):
        request = FixtureRequest("Kế hoạch có bao nhiêu giai đoạn?", frozenset({"guide"}))
        g, g0, g1 = self._pair(request, empty_retrieval=True)
        self.assertEqual(g, ("B", ("B",), (), (), (), False))
        self.assertEqual((g0.pipeline.pipeline_id, g1.pipeline.pipeline_id), ("G", "G"))
        self.assertEqual((g0.pipeline.answer, g1.pipeline.answer), (None, None))

        skip, s0, s1 = self._pair(request, budget=replace(_BUDGET, max_provider_calls=0))
        self.assertEqual(skip[0], "B")
        self.assertTrue(skip[2])  # context was built; the provider callback was not admitted
        self.assertFalse(skip[3])
        self.assertEqual((s0.stop, s1.stop), (BudgetStop.PROVIDER_CALLS,) * 2)

        failed, f0, f1 = self._pair(request, provider_failure=True)
        self.assertEqual(failed[0], "B")
        self.assertEqual(len(failed[3]), 1)  # a failed call counts as an admitted attempt
        self.assertEqual((f0.stop, f1.stop), (BudgetStop.PROVIDER_FAILURE,) * 2)


if __name__ == "__main__":
    unittest.main()
