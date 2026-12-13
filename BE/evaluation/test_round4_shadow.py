"""Synthetic acceptance fixtures, intentionally separate from the serving test suite."""
from __future__ import annotations

import json
import subprocess
import sys
import unicodedata
import unittest
from dataclasses import asdict
from unittest.mock import Mock, patch

from evaluation.round4_shadow import (
    ROUTER_VERSION,
    EvidenceState,
    Intent,
    QueryStructure,
    choose_route,
    extract_features,
    run_shadow,
)

from evaluation.round4_verification_fixture import ClaimAssessment, ClaimFixture, assess_claim_fixtures


class QueryFeaturesTests(unittest.TestCase):
    def test_vietnamese_canonical_equivalence(self) -> None:
        query = "Tóm tắt luận điểm của tài liệu ２"
        features = extract_features(query)
        self.assertEqual(features, extract_features(unicodedata.normalize("NFD", query)))
        self.assertEqual(features, extract_features("Tom tat luan diem cua tai lieu 2"))
        self.assertEqual(features.intent, Intent.SUMMARY)
        self.assertTrue(features.source_reference)
        self.assertTrue(features.has_number)

    def test_primary_intents(self) -> None:
        for query, intent in (
            ("AI là gì?", Intent.DEFINITION),
            ("Ai phát minh ra bóng đèn?", Intent.FACTOID),
            ("Mốc ra đời ở đâu?", Intent.FACTOID),
            ("Vì sao cây quang hợp?", Intent.EXPLANATION),
            ("Tỷ lệ là bao nhiêu?", Intent.NUMERICAL),
            ("How many ví dụ trong document?", Intent.NUMERICAL),
            ("Compare tiêu chí của tài liệu A và B", Intent.COMPARISON),
            ("?", Intent.UNKNOWN),
        ):
            with self.subTest(intent=intent):
                self.assertEqual(extract_features(query).intent, intent)

    def test_ambiguous_short_query_retains_legacy(self) -> None:
        for text in ("", "?", "Tóm", "Không rõ tài liệu nào đó"):
            with self.subTest(text=text):
                features = extract_features(text)
                self.assertTrue(features.ambiguous)
                self.assertEqual(choose_route(features, selected_source_count=1).pipeline_id, "A")

    def test_negation_and_multi_intent(self) -> None:
        for text in ("Đừng tóm tắt tài liệu", "KHÔNG TÓM TẮT FILE NÀY", "Do not summarize the document"):
            with self.subTest(text=text):
                self.assertTrue(extract_features(text).negated)
                self.assertEqual(choose_route(extract_features(text), selected_source_count=1).pipeline_id, "A")
        for text in (
            "Tóm tắt tài liệu và giải thích vì sao điều này quan trọng",
            "AI là gì? Nguồn gốc thế nào?",
            "Tóm tắt khác nhau giữa chương 1 và 2",
        ):
            with self.subTest(text=text):
                self.assertTrue(extract_features(text).multi_intent)
                self.assertEqual(choose_route(extract_features(text), selected_source_count=1).pipeline_id, "A")

    def test_accent_folding_does_not_treat_non_negative_homographs_as_negation(self) -> None:
        for query in (
            "Áp dụng quy trình vào lúc nào?",
            "Dung dịch được dùng bao nhiêu lít?",
            "Nội dung đúng là gì?",
            "Ap dung quy trinh vao khi nao?",
        ):
            features = extract_features(query)
            self.assertFalse(features.negated, query)
        for query in (
            "Dung tom luoc file nay", "Dung tóm lược file này",
            "Đừng tóm tắt file này", "Đừng tóm tắt file này",
        ):
            self.assertTrue(extract_features(query).negated, query)

    def test_direct_selected_source_summary_questions(self) -> None:
        for query in (
            "Tài liệu này nói về điều gì?",
            "Các ý chính trong bài giảng này là gì?",
            "Nội dung chính của nguồn này là gì?",
            "Hãy tóm tắt nguồn đã chọn.",
        ):
            features = extract_features(query)
            self.assertEqual(features.intent, Intent.SUMMARY, query)
            self.assertFalse(features.multi_intent, query)
            self.assertEqual(choose_route(features, selected_source_count=1).pipeline_id, "D", query)
            self.assertEqual(choose_route(features, selected_source_count=2).pipeline_id, "A", query)

    def test_summary_scope_and_compound_request_guards(self) -> None:
        for query in (
            "Tóm tắt chương trình nghiên cứu về sao Hỏa.",
            "Mô tả nguồn gốc của phong trào [fixture].",
            "Tóm tắt tài liệu này và cho biết hệ số an toàn là gì.",
            "Đừng tóm tắt tài liệu đã chọn.",
            "Khác biệt giữa phương án X và Y là gì?",
            "Các bước triển khai mô hình thử nghiệm là gì?",
            "Chi phí bao nhiêu và sẽ triển khai ra sao?",
            "Thiết bị tiêu tốn bao nhiêu điện và tiết kiệm bao nhiêu nước?",
        ):
            features = extract_features(query)
            self.assertEqual(choose_route(features, selected_source_count=1).pipeline_id, "A", query)

    def test_folded_section_homographs_do_not_select_hierarchical_summary(self) -> None:
        for query in (
            "Tóm tắt phần mềm quản lý kho.",
            "Tóm tắt mức tiêu thụ điện.",
            "Tóm tắt phân tích kết quả.",
        ):
            for text in (query, unicodedata.normalize("NFD", query)):
                with self.subTest(text=text):
                    features = extract_features(text)
                    self.assertEqual(features.structure, QueryStructure.SUMMARY_UNSPECIFIED)
                    self.assertEqual(choose_route(features, selected_source_count=1).pipeline_id, "A")
        for query in ("Tóm tắt phần 2.", "Tóm tắt mục này.", "Tóm tắt tài liệu này."):
            with self.subTest(query=query):
                self.assertEqual(choose_route(extract_features(query), selected_source_count=1).pipeline_id, "D")

    def test_numbered_entities_and_source_signals_are_conservative(self) -> None:
        for text, count in (
            ("Chương 1 và 2 khác nhau thế nào?", 2),
            ("So sánh tài liệu A với tài liệu B", 2),
            ("Chương 1 và chapter 1", 1),
            ("Chương 1 và mục 1", 2),
        ):
            with self.subTest(text=text):
                self.assertEqual(extract_features(text).entity_signal_count, count)
        self.assertTrue(extract_features("Tóm tắt cả hai tài liệu").multiple_sources)

    def test_followup_rewrite_used_without_overwriting_explicit_intent(self) -> None:
        self.assertTrue(extract_features("Còn cái đó thì sao?").ambiguous)
        resolved = extract_features("Còn cái đó thì sao?", rewritten_query="Định nghĩa quang hợp là gì?")
        self.assertTrue(resolved.followup)
        self.assertTrue(resolved.rewrite_resolved)
        self.assertEqual(choose_route(resolved, selected_source_count=1).pipeline_id, "B")
        same = extract_features("Còn mục 1?", rewritten_query="Con muc 1?")
        self.assertFalse(same.rewrite_resolved)
        conflicting = extract_features("Còn so sánh tài liệu A và B?", rewritten_query="AI là gì?")
        self.assertEqual(choose_route(conflicting, selected_source_count=1).pipeline_id, "A")
        independent = extract_features("AI là gì?", rewritten_query="Tóm tắt tài liệu")
        self.assertEqual(independent.intent, Intent.DEFINITION)


