"""Round 3: integrity checks for the AI-drafted corpus_v2 candidate package (300 questions).

The package is AI-generated (label_source = "ai"). These tests check structure, provenance
honesty and leakage; they say nothing about label correctness, which needs human review.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import pytest

from evaluation.dataset import FINAL_STATUSES, REQUIRED, freeze_dataset, load_jsonl, validate_dataset
from evaluation.scripts import build_corpus_v2 as builder

BE_ROOT = Path(__file__).resolve().parents[1]
ROOT = BE_ROOT / "evaluation" / "datasets" / "corpus_v2"
NEAR_DUP_RATIO = 0.85      # difflib ratio on normalized text
NEAR_DUP_JACCARD = 0.60    # character 3-gram Jaccard on normalized text


@pytest.fixture(autouse=True)
def _be_cwd(monkeypatch):
    # documents.jsonl stores sources relative to BE/, as dataset.freeze_corpus expects.
    monkeypatch.chdir(BE_ROOT)


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads((ROOT / "dataset_manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def items() -> list[dict]:
    return load_jsonl(ROOT / "query_candidates.jsonl")


@pytest.fixture(scope="module")
def documents() -> dict[str, dict]:
    return {d["doc_id"]: d for d in load_jsonl(ROOT / "documents.jsonl")}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def _grams(text: str, k: int = 3) -> set[str]:
    padded = f" {text} "
    return {padded[i:i + k] for i in range(len(padded) - k + 1)}


def _all_spans(item: dict) -> list[dict]:
    own = [{"doc_id": item["document_id"], **s} for s in item["candidate_evidence_spans"]]
    return own + item["candidate_cross_document_evidence_spans"]


def test_existing_loader_accepts_package(items):
    result = validate_dataset(ROOT)
    assert result["leakage_check"] == "pass"
    assert result["candidate_package"]["status"] == "candidate_only_valid"
    assert result["candidate_package"]["queries"] == 300
    assert len(items) == 300


def test_freeze_refuses_ai_candidates():
    with pytest.raises(ValueError):
        freeze_dataset(ROOT)


def test_ids_unique_and_split_sizes(items, manifest):
    ids = [i["query_id"] for i in items]
    assert len(set(ids)) == 300
    assert Counter(i["split"] for i in items) == {"development": 150, "test": 150}
    assert manifest["candidate_split_distribution"] == {"development": 150, "test": 150}
    for split in ("development", "test"):
        cats = Counter(i["benchmark_category"] for i in items if i["split"] == split)
        assert cats == builder.CATEGORY_PLAN
        assert manifest["candidate_benchmark_category_by_split"][split] == dict(sorted(cats.items()))


def test_split_is_document_disjoint(items, documents, manifest):
    dev = {d for d, r in documents.items() if r["split"] == "development"}
    test = {d for d, r in documents.items() if r["split"] == "test"}
    assert dev and test and not dev & test
    assert sorted(dev) == manifest["split_policy"]["development_documents"]
    assert sorted(test) == manifest["split_policy"]["test_documents"]
    assert manifest["split_policy"]["test_is_held_out"] is True
    assert "held out" in manifest["split_policy"]["test_use_policy"]
    for item in items:
        assert documents[item["document_id"]]["split"] == item["split"]
        for doc_id in set(item["relevant_doc_ids"]) | set(item["selected_doc_ids"]):
            assert documents[doc_id]["split"] == item["split"], item["query_id"]
        for span in _all_spans(item):
            assert documents[span["doc_id"]]["split"] == item["split"], item["query_id"]
    assert builder.cluster_splits() == manifest["split_policy"]["assignment"]


def test_no_duplicate_or_near_duplicate_questions_across_splits(items):
    norm = [(_norm(i["query"]), i) for i in items]
    assert len({n for n, _ in norm}) == 300, "exact duplicate question text"
    dev = [(n, _grams(n)) for n, i in norm if i["split"] == "development"]
    test = [(n, _grams(n)) for n, i in norm if i["split"] == "test"]
    offenders = []
    for a, ga in dev:
        for b, gb in test:
            jaccard = len(ga & gb) / len(ga | gb)
            if jaccard >= NEAR_DUP_JACCARD or SequenceMatcher(None, a, b).ratio() >= NEAR_DUP_RATIO:
                offenders.append((a, b))
    assert not offenders, offenders[:5]


def test_gold_quotes_are_verbatim_in_named_source(items, documents, manifest):
    units = {u["doc_id"]: u for u in load_jsonl(ROOT / "source_units.jsonl")}
    raw = {}
    for doc_id, doc in documents.items():
        data = (BE_ROOT / doc["source"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == doc["sha256"] == manifest["corpus"]["files"][doc["source"]]
        raw[doc_id] = unicodedata.normalize("NFC", data.decode("utf-8"))
        assert units[doc_id]["text"] == builder.unit_text(raw[doc_id])
        assert hashlib.sha256(units[doc_id]["text"].encode()).hexdigest() == units[doc_id]["text_sha256"]
    checked = 0
    for item in items:
        for span in _all_spans(item):
            quote = span["evidence_text"]
            assert quote and quote in raw[span["doc_id"]], (item["query_id"], quote[:60])
            assert units[span["doc_id"]]["text"][span["start_offset"]:span["end_offset"]] == quote
            assert hashlib.sha256(quote.encode()).hexdigest() == span["evidence_text_sha256"]
            checked += 1
    spans = load_jsonl(ROOT / "candidate_canonical_evidence_spans.jsonl")
    assert checked == len(spans) > 300
    for span in spans:
        assert span["evidence_text"] in raw[span["doc_id"]]


def test_spans_bridge_to_production_canonical_extraction(documents):
    evidence = pytest.importorskip("evaluation.evidence")
    pytest.importorskip("app.domains.ingest.document_loader")
    units = {u["doc_id"]: u for u in load_jsonl(ROOT / "source_units.jsonl")}
    records = {d: evidence.canonical_record_for_document(doc) for d, doc in documents.items()}
    for span in load_jsonl(ROOT / "candidate_canonical_evidence_spans.jsonl"):
        bridged = evidence.bridge_span_to_canonical(
            span, doc_id=span["doc_id"], source_unit=units[span["doc_id"]], canonical_record=records[span["doc_id"]])
        assert bridged["evidence_text"] == span["evidence_text"]


def test_provenance_is_ai_and_never_human_validated(items, documents, manifest):
    candidate_files = ["query_candidates.jsonl", "candidate_canonical_evidence_spans.jsonl",
                       "candidate_citation_annotations.jsonl", "candidate_contradictions.jsonl", "documents.jsonl"]
    for name in candidate_files:
        for row in load_jsonl(ROOT / name):
            assert row["label_source"] == "ai", name
            assert row["annotation_status"] == "candidate", name
            assert row["annotation_status"] not in FINAL_STATUSES
            assert not str(row.get("label_provenance", "")).startswith("human")
            assert row.get("review_status", "ai_draft") in {"ai_draft", "needs_human_review"}
    for name in sorted(set(REQUIRED) - {"documents.jsonl"}):  # human-imported labels only
        assert (ROOT / name).read_text(encoding="utf-8") == "", name
    assert manifest["label_source"] == "ai" and manifest["human_validated_count"] == 0
    assert manifest["status"] != "frozen" and manifest["freeze_blocked"] is True
    assert "candidate_unverified" in manifest["results_policy"]
    for item in items:
        expected = "pending_human_review" if item["review_status"] == "needs_human_review" else "ai_generated"
        assert item["label_provenance"] == expected


def test_human_review_batch(items, manifest):
    flagged = sorted(i["query_id"] for i in items if i["review_status"] == "needs_human_review")
    assert len(flagged) >= 150
    assert manifest["pending_human_review_count"] == len(flagged)
    assert manifest["provenance_counts"] == {"ai_generated": 300 - len(flagged), "pending_human_review": len(flagged)}
    for split in ("development", "test"):
        assert sum(1 for i in items if i["split"] == split and i["review_status"] == "needs_human_review") >= 75
    with (ROOT / "review_priority_batch.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert sorted(r["query_id"] for r in rows) == flagged
    assert all(r["gold_evidence"] or r["answerability_label"] in {"unanswerable", "out_of_scope", "ambiguous"} for r in rows)


def test_answerability_matches_manifest_and_contract(items, manifest):
    assert dict(sorted(Counter(i["answerability"] for i in items).items())) == manifest["candidate_answerability_distribution"]
    labels = Counter(i["answerability_label"] for i in items)
    assert dict(sorted(labels.items())) == manifest["candidate_answerability_label_distribution"]
    assert labels["unanswerable"] + labels["out_of_scope"] + labels["ambiguous"] >= 45
    assert labels["partially_answerable"] >= 10
    for item in items:
        assert item["reference_answer"], item["query_id"]
        if item["answerability"] == "answerable":
            assert item["candidate_answer"] and item["candidate_evidence_spans"]
            assert item["rubric"]["citation_required"] is True
        else:
            assert not item["candidate_answer"] and not _all_spans(item)
            assert item["rubric"]["abstention_expected"] or item["rubric"]["clarification_expected"]
        if item["answerability_label"] == "partially_answerable":
            assert item["rubric"]["unsupported_part"]
        if item["answerability"] == "ambiguous":
            assert item["ambiguity_reason"] and len(item["acceptable_interpretations"]) >= 2
        if item["benchmark_category"] == "multi_doc":
            assert len(item["relevant_doc_ids"]) >= 2
        if item["benchmark_category"] == "out_of_scope_topic_summary":
            assert item["answerability_label"] == "out_of_scope"


def test_manifest_file_hashes_match_working_tree(manifest):
    for name, digest in manifest["candidate_package_file_hashes"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name


def test_builder_reproduces_committed_package(tmp_path):
    builder.build(tmp_path)
    committed = sorted(p.name for p in ROOT.iterdir() if p.is_file() and not p.name.startswith("."))
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == committed
    for name in committed:
        assert (tmp_path / name).read_bytes() == (ROOT / name).read_bytes(), name


def test_false_premise_items_expect_premise_rejection(items):
    # One contract (spec D4 row 9): the system rejects the premise; no gold evidence, no retrieval gold.
    premise = [i for i in items if i["question_type"] == "false_premise"]
    assert len(premise) == 10
    for item in premise:
        assert item["answerability"] == "insufficient_evidence" and item["answerability_label"] == "unanswerable"
        assert item["rubric"]["premise_rejection_expected"] is True
        assert item["rubric"]["abstention_expected"] is True
        assert builder.FALSE_PREMISE_TRAP in item["rubric"]["must_not_include"]
        assert not _all_spans(item) and not item["candidate_answer"]
    assert not any(i["rubric"]["premise_rejection_expected"] for i in items if i["question_type"] != "false_premise")


def test_claim_support_check_sheet_lists_low_overlap_claims():
    with (ROOT / "review_claim_support_check.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    claims = {c["answer_or_claim_id"]: c for c in load_jsonl(ROOT / "candidate_citation_annotations.jsonl")}
    assert rows and all(r["claim_id"] in claims for r in rows)
    assert all(float(r["lexical_overlap"]) < builder.CLAIM_OVERLAP_CHECK for r in rows)
    # No candidate claim is a rubric note about what a good answer must contain.
    assert not any(c["claim"].startswith("Câu trả lời tốt") for c in claims.values())



def test_v2_read_only_audit_reports_real_candidate_counts():
    from evaluation.scripts.audit_corpus_v2 import audit
    result = audit(ROOT)
    assert result["query_count"] == 300
    assert result["review_priority"]["count"] == 156
    assert result["review_priority"]["decisions_recorded"] == 0
    assert result["evidence_spans_validated"] == 490
    assert result["multi_document"] == {"complete_items": 30, "cross_document_spans_validated": 34}
    assert not result["exact_duplicate_pairs"]
    assert not any(result["split_leakage"].values())


@pytest.mark.parametrize(("mutation", "message"), [
    ("missing_source", "evidence document is missing or outside selected sources"),
    ("source_alias", "is not an eligible document ID"),
    ("bad_quote", "evidence text/offset mismatch"),
    ("duplicate_span", "duplicate evidence span"),
    ("scope_omits_second", "evidence document is missing or outside selected sources"),
])
def test_v2_validator_refuses_malformed_cross_document_metadata(tmp_path, items, mutation, message):
    import copy
    import shutil
    from evaluation.dataset import validate_candidate_package

    root = tmp_path / "package"
    shutil.copytree(ROOT, root)
    rows = copy.deepcopy(items)
    q = next(r for r in rows if r["query_id"] == "cv2_a1_q26")
    cross = q["candidate_cross_document_evidence_spans"]
    if mutation == "missing_source":
        cross[0].pop("doc_id")
    elif mutation == "source_alias":
        q["selected_doc_ids"][1] += ".md"
    elif mutation == "bad_quote":
        cross[0]["evidence_text"] = "unsupported placeholder"
    elif mutation == "duplicate_span":
        cross.append(cross[0])
    else:
        q["selected_doc_ids"] = [q["document_id"]]
    (root / "query_candidates.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        validate_candidate_package(root)
