"""Round 3: review import keeps cross-document evidence for corpus_v2, and validation catches
dangling or silently re-cited gold labels (PR #306 review, P1-1).

Every review decision here is synthetic test input (reviewer ``SIM-TEST``), made on a throwaway
copy in ``tmp_path``. Nothing here reviews the AI labels or changes the committed package.
"""
from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pytest

from evaluation.dataset import load_jsonl, validate_dataset
from evaluation.review import import_review

pytest.importorskip("app.domains.ingest.document_loader")

BE_ROOT = Path(__file__).resolve().parents[1]
ROOT = BE_ROOT / "evaluation" / "datasets" / "corpus_v2"
REVIEWER = "SIM-TEST"
CROSS_DOC_PAIRS = {"cv2_a1_q26_pair01", "cv2_a1_q27_pair01", "cv2_b1_q26_pair01"}
SHEETS = ("human_review_queries.csv", "human_review_citations.csv",
          "human_review_contradictions.csv", "human_review_artifacts.csv")


@pytest.fixture
def package(tmp_path, monkeypatch) -> Path:
    # documents.jsonl names sources relative to BE/, so mirror that layout and run from its root.
    dst = tmp_path / "evaluation" / "datasets" / "corpus_v2"
    shutil.copytree(ROOT, dst)
    monkeypatch.chdir(tmp_path)
    return dst


def _rewrite(path: Path, change) -> None:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields, rows = reader.fieldnames, list(reader)
    for row in rows:
        change(row)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _review(root: Path, *, reject_queries=frozenset(), reject_pairs=frozenset(),
            query_edits: dict | None = None) -> Path:
    sheet = root.parents[2] / "review"
    sheet.mkdir()
    for name in SHEETS:
        shutil.copy(root / name, sheet / name)

    def query(row):
        row.update({"reviewer_id": REVIEWER, "review_decision": "approve", "approve_query": "yes",
                    "approve_answerability": "yes", "approve_answer": "yes", "approve_evidence": "yes",
                    "approve_citations": "yes"})
        if row["query_id"] in reject_queries:
            row["review_decision"] = "reject"
        if query_edits and row["query_id"] in query_edits:
            row.update({"review_decision": "edit", **query_edits[row["query_id"]]})

    def claim(row):
        row.update({"reviewer_id": REVIEWER, "review_decision": "approve"})

    def pair(row):
        row.update({"reviewer_id": REVIEWER, "human_rationale": "synthetic test rationale",
                    "review_decision": "reject" if row["pair_id"] in reject_pairs else "approve"})

    _rewrite(sheet / "human_review_queries.csv", query)
    _rewrite(sheet / "human_review_citations.csv", claim)
    _rewrite(sheet / "human_review_contradictions.csv", pair)
    manifest = json.loads((root / "dataset_manifest.json").read_text(encoding="utf-8"))
    (sheet / "human_review_summary.json").write_text(json.dumps({
        "schema_version": "human-review-summary-v1", "reviewer_id": REVIEWER,
        "candidate_package_hash": manifest["candidate_package_hash"],
        "counts": {"complete": True, "dataset_blocked": False},
        "contains_research_performance_metrics": False, "dataset_frozen": False,
    }), encoding="utf-8")
    (sheet / "corpus_approval.json").write_text(json.dumps({
        "schema_version": "corpus-approval-v1", "reviewer_id": REVIEWER,
        "reviewed_at": "2026-12-12T00:00:00+00:00",
        "candidate_package_hash": manifest["candidate_package_hash"],
        "documents": [{"document_id": d["doc_id"], "source_hash": d["sha256"], "include_in_corpus": "yes",
                       "split": d["proposed_split"], "reviewer_note": ""}
                      for d in load_jsonl(root / "documents.jsonl")],
    }), encoding="utf-8")
    return sheet / "human_review_queries.csv"


def _candidates(root: Path) -> dict[str, dict]:
    return {c["query_id"]: c for c in load_jsonl(root / "query_candidates.jsonl")}


