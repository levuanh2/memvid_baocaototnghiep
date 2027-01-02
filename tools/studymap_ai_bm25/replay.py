"""Offline replay of the standalone StudyMap BM25 exploratory result.

No chat/API/model calls, no dependency installation, no raw outputs.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import sys
from types import ModuleType
import unicodedata

INPUT_SHA = "c3d0881d12a383bb494c8d7c19f59ba355f386bb0f60a8e3043f728e43981e30"
METRICS_SHA = "eae88db2da657cc4ef63423b6dfc1fe05dc00089d3f7eb32caf53c1d361f9c49"
VERSION = "unique-credit-original-ranks-v2"
K, WIDTH, CANDIDATES = 6, 90, 20
SCORABLE = {"answerable", "partially_answerable"}
PROFILE = "StudyMap-228-AI-review"
SPLITS = {"development", "test"}


@dataclass(frozen=True)
class Chunk:
    sequence: int
    doc: str
    begin: int
    end: int
    tokens: Counter[str]


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def tokens(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold())


def checked(condition, message):
    if not condition:
        raise ValueError(message)


def make_chunks(doc: str, text: str, sequence: int) -> list[Chunk]:
    prev, result = 0, []
    words = list(re.finditer(r"\S+", text))
    for pos in range(0, len(words), WIDTH):
        start = words[pos].start()
        stop = words[min(pos + WIDTH, len(words)) - 1].end()
        checked(start >= prev, "non-partitioned chunk")
        prev = stop
        lo = len(text[:start].encode("utf-16-le")) // 2
        hi = len(text[:stop].encode("utf-16-le")) // 2
        result.append(Chunk(sequence + len(result), doc, lo, hi, Counter(tokens(text[start:stop]))))
    return result


class BM25:
    def __init__(self, chunks):
        self.chunks = chunks
        self.df = Counter(word for chunk in chunks for word in chunk.tokens)
        self.avg = statistics.fmean(sum(chunk.tokens.values()) for chunk in chunks)

    def rank(self, query: str) -> list[int]:
        query_terms = tuple(dict.fromkeys(tokens(query)))
        scores = []
        n = len(self.chunks)
        for chunk in self.chunks:
            size = sum(chunk.tokens.values())
            norm = 1.5 * (0.25 + 0.75 * size / self.avg)
            score = sum(
                math.log((n + 1) / (self.df[term] + 0.5)) * count * 2.5 / (count + norm)
                for term in query_terms if (count := chunk.tokens[term])
            )
            if score:
                scores.append((-score, chunk.sequence))
        return [number for _, number in sorted(scores)[:CANDIDATES][:K]]


def validate_and_load(data: dict):
    checked(
        data["profile"] == PROFILE and data["review_mode"] == "ai_review"
        and data["human_reviewer_count"] == 0 and data["blind"] is False
        and data["independent_double_review"] is False and data["locked"] is False
        and data["freeze"] is None,
        "wrong exploratory profile or lock metadata",
    )
    docs, chunks = {}, []
    for row in data["documents"]:
        key, split, text = row["id"], row["split"], row["text"]
        checked(key not in docs and split in SPLITS, "duplicate source or invalid source split")
        checked(digest(text.encode("utf-8")) == row["sha"], "source digest mismatch")
        docs[key] = (split, text.encode("utf-16-le"))
        if split == "test":
            chunks.extend(make_chunks(key, text, len(chunks) + 1))
    checked(Counter(d[0] for d in docs.values()) == {"development": 5, "test": 5}, "source roster mismatch")
    checked(len(chunks) == 39, "Test chunk roster mismatch")
    checked(Counter(r["split"] for r in data["final"].values()) == {"development": 78, "test": 150},
            "query roster mismatch")
    return docs, chunks


def checked_span(span, docs, split):
    key = span["doc"]
    source_split, raw = docs[key]
    l, h = span["start"], span["end"]
    checked(source_split == split, "evidence out of split scope")
    checked(type(l) is int and type(h) is int and 0 <= l < h <= len(raw) // 2, "invalid UTF-16 offsets")
    checked(raw[2*l:2*h].decode("utf-16-le") == span["text"], "source span text mismatch")
    return key, raw, l, h


def score_input(data, metric):
    docs, chunks = validate_and_load(data)
    engine = BM25(chunks)
    rows = data["final"]
    # Do retrieval first. No labels, primary IDs, or gold spans in retrieval inputs.
    ranked = {key: engine.rank(row["query"]) for key, row in rows.items() if row["split"] == "test"}
    scores, records, test_status = [], [], Counter()
    audit = Counter()
    for key, row in rows.items():
        split, status = row["split"], row["status"]
        checked(row["done"] is True and row["skip"] is False and row["decision"] in {"approve", "edit"},
                "unresolved AI annotation")
        checked(docs[row["primary"]][0] == split, "primary source out of split scope")
        spans = [checked_span(s, docs, split) for s in row["spans"]]
        if split != "test":
            continue
        test_status[status] += 1
        rank, gold = ranked[key], set()
        if status in SCORABLE:
            for doc, raw, l, h in spans:
                candidates = [c for c in chunks if c.doc == doc]
                matches = {c.sequence for c in candidates if max(l, c.begin) < min(h, c.end)
                           and raw[2*max(l, c.begin):2*min(h, c.end)].decode("utf-16-le").strip()}
                checked(bool(matches), "scorable span unmapped")
                gold.update(matches)
                audit["scored_spans"] += 1
                audit["spans_other_than_primary"] += int(doc != row["primary"])
                audit["spans_not_wholly_inside_one_chunk"] += int(
                    not any(c.begin <= l and h <= c.end for c in candidates)
                )
            checked(bool(gold), "scorable row without gold")
            audit["queries_with_more_than_k_gold_chunks"] += int(len(gold) > K)
            scored = metric(rank, gold, K)
            scores.append(scored)
        else:
            audit["excluded_queries_with_spans"] += int(bool(spans))
            scored = {}
        # In-memory private rows for local exact comparison only; never emitted by CLI.
        records.append(dict(query_id=key, status=status, rank=rank, gold=sorted(gold), **scored))
    checked(len(scores) == 123, "scored roster mismatch")
    summary = {
        "profile": PROFILE,
        "dataset_digest_sha256": INPUT_SHA,
        "metric_version": VERSION,
        "arm": "standalone_bm25_not_matched_e0",
        "k": K,
        "development_queries": 78,
        "test_queries": len(ranked),
        "test_scored": len(scores),
        "test_excluded": len(ranked) - len(scores),
        "test_documents": sum(split == "test" for split, _ in docs.values()),
        "test_chunks": len(chunks),
        "human_reviewer_count": 0,
        "blind": False,
        "hit_count_at_6": sum(r["mrr"] > 0 for r in scores),
        "top_1_count": sum(r["mrr"] == 1 for r in scores),
    }
    summary["hit_rate_at_6"] = summary["hit_count_at_6"] / len(scores)
    for key, name in [("recall@6", "recall_at_6"), ("precision@6", "precision_at_6"),
                      ("mrr", "mrr_at_6"), ("ndcg@6", "ndcg_at_6")]:
        summary[name] = statistics.fmean(r[key] for r in scores)
    return summary, dict(audit), dict(test_status), records


def load_metric():
    path = Path(__file__).resolve().parents[2] / "BE" / "evaluation" / "metrics.py"
    source = path.read_bytes()
    checked(digest(source) == METRICS_SHA, "checkout does not contain the audited scorer")
    module = ModuleType("_studymap_project_metrics")
    # Execute the checked source bytes, never an unchecked cached .pyc.
    exec(compile(source, str(path), "exec"), module.__dict__)
    checked(module.RETRIEVAL_METRIC_VERSION == VERSION, "metric version mismatch")
    return module.retrieval_metrics


def manifest(audit, status):
    return {
        "profile": PROFILE,
        "classification": "AI-labelled exploratory; standalone BM25; not official R7",
        "labels": {"human_reviewer_count": 0, "review_mode": "ai_review", "blind": False,
                   "freeze": None, "locked": False},
        "dataset_digest_sha256": INPUT_SHA,
        "standalone_archive_sha256": "a2fe970b1657d81dad086f8b2515e70d492756fd9d70523aa338c85c0af8f5d6",
        "fixed_replay": {"bm25": {"k1": 1.5, "b": 0.75, "query_terms": "unique", "positive_only": True},
                         "chunking": {"width_nonwhitespace_words": WIDTH, "overlap": 0},
                         "tokenizer": "NFC casefold, Python regex \\w+",
                         "candidate_k": CANDIDATES, "score_k": K, "tie_break": "original chunk ordinal",
                         "scope": "all five Test documents for every Test query", "seed": None,
                         "qrels": "non-whitespace overlap with an exact UTF-16 AI-evidence span"},
        "metric_version": VERSION,
        "metrics_py_sha256": METRICS_SHA,
        "metric_reference_sha": "261cae80113f46e0c5419900fea1bb750e8bcf50",
        "test_label_status_counts": status,
        "evidence_mapping_audit": audit,
        "runtime": {"python": sys.version.split()[0], "model": None, "paid_api": False},
        "timing": "not measured",
        "not_measured": ["matched E0-E7", "post-review E7", "answer quality", "refusal accuracy"],
    }


def json_write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Private StudyMap_228_AI.json")
    parser.add_argument("--output-dir", required=True, type=Path, help="New directory; must not exist")
    args = parser.parse_args()
    try:
        raw = args.input.read_bytes()
        checked(digest(raw) == INPUT_SHA, "wrong input digest; use the exact private benchmark input")
        report, audit, status, _ = score_input(json.loads(raw), load_metric())
        args.output_dir.mkdir(mode=0o700)
        json_write(args.output_dir / "bm25_ai_150_summary.json", report)
        json_write(args.output_dir / "benchmark_manifest.json", manifest(audit, status))
        with (args.output_dir / "bm25_ai_150_summary.csv").open("x", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(report))
            writer.writeheader()
            writer.writerow(report)
    except ValueError as exc:
        # Input is digest-pinned. Avoid exposing input strings or tracebacks.
        parser.exit(2, "Replay rejected: " + str(exc) + "\n")
    except (OSError, KeyError, TypeError):
        parser.exit(2, "Replay rejected: input, scorer, or fresh output directory unavailable\n")
    print("Verified standalone BM25; wrote three aggregate-only files.")


if __name__ == "__main__":
    main()

