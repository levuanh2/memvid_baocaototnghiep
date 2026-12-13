import copy
import hashlib

import pytest

from evaluation.independent_qa.dataset_audit import audit, audit_directory


def package():
    docs = [{"doc_id": "a", "source": "a.txt", "origin_type": "synthetic", "license": "MIT",
             "split": "test", "duplicate_group": "a", "sha256": "raw-a"}]
    queries = [{"query_id": "q1", "query": "Tài liệu quy định ngưỡng nào?", "split": "test",
                "relevant_doc_ids": ["a"], "gold_status": "answerable", "gold_answer": "42",
                "benchmark_category": "fact", "label_provenance": "pending_human_review",
                "annotation_status": "candidate"}]
    spans = [{"span_id": "s1", "query_id": "q1", "doc_id": "a", "evidence_text": "42",
              "evidence_text_sha256": hashlib.sha256(b"42").hexdigest(),
              "label_provenance": "pending_human_review", "annotation_status": "candidate"}]
    citations = [{"query_id": "q1", "answer_or_claim_id": "c1", "support_label": "supported",
                  "supporting_span_ids": ["s1"], "label_provenance": "pending_human_review",
                  "annotation_status": "candidate"}]
    return docs, queries, spans, citations


def codes(data):
    return {issue["code"] for issue in audit(*data, expected_size=1, human_floor=1)["issues"]}


def test_pending_candidate_is_partial_never_success():
    report = audit(*package(), expected_size=1, human_floor=1)
    assert report["status"] == "PARTIAL"
    assert report["human_verified_count"] == 0


@pytest.mark.parametrize("mutation,expected", [
    (lambda d: d[1].append(copy.deepcopy(d[1][0])), "duplicate_question"),
    (lambda d: d[1][0].update(relevant_doc_ids=["missing"]), "unknown_gold_document"),
    (lambda d: d[0][0].update(split="development"), "query_document_split_leakage"),
    (lambda d: d[1][0].update(annotation_status="human_validated"), "unsubstantiated_human_label"),
    (lambda d: d[2][0].update(evidence_text="fabricated"), "span_hash_mismatch"),
    (lambda d: d[3][0].update(supporting_span_ids=["missing"]), "invalid_citation_mapping"),
    (lambda d: d[1][0].update(gold_status="insufficient_evidence"), "unanswerable_has_gold"),
    (lambda d: d[1][0].update(benchmark_category="multi_doc"), "incomplete_multidoc_evidence"),
    (lambda d: d[0][0].update(source="/app/uploads/private.txt"), "unsafe_source_path"),
    (lambda d: d[0][0].update(origin_type="private"), "invalid_corpus_provenance"),
])
def test_validator_catches_corruptions(mutation, expected):
    data = package()
    mutation(data)
    assert expected in codes(data)


def test_absent_dataset_is_not_run(tmp_path):
    assert audit_directory(tmp_path)["status"] == "NOT RUN"


def test_claim_from_another_query_is_refused():
    data = package()
    data[3][0]["query_id"] = "foreign"
    assert "invalid_citation_mapping" in codes(data)


def test_fully_reviewed_fixture_can_succeed():
    docs, queries, spans, citations = package()
    queries.append({**queries[0], "query_id": "q2", "query": "Giải thích nguyên tắc vận hành?",
                    "benchmark_category": "how"})
    spans.append({**spans[0], "span_id": "s2", "query_id": "q2"})
    citations.append({**citations[0], "query_id": "q2", "supporting_span_ids": ["s2"]})
    for rows in (queries, spans, citations):
        for row in rows:
            row.update(annotation_status="human_validated", label_provenance="human_verified",
                       reviewer_id="synthetic-reviewer", reviewed_at="2026-12-13T00:00:00+07:00")
    report = audit(docs, queries, spans, citations, expected_size=2, human_floor=1)
    assert report["status"] == "SUCCESS"
    # Synthetic metadata tests the validator contract, not actual human review.


def test_same_raw_document_hash_cannot_cross_splits():
    data = package()
    data[0].append({**data[0][0], "doc_id": "b", "split": "development", "duplicate_group": "b"})
    assert "corpus_split_leakage" in codes(data)


def test_candidate_manifest_is_not_treated_as_frozen(tmp_path, monkeypatch):
    import json
    from evaluation import dataset, preflight
    for name, rows in zip(("documents.jsonl", "queries.jsonl", "canonical_evidence_spans.jsonl", "citation_annotations.jsonl"), package()):
        (tmp_path / name).write_text("\n".join(json.dumps(r) for r in rows))
    (tmp_path / "dataset_manifest.json").write_text(json.dumps({"status": "candidate"}))
    monkeypatch.setattr(dataset, "validate_dataset", lambda root: {})
    def forbid(*args):
        raise AssertionError("candidate must not enter frozen hash preflight")
    monkeypatch.setattr(preflight, "check_dataset_hashes", forbid)
    result = audit_directory(tmp_path)
    assert result["hash_verification"].startswith("NOT RUN")


def test_network_fixture_refuses_outbound_connections():
    import socket
    with pytest.raises(OSError, match="forbids network"):
        socket.create_connection(("example.invalid", 443))


from tests._codex_offline import codex_offline_network  # noqa: F401, E402