def _multi_doc(root: Path) -> set[str]:
    return {q for q, c in _candidates(root).items() if c["benchmark_category"] == "multi_doc"}


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def test_query_sheet_shows_cross_document_evidence(package):
    with (package / "human_review_queries.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = {r["query_id"]: r for r in csv.DictReader(handle)}
    assert "[cv2_a2_huong_dan_thuc_tap] " in rows["cv2_a1_q26"]["candidate_evidence"]
    assert not rows["cv2_a1_q01"]["candidate_evidence"].startswith("[")


def test_review_ui_shows_cross_document_evidence(package):
    from evaluation.review_app import ReviewWorkspace

    items = {i["query_id"]: i for i in ReviewWorkspace(package).items("queries", REVIEWER)}
    assert [v["doc_id"] for v in items["cv2_a1_q26"]["source_views"]] == [
        "cv2_a1_quy_che_dao_tao", "cv2_a1_quy_che_dao_tao", "cv2_a2_huong_dan_thuc_tap"]


def test_import_keeps_cross_document_evidence(package):
    result = import_review(package, _review(package))
    candidate_spans = load_jsonl(package / "candidate_canonical_evidence_spans.jsonl")
    assert result["spans_imported"] == len(candidate_spans)
    assert result["contradictions_imported"] == 4
    queries = {q["query_id"]: q for q in load_jsonl(package / "queries.jsonl")}
    spans = {s["span_id"]: s for s in load_jsonl(package / "canonical_evidence_spans.jsonl")}
    candidates = _candidates(package)
    for qid in _multi_doc(package):
        assert queries[qid]["relevant_doc_ids"] == candidates[qid]["relevant_doc_ids"]
        assert len(queries[qid]["relevant_doc_ids"]) == 2
        assert queries[qid]["evaluation_scope_status"] == "independent_scope_required"
        assert "selected_sources" not in queries[qid]
    multi_doc = _multi_doc(package)
    for qid, candidate in candidates.items():
        assert queries[qid]["answerability_label"] is None
        assert queries[qid]["answerability_label_status"] == "unverified"
        assert queries[qid]["candidate_answerability_label"] == candidate["answerability_label"]
        if qid not in multi_doc:
            assert queries[qid]["selected_sources"] == [candidate["document_id"]]
        if candidate["answerability_label"] == "out_of_scope":
            assert queries[qid]["gold_status"] == "insufficient_evidence"
            assert queries[qid]["gold_answer"] == "" and queries[qid]["relevant_doc_ids"] == []
    # Candidate span numbers survive import, so every reference keeps pointing at the same quote.
    for span in candidate_spans:
        final = spans[span["span_id"].replace("_candidate_s", "_s")]
        assert (final["doc_id"], final["source_start_offset"], final["evidence_text"]) == (
            span["doc_id"], span["start_offset"], span["evidence_text"])
    candidate_claims = {c["answer_or_claim_id"]: c for c in load_jsonl(package / "candidate_citation_annotations.jsonl")}
    for claim in load_jsonl(package / "citation_annotations.jsonl"):
        expected = [s.replace("_candidate_s", "_s") for s in candidate_claims[claim["answer_or_claim_id"]]["supporting_span_ids"]]
        assert claim["supporting_span_ids"] == expected
    b1_q26 = [c for c in load_jsonl(package / "citation_annotations.jsonl") if c["query_id"] == "cv2_b1_q26"]
    assert all(spans[s]["doc_id"] == "cv2_b2_bang_bam" for c in b1_q26 for s in c["supporting_span_ids"][1:])
    for pair in load_jsonl(package / "contradictions.jsonl"):
        assert pair["span_a_id"] in spans and pair["span_b_id"] in spans
    assert {p["span_b_id"] for p in load_jsonl(package / "contradictions.jsonl")} >= {"cv2_a1_q26_s03", "cv2_b1_q26_s02"}
    assert spans["cv2_b1_q26_s02"]["doc_id"] == "cv2_b2_bang_bam"
    checked = validate_dataset(package)
    assert checked["references"]["candidate_cross_check"] == "pass"
    assert checked["references"]["contradictions"] == 4


def test_import_refuses_pair_whose_query_was_rejected(package):
    review = _review(package, reject_queries=_multi_doc(package))
    with pytest.raises(ValueError, match="contradiction cv2_a1_q26_pair01: span_a_id"):
        import_review(package, review)
    assert load_jsonl(package / "queries.jsonl") == []
    assert load_jsonl(package / "contradictions.jsonl") == []


def test_import_after_rejecting_multi_doc_items_and_their_pairs(package):
    result = import_review(package, _review(package, reject_queries=_multi_doc(package), reject_pairs=CROSS_DOC_PAIRS))
    assert result["queries_imported"] == 300 - 30 and result["contradictions_imported"] == 1
    assert validate_dataset(package)["references"]["candidate_cross_check"] == "pass"


def test_import_refuses_pair_whose_span_was_corrected_away(package):
    candidate = _candidates(package)["cv2_b5_q14"]
    first_only = [candidate["candidate_evidence_spans"][0]]
    review = _review(package, query_edits={"cv2_b5_q14": {"corrected_evidence_json": json.dumps(first_only, ensure_ascii=False)}})
    with pytest.raises(ValueError, match="cv2_b5_q14_c01 references span 'cv2_b5_q14_candidate_s02'"):
        import_review(package, review)


def test_corrected_evidence_may_name_a_second_document(package):
    candidate = _candidates(package)["cv2_a1_q26"]
    own = [{**s, "doc_id": candidate["document_id"]} for s in candidate["candidate_evidence_spans"]]
    corrected = list(reversed(own + candidate["candidate_cross_document_evidence_spans"]))
    import_review(package, _review(package, query_edits={
        "cv2_a1_q26": {"corrected_evidence_json": json.dumps(corrected, ensure_ascii=False)}}))
    query = next(q for q in load_jsonl(package / "queries.jsonl") if q["query_id"] == "cv2_a1_q26")
    assert query["evidence_source"] == "reviewer_corrected"
    assert query["relevant_doc_ids"] == ["cv2_a1_quy_che_dao_tao", "cv2_a2_huong_dan_thuc_tap"]
    spans = {s["span_id"]: s for s in load_jsonl(package / "canonical_evidence_spans.jsonl") if s["query_id"] == "cv2_a1_q26"}
    assert spans["cv2_a1_q26_s01"]["doc_id"] == "cv2_a2_huong_dan_thuc_tap"  # renumbered in corrected order
    # Claims that cite candidate spans follow the same quote, not the same number.
    for claim in (c for c in load_jsonl(package / "citation_annotations.jsonl") if c["query_id"] == "cv2_a1_q26"):
        assert sorted(claim["supporting_span_ids"]) == ["cv2_a1_q26_s01", "cv2_a1_q26_s02", "cv2_a1_q26_s03"]
    pair = next(p for p in load_jsonl(package / "contradictions.jsonl") if p["pair_id"] == "cv2_a1_q26_pair01")
    assert spans[pair["span_b_id"]]["doc_id"] == "cv2_a2_huong_dan_thuc_tap"
    validate_dataset(package)


def test_corrected_evidence_from_another_split_is_refused(package):
    candidate = _candidates(package)["cv2_a1_q26"]
    foreign = load_jsonl(package / "candidate_canonical_evidence_spans.jsonl")
    test_span = next(s for s in foreign if s["doc_id"] == "cv2_b1_quy_dinh_thu_vien")
    corrected = [{**candidate["candidate_evidence_spans"][0], "doc_id": candidate["document_id"]},
                 {k: test_span[k] for k in ("doc_id", "locator", "start_offset", "end_offset", "evidence_text")}]
    review = _review(package, query_edits={"cv2_a1_q26": {"corrected_evidence_json": json.dumps(corrected, ensure_ascii=False)}})
    with pytest.raises(ValueError, match="is in another split"):
        import_review(package, review)


# The next tests rebuild the shape the old importer produced (PR #306 review, P1-1) and check that
# validate_dataset now rejects it. Before this change validate_dataset passed on all of them.

def _imported(package) -> Path:
    import_review(package, _review(package))
    for name, marker in (("queries.jsonl", "evidence_source"), ("citation_annotations.jsonl", "supporting_span_ids_source")):
        _write(package / name, [{k: v for k, v in r.items() if k != marker} for r in load_jsonl(package / name)])
    return package


def test_validation_rejects_dangling_contradiction_span(package):
    root = _imported(package)
    pairs = load_jsonl(root / "contradictions.jsonl")
    pairs[0]["span_b_id"] = pairs[0]["span_b_id"][:-2] + "09"
    _write(root / "contradictions.jsonl", pairs)
    with pytest.raises(ValueError, match="does not exist in canonical_evidence_spans.jsonl"):
        validate_dataset(root)


def test_validation_rejects_claim_recited_to_primary_spans(package):
    root = _imported(package)
    spans = {s["span_id"]: s for s in load_jsonl(root / "canonical_evidence_spans.jsonl")}
    primary = _candidates(root)["cv2_b1_q26"]["document_id"]
    claims = load_jsonl(root / "citation_annotations.jsonl")
    for claim in claims:
        if claim["query_id"] == "cv2_b1_q26":
            claim["supporting_span_ids"] = [s for s in claim["supporting_span_ids"]
                                            if spans[s]["doc_id"] == primary]
    _write(root / "citation_annotations.jsonl", claims)
    with pytest.raises(ValueError, match="claim cv2_b1_q26_c01: supporting spans differ .* stays 'full'"):
        validate_dataset(root)


def test_validation_rejects_old_import_that_dropped_second_document(package):
    root = _imported(package)
    candidates = _candidates(root)
    spans = load_jsonl(root / "canonical_evidence_spans.jsonl")
    kept = [s for s in spans if s["doc_id"] == candidates[s["query_id"]]["document_id"]]
    kept_ids = {s["span_id"] for s in kept}
    queries = load_jsonl(root / "queries.jsonl")
    for query in queries:
        if query["gold_status"] == "answerable":
            query["relevant_doc_ids"] = [candidates[query["query_id"]]["document_id"]]
    claims = load_jsonl(root / "citation_annotations.jsonl")
    for claim in claims:
        claim["supporting_span_ids"] = [s for s in claim["supporting_span_ids"] if s in kept_ids]
    pairs = [p for p in load_jsonl(root / "contradictions.jsonl")
             if p["span_a_id"] in kept_ids and p["span_b_id"] in kept_ids]
    for name, rows in (("canonical_evidence_spans.jsonl", kept), ("queries.jsonl", queries),
                       ("citation_annotations.jsonl", claims), ("contradictions.jsonl", pairs)):
        _write(root / name, rows)
    with pytest.raises(ValueError, match="cross-document evidence was dropped"):
        validate_dataset(root)



def test_corrected_evidence_in_another_document_outside_explicit_scope_is_refused(package):
    candidate = _candidates(package)["cv2_a1_q26"]
    # Third member of the same split: present in the corpus, not selected for this item.
    spans = load_jsonl(package / "candidate_canonical_evidence_spans.jsonl")
    third = next(s for s in spans if s["doc_id"] == "cv2_a3_tang_giao_van")
    corrected = [{**candidate["candidate_evidence_spans"][0], "doc_id": candidate["document_id"]},
                 candidate["candidate_cross_document_evidence_spans"][0],
                 {k: third[k] for k in ("doc_id", "locator", "start_offset", "end_offset", "evidence_text")}]
    review = _review(package, query_edits={"cv2_a1_q26": {"corrected_evidence_json": json.dumps(corrected)}})
    with pytest.raises(ValueError, match="is outside selected sources"):
        import_review(package, review)
    assert not load_jsonl(package / "queries.jsonl")


def test_corrected_duplicate_evidence_is_refused(package):
    candidate = _candidates(package)["cv2_a1_q26"]
    span = candidate["candidate_evidence_spans"][0]
    review = _review(package, query_edits={"cv2_a1_q26": {"corrected_evidence_json": json.dumps([span, span])}})
    with pytest.raises(ValueError, match="duplicate evidence span"):
        import_review(package, review)



def test_validation_rejects_missing_imported_source_selection(package):
    root = _imported(package)
    queries = load_jsonl(root / "queries.jsonl")
    next(q for q in queries if q["query_id"] == "cv2_a1_q01").pop("selected_sources")
    _write(root / "queries.jsonl", queries)
    with pytest.raises(ValueError, match="selected sources must be a nonempty list"):
        validate_dataset(root)
