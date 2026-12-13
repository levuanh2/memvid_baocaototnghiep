"""Pipeline substitution through the fixture registry, not production routing."""
from __future__ import annotations

import unittest
from dataclasses import replace
from typing import Literal, cast
from unittest.mock import Mock

from evaluation.round4_pipeline_fixture import FixtureRequest, fixture_plans, fixture_registry


class FixtureRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.legacy = Mock(return_value="original legacy answer")
        self.registry = fixture_registry(self.legacy)
        self.request = FixtureRequest("Kế hoạch gồm bao nhiêu giai đoạn?", frozenset({"guide"}))

    def test_existing_mapping_still_returns_original_legacy_and_abstention(self) -> None:
        plans = fixture_plans(self.legacy)
        self.assertEqual(set(plans), {"A", "B", "D", "G"})
        self.assertEqual(plans["A"].run(self.request).answer, "original legacy answer")
        self.legacy.assert_called_once_with(self.request)
        self.assertIsNone(plans["G"].run(self.request).answer)
        plans.clear()
        self.assertEqual(set(self.registry.as_dict()), {"A", "B", "D", "G"})

    def test_fast_retriever_swap_preserves_hierarchy_and_rewires_fallback(self) -> None:
        old_fast = self.registry.fast
        old_hierarchy = self.registry.hierarchical
        first = old_fast.retriever(self.request)[0]
        retriever = Mock(wraps=lambda request: (first,) if first.source_id in request.source_ids else ())
        updated = self.registry.with_retrieval_overrides("B", retriever=retriever)

        self.assertIs(updated.fast.reranker, old_fast.reranker)
        self.assertIs(updated.fast.generator, old_fast.generator)
        self.assertIs(updated.hierarchical.retriever, old_hierarchy.retriever)
        self.assertIs(updated.hierarchical.on_insufficient, updated.fast)
        self.assertIs(self.registry.hierarchical.on_insufficient, old_fast)
        self.assertEqual(updated.fast.run(self.request).answer, first.text)
        self.assertNotEqual(old_fast.run(self.request).answer, first.text)
        self.assertEqual(updated.hierarchical.run(self.request), old_hierarchy.run(self.request))
        self.assertEqual(retriever.call_count, 1)  # D succeeded without reaching B.

        appendix = FixtureRequest("Khi nào họp?", frozenset({"appendix"}))
        original_fallback = old_hierarchy.run(appendix)
        self.assertEqual(original_fallback.pipeline_id, "B")
        self.assertIn("thứ Ba", original_fallback.answer)
        self.assertEqual(updated.hierarchical.run(appendix).pipeline_id, "G")
        self.assertEqual(retriever.call_args.args[0], appendix)

    def test_hierarchy_reranker_swap_preserves_fast_plan_and_retriever(self) -> None:
        old_hierarchy = self.registry.hierarchical
        reranker = Mock(wraps=lambda request, items: tuple(reversed(old_hierarchy.reranker(request, items))))
        updated = self.registry.with_retrieval_overrides("D", reranker=reranker)

        self.assertIs(updated.fast, self.registry.fast)
        self.assertIs(updated.hierarchical.retriever, old_hierarchy.retriever)
        self.assertIs(updated.hierarchical.verifier, old_hierarchy.verifier)
        self.assertIs(updated.hierarchical.on_insufficient, self.registry.fast)
        original_answer = old_hierarchy.run(self.request).answer
        updated_answer = updated.hierarchical.run(self.request).answer
        self.assertIsNotNone(original_answer)
        self.assertIsNotNone(updated_answer)
        self.assertEqual(updated_answer.splitlines(), list(reversed(original_answer.splitlines())))
        self.assertEqual(updated.fast.run(self.request), self.registry.fast.run(self.request))
        reranker.assert_called_once()

    def test_budget_and_verifier_wrappers_can_share_the_registered_fallback(self) -> None:
        fast = self.registry.fast
        hierarchy = self.registry.hierarchical
        fast_retriever = Mock(wraps=fast.retriever)
        hierarchy_retriever = Mock(wraps=hierarchy.retriever)
        shared_verifier = Mock(wraps=fast.verifier)
        composed = replace(
            self.registry,
            fast=replace(fast, retriever=fast_retriever, verifier=shared_verifier),
            hierarchical=replace(hierarchy, retriever=hierarchy_retriever, verifier=shared_verifier),
        )
        appendix = FixtureRequest("Khi nào họp?", frozenset({"appendix"}))

        self.assertEqual(composed.hierarchical.run(appendix).pipeline_id, "B")
        hierarchy_retriever.assert_called_once_with(appendix)
        fast_retriever.assert_called_once_with(appendix)
        shared_verifier.assert_called_once()
        self.assertEqual(composed.hierarchical.run(self.request).pipeline_id, "D")
        self.assertEqual(fast_retriever.call_count, 1)
        self.assertEqual(shared_verifier.call_count, 2)

    def test_only_the_two_retrieval_routes_can_be_overridden(self) -> None:
        with self.assertRaisesRegex(ValueError, "only B and D"):
            self.registry.with_retrieval_overrides(cast(Literal["B", "D"], "A"), retriever=Mock())
        with self.assertRaisesRegex(ValueError, "cannot fall back"):
            replace(self.registry, fast=replace(self.registry.fast, on_insufficient=self.registry.hierarchical))


if __name__ == "__main__":
    unittest.main()