class RouteTests(unittest.TestCase):
    def test_pipeline_matrix(self) -> None:
        for text, sources, evidence, expected in (
            ("Không rõ", 1, EvidenceState.NOT_ASSESSED, "A"),
            ("Không rõ", 1, EvidenceState.AVAILABLE, "A"),
            ("AI là gì?", 0, EvidenceState.NOT_ASSESSED, "A"),
            ("AI là gì?", 1, EvidenceState.NOT_ASSESSED, "B"),
            ("Bao nhiêu chương?", 1, EvidenceState.NOT_ASSESSED, "B"),
            ("AI là gì?", 2, EvidenceState.NOT_ASSESSED, "A"),
            ("Tóm tắt", 1, EvidenceState.NOT_ASSESSED, "A"),
            ("Tóm tắt báo cáo", 1, EvidenceState.NOT_ASSESSED, "D"),
            ("Tóm tắt báo cáo", 2, EvidenceState.NOT_ASSESSED, "A"),
            ("Tóm tắt tài liệu A và B", 1, EvidenceState.NOT_ASSESSED, "A"),
            ("Tóm tắt và compare tài liệu", 1, EvidenceState.NOT_ASSESSED, "A"),
        ):
            with self.subTest(text=text, sources=sources, evidence=evidence):
                decision = choose_route(
                    extract_features(text), selected_source_count=sources, evidence_state=evidence,
                )
                self.assertEqual(decision.pipeline_id, expected)
                self.assertTrue(decision.pipeline_version)
                self.assertTrue(decision.required_evidence)
                self.assertTrue(decision.fallback_policy)

    def test_unvalidated_evidence_is_not_used(self) -> None:
        with self.assertRaises(TypeError):
            choose_route(extract_features("AI là gì?"), selected_source_count=1, evidence_state="empty")
        for count in (-1, True, 1.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                choose_route(extract_features("AI là gì?"), selected_source_count=count)

    def test_shadow_only_runs_legacy_and_trace_has_no_content(self) -> None:
        answer = object()
        callback = Mock(return_value=answer)
        result, trace = run_shadow(callback, query="Tóm tắt file unique_marker", selected_source_count=1)
        self.assertIs(result, answer)
        callback.assert_called_once_with()
        self.assertEqual(trace.would_route, "D")
        self.assertEqual(trace.actual_route, "A")
        self.assertEqual(trace.router_version, ROUTER_VERSION)
        self.assertGreaterEqual(trace.elapsed_ms, 0)
        self.assertEqual(
            set(asdict(trace)), {
                "would_route", "actual_route", "route_reason", "router_version", "elapsed_ms",
                "intent", "complexity", "deadline_monotonic_s", "fallback_reason",
            }
        )
        self.assertNotIn("unique_marker", json.dumps(asdict(trace)))

    def test_bad_shadow_input_does_not_prevent_legacy(self) -> None:
        legacy = Mock(return_value="unchanged")
        result, trace = run_shadow(legacy, query=None, selected_source_count=1)
        self.assertEqual(result, "unchanged")
        self.assertEqual(trace.route_reason, "invalid_shadow_input")
        legacy.assert_called_once_with()

    def test_router_failure_isolated_from_legacy(self) -> None:
        legacy = Mock(return_value="unchanged")
        with patch("evaluation.round4_shadow.extract_features", side_effect=RuntimeError("synthetic")):
            result, trace = run_shadow(legacy, query="AI là gì?", selected_source_count=1)
        self.assertEqual(result, "unchanged")
        self.assertEqual(trace.route_reason, "shadow_classifier_error")
        legacy.assert_called_once_with()

    def test_legacy_failure_is_not_retried_or_hidden(self) -> None:
        legacy = Mock(side_effect=RuntimeError("fixture"))
        with self.assertRaisesRegex(RuntimeError, "fixture"):
            run_shadow(legacy, query="AI là gì?", selected_source_count=1)
        legacy.assert_called_once_with()

    def test_offline_cli_entrypoint(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "evaluation.round4_shadow", "--source-count", "1",
             "--synthetic-evidence", "not_assessed", "Tóm tắt file marker"],
            check=True, capture_output=True, text=True, timeout=5,
        )
        outcome = json.loads(result.stdout)
        self.assertEqual(outcome["would_route"], "D")
        self.assertEqual(outcome["actual_route"], "A")
        self.assertNotIn("marker", result.stdout)


