"""Independent review regressions using only a temporary, synthetic development package."""
from __future__ import annotations

import hashlib
import json
from unittest.mock import Mock

import pytest

from evaluation import preflight
from evaluation.dataset import REQUIRED, freeze_dataset, load_jsonl, scaffold, validate_dataset
from evaluation.review import V2_REVIEW_FIELDS, export_review, import_review
from evaluation.review_app import ReviewWorkspace, read_csv, write_csv


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def write_rows(path, rows) -> None:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture
def development_package(tmp_path):
    pytest.importorskip("app.domains.ingest.document_loader")
    root = scaffold(tmp_path / "v2", dataset_id="corpus_v2", corpus_version="corpus_v2-candidate.1")
    docs, units = [], []
    passages = {"primary": "The planning window is Monday.", "second": "The cutoff is Friday.",
                "distractor": "The archive opens on Tuesday."}
    locator = {"type": "document"}
    for index, (doc_id, text) in enumerate(passages.items()):
        source = tmp_path / f"{doc_id}.md"
        source.write_text(text, encoding="utf-8")
        doc = {key: "" for key in REQUIRED["documents.jsonl"]}
        doc.update(doc_id=doc_id, filename=source.name, source=str(source), format="md", language="en",
                   length=len(text), duplicate_group=f"fixture-{index}", eligible_for_study=True,
                   split="development", proposed_split="development", sha256=digest(text),
                   annotation_status="candidate")
        docs.append(doc)
        units.append({"doc_id": doc_id, "locator": locator, "locator_label": "Line 1", "text": text, "text_sha256": digest(text)})
    write_rows(root / "documents.jsonl", docs)
    write_rows(root / "source_units.jsonl", units)

    spans, claims, queries = [], [], []
    cases = (
        ("multi", "What are the window and cutoff?", "answerable", "multi_doc", ["primary", "second"]),
        ("partial", "When is the window and how long is it?", "partially_answerable", "detail", ["primary"]),
        ("outside", "Who schedules the moon?", "out_of_scope", "out_of_scope_topic_summary", []),
    )
    for query_id, query, label, category, relevant in cases:
        query_spans = []
        for index, doc_id in enumerate(relevant, 1):
            text = passages[doc_id]
            span = {"doc_id": doc_id, "locator": locator, "start_offset": 0, "end_offset": len(text),
                    "evidence_text": text, "evidence_text_sha256": digest(text)}
            query_spans.append(span)
            spans.append({**span, "span_id": f"{query_id}_candidate_s{index:02d}", "query_id": query_id})
        if relevant:
            claims.append({"query_id": query_id, "answer_or_claim_id": f"{query_id}_c01",
                           "claim": "Source facts", "support_label": "full",
                           "supporting_span_ids": [s["span_id"] for s in spans if s["query_id"] == query_id]})
        queries.append({
            "query_id": query_id, "query": query, "document_id": "primary", "query_type": "cross-section",
            "language": "en", "difficulty": "medium", "benchmark_category": category, "split": "development",
            "requires_multi_chunk": len(relevant) > 1, "relevant_doc_ids": relevant,
            # Synthetic negative control: the old package's draft selection exposes gold docs.
            "selected_doc_ids": relevant or ["primary"],
            "answerability": "answerable" if relevant else "insufficient_evidence",
            "answerability_label": label, "candidate_answer": " ".join(passages[k] for k in relevant),
            "candidate_evidence_spans": query_spans[:1], "candidate_cross_document_evidence_spans": query_spans[1:],
            "annotation_status": "candidate", "review_status": "needs_human_review",
            "label_provenance": "pending_human_review",
        })
    for name, rows in (
        ("query_candidates", queries), ("candidate_canonical_evidence_spans", spans),
        ("candidate_citation_annotations", claims), ("candidate_contradictions", []),
        ("candidate_artifact_annotations", []),
    ):
        write_rows(root / f"{name}.jsonl", rows)
    export_review(root)
    manifest_path = root / "dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["candidate_package_hash"] = digest("synthetic development package")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return root


def complete_export(root, *, explicit_fine=False):
    ws = ReviewWorkspace(root)
    key = {"reviewer_id": "SYNTHETIC-TEST"}
    for q in ws.queries:
        data = {**key, "query_decision": "approve", "answerability": q["answerability"],
                "answer_decision": "approve", "evidence_decision": "approve"}
        if explicit_fine and q["query_id"] == "partial":
            data["reviewed_answerability_label"] = "partially_answerable"
        ws.save_decision("queries", q["query_id"], data)
    for c in ws.citations:
        ws.save_decision("citations", c["answer_or_claim_id"], {
            **key, "claim_decision": "approve", "support_label": "full",
            "supporting_span_ids": c["supporting_span_ids"],
        })
    ws.save_corpus_approval({**key, "documents": [
        {"document_id": d["doc_id"], "source_hash": d["sha256"], "split": d["split"], "include_in_corpus": "yes"}
        for d in ws.documents.values()
    ]})
    path = root / "reviews" / key["reviewer_id"] / "export" / "human_review_queries.csv"
    ws.export(key["reviewer_id"])
    return path


