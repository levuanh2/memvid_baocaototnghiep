"""Independent synthetic PR300 benchmark, including per-query metadata work.

Run as a script with --review-be pointing at the exact reviewed checkout's BE.
No provider, production index, database or network dependency is used.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import resource
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import faiss
import numpy as np


def numpy_oracle(vectors, ids, positions, query, k):
    """Independent float64 squared L2; ties resolved by external ID."""
    positions = np.asarray(positions, dtype=np.int64)
    if not len(positions):
        return [], []
    diff = vectors[positions].astype(np.float64) - query[0].astype(np.float64)
    distances = np.sum(diff * diff, axis=1)
    chosen = np.lexsort((ids[positions], distances))[:k]
    return ids[positions][chosen].tolist(), distances[chosen].tolist()


def run_case(sf, n, dim, kind, repeats, seed):
    rng = np.random.default_rng(seed + n)
    vectors = rng.normal(size=(n, dim)).astype(np.float32)
    ids = np.arange(n, dtype=np.int64) if kind == "flat" else rng.permutation(np.arange(n, dtype=np.int64) * 7 + 101)
    index = faiss.IndexFlatL2(dim)
    if kind == "idmap":
        index = faiss.IndexIDMap(index)
        index.add_with_ids(vectors, ids)
    else:
        index.add(vectors)
    documents = {f"d{i}": SimpleNamespace(metadata={"source_stem": "allowed" if i % 100 == 0 else "outside",
                 "chunk_id": int(ids[i])}, page_content=f"synthetic-{i}") for i in range(n)}
    class Store:
        def search(self, identifier):
            return documents[identifier]
    mapping = {int(ids[i]): f"d{i}" for i in range(n)}
    vs = SimpleNamespace(docstore=Store(), index_to_docstore_id=mapping)
    allowed_positions = list(range(0, n, 100))
    queries = rng.normal(size=(repeats, dim)).astype(np.float32)
    rows = []
    for strategy in ("global", "adaptive", "subset", "exact", "independent_numpy"):
        lat, setup, candidates, memory, recall, violations = [], [], [], [], [], []
        for query in queries:
            q = query.reshape(1, -1)
            gold, _ = numpy_oracle(vectors, ids, allowed_positions, q, 10)
            def execute():
                t0 = time.perf_counter_ns()
                allowed = sf.lc_allowed_positions(vs, lambda stem: stem == "allowed")
                # Include the mapping cost required by an independent numpy search.
                positions_by_id = {int(identifier): pos for pos, identifier in enumerate(ids)} if strategy == "independent_numpy" else None
                t1 = time.perf_counter_ns()
                stats = sf.ScopedSearchStats(strategy=strategy)
                if strategy == "independent_numpy":
                    positions = [positions_by_id[i] for i in allowed]
                    result, _ = numpy_oracle(vectors, ids, positions, q, 10)
                    stats.candidates = len(positions)
                else:
                    result = [i for _, i in sf.scoped_search(index, q, 10, allowed, strategy=strategy,
                              fetch_k=50, max_fetch=256, stats=stats)]
                # Include returned-ID lookup and live metadata scope recheck.
                result = [i for i in result if i in mapping
                          and vs.docstore.search(mapping[i]).metadata.get("source_stem") == "allowed"]
                t2 = time.perf_counter_ns()
                return result, stats, (t2 - t0) / 1e6, (t1 - t0) / 1e6
            got, stats, elapsed, build_ms = execute()
            lat.append(elapsed)
            setup.append(build_ms)
            candidates.append(stats.candidates)
            recall.append(len(set(got) & set(gold)) / len(gold) if gold else None)
            allowed_ids = {int(ids[i]) for i in allowed_positions}
            violations.append(len(set(got) - allowed_ids))
            if not memory:
                tracemalloc.start()
                try:
                    execute()
                    memory.append(tracemalloc.get_traced_memory()[1])
                finally:
                    tracemalloc.stop()
        rows.append({"n": n, "dim": dim, "index": kind, "strategy": strategy,
                     "recall_at_10": float(np.mean(recall)), "scope_violations": sum(violations),
                     "p50_total_ms": float(np.percentile(lat, 50)), "p95_total_ms": float(np.percentile(lat, 95)),
                     "p50_metadata_ms": float(np.percentile(setup, 50)), "mean_candidates": float(np.mean(candidates)),
                     "python_peak_alloc_bytes": max(memory), "allowed_count": len(allowed_positions)})
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--review-be", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dim", type=int, default=1024)
    parser.add_argument("--repeats", type=int, default=11)
    args = parser.parse_args()
    sys.path.insert(0, str(args.review_be.resolve()))
    from app.domains.retrieval import scoped_faiss as sf
    faiss.omp_set_num_threads(1)
    # Cross-check the independently vectorized oracle with PR301's Python oracle.
    spec = importlib.util.spec_from_file_location("codex_python_oracle", Path(__file__).with_name("scoped_oracle.py"))
    oracle = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = oracle
    spec.loader.exec_module(oracle)
    small = np.random.default_rng(901).normal(size=(459, 16)).astype(np.float32)
    positions = list(range(0, 459, 7))
    snap = oracle.Snapshot("v1", tuple(oracle.Row(i, tuple(map(float, v)), "a" if i in positions else "b") for i, v in enumerate(small)))
    q = np.ones((1, 16), dtype=np.float32)
    expected = oracle.exact(snap, tuple(map(float, q[0])), ("a",), 10).ids
    assert tuple(numpy_oracle(small, np.arange(459), positions, q, 10)[0]) == expected
    rows = []
    for n in (459, 5000, 50000):
        for kind in ("flat", "idmap"):
            rows.extend(run_case(sf, n, args.dim, kind, args.repeats, 20261213))
    report = {"head_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.review_be, text=True).strip(),
              "python": platform.python_version(), "numpy": np.__version__, "faiss": faiss.__version__,
              "threads": 1, "repeats": args.repeats, "seed": 20261213,
              "oracle_crosscheck": "PASS vs PR301 Python oracle on 459x16 synthetic vectors",
              "records": rows, "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
              "limitations": ["Synthetic metadata scan+allowed mapping+search+returned mapping measured per query.",
                              "Embedding/network/index load/build excluded equally; corpus/index setup outside timer.",
                              "Tracemalloc excludes native FAISS allocations; RSS is whole-process high-water, not per-strategy delta.",
                              "IDMap metadata keys use external labels; LC production row-position handling tested separately."]}
    args.output.write_text(json.dumps(report, indent=2))
    print(json.dumps({"output": str(args.output), "rows": len(rows), "max_scope_violations": max(r["scope_violations"] for r in rows)}))


if __name__ == "__main__":
    main()