class VerificationFixtureTests(unittest.TestCase):
    def test_supported_claim_with_complete_citations(self) -> None:
        result = assess_claim_fixtures(
            (ClaimFixture(ClaimAssessment.SUPPORTED, ("source-a",)),),
            evidence_ids=frozenset({"source-a"}),
        )
        self.assertTrue(result.evidence_sufficient)
        self.assertFalse(result.would_abstain)

    def test_fixture_citation_membership_is_not_semantic_support(self) -> None:
        result = assess_claim_fixtures(
            (
                ClaimFixture(ClaimAssessment.SUPPORTED, ("source-a",)),
                ClaimFixture(ClaimAssessment.CONTRADICTED, ("source-b",)),
            ),
            evidence_ids=frozenset({"source-a", "source-b"}),
        )
        self.assertTrue(result.citations_complete)
        self.assertTrue(result.citations_within_fixture)
        self.assertEqual(result.semantic_assessment, ClaimAssessment.CONTRADICTED)
        self.assertTrue(result.would_abstain)

    def test_supported_labels_do_not_hide_missing_or_unmapped_citations(self) -> None:
        for citations, complete, within in (((), False, True), (("source-b",), True, False)):
            with self.subTest(citations=citations):
                result = assess_claim_fixtures(
                    (ClaimFixture(ClaimAssessment.SUPPORTED, citations),),
                    evidence_ids=frozenset({"source-a"}),
                )
                self.assertEqual(result.semantic_assessment, ClaimAssessment.SUPPORTED)
                self.assertEqual(result.citations_complete, complete)
                self.assertEqual(result.citations_within_fixture, within)
                self.assertTrue(result.would_abstain)

    def test_empty_and_unassessed_claims_are_not_supported(self) -> None:
        for claims in ((), (ClaimFixture(ClaimAssessment.UNASSESSED, ("source-a",)),)):
            with self.subTest(claims=claims):
                result = assess_claim_fixtures(claims, evidence_ids=frozenset({"source-a"}))
                self.assertEqual(result.semantic_assessment, ClaimAssessment.UNASSESSED)
                self.assertTrue(result.would_abstain)


if __name__ == "__main__":
    unittest.main()
