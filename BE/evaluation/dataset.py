from __future__ import annotations

import json
import argparse
import hashlib
import csv
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

DATASET_SCHEMA_VERSION = "memvid-research-dataset-v1"

REQUIRED = {
    "documents.jsonl": {"doc_id", "source", "format", "language", "length", "structure_quality", "scan_status", "domain", "duplicate_group", "eligible_for_study", "annotation_status"},
    "queries.jsonl": {"query_id", "query", "query_type", "language", "relevant_doc_ids", "gold_status", "gold_answer", "difficulty", "ambiguity", "requires_multi_chunk", "requires_hierarchical_context", "contradiction_case", "split", "annotation_status"},
    "citation_annotations.jsonl": {"query_id", "answer_or_claim_id", "claim", "supporting_span_ids", "support_label", "annotation_status"},
    "contradictions.jsonl": {"span_a_id", "span_b_id", "label", "notes", "human_rationale", "annotation_status"},
    "artifact_annotations.jsonl": {"document_id", "evaluation_scope", "important_concepts", "important_sections", "expected_relations", "annotator", "annotation_status"},
    "canonical_evidence_spans.jsonl": {"span_id", "query_id", "doc_id", "locator", "evidence_text", "evidence_text_sha256", "annotation_status"},
    "representation_qrels.jsonl": {"query_id", "span_id", "representation_id", "chunk_id", "mapping_rule_version", "annotation_status"},
}

ANNOTATION_STATUSES = {"candidate", "human_validated", "adjudicated", "excluded"}
FINAL_STATUSES = {"human_validated", "adjudicated"}


V2_ANSWERABILITY = {
    "answerable": "answerable", "partially_answerable": "answerable",
    "ambiguous": "ambiguous", "unanswerable": "insufficient_evidence",
    "out_of_scope": "insufficient_evidence",
}


V2_PRIMARY_SCOPE = "primary_document"
V2_SCOPE_UNRESOLVED = "independent_scope_required"
V2_SCOPE_BLOCKED_REASON = "Corpus v2 includes items without independent evaluation scope; benchmark not run"
V2_CANDIDATE_PROVENANCE = {"ai_draft": "ai_generated", "needs_human_review": "pending_human_review"}


def is_corpus_v2(manifest: dict) -> bool:
    # Existing freeze-corpus versions could write corpus_v1.0, so preserve the corpus ID check.
    version = manifest.get("corpus_version")
    return (manifest.get("dataset_id") == "corpus_v2" or version == "corpus_v2"
            or isinstance(version, str) and version.startswith(("corpus_v2-", "corpus_v2.")))


