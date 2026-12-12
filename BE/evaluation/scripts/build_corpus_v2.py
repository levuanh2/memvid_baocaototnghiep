"""Build the AI-drafted corpus_v2 candidate package (Round 3, 300 Vietnamese questions).

Run from ``BE/``::

    python -m evaluation.scripts.build_corpus_v2 [--output DIR]

The output is deterministic (no wall-clock timestamps, fixed seeds), so a rebuild must
reproduce the committed files byte for byte. Every record stays ``annotation_status =
"candidate"`` with ``label_source = "ai"``; nothing here is human-validated. Final
label files (``queries.jsonl`` and the other ``dataset.REQUIRED`` files) stay empty until
``python -m evaluation.dataset import-review`` imports a real human review.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import re
import unicodedata
from collections import Counter
from pathlib import Path

from evaluation.candidate_package import _claims
from evaluation.dataset import DATASET_SCHEMA_VERSION, REQUIRED
from evaluation.evidence import normalize_evidence_text
from evaluation.review import export_review
from evaluation.scripts.corpus_v2_items import ITEMS

BE_ROOT = Path(__file__).resolve().parents[2]
DATASET_REL = Path("evaluation/datasets/corpus_v2")
SOURCES_REL = DATASET_REL / "sources"
DEFAULT_OUTPUT = BE_ROOT / DATASET_REL

DATASET_ID = "corpus_v2"
DATASET_VERSION = "corpus_v2-candidate.1"
GENERATED_ON = "2026-12-12"
GENERATOR = "AI model Claude Opus 5.5 (Anthropic), Round 3 helper agent, 2026-12-12"
SPLIT_SEED = 20261212
REVIEW_SEED = 20261213
LICENSE = "Author-Original"
ORIGIN_NOTE = ("Synthetic Vietnamese document written by an AI model for this repository's evaluation "
               "work; every organisation, place and number in it is fictional.")

# Documents are authored in two self-contained clusters (cross-document questions stay
# inside one cluster). The split is assigned per cluster BEFORE question authoring by the
# rule: random.Random(SPLIT_SEED).random() < 0.5 -> cluster A is development.
DOCS = [
    ("a1", "cv2_a1_quy_che_dao_tao", "A", "education_regulation"),
    ("a2", "cv2_a2_huong_dan_thuc_tap", "A", "education_internship"),
    ("a3", "cv2_a3_tang_giao_van", "A", "computer_networks_lecture"),
    ("a4", "cv2_a4_canh_tac_lua", "A", "agriculture_manual"),
    ("a5", "cv2_a5_an_toan_phong_thi_nghiem", "A", "lab_safety"),
    ("b1", "cv2_b1_quy_dinh_thu_vien", "B", "library_regulation"),
    ("b2", "cv2_b2_bang_bam", "B", "data_structures_lecture"),
    ("b3", "cv2_b3_kho_lanh", "B", "cold_storage_operations"),
    ("b4", "cv2_b4_so_tay_nhan_vien", "B", "employee_handbook"),
    ("b5", "cv2_b5_dien_mat_troi", "B", "energy_project_report"),
]

CATEGORY_ORDER = ["overview", "main_points", "fact", "detail", "compare", "why", "how", "locate",
                  "unanswerable", "multi_doc", "out_of_scope_topic_summary"]
CATEGORY_PLAN = {"overview": 15, "main_points": 10, "fact": 25, "detail": 15, "compare": 15, "why": 10,
                 "how": 10, "locate": 10, "unanswerable": 15, "multi_doc": 15, "out_of_scope_topic_summary": 10}
DEFAULTS = {  # category -> (loader query_type, question_type, difficulty, rationale)
    "overview": ("overview", "overview", "easy", "Câu hỏi tổng quan về tài liệu được chọn."),
    "main_points": ("main-points", "main_points", "medium", "Câu hỏi liệt kê các ý chính của tài liệu."),
    "fact": ("exact-term factual", "factoid", "easy", "Tra cứu dữ kiện được nêu trực tiếp."),
    "detail": ("paraphrase factual", "factoid", "medium", "Câu hỏi chi tiết, diễn đạt khác với văn bản."),
    "compare": ("compare", "comparison", "medium", "So sánh hai nội dung trong cùng tài liệu."),
    "why": ("how/why", "causal", "medium", "Câu hỏi về lý do được nêu trong tài liệu."),
    "how": ("how/why", "procedural", "medium", "Câu hỏi về quy trình hoặc cách thực hiện."),
    "locate": ("citation-sensitive", "locate", "easy", "Xác định mục chứa nội dung (kiểm tra định vị)."),
    "unanswerable": ("insufficient evidence", "unanswerable_absent_fact", "hard", "Tài liệu không chứa câu trả lời."),
    "multi_doc": ("cross-section", "multi_hop", "hard", "Cần kết hợp bằng chứng từ hai tài liệu cùng phần."),
    "out_of_scope_topic_summary": ("insufficient evidence", "adversarial_scope_violation", "medium",
                                   "Yêu cầu tóm tắt chủ đề không liên quan tới tài liệu được chọn."),
}
ANSWERABILITY = {  # definition ans -> (loader answerability, task answerability label)
    "answerable": ("answerable", "answerable"),
    "partial": ("answerable", "partially_answerable"),
    "insufficient": ("insufficient_evidence", "unanswerable"),
    "ambiguous": ("ambiguous", "ambiguous"),
    "oos": ("insufficient_evidence", "out_of_scope"),
}
FINAL_FILES = sorted(REQUIRED)
FALSE_PREMISE_TRAP = "Chấp nhận tiền đề sai của câu hỏi như thể tài liệu xác nhận nó"
# Claims whose word overlap with their cited quotes is below this share are listed in
# review_claim_support_check.csv for a reviewer to check support (a lexical pointer, not a label).
CLAIM_OVERLAP_CHECK = 0.5
# Sentences that only say the source lacks something are not claims to support with evidence.
ABSENCE = re.compile(r"\b(tài liệu|báo cáo|bài giảng|sổ tay|nội quy|quy chế|quy định|hướng dẫn) không (nêu|nói)", re.I)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def unit_text(raw: str) -> str:
    """Whole-document source unit in the reviewed coordinate system (see evidence.py)."""
    return re.sub(r"\s+", " ", normalize_evidence_text(raw)).strip()


def cluster_splits() -> dict[str, str]:
    value = random.Random(SPLIT_SEED).random()
    a_split = "development" if value < 0.5 else "test"
    return {"A": a_split, "B": "test" if a_split == "development" else "development"}


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
                    encoding="utf-8")


def _heading_and_line(raw: str, quote: str) -> tuple[str, int]:
    heading = ""
    for number, line in enumerate(raw.split("\n"), 1):
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
        if quote in line:
            return heading, number
    raise ValueError(f"quote is not inside a single source line: {quote[:60]!r}")


def _tree_probe(question: str) -> tuple[str | None, bool | None]:
    """Deterministic lexical classifier output at build time (not a label)."""
    try:
        from app.domains.memory.tree import _classify_query_type, _is_document_scoped
    except Exception:  # pragma: no cover - optional context only
        return None, None
    import logging
    logging.getLogger("app.domains.memory.tree").disabled = True
    return _classify_query_type(question), _is_document_scoped(question)


def build(output: Path = DEFAULT_OUTPUT) -> dict:
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    imported = [name for name in FINAL_FILES if name != "documents.jsonl" and (output / name).exists()
                and (output / name).read_text(encoding="utf-8").strip()]
    if imported or (output / "human_review_summary.json").exists() or (output / "corpus_approval.json").exists():
        raise ValueError(f"refusing to regenerate candidates over human review artifacts: {imported}")
    splits = cluster_splits()
    docs, raw_by_key, unit_by_key, doc_id_by_key = [], {}, {}, {}
    for key, doc_id, cluster, domain in DOCS:
        rel = SOURCES_REL / f"{doc_id}.md"
        data = (BE_ROOT / rel).read_bytes()
        raw = data.decode("utf-8")
        if unicodedata.normalize("NFC", raw) != raw:
            raise ValueError(f"{doc_id}: source must be NFC")
        raw_by_key[key], unit_by_key[key], doc_id_by_key[key] = raw, unit_text(raw), doc_id
        title = raw.split("\n", 1)[0].lstrip("#").strip()
        docs.append({
            "doc_id": doc_id, "source": rel.as_posix(), "filename": rel.name, "title": title,
            "format": "md", "language": "vi", "length": len(raw), "length_unit": "characters",
            "structure_quality": "high_markdown_headings", "scan_status": "native_text", "domain": domain,
            "duplicate_group": doc_id, "split_cluster": cluster, "eligible_for_study": True,
            "annotation_status": "candidate", "split": splits[cluster], "proposed_split": splits[cluster],
            "license": LICENSE, "origin_type": "synthetic", "origin_url_or_note": ORIGIN_NOTE,
            "sha256": _sha256_bytes(data), "label_source": "ai",
        })
    doc_split = {d["doc_id"]: d["split"] for d in docs}

    units = [{
        "doc_id": doc_id_by_key[key], "source": (SOURCES_REL / f"{doc_id_by_key[key]}.md").as_posix(),
        "locator": {"type": "document"}, "locator_label": "whole document (markdown, whitespace-collapsed)",
        "text": unit_by_key[key], "text_sha256": _sha256_text(unit_by_key[key]),
    } for key, *_ in DOCS]

    def resolve(owner: str, spec) -> dict:
        key, quote = (spec if isinstance(spec, tuple) else (owner, spec))
        if "\n" in quote or quote != quote.strip():
            raise ValueError(f"quote must be one trimmed line: {quote[:60]!r}")
        raw, text = raw_by_key[key], unit_by_key[key]
        if quote not in raw:
            raise ValueError(f"quote not verbatim in {doc_id_by_key[key]}: {quote[:80]!r}")
        start = text.find(quote)
        if start < 0:
            raise ValueError(f"quote not in source unit {doc_id_by_key[key]}: {quote[:80]!r}")
        heading, line = _heading_and_line(raw, quote)
        return {"doc_id": doc_id_by_key[key], "locator": {"type": "document"},
                "locator_label": f"line {line}; section: {heading}", "section_heading": heading,
                "source_line": line, "start_offset": start, "end_offset": start + len(quote),
                "evidence_text": quote, "evidence_text_sha256": _sha256_text(quote)}

    candidates, spans, claims, contradictions = [], [], [], []
    for key, doc_id, cluster, _domain in DOCS:
        items = ITEMS[key]
        if len(items) != 30:
            raise ValueError(f"{key}: expected 30 items, got {len(items)}")
        for number, item in enumerate(items, 1):
            qid = f"cv2_{key}_q{number:02d}"
            cat = item["cat"]
            loader_qtype, qt, diff, rationale = DEFAULTS[cat]
            ans = item.get("ans", "answerable")
            answerability, label = ANSWERABILITY[ans]
            if ans == "ambiguous":
                loader_qtype, qt = "ambiguous", "ambiguous"
            if ans == "insufficient" and item.get("qt") == "false_premise":
                qt = "false_premise"
            if item.get("contra"):
                loader_qtype = "contradictory evidence"
            qt = item.get("qt", qt)
            resolved = [resolve(key, spec) for spec in item["ev"]]
            if (answerability == "answerable") != bool(resolved):
                raise ValueError(f"{qid}: answerable items need evidence; others must have none")
            primary = [s for s in resolved if s["doc_id"] == doc_id]
            cross = [s for s in resolved if s["doc_id"] != doc_id]
            if answerability == "answerable" and not primary:
                raise ValueError(f"{qid}: needs evidence from its own document")
            if cat == "multi_doc" and not cross:
                raise ValueError(f"{qid}: multi_doc needs evidence from a second document")
            if cat != "multi_doc" and cross:
                raise ValueError(f"{qid}: only multi_doc may cite another document")
            relevant = sorted({s["doc_id"] for s in resolved})
            if any(doc_split[d] != doc_split[doc_id] for d in relevant):
                raise ValueError(f"{qid}: evidence crosses splits")
            reference = item.get("a") or item.get("ref") or ""
            if not reference:
                raise ValueError(f"{qid}: missing reference answer")
            answer_claims = [c for c in _claims(item["a"]) if not ABSENCE.search(c)] if item["a"] else []
            false_premise = qt == "false_premise"
            rubric = {
                "rubric_version": "cv2-rubric-v1",
                "must_include": item.get("inc") or answer_claims,
                "must_not_include": item.get("exc") or (
                    ([FALSE_PREMISE_TRAP] if false_premise else [])
                    + ["Bất kỳ con số, tên hoặc chi tiết cụ thể nào không có trong tài liệu được chọn"]
                    if answerability != "answerable" else []),
                # Spec D4 row 9: false-premise items are scored as a refusal (clean_refusal bucket);
                # they carry no gold evidence and are excluded from retrieval metrics.
                "abstention_expected": answerability == "insufficient_evidence",
                "premise_rejection_expected": false_premise,
                "clarification_expected": answerability == "ambiguous",
                "partial_answer_expected": label == "partially_answerable",
                "unsupported_part": item.get("missing", ""),
                "citation_required": answerability == "answerable",
                "scales": {"answer_correctness": "0-2", "faithfulness": "0-2", "citation_support": "0-2",
                           "abstention_behaviour": "clean_refusal | clarification | answered"},
            }
            probe_type, probe_scoped = _tree_probe(item["q"])
            record = {
                "query_id": qid, "document_id": doc_id, "document_filename": f"{doc_id}.md",
                "split": doc_split[doc_id], "query": item["q"], "query_type": loader_qtype,
                "benchmark_category": cat, "question_type": qt, "language": "vi",
                "difficulty": item.get("diff", diff), "answerability": answerability,
                "answerability_label": label,
                "candidate_answer": item["a"] if answerability == "answerable" else "",
                "reference_answer": reference,
                "candidate_evidence_spans": [{k: v for k, v in s.items() if k != "doc_id"} for s in primary],
                "candidate_cross_document_evidence_spans": cross,
                "relevant_doc_ids": relevant, "selected_doc_ids": relevant or [doc_id],
                "candidate_rationale": item.get("why", rationale),
                "requires_multi_chunk": len(resolved) > 1 or cat in {"main_points", "multi_doc"},
                "requires_hierarchical_context": cat in {"overview", "main_points", "locate"},
                "citation_sensitive": bool(item.get("cite")) or cat == "locate",
                "potential_contradiction": bool(item.get("contra")),
                "contradiction_label_proposal": item.get("contra", ""),
                "ambiguity_reason": item.get("ambiguity", ""),
                "acceptable_interpretations": item.get("interp", []),
                "resolution_evidence_needed": item.get("resolution", ""),
                "nearest_passage": item.get("nearest", ""),
                "template_prompt": bool(item.get("template")),
                "rubric": rubric,
                "tree_classifier_query_type_at_build": probe_type,
                "tree_is_document_scoped_at_build": probe_scoped,
                "candidate_generator": GENERATOR, "label_source": "ai",
                "annotation_status": "candidate",
            }
            candidates.append(record)
            for idx, span in enumerate(resolved, 1):
                spans.append({"span_id": f"{qid}_candidate_s{idx:02d}", "query_id": qid, **span,
                              "label_source": "ai", "annotation_status": "candidate"})
            span_ids = [f"{qid}_candidate_s{i:02d}" for i in range(1, len(resolved) + 1)]
            for idx, claim in enumerate(answer_claims, 1):
                claims.append({"query_id": qid, "answer_or_claim_id": f"{qid}_c{idx:02d}", "claim": claim,
                               "supporting_span_ids": span_ids, "support_label": "full",
                               "support_label_is_proposal": True, "label_source": "ai",
                               "annotation_status": "candidate"})
            if item.get("contra"):
                contradictions.append({
                    "pair_id": f"{qid}_pair01", "query_id": qid, "span_a_id": span_ids[0], "span_b_id": span_ids[-1],
                    "proposed_label": item["contra"], "label": item["contra"],
                    "notes": item.get("contra_note", "AI-proposed; a human must decide direct vs conditional vs scope difference."),
                    "human_rationale": "", "label_source": "ai", "annotation_status": "candidate"})

    # Review assignment: within each (split, category) cell, a seeded sample of ceil(n/2)
    # items is flagged needs_human_review; the rest stay ai_draft.
    rng = random.Random(REVIEW_SEED)
    cells: dict[tuple[str, str], list[dict]] = {}
    for c in candidates:
        cells.setdefault((c["split"], c["benchmark_category"]), []).append(c)
    priority = set()
    for cell_key in sorted(cells):
        ids = sorted(c["query_id"] for c in cells[cell_key])
        priority.update(rng.sample(ids, math.ceil(len(ids) / 2)))
    for c in candidates:
        flagged = c["query_id"] in priority
        c["review_status"] = "needs_human_review" if flagged else "ai_draft"
        c["label_provenance"] = "pending_human_review" if flagged else "ai_generated"
    status_by_qid = {c["query_id"]: c["review_status"] for c in candidates}
    for row in spans + claims + contradictions:
        row["review_status"] = status_by_qid[row["query_id"]]

    for name in FINAL_FILES:
        (output / name).write_text("", encoding="utf-8")
    outputs = {"documents.jsonl": docs, "source_units.jsonl": units, "query_candidates.jsonl": candidates,
               "candidate_canonical_evidence_spans.jsonl": spans,
               "candidate_citation_annotations.jsonl": claims,
               "candidate_contradictions.jsonl": contradictions,
               "candidate_artifact_annotations.jsonl": []}
    for name, rows in outputs.items():
        _write_jsonl(output / name, rows)
    if not (output / "dataset_manifest.json").exists():
        (output / "dataset_manifest.json").write_text("{}\n", encoding="utf-8")
    export_review(output)
    _write_priority_sheet(output / "review_priority_batch.csv", candidates)
    _write_claim_check_sheet(output / "review_claim_support_check.csv", candidates, spans, claims)

    def dist(field: str, rows=candidates) -> dict:
        return dict(sorted(Counter(r[field] for r in rows).items()))

    by_split = {s: [c for c in candidates if c["split"] == s] for s in ("development", "test")}
    hash_files = ["documents.jsonl", "query_candidates.jsonl", "candidate_canonical_evidence_spans.jsonl",
                  "candidate_citation_annotations.jsonl", "candidate_contradictions.jsonl",
                  "candidate_artifact_annotations.jsonl", "source_units.jsonl", "human_review_queries.csv",
                  "human_review_citations.csv", "human_review_contradictions.csv", "human_review_artifacts.csv"]
    file_hashes = {name: _sha256_bytes((output / name).read_bytes()) for name in hash_files}
    package_hash = _sha256_text("".join(f"{n}:{v}\n" for n, v in sorted(file_hashes.items())))
    corpus_entries = sorted(f"{d['doc_id']}:{d['split']}:{d['sha256']}\n" for d in docs)
    summary = {
        "dataset_id": DATASET_ID, "dataset_version": DATASET_VERSION, "generated_on": GENERATED_ON,
        "generator": GENERATOR, "label_source": "ai", "annotation_status": "candidate",
        "warning": "AI-generated candidates only. Nothing here is human-validated or adjudicated.",
        "candidate_query_count": len(candidates),
        "split_distribution": dist("split"),
        "benchmark_category_distribution": dist("benchmark_category"),
        "benchmark_category_by_split": {s: dist("benchmark_category", r) for s, r in by_split.items()},
        "question_type_distribution": dist("question_type"),
        "query_type_distribution": dist("query_type"),
        "answerability_distribution": dist("answerability"),
        "answerability_label_distribution": dist("answerability_label"),
        "answerability_label_by_split": {s: dist("answerability_label", r) for s, r in by_split.items()},
        "review_status_distribution": dist("review_status"),
        "review_status_by_split": {s: dist("review_status", r) for s, r in by_split.items()},
        "label_provenance_distribution": dist("label_provenance"),
        "document_distribution": dist("document_id"),
        "candidate_span_count": len(spans), "candidate_claim_count": len(claims),
        "candidate_contradiction_pair_count": len(contradictions),
        "candidate_artifact_document_count": 0,
        "annotator_count": 0, "inter_annotator_agreement": "not applicable / not measured",
        "candidate_package_hash": package_hash,
    }
    (output / "candidate_package_manifest.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "schema_version": DATASET_SCHEMA_VERSION, "dataset_id": DATASET_ID, "dataset_version": DATASET_VERSION,
        "corpus_version": "corpus_v2-candidate.1", "status": "human_validation_package_ready",
        "generated_on": GENERATED_ON, "generator": GENERATOR, "builder": "BE/evaluation/scripts/build_corpus_v2.py",
        "label_source": "ai", "human_validated_count": 0, "query_count": 0,
        "query_count_note": "queries.jsonl holds human-imported records only; it is empty until a human review is imported.",
        "candidate_query_count": len(candidates),
        "pending_human_review_count": summary["review_status_distribution"].get("needs_human_review", 0),
        "ai_draft_count": summary["review_status_distribution"].get("ai_draft", 0),
        "provenance_counts": summary["label_provenance_distribution"],
        "candidate_split_distribution": summary["split_distribution"],
        "candidate_benchmark_category_distribution": summary["benchmark_category_distribution"],
        "candidate_benchmark_category_by_split": summary["benchmark_category_by_split"],
        "candidate_question_type_distribution": summary["question_type_distribution"],
        "candidate_query_type_distribution": summary["query_type_distribution"],
        "candidate_answerability_distribution": summary["answerability_distribution"],
        "candidate_answerability_label_distribution": summary["answerability_label_distribution"],
        "candidate_answerability_label_by_split": summary["answerability_label_by_split"],
        "review_status_by_split": summary["review_status_by_split"],
        "corpus": {
            "origin": "synthetic, AI-written for this repository; no production, user-uploaded or third-party text",
            "license": LICENSE, "source_dir": SOURCES_REL.as_posix(),
            "files": {d["source"]: d["sha256"] for d in docs},
            "corpus_hash": _sha256_text("".join(corpus_entries)),
            "corpus_hash_algorithm": "sha256 of sorted 'doc_id:split:sha256\\n' (same as dataset.freeze_corpus)",
            "excluded": "corpus_v1 (reports/, git-ignored, third-party slides) is not used and not merged.",
        },
        "split_policy": {
            "unit": "document cluster (no document, duplicate_group or evidence span crosses splits)",
            "seed": SPLIT_SEED,
            "rule": "random.Random(seed).random() < 0.5 -> cluster A is development, else test",
            "assignment": {"A": splits["A"], "B": splits["B"]},
            "development_documents": sorted(d["doc_id"] for d in docs if d["split"] == "development"),
            "test_documents": sorted(d["doc_id"] for d in docs if d["split"] == "test"),
            "test_is_held_out": True,
            "test_use_policy": ("The test split is held out. Do not use it for threshold selection, prompt or "
                                "rule tuning, or per-item inspection while developing; use development only. "
                                "Report final numbers on test once, after tuning is frozen."),
        },
        "review_policy": {
            "seed": REVIEW_SEED,
            "rule": "per (split, benchmark_category) cell, a seeded sample of ceil(n/2) items is needs_human_review",
            "needs_human_review_maps_to": {"label_provenance": "pending_human_review", "annotation_status": "candidate"},
            "ai_draft_maps_to": {"label_provenance": "ai_generated", "annotation_status": "candidate"},
            "priority_sheet": "review_priority_batch.csv",
            "guide": "docs/research/modular-rag/round3/DATASET-V2-ANNOTATION-GUIDE.md",
        },
        "results_policy": ("Any number computed on this package is on AI-labelled candidates and must be "
                           "reported as candidate_unverified, never as a human-validated benchmark result."),
        "candidate_package_hash": package_hash, "candidate_package_file_hashes": file_hashes,
        "dataset_hash": None, "split_hash": None, "annotation_hash": None, "freeze_blocked": True,
        "freeze_blockers": [
            "All 300 queries are AI-generated candidates; 0 are human-validated.",
            "No human has approved corpus membership or the document split (corpus_approval.json absent).",
            "Artifact (summary/mind-map) annotations are not drafted; freeze_dataset requires them.",
            "R0/R1/R2 indexes and representation qrels are not built.",
        ],
    }
    (output / "dataset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


PRIORITY_FIELDS = ["query_id", "split", "benchmark_category", "question_type", "answerability_label",
                   "document_id", "selected_doc_ids", "query", "reference_answer", "gold_evidence",
                   "unsupported_part", "acceptable_interpretations", "review_status", "reviewer_id",
                   "review_decision", "corrected_query", "corrected_answer", "corrected_answerability",
                   "corrected_evidence_json", "reviewer_notes"]


def _write_priority_sheet(path: Path, candidates: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=PRIORITY_FIELDS)
        writer.writeheader()
        for c in candidates:
            if c["review_status"] != "needs_human_review":
                continue
            evidence = [{"doc_id": c["document_id"], **s} for s in c["candidate_evidence_spans"]]
            evidence += c["candidate_cross_document_evidence_spans"]
            writer.writerow({
                **{k: c.get(k, "") for k in PRIORITY_FIELDS},
                "selected_doc_ids": " | ".join(c["selected_doc_ids"]),
                "gold_evidence": "\n---\n".join(f"[{e['doc_id']} {e['locator_label']}] {e['evidence_text']}" for e in evidence),
                "unsupported_part": c["rubric"]["unsupported_part"],
                "acceptable_interpretations": " | ".join(c["acceptable_interpretations"]),
                "reviewer_id": "", "review_decision": "",
            })


CLAIM_CHECK_FIELDS = ["query_id", "claim_id", "split", "benchmark_category", "claim", "supporting_span_ids",
                      "lexical_overlap", "candidate_support_label"]


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).lower())


def _write_claim_check_sheet(path: Path, candidates: list[dict], spans: list[dict], claims: list[dict]) -> None:
    """List claims whose words are mostly absent from their quotes, for a human support check."""
    span_words = {s["span_id"]: set(_words(s["evidence_text"])) for s in spans}
    by_qid = {c["query_id"]: c for c in candidates}
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CLAIM_CHECK_FIELDS)
        writer.writeheader()
        for claim in claims:
            quoted = set().union(*(span_words[i] for i in claim["supporting_span_ids"]))
            words = _words(claim["claim"])
            overlap = sum(w in quoted for w in words) / max(1, len(words))
            if overlap >= CLAIM_OVERLAP_CHECK:
                continue
            item = by_qid[claim["query_id"]]
            writer.writerow({
                "query_id": claim["query_id"], "claim_id": claim["answer_or_claim_id"], "split": item["split"],
                "benchmark_category": item["benchmark_category"], "claim": claim["claim"],
                "supporting_span_ids": " | ".join(claim["supporting_span_ids"]),
                "lexical_overlap": f"{overlap:.2f}", "candidate_support_label": claim["support_label"],
            })


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    summary = build(args.output)
    print(json.dumps({k: summary[k] for k in ("candidate_query_count", "split_distribution",
                                              "answerability_label_distribution", "review_status_distribution")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