def test_review_roundtrip_keeps_candidate_fine_label_unverified_and_quarantines_oracle(development_package):
    root = development_package
    sheet = complete_export(root, explicit_fine=True)
    rows = {r["query_id"]: r for r in read_csv(sheet)}
    assert rows["outside"]["candidate_answerability_label"] == "out_of_scope"
    assert rows["outside"]["reviewed_answerability_label"] == ""
    assert rows["partial"]["reviewed_answerability_label"] == "partially_answerable"
    # An explicit re-entry of the same coarse answer cannot convert an AI scope proposal to unanswerable.
    rows["outside"].update(review_decision="edit", corrected_answerability="insufficient_evidence")
    write_csv(sheet, V2_REVIEW_FIELDS, list(rows.values()))
    result = import_review(root, sheet)
    assert result["spans_imported"] == 3
    q = {row["query_id"]: row for row in load_jsonl(root / "queries.jsonl")}
    assert q["outside"]["answerability_label"] is None
    assert q["outside"]["answerability_label_status"] == "unverified"
    assert q["outside"]["candidate_answerability_label"] == "out_of_scope"
    assert q["partial"]["answerability_label"] == "partially_answerable"
    assert q["partial"]["answerability_label_status"] == "human_confirmed"
    assert q["partial"]["selected_sources"] == ["primary"]
    assert q["multi"]["relevant_doc_ids"] == ["primary", "second"]
    assert q["multi"]["evaluation_scope_status"] == "independent_scope_required"
    assert "selected_sources" not in q["multi"]
    assert sorted(s["doc_id"] for s in load_jsonl(root / "canonical_evidence_spans.jsonl")
                  if s["query_id"] == "multi") == ["primary", "second"]
    validate_dataset(root)


def test_ui_and_import_refuse_incompatible_signed_fine_label(development_package):
    root = development_package
    ws = ReviewWorkspace(root)
    with pytest.raises(ValueError, match="agree with the approved coarse"):
        ws.validate_decision("queries", "outside", {
            "reviewer_id": "SYNTHETIC-TEST", "query_decision": "approve",
            "answerability": "insufficient_evidence", "reviewed_answerability_label": "partially_answerable",
        })
    sheet = complete_export(root)
    rows = read_csv(sheet)
    next(r for r in rows if r["query_id"] == "outside")["reviewed_answerability_label"] = "partially_answerable"
    write_csv(sheet, V2_REVIEW_FIELDS, rows)
    with pytest.raises(ValueError, match="agree with the approved coarse"):
        import_review(root, sheet)
    assert load_jsonl(root / "queries.jsonl") == []


@pytest.mark.parametrize("missing", ["evaluation_scope_status", "answerability_label_status"])
def test_manifest_identity_requires_scope_and_provenance_even_without_candidates(development_package, missing):
    root = development_package
    import_review(root, complete_export(root))
    (root / "query_candidates.jsonl").unlink()
    rows = load_jsonl(root / "queries.jsonl")
    next(row for row in rows if row["query_id"] == "partial").pop(missing)
    write_rows(root / "queries.jsonl", rows)
    with pytest.raises(ValueError, match="scope policy is missing|answerability provenance"):
        validate_dataset(root)


def test_unresolved_oracle_scope_blocks_final_freeze_and_preflight_before_models(development_package, monkeypatch):
    root = development_package
    import_review(root, complete_export(root))
    with pytest.raises(ValueError, match="without independent evaluation scope"):
        freeze_dataset(root)
    manifest = json.loads((root / "dataset_manifest.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(preflight, "check_dataset_hashes", lambda _: manifest)
    monkeypatch.setattr(preflight, "check_dependencies", lambda: None)
    blocked_model = Mock(side_effect=AssertionError("provider/model must not run"))
    monkeypatch.setattr(preflight, "check_local_models", blocked_model)
    with pytest.raises(preflight.PreflightError, match="without independent evaluation scope") as error:
        preflight.check_preflight({"split": "development"}, root, root)
    assert error.value.status == "INVALID"
    assert error.value.__suppress_context__
    blocked_model.assert_not_called()


def test_scope_preflight_formats_only_fixed_codes(development_package, monkeypatch):
    root = development_package
    manifest = json.loads((root / "dataset_manifest.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(preflight, "check_dataset_hashes", lambda _: manifest)
    monkeypatch.setattr(preflight, "check_dependencies", lambda: None)
    monkeypatch.setattr(preflight, "validate_dataset", lambda _: None)
    model = Mock(side_effect=AssertionError("provider/model must not run"))
    monkeypatch.setattr(preflight, "check_local_models", model)
    benign_marker = "synthetic document payload marker"
    for failure, expected in (
        (preflight.V2EvaluationScopeError(benign_marker), preflight.V2_SCOPE_BLOCKED_REASON),
        (ValueError(benign_marker), "dataset validation failed: ValueError"),
    ):
        monkeypatch.setattr(preflight, "require_benchmarkable_v2_scope", Mock(side_effect=failure))
        with pytest.raises(preflight.PreflightError) as error:
            preflight.check_preflight({"split": "development"}, root, root)
        assert error.value.status == "INVALID"
        assert str(error.value) == expected
        assert error.value.__suppress_context__
    model.assert_not_called()
