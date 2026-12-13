"""Read-only integrity report for the synthetic Corpus v2 candidate package."""
from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from evaluation.dataset import load_jsonl, validate_candidate_package
from evaluation.scripts.build_corpus_v2 import unit_text


DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "datasets" / "corpus_v2"


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def _grams(text: str) -> set[str]:
    padded = f" {text} "
    return {padded[i:i + 3] for i in range(len(padded) - 2)}


def audit(root: Path) -> dict:
    root = Path(root)
    if not (root / "query_candidates.jsonl").exists():
        raise ValueError("candidate query file is required")
    checked = validate_candidate_package(root)
    candidates = load_jsonl(root / "query_candidates.jsonl")
    docs = load_jsonl(root / "documents.jsonl")
    source_units = {u["doc_id"]: u for u in load_jsonl(root / "source_units.jsonl")}
    raw = {}
    duplicate_groups: dict[str, set[str]] = {}
    for d in docs:
        filename = Path(d["filename"])
        if filename.name != str(filename):
            raise ValueError(f"document {d['doc_id']}: invalid source filename")
        content = (root / "sources" / filename).read_bytes()
        unit = source_units[d["doc_id"]]
        text = unit_text(content.decode("utf-8"))
        if (hashlib.sha256(content).hexdigest() != d["sha256"]
                or unit["text"] != text
                or hashlib.sha256(text.encode("utf-8")).hexdigest() != unit["text_sha256"]):
            raise ValueError(f"document {d['doc_id']}: original source or extracted text has changed")
        raw[d["doc_id"]] = unicodedata.normalize("NFC", content.decode("utf-8"))
        if d.get("duplicate_group") and d.get("split"):
            duplicate_groups.setdefault(d["duplicate_group"], set()).add(d["split"])
    for span in load_jsonl(root / "candidate_canonical_evidence_spans.jsonl"):
        if span["evidence_text"] not in raw[span["doc_id"]]:
            raise ValueError(f"candidate span {span['span_id']}: quote absent from original source")
    extras = [(item, _normalize(item["query"])) for item in candidates]
    prepared = [(item, norm, _grams(norm)) for item, norm in extras]
    duplicates, near = [], []
    for (a, na, ga), (b, nb, gb) in itertools.combinations(prepared, 2):
        pair = {"query_ids": [a["query_id"], b["query_id"]],
                "cross_split": a["split"] != b["split"]}
        if na == nb:
            duplicates.append(pair)
            continue
        jaccard = len(ga & gb) / len(ga | gb) if ga or gb else 0.0
        matcher = SequenceMatcher(None, na, nb)
        ratio = matcher.ratio() if jaccard >= 0.60 or matcher.quick_ratio() >= 0.85 else 0.0
        if jaccard >= 0.60 or ratio >= 0.85:
            near.append({**pair, "jaccard": round(jaccard, 4), "ratio": round(ratio, 4)})

    expected = {c["query_id"] for c in candidates if c["review_status"] == "needs_human_review"}
    with (root / "review_priority_batch.csv").open(encoding="utf-8-sig", newline="") as sheet:
        priority = list(csv.DictReader(sheet))
    if (len(priority) != len(expected) or {r["query_id"] for r in priority} != expected
            or any(r["reviewer_id"] or r["review_decision"] for r in priority)):
        raise ValueError("priority sheet does not match the pending human-review IDs")
    multi = [row for row in candidates if row["benchmark_category"] == "multi_doc"]
    split_leakage = {
        "near_duplicate_pairs": sum(p["cross_split"] for p in near),
        "exact_duplicate_pairs": sum(p["cross_split"] for p in duplicates),
        "document_duplicate_groups": sorted(k for k, splits in duplicate_groups.items() if len(splits) > 1),
    }
    return {
        "status": "candidate_only; no human or semantic verification performed",
        "query_count": len(candidates), "evidence_spans_validated": checked["spans"],
        "category_distribution": dict(Counter(c["benchmark_category"] for c in candidates)),
        "answerability_distribution": dict(Counter(c["answerability_label"] for c in candidates)),
        "split_distribution": dict(Counter(c["split"] for c in candidates)),
        "exact_duplicate_pairs": duplicates, "near_duplicate_pairs": near,
        "near_duplicate_thresholds": {"character_trigram_jaccard": 0.60, "sequence_ratio": 0.85},
        "split_leakage": split_leakage,
        "multi_document": {"complete_items": len(multi),
                           "cross_document_spans_validated": sum(len(c["candidate_cross_document_evidence_spans"]) for c in multi)},
        "review_priority": {"count": len(priority), "file": "review_priority_batch.csv",
                            "decisions_recorded": 0},
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", nargs="?", default=DEFAULT_ROOT, type=Path)
    report = audit(parser.parse_args(argv).dataset)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return int(any(report["split_leakage"].values()) or bool(report["exact_duplicate_pairs"]))


if __name__ == "__main__":
    raise SystemExit(main())
