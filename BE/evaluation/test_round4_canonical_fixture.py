"""Synthetic parity and boundary tests for the canonical fixture adapter."""
from __future__ import annotations

import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from evaluation.round4_canonical_fixture import CanonicalFixtureAdapter, _CanonicalFixtureBatch
from evaluation.round4_pipeline_fixture import FixtureTerminalStatus, RetrievalPlan, fixture_registry
from evaluation.round4_shadow_execution import run_legacy_with_shadow
from shared.interfaces.rag import AuthorizedScope, EvidenceSet


def fixture_scope(stems=("guide",), *, protected=True, all_sources=False):
    return AuthorizedScope.from_authorized(
        "fixture-user" if protected else None,
        stems, auth_protected=protected, all_sources=all_sources,
    )


class CanonicalFixtureAdapterTests(unittest.TestCase):
    def test_scoped_registry_paths_and_legacy_projection_remain_in_parity(self) -> None:
        scope = fixture_scope()
        adapter = CanonicalFixtureAdapter(scope, index_version="synthetic-index-v1")
        request = adapter.request("Kế hoạch gồm bao nhiêu giai đoạn?")
        registry = fixture_registry(lambda _request: "legacy", use_shared_verification=True)
        self.assertEqual(request.source_ids, frozenset({"guide"}))
        for plan in (registry.fast, registry.hierarchical):
            with self.subTest(pipeline=plan.pipeline_id):
                found = plan.retriever(request)
                ordered = plan.reranker(request, found)
                evidence = adapter.reranked(found, ordered)
                self.assertIsInstance(evidence, EvidenceSet)
                self.assertIs(evidence.scope, scope)
                self.assertEqual(evidence.index_version, "synthetic-index-v1")
                self.assertEqual([item.rank for item in evidence.items], list(range(1, len(ordered) + 1)))
                self.assertTrue(all(item.legacy_embedding_id is None for item in evidence.items))
                self.assertTrue(all(item.index_version == "synthetic-index-v1" for item in evidence.items))
                lists = evidence.to_legacy_lists()
                self.assertEqual(lists["retrieved_chunks"], [item.text for item in ordered])
                self.assertEqual(lists["retrieved_chunk_ids"], [item.evidence_id for item in ordered])
                self.assertEqual(lists["retrieved_stems"], [item.source_id for item in ordered])
                self.assertEqual(lists["retrieved_sources"], ["guide"])
                self.assertEqual(lists["rerank_scores"], [])
                self.assertEqual(EvidenceSet.from_dict(evidence.to_dict()), evidence)
                result = plan.run(request)
                self.assertEqual(result.pipeline_id, plan.pipeline_id)
                self.assertEqual(result.answer, "\n".join(lists["retrieved_chunks"]))

    def test_canonical_carrier_feeds_the_live_fixture_stages(self) -> None:
        adapter = CanonicalFixtureAdapter(fixture_scope(), "fixture-v1")
        request = adapter.request("AI là gì?")
        for shared in (False, True):
            registry = fixture_registry(lambda _request: "legacy", use_shared_verification=shared)
            for plan in (registry.fast, registry.hierarchical):
                with self.subTest(shared=shared, plan=plan.pipeline_id):
                    threshold = Mock(return_value=True)
                    context = Mock(wraps=plan.context_builder)
                    generate = Mock(wraps=plan.generator)
                    original = _CanonicalFixtureBatch.select
                    batches = []

                    def record(batch, ranked):
                        result = original(batch, ranked)
                        batches.append((batch, result))
                        return result

                    ordered = []

                    def select(_request, items):
                        # Distinct synthetic values prove downstream rows are
                        # projected from the reordered canonical carrier.
                        ordered.extend(replace(row) for row in reversed(items))
                        return tuple(ordered)

                    path = replace(plan, reranker=select, enough=threshold,
                                   context_builder=context, generator=generate)
                    with patch.object(_CanonicalFixtureBatch, "select", autospec=True, side_effect=record):
                        outcome = path.run(request)
                    (before, after), = batches
                    self.assertIs(before.carrier.scope, adapter.scope)
                    self.assertIs(after.carrier.scope, adapter.scope)
                    self.assertEqual(after.carrier.index_version, "fixture-v1")
                    self.assertEqual(after.carrier.stage, "fixture_rerank")
                    self.assertEqual([row.chunk_id for row in after.carrier.items],
                                     [row.evidence_id for row in ordered])
                    rows = context.call_args.args[0]
                    self.assertEqual(rows, tuple(ordered))
                    self.assertIsNot(rows[0], ordered[0])
                    self.assertIs(threshold.call_args.args[0], rows)
                    self.assertIs(generate.call_args.args[2], rows)
                    self.assertEqual(outcome.pipeline_id, plan.pipeline_id)

    def test_adapted_request_keeps_exact_selected_scope(self) -> None:
        adapter = CanonicalFixtureAdapter(fixture_scope())
        request = adapter.request("AI là gì?")
        plan = fixture_registry(lambda _request: "legacy").fast
        retriever = Mock(wraps=plan.retriever)
        outcome = replace(plan, retriever=retriever).run(replace(request, source_ids=frozenset({"other"})))
        self.assertIs(outcome.status, FixtureTerminalStatus.INVALID_SCOPE)
        retriever.assert_not_called()

    def test_fallback_retains_adapted_request_and_empty_evidence_result_is_g(self) -> None:
        adapter = CanonicalFixtureAdapter(fixture_scope())
        request = adapter.request("AI là gì?")
        registry = fixture_registry(lambda _request: "legacy", use_shared_verification=True)
        retriever = Mock(wraps=registry.fast.retriever)
        empty_d = replace(registry.hierarchical, retriever=lambda _request: (),
                          on_insufficient=replace(registry.fast, retriever=retriever))
        self.assertEqual(empty_d.run(request).pipeline_id, "B")
        self.assertIs(retriever.call_args.args[0], request)

        no_draft = Mock()
        empty_b = replace(registry.fast, retriever=lambda _request: (), generator=no_draft)
        self.assertEqual(replace(empty_d, on_insufficient=empty_b).run(request).pipeline_id, "G")
        no_draft.assert_not_called()

    def test_uses_existing_scope_without_enumerating_wildcards_or_growing_selection(self) -> None:
        scope = fixture_scope(all_sources=True)
        adapter = CanonicalFixtureAdapter(scope)
        self.assertEqual(adapter.request("Tóm tắt tài liệu này").source_ids, frozenset({"guide"}))
        empty = CanonicalFixtureAdapter(fixture_scope(stems=()))
        self.assertEqual(empty.request("AI là gì?").source_ids, frozenset())
        self.assertEqual(empty.retrieval(()).items, ())
        with self.assertRaisesRegex(ValueError, "explicitly listed"):
            CanonicalFixtureAdapter(fixture_scope(stems=(), protected=False, all_sources=True))
        with self.assertRaises(TypeError):
            CanonicalFixtureAdapter({"source_stems": ["guide"]})

    def test_rejects_fixture_evidence_without_explicit_membership_or_unique_id(self) -> None:
        adapter = CanonicalFixtureAdapter(fixture_scope())
        plan = fixture_registry(lambda _request: "legacy").fast
        first, *others = plan.retriever(adapter.request("AI là gì?"))
        self.assertIsNone(adapter.retrieval((first, *others)).index_version)
        invalid = (replace(first, source_id="appendix"), replace(first, source_id="guide.md"))
        for item in invalid:
            with self.subTest(source=item.source_id), self.assertRaisesRegex(ValueError, "explicit scope"):
                adapter.retrieval((item,))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            adapter.retrieval((first, first))

    def test_rerank_is_a_subset_of_unchanged_fixture_evidence_without_score(self) -> None:
        adapter = CanonicalFixtureAdapter(fixture_scope())
        plan = fixture_registry(lambda _request: "legacy").fast
        retrieved = plan.retriever(adapter.request("AI là gì?"))
        first, second = retrieved
        cut = adapter.reranked(retrieved, (second,))
        self.assertEqual(cut.stage, "fixture_rerank")
        self.assertEqual(cut.items[0].chunk_id, second.evidence_id)
        self.assertEqual(cut.items[0].rank, 1)
        self.assertIsNone(cut.items[0].rerank_score)
        self.assertIsNone(cut.rerank_status)
        for items in (
            (replace(first, text="different synthetic fixture text"),),
            (replace(first, section_id="other-fixture-section"),),
            (replace(first, evidence_id="another-fixture"),),
            (first, first),
        ):
            with self.subTest(items=items), self.assertRaises(ValueError):
                adapter.reranked(retrieved, items)

    def test_shadow_through_adapted_request_invokes_only_existing_legacy_callback(self) -> None:
        scope = fixture_scope()
        adapter = CanonicalFixtureAdapter(scope)
        request = adapter.request("Tóm tắt tài liệu này")
        legacy = Mock(return_value="unchanged fixture")
        registry = fixture_registry(legacy)
        with (
            patch.object(RetrievalPlan, "run", side_effect=AssertionError("unexpected alternate execution")),
        ):
            outcome, trace = run_legacy_with_shadow(
                lambda: registry.legacy.run(request), query=request.query,
                selected_source_count=len(request.source_ids),
            )
        legacy.assert_called_once_with(request)
        self.assertEqual(outcome.answer, "unchanged fixture")
        self.assertEqual((trace.would_route, trace.actual_route), ("D", "A"))


if __name__ == "__main__":
    unittest.main()
