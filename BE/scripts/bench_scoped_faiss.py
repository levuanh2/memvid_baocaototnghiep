"""Benchmark scoped FAISS strategies A/B/C/D (Round 3, PR-R3-03, RET-01).

Synthetic, local, free. No model is loaded and the production index is not read:
vectors are random unit vectors clustered per document, in the dimension of
bge-m3 (1024) by default.

    python scripts/bench_scoped_faiss.py --out /tmp/bench.json

Strategies (see app/domains/retrieval/scoped_faiss.py):
  A global   one global window (fetch_k = max(30, 5k)) then post-filter (pre-Round-3)
  B adaptive doubling window, bound = whole index, then C
  C subset   IDSelectorBatch over the allowed ids (production default)
  D exact    brute force over the allowed vectors (oracle)

Metrics per (corpus, scope, strategy): Recall@K and Precision@K against a full-scan
ground truth that does not use scoped_faiss,
fill rate (returned / min(K, |allowed|)), p50/p95 latency, mean candidates,
peak traced memory of one search, scope violations.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
import tracemalloc
from pathlib import Path

import faiss
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.domains.retrieval import scoped_faiss as sf  # noqa: E402

K = 10


def _norm(x):
    x = x.astype("float32")
    faiss.normalize_L2(x)
    return x


def build_corpus(n: int, dim: int, rng):
    """Documents with Zipf-like chunk counts; each document is a cluster."""
    sizes = []
    left = n
    while left > 0:
        s = int(min(left, max(1, rng.zipf(1.6))))
        s = min(s, max(1, n // 4))
        sizes.append(s)
        left -= s
    centers = _norm(rng.standard_normal((len(sizes), dim)))
    vecs, doc_of = [], []
    for d, s in enumerate(sizes):
        pts = centers[d] + 0.35 * rng.standard_normal((s, dim)).astype("float32") / np.sqrt(dim) * 8
        vecs.append(_norm(pts))
        doc_of += [d] * s
    return _norm(np.concatenate(vecs)), np.array(doc_of), centers


def adversarial(n_b: int, dim: int, rng):
    """Doc A: 1 chunk. Doc B: n_b chunks closer to the query. Plus filler."""
    q = _norm(rng.standard_normal((1, dim)))[0]
    # B chunks sit at noise norm 0.3 from q, A at noise norm 1.0: every B is closer.
    b = _norm(q + 0.3 * _norm(rng.standard_normal((n_b, dim))))
    a = _norm((q + 1.0 * _norm(rng.standard_normal((1, dim)))[0]).reshape(1, -1))
    filler = _norm(rng.standard_normal((400, dim)))
    vecs = np.concatenate([b, a, filler])
    doc_of = np.array([1] * n_b + [0] + [2 + i // 20 for i in range(400)])
    return vecs, doc_of, q


def scopes(doc_of, rng):
    docs, counts = np.unique(doc_of, return_counts=True)
    order = np.argsort(counts)
    out = {
        "single_small_doc": [int(docs[order[0]])],
        "single_large_doc": [int(docs[order[-1]])],
        "three_docs": [int(d) for d in rng.choice(docs, size=min(3, len(docs)), replace=False)],
    }
    tot = 0
    pick = []
    for d in rng.permutation(docs):
        pick.append(int(d))
        tot += int(counts[docs == d][0])
        if tot >= 0.10 * len(doc_of):
            break
    out["about_10pct"] = pick
    return out


def full_scan_truth(vecs, ids, q, allowed):
    """Ground truth independent of scoped_faiss: score all vectors, filter, sort."""
    dist = ((vecs - q[0]) ** 2).sum(1)
    order = np.argsort(dist, kind="stable")
    return [int(ids[j]) for j in order if int(ids[j]) in allowed][:K]


def run_case(index, queries, allowed, strategies, fetch_k, vecs, ids=None):
    res = {}
    ids = np.arange(len(vecs)) if ids is None else ids
    oracle = [full_scan_truth(vecs, ids, q, allowed) for q in queries]
    for strat in strategies:
        lat, cand, rec, prec, fill, viol = [], [], [], [], [], 0
        for qi, q in enumerate(queries):
            st = sf.ScopedSearchStats(strategy=strat)
            t0 = time.perf_counter()
            hits = sf.scoped_search(index, q, K, allowed, strategy=strat, fetch_k=fetch_k, stats=st)
            lat.append((time.perf_counter() - t0) * 1000)
            ids = [i for _, i in hits]
            viol += sum(1 for i in ids if i not in allowed)
            o = set(oracle[qi])
            want = min(K, len(allowed))
            rec.append(len(o & set(ids)) / max(1, len(o)))
            prec.append(len(o & set(ids)) / len(ids) if ids else 0.0)
            fill.append(len(ids) / max(1, want))
            cand.append(st.candidates)
        tracemalloc.start()
        sf.scoped_search(index, queries[0], K, allowed, strategy=strat, fetch_k=fetch_k)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        res[strat] = {
            "recall_at_k": round(float(np.mean(rec)), 4),
            "precision_at_k": round(float(np.mean(prec)), 4),
            "fill_rate": round(float(np.mean(fill)), 4),
            "p50_ms": round(float(np.percentile(lat, 50)), 3),
            "p95_ms": round(float(np.percentile(lat, 95)), 3),
            "mean_candidates": round(float(np.mean(cand)), 1),
            "peak_traced_kb": round(peak / 1024, 1),
            "scope_violations": viol,
        }
    return res


def lc_allowed_set_cost(n: int, rng):
    """Time to build the allowed position set from a LangChain docstore of n docs,
    with the predicate production uses (canonical stem + timestamp alias)."""
    from app.domains.retrieval.hybrid import _chunk_visible_for_sources, _norm_stem, _selected_stem_aliases
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_core.documents import Document

    store = InMemoryDocstore({f"d{i}": Document(page_content="x", metadata={
        "chunk_id": i, "source_stem": f"Bai giang so {i % 50}_pdf_20261201_0{i % 7}0000"})
        for i in range(n)})
    norms, bases = _selected_stem_aliases(["Bai giang so 7.pdf", "Bai giang so 8.pdf"])

    class VS:
        docstore = store
        index_to_docstore_id = {i: f"d{i}" for i in range(n)}

    lat = []
    for _ in range(20):
        t0 = time.perf_counter()
        sf.lc_allowed_positions(VS, lambda s: _chunk_visible_for_sources(_norm_stem(s), norms, bases))
        lat.append((time.perf_counter() - t0) * 1000)
    return {"n": n, "p50_ms": round(float(np.percentile(lat, 50)), 3),
            "p95_ms": round(float(np.percentile(lat, 95)), 3)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dim", type=int, default=1024)
    ap.add_argument("--sizes", default="459,5000,50000")
    ap.add_argument("--queries", type=int, default=100)
    ap.add_argument("--seed", type=int, default=20261212)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    rng = np.random.default_rng(args.seed)
    strategies = ["global", "adaptive", "subset", "exact"]
    fetch_k = max(30, 5 * K)
    report = {
        "env": {"python": platform.python_version(), "faiss": faiss.__version__,
                "numpy": np.__version__, "machine": platform.machine(),
                "threads": faiss.omp_get_max_threads()},
        "params": {"dim": args.dim, "k": K, "fetch_k_A": fetch_k, "queries": args.queries,
                   "seed": args.seed, "index": "IndexFlatL2 (as production)"},
        "cases": [],
        "lc_allowed_set": [],
    }
    for n in [int(s) for s in args.sizes.split(",")]:
        vecs, doc_of, centers = build_corpus(n, args.dim, rng)
        index = faiss.IndexFlatL2(args.dim)
        index.add(vecs)
        for name, docs in scopes(doc_of, rng).items():
            allowed = {int(i) for i in np.flatnonzero(np.isin(doc_of, docs))}
            # Half the queries near an in-scope chunk, half near a random chunk.
            qs = []
            al = np.array(sorted(allowed))
            for j in range(args.queries):
                base = vecs[rng.choice(al)] if j % 2 == 0 else vecs[rng.integers(len(vecs))]
                qs.append(_norm((base + 0.05 * rng.standard_normal(args.dim).astype("float32")).reshape(1, -1)))
            report["cases"].append({"corpus": n, "docs": int(doc_of.max() + 1), "scope": name,
                                    "allowed": len(allowed),
                                    "results": run_case(index, qs, allowed, strategies, fetch_k, vecs)})
        report["lc_allowed_set"].append(lc_allowed_set_cost(n, rng))
    # Required adversarial case: Doc A 1 chunk, Doc B n_b closer chunks. The windows
    # the old code used are 30 (LangChain path, top_k=6), 12 (legacy, top_k=6) and 10
    # (retrieve_scored); this benchmark's A window is fetch_k = max(30, 5k) = 50.
    for n_b in (40, 200):
        vecs, doc_of, q = adversarial(n_b, args.dim, rng)
        index = faiss.IndexFlatL2(args.dim)
        index.add(vecs)
        allowed = {int(i) for i in np.flatnonzero(doc_of == 0)}
        qs = [_norm((q + 0.01 * rng.standard_normal(args.dim).astype("float32")).reshape(1, -1))
              for _ in range(args.queries)]
        for fk in (30, fetch_k):
            report["cases"].append({"corpus": len(vecs), "docs": int(doc_of.max() + 1),
                                    "scope": f"adversarial_docA_vs_{n_b}_docB_fetchk{fk}",
                                    "allowed": len(allowed),
                                    "results": run_case(index, qs, allowed, strategies, fk, vecs)})
    # Legacy layout: IndexIDMap with non-positional chunk ids, 5 000 chunks.
    vecs, doc_of, _ = build_corpus(5000, args.dim, rng)
    ids = (100 + 3 * np.arange(len(vecs)) + rng.integers(0, 2, len(vecs)).cumsum()).astype("int64")
    index = faiss.IndexIDMap(faiss.IndexFlatL2(args.dim))
    index.add_with_ids(vecs, ids)
    docs = scopes(doc_of, rng)["three_docs"]
    allowed = {int(ids[i]) for i in np.flatnonzero(np.isin(doc_of, docs))}
    pos = np.flatnonzero(np.isin(doc_of, docs))
    qs = [_norm((vecs[rng.choice(pos)] + 0.05 * rng.standard_normal(args.dim).astype("float32")).reshape(1, -1))
          for _ in range(args.queries)]
    report["cases"].append({"corpus": len(vecs), "docs": int(doc_of.max() + 1), "scope": "idmap_sparse_ids_three_docs",
                            "allowed": len(allowed),
                            "results": run_case(index, qs, allowed, strategies, fetch_k, vecs, ids)})
    txt = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        args.out.write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()
