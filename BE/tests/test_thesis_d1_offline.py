"""Synthetic domain-level checks, runnable without a DB, HTTP server or model."""
import unittest

from app.domains.attempts.grading import grade_objective, grade_short_answer, totals
from app.domains.gap_analysis.service import compute_masteries
from app.graphs import evidence_gate
from shared.interfaces.rag import AuthorizedScope


class ThesisDomainTests(unittest.TestCase):
    def test_d15_equal_totals_different_weak_topics(self):
        questions = [{"question_id": topic, "concept_tags": [topic]}
                     for topic in ("fixture-orbit", "fixture-prism")]
        summaries = []
        weak_topics = []
        for choices in (("blue", "red"), ("red", "blue")):
            answers = []
            for question, choice in zip(questions, choices):
                verdict, score = grade_objective("multiple_choice", choice, "blue")
                answers.append(dict(question_id=question["question_id"], verdict=verdict, score=score))
            summaries.append(totals(answers, 2))
            weak_topics.append([m["concept_name"] for m in compute_masteries(questions, answers)
                                if m["status"] != "mastered"])
        self.assertEqual(summaries[0], summaries[1])
        self.assertEqual(summaries[0]["percentage"], 50)
        self.assertEqual(weak_topics, [["fixture-prism"], ["fixture-orbit"]])

    def test_d17_ungraded_excluded_from_score_and_mastery(self):
        pending = grade_short_answer(question="Fixture colour?", correct_answer="blue",
                                     user_answer="sky blue", ask=lambda *a, **kw: "{}")
        self.assertIsNone(pending)
        answers = [dict(question_id="p", verdict=None, score=None)]
        self.assertIsNone(totals(answers, 1)["percentage"])
        answers.append(dict(question_id="c", verdict="correct", score=1))
        self.assertEqual(totals(answers, 2), dict(score=1, max_score=1, percentage=100,
                                                  correct_count=1, incorrect_count=0))
        questions = [dict(question_id=q, concept_tags=[q]) for q in ("p", "c")]
        self.assertEqual([m["concept_name"] for m in compute_masteries(questions, answers)], ["c"])

    def test_d04_no_retrieved_source(self):
        scope = AuthorizedScope.from_authorized("fixture-learner", ["fixture-prism"],
                                                all_sources=False, auth_protected=True)
        state = {"authorized_scope": scope.to_dict(), "retrieved_chunks": [],
                 "runtime_path": "retrieval_empty", "index_version_at_retrieval": "v1"}
        payload, result = evidence_gate.publishable_payload(
            {"answer": "Fixture ungrounded answer."}, state, auth_enabled=True, live_index_version="v1")
        self.assertEqual(result.status, evidence_gate.INSUFFICIENT_EVIDENCE)
        self.assertEqual(payload, {"evidence_status": "INSUFFICIENT_EVIDENCE",
                                   "answer": "Không đủ căn cứ trong tài liệu để trả lời."})
