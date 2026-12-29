"""Regression checks for source binding and incomplete grading."""
import pytest

from app.domains.ai_validation.rules import RULE_NO_SOURCE, validate_questions
from app.domains.gap_analysis.service import compute_masteries


def test_section_must_match_a_cited_chunk_before_deduplication():
    item = dict(question_type="true_false", question_text="Khóa chính được NULL.",
                correct_answer="false", explanation="Khóa chính không được NULL.",
                concept_tags=["Khóa chính"], chunk_refs=["c0"], section_id="B")
    bindings = {"c0": "A", "c1": "B"}
    accepted, rejected = validate_questions(
        [item, dict(item, section_id="A")], allowed_chunk_refs=bindings,
        allowed_section_ids=["A", "B"], section_by_ref=bindings)
    assert [q["section_id"] for q in accepted] == ["A"]
    assert [r["rule_code"] for r in rejected] == [RULE_NO_SOURCE]


@pytest.mark.parametrize("verdict,score", [
    (None, 1), ("incorrect", None), ("partial", None), ("error", 0),
    ("correct", float("nan")), ("incorrect", -1), ("partial", 2),
    ("incorrect", False), ("incorrect", ""),
])
def test_missing_or_invalid_grade_does_not_reduce_mastery(verdict, score):
    questions = [dict(question_id=i, concept_tags=["common"]) for i in range(3)]
    questions[2]["concept_tags"].append("ungraded")
    answers = [dict(question_id=0, verdict="incorrect", score=0),
               dict(question_id=1, verdict="partial", score=0.5),
               dict(question_id=2, verdict=verdict, score=score)]
    mastery, = compute_masteries(questions, answers)
    assert mastery["total_count"] == 2
    assert mastery["mastery_score"] == 0.25
    assert mastery["wrong_question_ids"] == [0, 1]
    answers[2].update(verdict="correct", score=1)
    assert [m["mastery_score"] for m in compute_masteries(questions, answers)] == [0.5, 1]
