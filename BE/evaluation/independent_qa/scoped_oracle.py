"""Exact scoped ranking and deliberately bounded comparison strategies.

This is a research oracle, not a replacement production retriever. All strategies
use the same exhaustive scorer: timing compares Python algorithms, not FAISS ANN.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import time
import tracemalloc
from dataclasses import dataclass
from typing import Callable

from shared.source_id import canonical_source_stem


@dataclass(frozen=True)
class Row:
    chunk_id: int
    vector: tuple[float, ...]
    source: str | None
    deleted: bool = False


@dataclass(frozen=True)
class Snapshot:
    version: str
    rows: tuple[Row, ...]
    metric: str = "l2"

    def __post_init__(self):
        if self.metric not in {"l2", "ip", "cosine"}:
            raise ValueError("unknown metric")
        if not isinstance(self.rows, tuple) or any(not isinstance(r.vector, tuple) for r in self.rows):
            raise TypeError("snapshot rows and vectors must be immutable tuples")
        if len({r.chunk_id for r in self.rows}) != len(self.rows):
            raise ValueError("duplicate chunk ID")
        if len({len(r.vector) for r in self.rows}) > 1:
            raise ValueError("mixed dimensions")
        if any(not r.vector or not all(math.isfinite(x) for x in r.vector) for r in self.rows):
            raise ValueError("invalid vector")


@dataclass(frozen=True)
class Result:
    ids: tuple[int, ...]
    candidate_count: int
    scored_count: int
    version: str


def allowed_rows(snapshot: Snapshot, sources: tuple[str, ...]) -> list[Row]:
    allowed = {canonical_source_stem(s) for s in sources}
    allowed.discard("")
    return [r for r in snapshot.rows if not r.deleted and r.source
            and canonical_source_stem(r.source) in allowed]


def score(query: tuple[float, ...], row: Row, metric: str) -> float:
    if len(query) != len(row.vector) or not query or not all(math.isfinite(x) for x in query):
        raise ValueError("invalid query dimension or value")
    if metric == "l2":
        return sum((a - b) ** 2 for a, b in zip(query, row.vector))
    dot = sum(a * b for a, b in zip(query, row.vector))
    if metric == "ip":
        return -dot
    norm = math.sqrt(sum(a * a for a in query) * sum(b * b for b in row.vector))
    if not norm:
        raise ValueError("cosine undefined for zero vectors")
    return -dot / norm


def _rank(snapshot, query, rows):
    return sorted(rows, key=lambda r: (score(query, r, snapshot.metric), r.chunk_id))


def exact(snapshot: Snapshot, query: tuple[float, ...], sources: tuple[str, ...], k: int) -> Result:
    if type(k) is not int or k < 0:
        raise ValueError("k must be nonnegative")
    rows = allowed_rows(snapshot, sources)
    ranked = _rank(snapshot, query, rows) if k else []
    return Result(tuple(r.chunk_id for r in ranked[:k]), len(rows), len(rows) if k else 0, snapshot.version)


def post_filter(snapshot, query, sources, k, *, fetch_k=None):
    if type(k) is not int or k < 0:
        raise ValueError("k must be nonnegative")
    cap = k if fetch_k is None else fetch_k
    if type(cap) is not int or cap < 0:
        raise ValueError("fetch_k must be nonnegative")
    candidates = _rank(snapshot, query, snapshot.rows)[:cap] if k else []
    allowed = {r.chunk_id for r in allowed_rows(snapshot, sources)}
    return Result(tuple(r.chunk_id for r in candidates if r.chunk_id in allowed)[:k],
                  len(candidates), len(snapshot.rows) if k else 0, snapshot.version)


def adaptive(snapshot, query, sources, k, *, cap=256):
    """Allowed-fraction estimate with a budget; no exact recall guarantee."""
    n = len(snapshot.rows)
    n_allowed = len(allowed_rows(snapshot, sources))
    fetch = min(n, cap, max(k, math.ceil(k * n / n_allowed))) if n_allowed else 0
    return post_filter(snapshot, query, sources, k, fetch_k=fetch)


def subset(snapshot, query, sources, k):
    """Reference allowed-ID subset using the same metric and deterministic tie rule."""
    return exact(snapshot, query, sources, k)


def cases():
    for n in (40, 1000, 10000):
        rows = tuple(Row(i, (float(i + 1),), "outside") for i in range(n))
        rows += (Row(n, (float(n + 1),), "allowed"),)
        yield f"distractors_{n}", Snapshot("v1", rows), (0.0,), ("allowed",), 1
    yield "multiple_sources", Snapshot("v1", (Row(1, (1.,), "a"), Row(2, (2.,), "b"),
                                                Row(3, (0.,), "outside"))), (0.,), ("a", "b"), 2
    for name, rows, scope in (
        ("single_chunk", (Row(1, (1.,), "a"),), ("a",)),
        ("deleted", (Row(1, (0.,), "a", True), Row(2, (1.,), "a")), ("a",)),
        ("missing_metadata", (Row(1, (0.,), None), Row(2, (1.,), "a")), ("a",)),
        ("duplicate_vectors", (Row(2, (1.,), "a"), Row(1, (1.,), "a")), ("a",)),
        ("equal_distance", (Row(2, (-1.,), "a"), Row(1, (1.,), "a")), ("a",)),
        ("empty_scope", (Row(1, (0.,), "a"),), ()),
        ("source_alias", (Row(1, (1.,), "Doc Alpha.pdf"),), ("Doc Alpha.pdf",)),
    ):
        yield name, Snapshot("v1", rows), (0.,), scope, 2


def compare(snapshot: Snapshot, query, sources, k: int, adapter: Callable) -> dict:
    """Evaluate an external retriever adapter returning Result against this snapshot."""
    gold = exact(snapshot, query, sources, k)
    result = adapter(snapshot, query, sources, k)
    gold_ids, ids = set(gold.ids), set(result.ids)
    allowed = {r.chunk_id for r in allowed_rows(snapshot, sources)}
    duplicates = len(result.ids) - len(ids)
    return {"recall_at_k": len(ids & gold_ids) / len(gold_ids) if gold_ids else None,
            "precision_at_k": len(ids & gold_ids) / k if k else None,
            "scope_violations": len(ids - allowed), "duplicate_results": duplicates,
            "snapshot_match": result.version == snapshot.version,
            "candidate_count": result.candidate_count, "scored_count": result.scored_count,
            "exact_order": result.ids == gold.ids, "expected_ids": gold.ids, "actual_ids": result.ids}


def benchmark(repeats=11):
    if repeats < 2:
        raise ValueError("at least two repeats")
    records = []
    for name, snap, q, sources, k in cases():
        for label, fn in (("global_post_filter", post_filter), ("adaptive_capped_256", adaptive),
                          ("allowed_subset", subset), ("exact_oracle", exact)):
            metrics = compare(snap, q, sources, k, fn)
            samples = []
            for _ in range(repeats):
                start = time.perf_counter_ns()
                fn(snap, q, sources, k)
                samples.append((time.perf_counter_ns() - start) / 1e6)
            tracemalloc.start()
            try:
                fn(snap, q, sources, k)
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
            records.append({"case": name, "strategy": label, **metrics,
                            "latency_p50_ms": statistics.median(samples),
                            "latency_p95_ms": sorted(samples)[math.ceil(.95 * repeats) - 1],
                            "python_peak_alloc_bytes": peak})
    return {"status": "SUCCESS", "fixture_only": True, "python": platform.python_version(),
            "repeats": repeats, "metric": "squared_l2", "records": records,
            "limitations": ["Exhaustive Python scorer, not FAISS latency or RSS.",
                            "Subset and oracle share a scorer; FAISS cross-check is in tests.",
                            "Concurrent snapshot replacement is tested separately."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=11)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.repeats), indent=2))