def reviewed_v2_answerability_label(value: object, coarse_status: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or V2_ANSWERABILITY.get(value) != coarse_status:
        raise ValueError("reviewed answerability label must agree with the approved coarse status")
    return value


def v2_needs_independent_scope(candidate: dict) -> bool:
    # Historical selected_doc_ids were derived from evidence; they can trigger quarantine,
    # but must not become execution input. Scope for all other items is the primary document.
    return candidate.get("benchmark_category") == "multi_doc" or len(candidate["selected_doc_ids"]) > 1


class V2EvaluationScopeError(ValueError):
    """An item in the requested dataset lacks an independent scope."""


def require_benchmarkable_v2_scope(root: Path, manifest: dict, *, split: str | None = None) -> None:
    if is_corpus_v2(manifest) and any(
        row.get("evaluation_scope_status") != V2_PRIMARY_SCOPE
        for row in load_jsonl(root / "queries.jsonl") if split is None or row["split"] == split
    ):
        raise V2EvaluationScopeError(V2_SCOPE_BLOCKED_REASON)


def validate_selected_sources(value, documents: dict, split: str, qid: str) -> list[str]:
    """Validate benchmark input against stable IDs used by the index builder.

    Neither filenames nor source aliases qualify as canonical document IDs.
    This is evaluation data validation, not runtime authorization.
    """
    if not isinstance(value, list) or not value or any(not isinstance(v, str) or not v for v in value):
        raise ValueError(f"query {qid}: selected sources must be a nonempty list of document IDs")
    if len(set(value)) != len(value):
        raise ValueError(f"query {qid}: duplicate selected source ID")
    for doc_id in value:
        doc = documents.get(doc_id)
        if not doc or not doc.get("eligible_for_study"):
            raise ValueError(f"query {qid}: selected source {doc_id!r} is not an eligible document ID")
        if (doc.get("split") or doc.get("proposed_split")) != split:
            raise ValueError(f"query {qid}: selected source {doc_id!r} is in another split")
    return list(value)


def validate_candidate_package(root: Path) -> dict:
    """Validate annotation aids without treating them as final research labels."""
    root = Path(root)
    candidate_path = root / "query_candidates.jsonl"
    if not candidate_path.exists():
        return {}
    documents = {d["doc_id"]: d for d in load_jsonl(root / "documents.jsonl")}
    units = {
        (u["doc_id"], json.dumps(u["locator"], ensure_ascii=False, sort_keys=True)): u
        for u in load_jsonl(root / "source_units.jsonl")
    }
    queries = load_jsonl(candidate_path)
    query_ids: set[str] = set()
    v2_ids: set[str] = set()
    expected: Counter = Counter()
    answerability = {"answerable", "ambiguous", "insufficient_evidence"}
    for row in queries:
        qid = row.get("query_id")
        if not qid or qid in query_ids:
            raise ValueError(f"candidate query_id missing or duplicate: {qid!r}")
        query_ids.add(qid)
        if row.get("annotation_status") != "candidate":
            raise ValueError(f"candidate query {qid}: annotation_status must be candidate")
        if row.get("document_id") not in documents or not documents[row["document_id"]].get("eligible_for_study"):
            raise ValueError(f"candidate query {qid}: unknown/ineligible document")
        if row.get("answerability") not in answerability:
            raise ValueError(f"candidate query {qid}: invalid answerability")
        primary = row["document_id"]
        spans = [{**span, "doc_id": primary} for span in row.get("candidate_evidence_spans") or []]
        spans.extend(row.get("candidate_cross_document_evidence_spans") or [])
        selected = None
        if "selected_doc_ids" in row:
            v2_ids.add(qid)
            selected = validate_selected_sources(row["selected_doc_ids"], documents, row["split"], qid)
            if primary not in selected:
                raise ValueError(f"candidate query {qid}: primary document is not a selected source")
            if V2_ANSWERABILITY.get(row.get("answerability_label")) != row["answerability"]:
                raise ValueError(f"candidate query {qid}: inconsistent answerability label")
        if row["answerability"] == "answerable" and (not row.get("candidate_answer") or not spans):
            raise ValueError(f"candidate query {qid}: answerable proposal needs answer and evidence")
        if row["answerability"] != "answerable" and (row.get("candidate_answer") or spans):
            raise ValueError(f"candidate query {qid}: non-answerable proposal must not carry gold-like answer/evidence")
        seen: set[tuple] = set()
        for span in spans:
            doc_id = span.get("doc_id")
            if not doc_id or (selected is not None and doc_id not in selected):
                raise ValueError(f"candidate query {qid}: evidence document is missing or outside selected sources")
            locator = json.dumps(span.get("locator"), ensure_ascii=False, sort_keys=True)
            unit = units.get((doc_id, locator))
            start, end = span.get("start_offset"), span.get("end_offset")
            if unit is None or type(start) is not int or type(end) is not int or not 0 <= start < end <= len(unit["text"]):
                raise ValueError(f"candidate query {qid}: unresolved evidence locator/offset")
            quote = unit["text"][start:end]
            if quote != span.get("evidence_text"):
                raise ValueError(f"candidate query {qid}: evidence text/offset mismatch")
            digest = span.get("evidence_text_sha256")
            if digest is not None and hashlib.sha256(quote.encode("utf-8")).hexdigest() != digest:
                raise ValueError(f"candidate query {qid}: evidence hash mismatch")
            key = (doc_id, locator, start, end)
            if key in seen:
                raise ValueError(f"candidate query {qid}: duplicate evidence span")
            seen.add(key)
            if selected is not None:
                expected[(qid, *key, quote, digest)] += 1
        if selected is not None:
            if sorted({span["doc_id"] for span in spans}) != sorted(row.get("relevant_doc_ids") or []):
                raise ValueError(f"candidate query {qid}: relevant documents do not match evidence")
            if row.get("benchmark_category") == "multi_doc" and len({span["doc_id"] for span in spans}) < 2:
                raise ValueError(f"candidate query {qid}: multi-document evidence is incomplete")
    candidate_spans = load_jsonl(root / "candidate_canonical_evidence_spans.jsonl")
    span_ids = {s["span_id"] for s in candidate_spans}
    if len(span_ids) != len(candidate_spans) or any(s.get("query_id") not in query_ids for s in candidate_spans):
        raise ValueError("candidate span IDs are duplicate or reference unknown queries")
    actual = Counter(
        (s["query_id"], s.get("doc_id"), json.dumps(s.get("locator"), ensure_ascii=False, sort_keys=True),
         s.get("start_offset"), s.get("end_offset"), s.get("evidence_text"), s.get("evidence_text_sha256"))
        for s in candidate_spans if s["query_id"] in v2_ids
    )
    if actual != expected:
        raise ValueError("canonical candidate span table does not match the query evidence")

    claims = load_jsonl(root / "candidate_citation_annotations.jsonl")
    if any(c.get("query_id") not in query_ids or any(s not in span_ids for s in c.get("supporting_span_ids", [])) for c in claims):
        raise ValueError("candidate claim references unknown query/span")
    span_query = {s["span_id"]: s.get("query_id") for s in candidate_spans}
    if any(span_query[s] != c.get("query_id") for c in claims for s in c.get("supporting_span_ids", [])):
        raise ValueError("candidate claim cites a span of another query")
    contradictions = load_jsonl(root / "candidate_contradictions.jsonl")
    if any(p.get("span_a_id") not in span_ids or p.get("span_b_id") not in span_ids for p in contradictions):
        raise ValueError("candidate contradiction references unknown span")
    if any(p.get("query_id") and {span_query[p["span_a_id"]], span_query[p["span_b_id"]]} != {p["query_id"]}
           for p in contradictions):
        raise ValueError("candidate contradiction cites a span of another query")
    artifacts = load_jsonl(root / "candidate_artifact_annotations.jsonl")
    if any(a.get("document_id") not in documents for a in artifacts):
        raise ValueError("candidate artifact references unknown document")
    review_counts = {}
    for filename in ("human_review_queries.csv", "human_review_citations.csv", "human_review_contradictions.csv", "human_review_artifacts.csv"):
        with (root / filename).open("r", encoding="utf-8-sig", newline="") as handle:
            review_counts[filename] = sum(1 for _ in csv.DictReader(handle))
    expected = {
        "human_review_queries.csv": len(queries), "human_review_citations.csv": len(claims),
        "human_review_contradictions.csv": len(contradictions), "human_review_artifacts.csv": len(artifacts),
    }
    if review_counts != expected:
        raise ValueError(f"human review sheet counts do not match candidates: {review_counts} != {expected}")
    return {
        "queries": len(queries), "spans": len(candidate_spans), "claims": len(claims),
        "contradictions": len(contradictions), "artifact_documents": len(artifacts),
        "review_sheets": review_counts, "status": "candidate_only_valid",
    }


def _span_key(span: dict) -> tuple:
    return (span.get("doc_id"), span.get("source_start_offset", span.get("start_offset")),
            span.get("source_end_offset", span.get("end_offset")))


def validate_references(root: Path) -> dict:
    """Check that final labels reference each other consistently.

    Every span belongs to a known query and to one of its ``relevant_doc_ids``; every claim and
    contradiction cites spans that exist (claims: spans of the same query). When the candidate
    package is present, an imported query or claim whose evidence was not corrected by the
    reviewer must keep exactly the candidate's evidence. This catches imports that dropped
    cross-document evidence or re-cited claims while keeping their support label.
    """
    root = Path(root)
    queries = {q["query_id"]: q for q in load_jsonl(root / "queries.jsonl")}
    spans = load_jsonl(root / "canonical_evidence_spans.jsonl")
    claims = load_jsonl(root / "citation_annotations.jsonl")
    contradictions = load_jsonl(root / "contradictions.jsonl")
    span_by_id: dict[str, dict] = {}
    for span in spans:
        span_id = span["span_id"]
        if span_id in span_by_id:
            raise ValueError(f"duplicate span_id in canonical_evidence_spans.jsonl: {span_id}")
        span_by_id[span_id] = span
        query = queries.get(span["query_id"])
        if query is None:
            raise ValueError(f"span {span_id} references unknown query {span['query_id']}")
        if span["doc_id"] not in (query.get("relevant_doc_ids") or []):
            raise ValueError(f"span {span_id} cites document {span['doc_id']}, which is not in "
                             f"relevant_doc_ids of {query['query_id']}")
    for claim in claims:
        claim_id = claim.get("answer_or_claim_id")
        if claim["query_id"] not in queries:
            raise ValueError(f"claim {claim_id} references unknown query {claim['query_id']}")
        for span_id in claim.get("supporting_span_ids") or []:
            span = span_by_id.get(span_id)
            if span is None:
                raise ValueError(f"claim {claim_id}: supporting span {span_id!r} does not exist")
            if span["query_id"] != claim["query_id"]:
                raise ValueError(f"claim {claim_id}: supporting span {span_id} belongs to another query")
    for pair in contradictions:
        for field in ("span_a_id", "span_b_id"):
            if pair[field] not in span_by_id:
                raise ValueError(f"contradiction {pair.get('pair_id')}: {field} {pair[field]!r} does not exist "
                                 "in canonical_evidence_spans.jsonl")
    checked = {"spans": len(spans), "claims": len(claims), "contradictions": len(contradictions),
               "candidate_cross_check": "not_applicable"}
    if not (root / "query_candidates.jsonl").exists() or not queries:
        return checked
    candidates = {c["query_id"]: c for c in load_jsonl(root / "query_candidates.jsonl")}
    candidate_spans = {s["span_id"]: s for s in load_jsonl(root / "candidate_canonical_evidence_spans.jsonl")}
    candidate_claims = {c["answer_or_claim_id"]: c for c in load_jsonl(root / "candidate_citation_annotations.jsonl")}
    spans_by_query: dict[str, list[tuple]] = {}
    for span in spans:
        spans_by_query.setdefault(span["query_id"], []).append(_span_key(span))
    candidate_keys_by_query: dict[str, list[tuple]] = {}
    for span in candidate_spans.values():
        candidate_keys_by_query.setdefault(span["query_id"], []).append(_span_key(span))
    for qid, query in queries.items():
        if qid not in candidates or query.get("gold_status") != "answerable":
            continue
        if query.get("evidence_source", "candidate") == "reviewer_corrected":
            continue
        expected = sorted(candidate_keys_by_query.get(qid, []))
        if sorted(spans_by_query.get(qid, [])) != expected:
            raise ValueError(f"query {qid}: imported evidence differs from the candidate evidence without a "
                             "reviewer correction (for example, cross-document evidence was dropped)")
        expected_docs = sorted({key[0] for key in expected})
        if sorted(query.get("relevant_doc_ids") or []) != expected_docs:
            raise ValueError(f"query {qid}: relevant_doc_ids {query.get('relevant_doc_ids')} differ from the "
                             f"candidate evidence documents {expected_docs}")
    for claim in claims:
        candidate = candidate_claims.get(claim.get("answer_or_claim_id"))
        if candidate is None or claim.get("supporting_span_ids_source", "candidate") == "reviewer_corrected":
            continue
        final = sorted(_span_key(span_by_id[s]) for s in claim.get("supporting_span_ids") or [])
        proposed = sorted(_span_key(candidate_spans[s]) for s in candidate.get("supporting_span_ids") or []
                          if s in candidate_spans)
        if final != proposed:
            raise ValueError(f"claim {claim['answer_or_claim_id']}: supporting spans differ from the candidate "
                             f"claim without a reviewer correction, but support_label stays "
                             f"{claim.get('support_label')!r}")
    checked["candidate_cross_check"] = "pass"
    return checked


def load_jsonl(path: Path) -> list[dict]:
    records = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError(f"{path}:{line_no}: record must be an object")
        records.append(obj)
    return records


def validate_dataset(root: Path) -> dict:
    root = Path(root)
    manifest = json.loads((root / "dataset_manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != DATASET_SCHEMA_VERSION:
        raise ValueError("unsupported dataset schema_version")
    counts = {}
    for filename, required in REQUIRED.items():
        path = root / filename
        rows = load_jsonl(path)
        for line_no, row in enumerate(rows, 1):
            missing = required - row.keys()
            if missing:
                raise ValueError(f"{filename}:{line_no}: missing {sorted(missing)}")
            if row.get("annotation_status") not in ANNOTATION_STATUSES:
                raise ValueError(f"{filename}:{line_no}: invalid annotation_status")
        counts[filename] = len(rows)
    # Leakage guard: a document/group may belong to only one split.
    queries = load_jsonl(root / "queries.jsonl")
    split_by_group: dict[str, str] = {}
    for q in queries:
        group = str(q.get("near_duplicate_group") or "").strip()
        if not group:
            continue
        old = split_by_group.setdefault(group, q["split"])
        if old != q["split"]:
            raise ValueError(f"near_duplicate_group {group!r} crosses splits")
    documents = load_jsonl(root / "documents.jsonl")
    by_doc = {d["doc_id"]: d for d in documents}
    doc_split = {d["doc_id"]: d.get("split") for d in documents if d.get("eligible_for_study")}
    v2 = is_corpus_v2(manifest)
    candidate_path = root / "query_candidates.jsonl"
    candidates = {c["query_id"]: c for c in load_jsonl(candidate_path)} if v2 and candidate_path.exists() else {}
    for q in queries:
        qid = q["query_id"]
        if v2:
            candidate = candidates.get(qid)
            primary = q.get("document_id")
            validate_selected_sources([primary], by_doc, q["split"], qid)
            label = reviewed_v2_answerability_label(q.get("answerability_label"), q["gold_status"])
            expected_label_status = "human_confirmed" if label is not None else "unverified"
            candidate_status = q.get("candidate_review_status")
            candidate_provenance = q.get("candidate_label_provenance")
            candidate_label = q.get("candidate_answerability_label")
            if (q.get("answerability_label_status") != expected_label_status
                    or not isinstance(candidate_label, str) or candidate_label not in V2_ANSWERABILITY
                    or not isinstance(candidate_status, str) or candidate_status not in V2_CANDIDATE_PROVENANCE
                    or V2_CANDIDATE_PROVENANCE[candidate_status] != candidate_provenance):
                raise ValueError(f"query {qid}: missing or inconsistent v2 answerability provenance")
            if candidate is not None and (candidate["document_id"] != primary
                    or candidate["answerability_label"] != candidate_label
                    or candidate["review_status"] != candidate_status
                    or candidate["label_provenance"] != candidate_provenance):
                raise ValueError(f"query {qid}: v2 candidate provenance differs from the candidate package")
            scope = q.get("evaluation_scope_status")
            if candidate is not None and scope != (
                    V2_SCOPE_UNRESOLVED if v2_needs_independent_scope(candidate) else V2_PRIMARY_SCOPE):
                raise ValueError(f"query {qid}: scope policy differs from the candidate item")
            if scope == V2_PRIMARY_SCOPE:
                selected = validate_selected_sources(q.get("selected_sources"), by_doc, q["split"], qid)
                if selected != [primary] or not set(q.get("relevant_doc_ids") or []).issubset(selected):
                    raise ValueError(f"query {qid}: primary-document scope does not match the reviewed item")
            elif scope == V2_SCOPE_UNRESOLVED:
                if "selected_sources" in q:
                    raise ValueError(f"query {qid}: unresolved evaluation scope cannot carry selected sources")
            else:
                raise ValueError(f"query {qid}: Corpus v2 evaluation scope policy is missing")
        for doc_id in q.get("relevant_doc_ids") or []:
            if doc_split.get(doc_id) and doc_split[doc_id] != q["split"]:
                raise ValueError(f"query {q['query_id']} leaks document {doc_id} across splits")
    groups: dict[str, set[str]] = {}
    for d in documents:
        if d.get("duplicate_group") and d.get("split"):
            groups.setdefault(str(d["duplicate_group"]), set()).add(str(d["split"]))
    leaking_groups = sorted(g for g, splits in groups.items() if len(splits) > 1)
    if leaking_groups:
        raise ValueError(f"document duplicate groups cross splits: {leaking_groups}")
    return {"schema_version": DATASET_SCHEMA_VERSION, "counts": counts,
            "candidate_package": validate_candidate_package(root),
            "references": validate_references(root),
            "splits": sorted({q["split"] for q in queries}), "leakage_check": "pass"}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_dataset(root: Path) -> dict:
    """Freeze only fully human-validated data. Refuses candidate or empty research labels."""
    root = Path(root)
    validation = validate_dataset(root)
    manifest = json.loads((root / "dataset_manifest.json").read_text(encoding="utf-8"))
    require_benchmarkable_v2_scope(root, manifest)
    documents = load_jsonl(root / "documents.jsonl")
    queries = load_jsonl(root / "queries.jsonl")
    if not queries:
        raise ValueError("cannot freeze: queries.jsonl is empty")
    test = [q for q in queries if q.get("split") == "test"]
    development = [q for q in queries if q.get("split") == "development"]
    if not test or not development:
        raise ValueError("cannot freeze: both development and test queries are required")
    pending = [(name, row.get("query_id") or row.get("span_id") or row.get("answer_or_claim_id"))
               for name in REQUIRED for row in load_jsonl(root / name)
               if row.get("annotation_status") not in FINAL_STATUSES and row.get("annotation_status") != "excluded"]
    if pending:
        raise ValueError(f"cannot freeze: non-final annotations remain (first five: {pending[:5]})")
    spans = load_jsonl(root / "canonical_evidence_spans.jsonl")
    canonical_path = root / "canonical_documents.jsonl"
    if not canonical_path.is_file():
        raise ValueError("cannot freeze: canonical_documents.jsonl is missing")
    canonical_documents = load_jsonl(canonical_path)
    canonical_by_doc = {record.get("doc_id"): record for record in canonical_documents}
    eligible_doc_ids = {d["doc_id"] for d in documents if d.get("eligible_for_study")}
    if set(canonical_by_doc) != eligible_doc_ids:
        raise ValueError("cannot freeze: canonical document coverage does not match frozen corpus")
    from evaluation.evidence import validate_canonical_span
    for record in canonical_documents:
        text = str(record.get("canonical_text") or "")
        if not text or hashlib.sha256(text.encode("utf-8")).hexdigest() != record.get("canonical_text_sha256"):
            raise ValueError(f"cannot freeze: canonical document hash invalid: {record.get('doc_id')}")
        document = next((d for d in documents if d.get("doc_id") == record.get("doc_id")), None)
        if document is None or record.get("source_sha256") != document.get("sha256"):
            raise ValueError(f"cannot freeze: canonical source identity invalid: {record.get('doc_id')}")
    for span in spans:
        record = canonical_by_doc.get(span.get("doc_id"))
        if record is None:
            raise ValueError(f"cannot freeze: span references missing canonical document: {span.get('span_id')}")
        validate_canonical_span(span, record)
    span_queries = {s["query_id"] for s in spans if s["annotation_status"] in FINAL_STATUSES}
    answerable = {q["query_id"] for q in queries if q.get("gold_status") == "answerable"}
    missing_answers = sorted(q["query_id"] for q in queries if q["query_id"] in answerable and not q.get("gold_answer"))
    if missing_answers:
        raise ValueError(f"cannot freeze: answerable queries without gold answers: {missing_answers[:10]}")
    if not any(q.get("gold_status") == "insufficient_evidence" for q in queries):
        raise ValueError("cannot freeze: insufficient-evidence subset is empty")
    if not any(q.get("ambiguity") for q in queries):
        raise ValueError("cannot freeze: ambiguous-query subset is empty")
    missing = sorted(answerable - span_queries)
    if missing:
        raise ValueError(f"cannot freeze: answerable queries without canonical spans: {missing[:10]}")
    rqrels = load_jsonl(root / "representation_qrels.jsonl")
    span_by_id = {s["span_id"]: s for s in spans}
    for qrel in rqrels:
        span = span_by_id.get(qrel.get("span_id"))
        if span is None or qrel.get("query_id") != span.get("query_id") or qrel.get("doc_id") != span.get("doc_id"):
            raise ValueError(f"cannot freeze: qrel provenance mismatch: {qrel}")
    coverage = {(r["query_id"], r["representation_id"]) for r in rqrels if r["annotation_status"] in FINAL_STATUSES}
    missing_mappings = sorted((qid, rid) for qid in answerable for rid in ("R0", "R1", "R2") if (qid, rid) not in coverage)
    if missing_mappings:
        raise ValueError(f"cannot freeze: representation qrels incomplete (first ten: {missing_mappings[:10]})")
    citations = [c for c in load_jsonl(root / "citation_annotations.jsonl") if c["annotation_status"] in FINAL_STATUSES]
    citation_queries = {c["query_id"] for c in citations}
    if answerable - citation_queries:
        raise ValueError(f"cannot freeze: claim annotations missing for queries: {sorted(answerable - citation_queries)[:10]}")
    contradictions = [c for c in load_jsonl(root / "contradictions.jsonl") if c["annotation_status"] in FINAL_STATUSES]
    if not contradictions:
        raise ValueError("cannot freeze: validated contradiction/difference subset is empty")
    artifacts = [a for a in load_jsonl(root / "artifact_annotations.jsonl") if a["annotation_status"] in FINAL_STATUSES]
    scopes = {scope for a in artifacts for scope in a.get("evaluation_scope", [])}
    if not {"summary", "mind_map"}.issubset(scopes):
        raise ValueError("cannot freeze: summary and mind-map artifact annotations are both required")
    qrel_manifest_path = root / "qrel_manifest.json"
    if not qrel_manifest_path.is_file():
        raise ValueError("cannot freeze: qrel_manifest.json is missing")
    qrel_manifest = json.loads(qrel_manifest_path.read_text(encoding="utf-8"))
    if set((qrel_manifest.get("representations") or {})) != {"R0", "R1", "R2"}:
        raise ValueError("cannot freeze: qrel manifest must cover R0, R1, and R2")
    if qrel_manifest.get("corpus_hash") != manifest.get("corpus_hash"):
        raise ValueError("cannot freeze: qrel manifest corpus hash mismatch")
    if qrel_manifest.get("representation_qrels_sha256") != _sha256(root / "representation_qrels.jsonl"):
        raise ValueError("cannot freeze: qrel manifest hash is stale")
    files = sorted(root.glob("*.jsonl"))
    dataset_hash = hashlib.sha256("".join(f"{p.name}:{_sha256(p)}\n" for p in files).encode()).hexdigest()
    split_hash = hashlib.sha256("\n".join(sorted(f"{q['query_id']}:{q['split']}" for q in queries)).encode()).hexdigest()
    annotation_files = [p for p in files if p.name != "documents.jsonl"]
    annotation_hash = hashlib.sha256("".join(f"{p.name}:{_sha256(p)}\n" for p in annotation_files).encode()).hexdigest()
    manifest_path = root / "dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.update({"status": "frozen", "annotation_status": "human_validated_or_adjudicated",
                     "split_status": "frozen", "frozen_at": datetime.now(timezone.utc).isoformat(),
                     "dataset_version": manifest.get("dataset_version") or manifest["dataset_id"],
                     "dataset_hash": dataset_hash, "split_hash": split_hash, "annotation_hash": annotation_hash,
                     "query_count": len(queries), "document_count_eligible": len(eligible_doc_ids),
                     "freeze_blocked": False, "freeze_blockers": [],
                     "file_hashes": {p.name: _sha256(p) for p in files}})
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    qrel_manifest.update({"frozen_dataset_hash": dataset_hash, "frozen_annotation_hash": annotation_hash})
    qrel_manifest_path.write_text(json.dumps(qrel_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    study_path = root.parent.parent / "study_manifest.json"
    if study_path.is_file():
        study = json.loads(study_path.read_text(encoding="utf-8"))
        study["dataset"] = {
            "path": str(root).replace("\\", "/"),
            "dataset_version": manifest["dataset_version"],
            "status": "frozen",
            "corpus_hash": manifest.get("corpus_hash"),
            "dataset_hash": dataset_hash,
            "split_hash": split_hash,
            "annotation_hash": annotation_hash,
        }
        study["representation_indexes"] = qrel_manifest["representations"]
        study["final_benchmark_authorized"] = True
        study["authorized_at"] = datetime.now(timezone.utc).isoformat()
        study["note"] = "Dataset, qrels, and R0/R1/R2 index manifests passed the reproducibility gate; no benchmark has been run."
        study_path.write_text(json.dumps(study, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {**validation, "dataset_hash": dataset_hash, "split_hash": split_hash, "annotation_hash": annotation_hash}


def freeze_corpus(root: Path) -> dict:
    """Lock human-approved source membership/hashes before representation indexes."""
    root = Path(root)
    validate_dataset(root)
    docs = [d for d in load_jsonl(root / "documents.jsonl") if d.get("eligible_for_study")]
    if not docs:
        raise ValueError("cannot freeze corpus: no eligible documents")
    pending = [d["doc_id"] for d in docs if d.get("annotation_status") not in FINAL_STATUSES]
    if pending:
        raise ValueError(f"cannot freeze corpus: eligible documents not human-approved: {pending}")
    if any(d.get("split") not in {"development", "test"} for d in docs):
        raise ValueError("cannot freeze corpus: each eligible document needs a human-approved split")
    entries = []
    for d in docs:
        path = Path(d["source"])
        if not path.is_file():
            raise ValueError(f"cannot freeze corpus: missing source {path}")
        actual = _sha256(path)
        if actual != d.get("sha256"):
            raise ValueError(f"cannot freeze corpus: source hash changed for {d['doc_id']}")
        entries.append(f"{d['doc_id']}:{d['split']}:{actual}\n")
    corpus_hash = hashlib.sha256("".join(sorted(entries)).encode()).hexdigest()
    manifest_path = root / "dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    corpus_version = manifest.get("corpus_version") if is_corpus_v2(manifest) else "corpus_v1.0"
    manifest.update({"status": "corpus_frozen_annotation_in_progress", "corpus_version": corpus_version,
                     "corpus_frozen_at": datetime.now(timezone.utc).isoformat(), "corpus_hash": corpus_hash,
                     "split_status": "document_split_frozen", "split_hash": hashlib.sha256(
                         "".join(sorted(f"{d['doc_id']}:{d['split']}\n" for d in docs)).encode()).hexdigest(),
                     "query_count": len(load_jsonl(root / "queries.jsonl")),
                     "document_count_eligible": len(docs),
                     "annotation_status": "review_imported_qrel_mapping_pending",
                     "freeze_blocked": True,
                     "freeze_blockers": ["R0/R1/R2 indexes and representation qrels are required before final dataset freeze."]})
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    study_path = root.parent.parent / "study_manifest.json"
    if study_path.is_file():
        study = json.loads(study_path.read_text(encoding="utf-8"))
        study["dataset"] = {
            "path": str(root).replace("\\", "/"),
            "dataset_version": manifest.get("dataset_version"),
            "status": "corpus_frozen_annotation_in_progress",
            "corpus_hash": corpus_hash,
            "dataset_hash": None,
            "split_hash": manifest["split_hash"],
            "annotation_hash": None,
        }
        study["representation_indexes"] = {"R0": "pending", "R1": "pending", "R2": "pending"}
        study["final_benchmark_authorized"] = False
        study["note"] = "Review import and canonical coordinate bridge passed; exact embedding index build and qrels remain pending."
        study_path.write_text(json.dumps(study, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"corpus_version": manifest["corpus_version"], "corpus_hash": corpus_hash,
            "document_count": len(docs), "split_hash": manifest["split_hash"]}


def scaffold(root: Path, *, dataset_id: str, corpus_version: str) -> Path:
    root = Path(root)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"refusing to overwrite dataset directory: {root}")
    root.mkdir(parents=True, exist_ok=True)
    manifest = {"schema_version": DATASET_SCHEMA_VERSION, "dataset_id": dataset_id, "corpus_version": corpus_version,
                "status": "annotation_in_progress", "warning": "Empty scaffold; do not run experiments until human annotations validate."}
    (root / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for filename in REQUIRED:
        (root / filename).write_text("", encoding="utf-8")
    return root


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("root", type=Path); init.add_argument("--dataset-id", required=True); init.add_argument("--corpus-version", required=True)
    val = sub.add_parser("validate"); val.add_argument("root", type=Path)
    freeze = sub.add_parser("freeze"); freeze.add_argument("root", type=Path)
    freeze_c = sub.add_parser("freeze-corpus"); freeze_c.add_argument("root", type=Path)
    export_r = sub.add_parser("export-review")
    export_r.add_argument("root", type=Path)
    export_r.add_argument("--output", type=Path)
    import_r = sub.add_parser("import-review")
    import_r.add_argument("root", type=Path)
    import_r.add_argument("--input", type=Path, required=True)
    args = p.parse_args(argv)
    if args.command == "init":
        print(scaffold(args.root, dataset_id=args.dataset_id, corpus_version=args.corpus_version))
    elif args.command == "freeze":
        print(json.dumps(freeze_dataset(args.root), indent=2))
    elif args.command == "freeze-corpus":
        print(json.dumps(freeze_corpus(args.root), indent=2))
    elif args.command == "export-review":
        from .review import export_review
        print(json.dumps(export_review(args.root, args.output), indent=2))
    elif args.command == "import-review":
        from .review import import_review
        print(json.dumps(import_review(args.root, args.input), indent=2))
    else:
        print(json.dumps(validate_dataset(args.root), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
