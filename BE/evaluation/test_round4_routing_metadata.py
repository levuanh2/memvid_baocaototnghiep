"""Offline routing metadata is observational and never creates execution authority."""
from __future__ import annotations

import json
import unittest
from dataclasses import asdict, replace
from unittest.mock import Mock, patch

from evaluation.round4_shadow import (
    ROUTER_VERSION,
    AdmittedQueryMetadata,
    EvidenceState,
    Intent,
    QueryComplexity,
    ShadowFallbackReason,
    choose_route,
    extract_features,
    run_shadow,
)
from evaluation.round4_shadow_execution import ShadowReason, ShadowRoute, run_legacy_with_shadow


class RoutingMetadataTests(unittest.TestCase):
    def test_supplied_deadline_and_complexity_do_not_determine_eligibility(self) -> None:
        cases = (
            ("AI là gì?", 1, EvidenceState.NOT_ASSESSED, Intent.DEFINITION, QueryComplexity.SIMPLE, "B"),
            ("Tóm tắt tài liệu này", 1, EvidenceState.NOT_ASSESSED, Intent.SUMMARY, QueryComplexity.SIMPLE, "D"),
            ("Khác biệt giữa A và B là gì?", 1, EvidenceState.NOT_ASSESSED, Intent.COMPARISON, QueryComplexity.COMPLEX, "A"),
            ("?", 1, EvidenceState.NOT_ASSESSED, Intent.UNKNOWN, QueryComplexity.AMBIGUOUS, "A"),
            ("Lập bảng dự toán thử nghiệm", 1, EvidenceState.NOT_ASSESSED, Intent.UNKNOWN, QueryComplexity.UNKNOWN, "A"),
            ("AI là gì?", 0, EvidenceState.NOT_ASSESSED, Intent.DEFINITION, QueryComplexity.SIMPLE, "A"),
            ("?", 1, EvidenceState.EMPTY, Intent.UNKNOWN, QueryComplexity.AMBIGUOUS, "G"),
        )
        for query, source_count, evidence, intent, complexity, expected_route in cases:
            with self.subTest(query=query, evidence=evidence):
                features = extract_features(query)
                kwargs = {"selected_source_count": source_count, "evidence_state": evidence}
                route = choose_route(features, **kwargs)
                self.assertEqual((route.pipeline_id, route.intent, route.complexity), (expected_route, intent, complexity))
                self.assertEqual(route.router_version, ROUTER_VERSION)
                self.assertIsNone(route.deadline_monotonic_s)
                # A finite deadline may already be expired; router carries it
                # unchanged and leaves enforcement to the admitting coordinator.
                for deadline in (0, 234.5):
                    with patch("time.monotonic", side_effect=AssertionError("unexpected deadline generation")):
                        typed = choose_route(features, **kwargs, admitted=AdmittedQueryMetadata(deadline))
                    self.assertEqual(typed, replace(route, deadline_monotonic_s=deadline))

    def test_admitted_metadata_rejects_nonfinite_and_untyped_inputs(self) -> None:
        for invalid in (True, -1, float("NaN"), float("Inf"), "internal_marker", 10**500):
            with self.subTest(invalid=type(invalid)), self.assertRaises(ValueError):
                AdmittedQueryMetadata(invalid)
        with self.assertRaises(TypeError):
            choose_route(extract_features("AI là gì?"), selected_source_count=1, admitted={"deadline": 123})

    def test_shadow_pins_same_deadline_and_legacy_is_not_a_fallback(self) -> None:
        token = object()
        for entry in (run_shadow, run_legacy_with_shadow):
            with self.subTest(entry=entry):
                legacy = Mock(return_value=token)
                result, trace = entry(
                    legacy, query="AI là gì?", selected_source_count=1, admitted=AdmittedQueryMetadata(410.5)
                )
                self.assertIs(result, token)
                legacy.assert_called_once_with()
                self.assertEqual((trace.would_route, trace.actual_route), ("B", "A"))
                self.assertIs(trace.intent, Intent.DEFINITION)
                self.assertIs(trace.complexity, QueryComplexity.SIMPLE)
                self.assertEqual(trace.deadline_monotonic_s, 410.5)
                self.assertIsNone(trace.fallback_reason)
        _, planned_legacy = run_legacy_with_shadow(lambda: token, query="?", selected_source_count=1)
        self.assertEqual((planned_legacy.would_route, planned_legacy.actual_route), ("A", "A"))
        self.assertIsNone(planned_legacy.fallback_reason)

    def test_invalid_input_and_classifier_outputs_only_emit_fixed_enum_fallbacks(self) -> None:
        legacy = Mock(return_value="legacy_marker")
        result, trace = run_legacy_with_shadow(legacy, query="AI là gì?", selected_source_count=1, admitted="private_marker")
        legacy.assert_called_once_with()
        self.assertEqual(result, "legacy_marker")
        self.assertIs(trace.route_reason, ShadowReason.INVALID_INPUT)
        self.assertIs(trace.fallback_reason, ShadowFallbackReason.INVALID_INPUT)
        self.assertIsNone(trace.deadline_monotonic_s)
        good = choose_route(extract_features("AI là gì?"), selected_source_count=1)
        for bad in (
            replace(good, intent="private_marker"), replace(good, complexity="private_marker"),
            replace(good, deadline_monotonic_s=123), replace(good, router_version="private_marker"),
        ):
            with self.subTest(bad=bad), patch("evaluation.round4_shadow.choose_route", return_value=bad):
                value, observation = run_legacy_with_shadow(lambda: "unchanged", query="AI là gì?", selected_source_count=1)
                self.assertEqual(value, "unchanged")
                self.assertIs(observation.would_route, ShadowRoute.LEGACY)
                self.assertIs(observation.fallback_reason, ShadowFallbackReason.CLASSIFIER_ERROR)
                self.assertIs(observation.intent, Intent.UNKNOWN)
                self.assertIs(observation.complexity, QueryComplexity.UNKNOWN)
                self.assertNotIn("private_marker", json.dumps(asdict(observation)))


if __name__ == "__main__":
    unittest.main()
