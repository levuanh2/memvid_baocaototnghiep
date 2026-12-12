"""Independent v2 governance checks; reports candidates without relabelling them."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path


def _normalize(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold()))


def audit(documents, queries, spans, citations, *, expected_size=300, human_floor=150):
    issues = []

    def add(code, *ids, severity="error"):
        issues.append({"code": code, "ids": list(ids), "severity": severity})

    for label, rows, key in (("document", documents, "doc_id"), ("query", queries, "query_id"),
                             ("span", spans, "span_id")):
        for identifier, count in Counter(r.get(key) for r in rows).items():
            if not identifier or count > 1:
                add(f"duplicate_or_missing_{label}_id", identifier)
    docs = {d.get("doc_id"): d for d in documents}
    qs = {q.get("query_id"): q for q in queries}
    ss = {s.get("span_id"): s for s in spans}
    groups = {}
    for d in documents:
        did = d.get("doc_id")
        if d.get("origin_type") not in {"public", "self_made", "synthetic"} or not d.get("license"):
            add("invalid_corpus_provenance", did)
        source = str(d.get("source") or "")
        if source.startswith(("/app/", "\\app\\")) or ".." in Path(source).parts or Path(source).is_absolute():
            add("unsafe_source_path", did)
        for key in ("duplicate_group", "sha256"):
            if d.get(key):
                group = groups.setdefault((key, d[key]), set())
                group.add(d.get("split"))
                if len(group) > 1:
                    add("corpus_split_leakage", did)
    for i, q in enumerate(queries):
        qid = q.get("query_id")
        text = _normalize(str(q.get("query") or ""))
        if not text:
            add("empty_question", qid)
        if q.get("split") not in {"development", "test"}:
            add("invalid_split", qid)
        for other in queries[:i]:
            other_text = _normalize(str(other.get("query") or ""))
            a, b = set(text.split()), set(other_text.split())
            if text == other_text:
                add("duplicate_question", other.get("query_id"), qid)
            elif a and b and len(a & b) / len(a | b) >= .85:
                add("near_duplicate_question", other.get("query_id"), qid, severity="review")
        relevant = q.get("relevant_doc_ids") or []
        for did in relevant:
            if did not in docs:
                add("unknown_gold_document", qid, did)
            elif docs[did].get("split") != q.get("split"):
                add("query_document_split_leakage", qid, did)
        evidence = [s for s in spans if s.get("query_id") == qid]
        if q.get("gold_status") == "answerable":
            if not q.get("gold_answer") or not relevant or not evidence:
                add("answerable_missing_gold", qid)
            if q.get("benchmark_category") == "multi_doc" and (
                len(set(relevant)) < 2 or set(relevant) - {s.get("doc_id") for s in evidence}
            ):
                add("incomplete_multidoc_evidence", qid)
        elif q.get("gold_status") == "insufficient_evidence":
            if q.get("gold_answer") or evidence or relevant:
                add("unanswerable_has_gold", qid)
        elif q.get("gold_status") == "ambiguous":
            if not q.get("ambiguity"):
                add("ambiguous_missing_rationale", qid)
        else:
            add("invalid_answerability", qid)
    for label, rows, id_key in (("query", queries, "query_id"), ("span", spans, "span_id"),
                               ("citation", citations, "answer_or_claim_id")):
        for row in rows:
            provenance = row.get("label_provenance")
            status = row.get("annotation_status")
            if status in {"human_validated", "adjudicated"}:
                if provenance != "human_verified" or not row.get("reviewer_id") or not row.get("reviewed_at"):
                    add("unsubstantiated_human_label", label, row.get(id_key))
            elif status != "candidate" or provenance not in {"ai_generated", "pending_human_review"}:
                add("invalid_annotation_provenance", label, row.get(id_key))
    for span in spans:
        sid, qid, did = span.get("span_id"), span.get("query_id"), span.get("doc_id")
        if qid not in qs or did not in docs:
            add("unresolved_span", sid)
            continue
        if did not in (qs[qid].get("relevant_doc_ids") or []):
            add("span_outside_gold_documents", sid)
        expected = hashlib.sha256(str(span.get("evidence_text") or "").encode()).hexdigest()
        if not span.get("evidence_text") or expected != span.get("evidence_text_sha256"):
            add("span_hash_mismatch", sid)
    for c in citations:
        qid = c.get("query_id")
        refs = c.get("supporting_span_ids") or []
        if qid not in qs or any(s not in ss or ss[s].get("query_id") != qid for s in refs):
            add("invalid_citation_mapping", qid, c.get("answer_or_claim_id"))
        if c.get("support_label") == "supported" and not refs:
            add("supported_claim_without_span", qid)
    human = sum(q.get("label_provenance") == "human_verified"
                and q.get("annotation_status") in {"human_validated", "adjudicated"}
                and bool(q.get("reviewer_id")) and bool(q.get("reviewed_at")) for q in queries)
    pending = sum(q.get("label_provenance") == "pending_human_review" for q in queries)
    if len(queries) != expected_size:
        add("dataset_size", len(queries), expected_size)
    if human < expected_size and pending < human_floor:
        add("human_review_preparation_floor", pending, human_floor)
    categories = dict(Counter(q.get("benchmark_category", "unknown") for q in queries))
    if len(categories) <= 1 and queries:
        add("category_imbalance", severity="review")
    return {"status": "INVALID" if any(x["severity"] == "error" for x in issues)
            else "PARTIAL" if human < expected_size or issues else "SUCCESS",
            "query_count": len(queries), "human_verified_count": human,
            "pending_human_review_count": pending, "categories": categories, "issues": issues,
            "limitations": ["Heuristic near-duplicates need adjudication.",
                            "Gold support and Vietnamese wording require human review.",
                            "Span hash alone does not verify canonical offsets or semantics."]}


def audit_directory(root):
    root = Path(root)
    names = ("documents.jsonl", "queries.jsonl", "canonical_evidence_spans.jsonl", "citation_annotations.jsonl")
    if any(not (root / name).is_file() for name in names):
        return {"status": "NOT RUN", "reason": "required dataset files missing"}
    from evaluation.dataset import load_jsonl, validate_dataset
    from evaluation.preflight import check_dataset_hashes
    report = audit(*(load_jsonl(root / name) for name in names))
    try:
        validate_dataset(root)
        manifest = json.loads((root / "dataset_manifest.json").read_text())
        if manifest.get("status") == "frozen":
            check_dataset_hashes(root)
            report["hash_verification"] = "SUCCESS"
        else:
            report["hash_verification"] = "NOT RUN: candidate dataset is not frozen"
            if report["status"] == "SUCCESS":
                report["status"] = "PARTIAL"
    except Exception as exc:
        report["status"] = "INVALID"
        report["issues"].append({"code": "repository_schema_or_hash_validation", "exception_type": type(exc).__name__})
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    report = audit_directory(args.dataset)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    raise SystemExit(0 if report["status"] == "SUCCESS" else 2)
