"""Tests for offline module substitution, publication outcomes and route evaluation."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from evaluation.round4_pipeline_fixture import (
    FixtureDraft,
    FixtureRequest,
    Provenance,
    RetrievalPlan,
    fixture_plans,
)
from evaluation.round4_router_eval import (
    SYNTHETIC_FIXTURES,
    ScopeOrigin,
    development_scope_report,
    load_development_cases,
    summarize,
)
from evaluation.round4_verification_fixture import ClaimAssessment, ClaimFixture


class PipelineCompositionTests(unittest.TestCase):
    request = FixtureRequest("Kế hoạch gồm bao nhiêu giai đoạn?", frozenset({"guide"}))

    def setUp(self) -> None:
        self.legacy = Mock(return_value="legacy string must be preserved")
        self.plans = fixture_plans(self.legacy)

    def test_legacy_compatibility_and_explicit_abstention(self) -> None:
        legacy = self.plans["A"].run(self.request)
        self.legacy.assert_called_once_with(self.request)
        self.assertEqual(legacy.answer, "legacy string must be preserved")
        self.assertEqual(legacy.provenance, Provenance.NOT_CHECKED)
        empty_retrieval = replace(self.plans["B"], retriever=lambda _request: ())
        abstention = empty_retrieval.run(self.request)
        self.assertEqual(abstention.pipeline_id, "G")
        self.assertIsNone(abstention.answer)

    def test_fast_and_hierarchical_fixture_paths(self) -> None:
        fast = self.plans["B"].run(self.request)
        hierarchy = self.plans["D"].run(self.request)
        self.assertEqual((fast.pipeline_id, hierarchy.pipeline_id), ("B", "D"))
        self.assertEqual(fast.provenance, Provenance.VERIFIED_FIXTURE)
        self.assertTrue(fast.enough_evidence)
        self.assertTrue(fast.complete_citations)
        self.assertEqual(fast.semantic_assessment, ClaimAssessment.SUPPORTED)
        self.assertIn("hai giai đoạn", fast.answer)
        self.assertIn("Kế hoạch\n", hierarchy.answer)
        self.assertNotIn("thứ Ba", hierarchy.answer)

    def test_fast_fixture_fuses_lexical_and_dense_candidates(self) -> None:
        plan = self.plans["B"]
        self.assertIsInstance(plan, RetrievalPlan)
        dense_only = plan.retriever(FixtureRequest("zz_fixture", frozenset({"guide"})))
        with_lexical = plan.retriever(FixtureRequest("giai đoạn", frozenset({"guide"})))
        self.assertEqual([item.evidence_id for item in dense_only], ["guide-p2", "guide-p1"])
        self.assertEqual([item.evidence_id for item in with_lexical], ["guide-p1", "guide-p2"])

    def test_hierarchy_can_fall_back_without_granting_any_sources(self) -> None:
        fallback = self.plans["D"].run(FixtureRequest("Khi nào họp?", frozenset({"appendix"})))
        self.assertEqual(fallback.pipeline_id, "B")
        self.assertIn("thứ Ba", fallback.answer)
        self.assertNotIn("thứ Hai", fallback.answer)
        no_sources = self.plans["D"].run(FixtureRequest("Khi nào họp?", frozenset()))
        self.assertIsNone(no_sources.pipeline_id)
        self.assertEqual(no_sources.reason, "invalid_scope")

    def test_independent_retriever_and_reranker_substitution(self) -> None:
        plan = self.plans["B"]
        self.assertIsInstance(plan, RetrievalPlan)
        candidates = plan.retriever(self.request)
        reverse = replace(plan, reranker=lambda _request, items: tuple(reversed(items)))
        one = replace(plan, retriever=lambda _request: candidates[1:])
        original = plan.run(self.request)
        self.assertEqual(reverse.run(self.request).answer.splitlines(), original.answer.splitlines()[::-1])
        self.assertEqual(one.run(self.request).answer, candidates[1].text)
        self.assertEqual(plan.run(self.request), original)

    def test_provenance_is_checked_before_generation(self) -> None:
        plan = self.plans["B"]
        self.assertIsInstance(plan, RetrievalPlan)
        generator = Mock()
        no_catalog = replace(plan, trusted_catalog={}, generator=generator)
        result = no_catalog.run(self.request)
        self.assertEqual(result.reason, "invalid_fixture_provenance")
        self.assertIsNone(result.pipeline_id)
        self.assertIsNone(result.answer)
        generator.assert_not_called()

    def test_semantic_and_citation_findings_are_independent(self) -> None:
        plan = self.plans["B"]
        self.assertIsInstance(plan, RetrievalPlan)
        for label, cite, complete in (
            (ClaimAssessment.CONTRADICTED, True, True),
            (ClaimAssessment.SUPPORTED, False, False),
        ):
            with self.subTest(label=label):
                candidate = replace(
                    plan,
                    generator=lambda _request, _text, evidence: FixtureDraft(
                        "fixture draft", (ClaimFixture(label, (evidence[0].evidence_id,) if cite else ()),)
                    ),
                )
                output = candidate.run(self.request)
                self.assertEqual(output.reason, "verification_withheld")
                self.assertIsNone(output.pipeline_id)
                self.assertEqual(output.provenance, Provenance.VERIFIED_FIXTURE)
                self.assertTrue(output.enough_evidence)
                self.assertEqual(output.complete_citations, complete)
                self.assertEqual(output.semantic_assessment, label)
                self.assertIsNone(output.answer)


class RouterEvaluationTests(unittest.TestCase):
    def test_bundled_development_prefix_never_parses_tail(self) -> None:
        dev = {
            "split": "development",
            "query": "AI là gì?",
            "document_id": "source-a",
            "benchmark_category": "fact",
            "query_type": "exact-term factual",
        }
        with tempfile.TemporaryDirectory() as directory:
            dataset = Path(directory) / "candidates.jsonl"
            dataset.write_text(json.dumps(dev) + "\nnot-json-outside-development-prefix", encoding="utf-8")
            (dataset.parent / "dataset_manifest.json").write_text(
                json.dumps({
                    "candidate_split_distribution": {"development": 1},
                    "split_policy": {"development_documents": ["source-a"]},
                }),
                encoding="utf-8",
            )
            with patch("evaluation.round4_router_eval.DEFAULT_CANDIDATES", dataset):
                (case,) = load_development_cases(dataset)
        self.assertEqual((case.provisional_route, case.source_count, case.scope_origin), ("B", 1, ScopeOrigin.PRIMARY))
        self.assertEqual(summarize([case], timing_repeats=2)["provisional_label_agreement"], 1)

    def test_custom_inputs_must_be_development_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dataset = Path(directory) / "candidates.jsonl"
            dataset.write_text(json.dumps({"split": "test"}) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "non-development"):
                load_development_cases(dataset)

    def test_evidence_derived_source_count_is_never_used(self) -> None:
        common = {"split": "development", "query": "AI là gì?", "query_type": "exact-term factual"}
        rows = (
            dict(common, benchmark_category="multi_doc", document_id="declared",
                 selected_doc_ids=["evidence-oracle"], relevant_doc_ids=["evidence-oracle"]),
            dict(common, benchmark_category="multi_doc", document_id="declared",
                 selected_doc_ids=["oracle-1", "oracle-2", "oracle-3"]),
            dict(common, benchmark_category="fact", document_id="declared",
                 selected_doc_ids={"invalid_unused_value": True}, relevant_doc_ids=["evidence-oracle"]),
            dict(common, benchmark_category="fact", selected_doc_ids=["evidence-oracle"]),
        )
        with tempfile.TemporaryDirectory() as directory:
            dataset = Path(directory) / "candidates.jsonl"
            dataset.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            cases = load_development_cases(dataset)
        self.assertEqual(cases[0], cases[1])
        self.assertEqual([case.source_count for case in cases], [0, 0, 1, 0])
        self.assertEqual([case.provisional_route for case in cases], ["A", "A", "B", "B"])
        scope_report = development_scope_report(cases, lambda data: summarize(data, timing_repeats=1))
        self.assertEqual(scope_report["quarantined_rows"], 3)
        self.assertEqual(scope_report["declared_primary_only"]["rows"], 1)
        all_rows = scope_report["all_rows_with_unknown_scope_fallback"]
        self.assertEqual(all_rows["confusion_expected_rows_predicted_columns"]["A"]["A"], 2)
        self.assertEqual(all_rows["confusion_expected_rows_predicted_columns"]["B"]["A"], 1)
        self.assertEqual(all_rows["provisional_label_agreement"], 0.75)

    def test_confusion_contains_misses_and_challenge_groups(self) -> None:
        result = summarize(SYNTHETIC_FIXTURES, timing_repeats=2)
        matrix = result["confusion_expected_rows_predicted_columns"]
        self.assertEqual(sum(sum(row.values()) for row in matrix.values()), result["rows"])
        self.assertLess(result["provisional_label_agreement"], 1)
        self.assertTrue({"ambiguity", "multi_intent", "followup", "unsupported_intent"} <= result["groups"].keys())
        timing = result["router_microseconds"]
        self.assertEqual(timing["samples"], result["rows"] * 2)
        self.assertGreaterEqual(timing["p95"], timing["p50"])

    def test_eval_command_emits_aggregates(self) -> None:
        execution = subprocess.run(
            [sys.executable, "-m", "evaluation.round4_router_eval", "--timing-repeats", "1"],
            check=True, capture_output=True, text=True, timeout=10,
        )
        report = json.loads(execution.stdout)
        self.assertEqual(report["label_status"], "provisional_not_human_validated")
        development = report["development"]
        self.assertEqual(development["quarantined_rows"], 15)
        self.assertEqual(development["declared_primary_only"]["rows"], 135)
        self.assertEqual(development["all_rows_with_unknown_scope_fallback"]["rows"], 150)
        self.assertEqual(report["synthetic_fixtures"]["rows"], len(SYNTHETIC_FIXTURES))
        self.assertNotIn("selected_doc_ids", execution.stdout)


if __name__ == "__main__":
    unittest.main()
