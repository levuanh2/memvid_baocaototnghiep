"""Defensive tests for the development-only one-callback shadow harness."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from evaluation.round4_shadow import ROUTER_VERSION, EvidenceState
from evaluation.round4_shadow_execution import ShadowReason, ShadowRoute, run_legacy_with_shadow


MODULE = "evaluation.round4_shadow_execution"

def run(legacy, **kwargs):
    return run_legacy_with_shadow(legacy, **({"query": "AI là gì?", "selected_source_count": 1} | kwargs))


class ShadowExecutionTests(unittest.TestCase):
    def test_all_suggested_routes_execute_same_legacy_once_and_return_identical_value(self):
        for query, evidence, would in (
            ("?", EvidenceState.NOT_ASSESSED, ShadowRoute.LEGACY),
            ("AI là gì?", EvidenceState.NOT_ASSESSED, ShadowRoute.FACTUAL),
            ("Tóm tắt tài liệu này", EvidenceState.NOT_ASSESSED, ShadowRoute.HIERARCHICAL),
            ("?", EvidenceState.EMPTY, ShadowRoute.ABSTAIN),
        ):
            with self.subTest(would=would):
                expected = object()
                legacy = Mock(return_value=expected)
                with patch(f"{MODULE}.perf_counter_ns", side_effect=[1_000_000, 2_000_000]):
                    result, trace = run(legacy, query=query, evidence_state=evidence)
                legacy.assert_called_once_with()
                self.assertIs(result, expected)
                self.assertIs(trace.would_route, would)
                self.assertIs(trace.actual_route, ShadowRoute.LEGACY)
                self.assertIsInstance(trace.route_reason, ShadowReason)
                self.assertEqual(trace.router_version, ROUTER_VERSION)
                self.assertEqual(trace.elapsed_ms, 1.0)

    def test_legacy_executes_before_shadow_metadata_and_its_error_is_not_retried(self):
        error = RuntimeError("legacy-fixture")
        legacy = Mock(side_effect=error)
        with patch(f"{MODULE}.router.choose_route") as chooser:
            with self.assertRaises(RuntimeError) as raised:
                run(legacy)
        self.assertIs(raised.exception, error)
        legacy.assert_called_once_with()
        chooser.assert_not_called()

    def test_bad_input_and_classifier_failure_do_not_replace_legacy_result(self):
        for kwargs, failure, expected in (
            ({"selected_source_count": -1}, None, ShadowReason.INVALID_INPUT),
            ({}, RuntimeError("private_error_marker"), ShadowReason.CLASSIFIER_ERROR),
        ):
            with self.subTest(error=expected):
                value = object()
                legacy = Mock(return_value=value)
                if failure is None:
                    result, trace = run(legacy, **kwargs)
                else:
                    with patch(f"{MODULE}.router.choose_route", side_effect=failure):
                        result, trace = run(legacy)
                legacy.assert_called_once_with()
                self.assertIs(result, value)
                self.assertIs(trace.would_route, ShadowRoute.LEGACY)
                self.assertIs(trace.route_reason, expected)
                self.assertNotIn("private_error_marker", json.dumps(asdict(trace)))

    def test_unknown_or_inconsistent_route_metadata_fails_closed(self):
        for route, reason in (("B", "injected_extra_text"), ("D", "single_source_factual"), ("X", "legacy_default")):
            with self.subTest(route=route):
                with patch(f"{MODULE}.router.choose_route", return_value=SimpleNamespace(pipeline_id=route, route_reason=reason)):
                    result, trace = run(lambda: "private_answer_marker", query="private_query_marker")
                self.assertEqual(result, "private_answer_marker")
                self.assertIs(trace.would_route, ShadowRoute.LEGACY)
                self.assertIs(trace.route_reason, ShadowReason.CLASSIFIER_ERROR)
                serialized = json.dumps(asdict(trace))
                for text in ("injected_extra_text", "private_answer_marker", "private_query_marker"):
                    self.assertNotIn(text, serialized)

    def test_clock_failures_leave_route_prediction_and_legacy_result_intact(self):
        for ticks in ([RuntimeError("clock-fault"), 2], [2, RuntimeError("clock-fault")], [2, 1], [1, object()]):
            with self.subTest(ticks=ticks):
                legacy = Mock(return_value="baseline")
                with patch(f"{MODULE}.perf_counter_ns", side_effect=ticks):
                    result, trace = run(legacy)
                self.assertEqual(result, "baseline")
                legacy.assert_called_once_with()
                self.assertIs(trace.would_route, ShadowRoute.FACTUAL)
                self.assertIsNone(trace.elapsed_ms)

    def test_evaluator_executes_existing_legacy_plan_and_never_runs_other_fixtures(self):
        from evaluation.round4_pipeline_fixture import AbstentionPlan, LegacyPlan, RetrievalPlan
        from evaluation.round4_router_eval import SYNTHETIC_FIXTURES
        from evaluation.round4_shadow_execution_eval import summarize

        with (
            patch.object(LegacyPlan, "run", autospec=True, side_effect=LegacyPlan.run) as legacy,
            patch.object(RetrievalPlan, "run", side_effect=AssertionError("unexpected retrieval plan")) as retrieval,
            patch.object(AbstentionPlan, "run", side_effect=AssertionError("unexpected abstention plan")) as abstention,
        ):
            summary = summarize(SYNTHETIC_FIXTURES)
        self.assertEqual(legacy.call_count, len(SYNTHETIC_FIXTURES))
        self.assertEqual(summary["legacy_callback_calls"], len(SYNTHETIC_FIXTURES))
        self.assertGreater(summary["would_route"]["G"], 0)
        retrieval.assert_not_called()
        abstention.assert_not_called()

    def test_cli_quarantines_historical_scope_and_emits_only_aggregates(self):
        development = {"split": "development", "document_id": "scope_marker", "benchmark_category": "fact",
                       "query_type": "factual", "query": "AI là gì? query_marker"}
        multi_doc = dict(development, benchmark_category="multi_doc",
                         selected_doc_ids=["oracle_marker"], relevant_doc_ids=["oracle_marker"])
        with tempfile.TemporaryDirectory() as tmpdir:
            cases = Path(tmpdir) / "candidate-fixture.jsonl"
            cases.write_text("\n".join(map(json.dumps, (development, multi_doc))), encoding="utf-8")
            execution = subprocess.run(
                [sys.executable, "-m", "evaluation.round4_shadow_execution_eval", "--candidates", str(cases)],
                check=True, capture_output=True, text=True, timeout=10,
            )
        data = json.loads(execution.stdout)
        result = data["development"]
        self.assertEqual(result["quarantined_rows"], 1)
        self.assertEqual(result["declared_primary_only"]["would_route"]["B"], 1)
        self.assertEqual(result["all_rows_with_unknown_scope_fallback"]["would_route"]["A"], 1)
        self.assertEqual(result["all_rows_with_unknown_scope_fallback"]["legacy_callback_calls"], 2)
        self.assertEqual(result["all_rows_with_unknown_scope_fallback"]["actual_route"], {"A": 2, "B": 0, "D": 0, "G": 0})
        self.assertEqual(data["synthetic"]["rows"], data["synthetic"]["legacy_callback_calls"])
        for marker in ("oracle_marker", "scope_marker", "query_marker"):
            self.assertNotIn(marker, execution.stdout)


if __name__ == "__main__":
    unittest.main()
