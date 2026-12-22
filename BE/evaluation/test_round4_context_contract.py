"""Synthetic fixture checks for the context/citation ID contract."""
from dataclasses import replace
import unittest
from unittest.mock import Mock

from evaluation.round4_budget import QueryBudget, run_budgeted
from evaluation.round4_canonical_fixture import CanonicalFixtureAdapter
from evaluation.round4_pipeline_fixture import (
    FixtureContext,
    FixtureRequest,
    FixtureTerminalStatus,
    fixture_registry,
)
from shared.interfaces.rag import AuthorizedScope


class ContextContractTest(unittest.TestCase):
    def _request(self, adapted):
        query = "Kế hoạch có bao nhiêu giai đoạn?"
        if not adapted:
            return FixtureRequest(query, frozenset({"guide"}))
        scope = AuthorizedScope.from_authorized(
            "fixture-user", ["guide"], all_sources=False, auth_protected=True,
        )
        return CanonicalFixtureAdapter(scope).request(query)

    def test_context_subset_is_the_same_for_generation_and_both_verifiers(self):
        for adapted in (False, True):
            request = self._request(adapted)
            for shared in (False, True):
                registry = fixture_registry(lambda _: "legacy", use_shared_verification=shared)
                for plan in (registry.fast, registry.hierarchical):
                    with self.subTest(adapted=adapted, shared=shared, route=plan.pipeline_id):
                        def shortened(rows):
                            row = rows[-1]
                            return FixtureContext(row.text, (row.evidence_id,))

                        context = Mock(side_effect=shortened)
                        generator = Mock(wraps=plan.generator)
                        verifier = Mock(wraps=plan.verifier)
                        shared_verifier = Mock(wraps=plan.shared_verifier) if shared else None
                        path = replace(plan, context_builder=context, generator=generator,
                                       verifier=verifier, shared_verifier=shared_verifier)
                        outcome = path.run(request)
                        ranked = context.call_args.args[0]
                        chosen = ranked[-1]
                        self.assertGreater(len(ranked), 1)
                        self.assertEqual(outcome.pipeline_id, plan.pipeline_id)
                        self.assertEqual(outcome.answer, chosen.text)
                        generator.assert_called_once_with(request, chosen.text, (chosen,))
                        expected = frozenset({chosen.evidence_id})
                        if shared:
                            self.assertEqual(shared_verifier.call_args.kwargs["evidence"].evidence_ids, expected)
                            verifier.assert_not_called()
                        else:
                            self.assertEqual(verifier.call_args.args[1], expected)

    def test_missing_context_manifest_stops_before_any_provider_call(self):
        request = self._request(adapted=True)
        for shared in (False, True):
            plan = fixture_registry(lambda _: "legacy", use_shared_verification=shared).fast
            for invalid in ("untyped", FixtureContext("", ("unused",)), FixtureContext("synthetic", ())):
                with self.subTest(shared=shared, invalid=invalid):
                    context = Mock(return_value=invalid)
                    generator = Mock(wraps=plan.generator)
                    path = replace(plan, context_builder=context, generator=generator)
                    result = run_budgeted(path, request, QueryBudget(), clock=lambda: 0.0)
                    self.assertIs(result.pipeline.status, FixtureTerminalStatus.INVALID_CONTEXT)
                    self.assertIsNone(result.pipeline.answer)
                    self.assertEqual(result.provider_calls, 0)
                    generator.assert_not_called()

    def test_context_reordering_is_used_by_the_generator(self):
        request = self._request(adapted=True)
        plan = fixture_registry(lambda _: "legacy", use_shared_verification=True).hierarchical

        def reverse_context(rows):
            ordered = tuple(reversed(rows))
            return FixtureContext(" / ".join(row.text for row in ordered),
                                  tuple(row.evidence_id for row in ordered))

        context = Mock(side_effect=reverse_context)
        generator = Mock(wraps=plan.generator)
        path = replace(plan, context_builder=context, generator=generator)
        result = path.run(request)
        rows = tuple(reversed(context.call_args.args[0]))
        self.assertEqual(result.answer, " / ".join(row.text for row in rows))
        self.assertEqual(generator.call_args.args[2], rows)


if __name__ == "__main__":
    unittest.main()
