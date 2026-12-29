"""Synthetic API receipts. Requires the repository's dedicated PostgreSQL test DB."""
from sqlalchemy import update

from tests.test_gap_and_review import (
    _fake_guide, _need_db, _protect, _seed_quiz, _take_quiz, be, owner,
)
from tests.test_documents_api import _seed_structure, _upload


def test_d16_wrong_and_partial_are_the_only_review_sources(be, client, monkeypatch, owner):
    from app.db.models import QuizAnswer
    from app.domains.gap_analysis import service
    from tests._owner_db import owner_session_scope

    _protect(be, monkeypatch, owner)
    quiz, qids, chunks = _seed_quiz(client, owner)
    attempt = _take_quiz(client, quiz, qids, ["sai", "sai", "dung"])
    # Seed one partial verdict; this case exercises review generation, not grading.
    with owner_session_scope() as session:
        session.execute(update(QuizAnswer).where(QuizAnswer.attempt_id == attempt,
                        QuizAnswer.question_id == qids[1]).values(verdict="partial", score=0.5))
    service.analyze_attempt(attempt)
    _fake_guide(monkeypatch, {"items": []})
    response = client.post("/api/review-plans/generate", json={"attempt_id": attempt})
    assert response.status_code == 201
    item, = response.get_json()["items"]
    assert item["mastery_score"] == 0.25
    assert set(item["chunk_ids"]) == {chunks[0]["chunk_id"], chunks[1]["chunk_id"]}


def test_d18_delete_warmed_document(be, client, monkeypatch, owner):
    from app.domains.documents import repository

    _protect(be, monkeypatch, owner)
    doc = _upload(client, name="fixture-lantern.md").get_json()["document_id"]
    _seed_structure(doc)
    url = f"/api/documents/{doc}"
    assert client.get(url + "/chunks").get_json()["total"] == 3
    monkeypatch.setattr(repository, "_CACHE_TTL", 300)
    rows = repository.all_rows()
    assert doc in rows and rows is repository.all_rows()
    assert client.delete(url).status_code == 200
    assert doc not in repository.all_rows()
    assert client.get(url).status_code == 404
    assert client.get(url + "/chunks").status_code == 404


def test_d20_retake_preserves_original_result(be, client, monkeypatch, owner):
    _protect(be, monkeypatch, owner)
    quiz, qids, _ = _seed_quiz(client, owner)
    first = _take_quiz(client, quiz, qids, ["sai", "sai", "dung"])
    first_url = f"/api/quizzes/results/{first}"
    before = client.get(first_url).get_json()
    second = _take_quiz(client, quiz, qids, ["dung", "dung", "dung"])
    assert first != second
    history = client.get(f"/api/quizzes/{quiz}/attempts").get_json()["attempts"]
    assert {a["attempt_id"]: a["score"] for a in history} == {first: 1, second: 3}
    after = client.get(first_url).get_json()
    assert after["questions"] == before["questions"]
    assert before["score"] == after["score"] == 1


def test_d12_quiz_by_selected_topic(be, client, monkeypatch, owner):
    from tests.test_quiz_generation import _fake_llm, _generate, _question, _run_inline, _seed_document

    _protect(be, monkeypatch, owner)
    doc, sections = _seed_document(client, name="fixture-calculus.md")
    target = sections[-1]
    prompts = []
    _run_inline(monkeypatch)
    question = _question("Nguyên hàm của 2x?", options=["x^2 + C", "2", "0"],
                         correct_answer="x^2 + C", concept_tags=["tich phan"],
                         explanation="Nguyên hàm trong mục tích phân.")
    _fake_llm(monkeypatch, {"questions": [question]}, capture=prompts)
    start = _generate(client, doc, scope={"section_ids": [target]}, question_count=1)
    assert start.status_code == 202
    job = client.get(f"/api/quizzes/jobs/{start.get_json()['job_id']}").get_json()
    assert job["status"] == "done"
    quiz = client.get(f"/api/quizzes/{job['result']['quiz_id']}").get_json()
    saved, = quiz["questions"]
    assert saved["section_id"] == target and saved["concept_tags"] == ["tich phan"]
    assert "Tich phan cua 2x" in prompts[0] and "Dao ham cua" not in prompts[0]
