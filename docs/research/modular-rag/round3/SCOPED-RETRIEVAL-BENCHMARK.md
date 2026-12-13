# Scoped FAISS retrieval benchmark (Round 3, PR-R3-03, RET-01)

Status: **MEASURED on synthetic data.** Production-equivalent quality: **NOT RUN** (no
production index, no real embeddings; IDX-06 is withdrawn and the index was not rebuilt).

## The problem

Every FAISS path searched the whole index for a fixed window and dropped out-of-scope
hits afterwards: `max(30, 5·top_k)` on the LangChain path (production,
`USE_LC_VECTOR_STORE=1`), `max(10, 2·top_k)` on the legacy `IndexIDMap` path, and a
fixed 10 inside `retrieve_scored`. When another document has more chunks closer to the
query than the window holds, the user's own chunks are never seen.

## Strategies

Code: `BE/app/domains/retrieval/scoped_faiss.py`. Benchmark: `BE/scripts/bench_scoped_faiss.py`.

| | Strategy | How |
|---|---|---|
| A | `global` | one global window, then post-filter (the pre-Round-3 code) |
| B | `adaptive` | global window doubled until K in-scope hits or the whole index, then C |
| C | `subset` | `faiss.IDSelectorBatch` over the allowed ids; exact for `IndexFlatL2` |
| D | `exact` | reconstruct the allowed vectors and rank with numpy (oracle) |

## Method

- Synthetic unit vectors, dim 1024 (bge-m3 size), `IndexFlatL2` as in production.
- Corpora of 459 (production chunk count), 5 000 and 50 000 chunks; documents have
  Zipf-like chunk counts and are clusters.
- Scopes: the smallest document, the largest document, three random documents, about
  10 % of the corpus. 100 queries per scope: half near an in-scope chunk, half near a
  random chunk.
- Required adversarial case: Doc A has 1 chunk, Doc B has 40 (and 200) chunks that are
  all closer to the query; A's window measured at 30 (old LangChain path at top_k=6)
  and at 50 (this benchmark's K=10).
- Legacy layout: `IndexIDMap` with non-positional chunk ids, 5 000 chunks, three documents.
- K=10. Recall@K and Precision@K against a full scan of every vector, filtered and
  sorted in numpy, which does not use the code under test. Fill = returned / min(K, allowed).
  Candidates = vectors returned by FAISS (A, B) or scored (C, D). Peak KB = Python
  `tracemalloc` peak of one search (FAISS's C++ allocations are not traced).
- Seed 20261212. Environment: Python 3.11.18, faiss-cpu 1.16.1, numpy 2.4.6, x86_64, 4 threads,
  cloud container. Raw output: `bench/scoped-faiss-bench.json`.

## Results

Run on an otherwise idle container (an earlier run made while the test suite was running
gave 2–3× higher latencies for A and B; recall values were identical).

| Corpus | Scope | Allowed | Strategy | Recall@10 | Precision@10 | Fill | p50 ms | p95 ms | Candidates | Peak KB | Violations |
|---:|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 459 | single_small_doc | 1 | global | 0.53 | 0.53 | 0.53 | 0.062 | 0.11 | 50.0 | 3.5 | 0 |
| 459 | single_small_doc | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.118 | 0.472 | 322.5 | 3.5 | 0 |
| 459 | single_small_doc | 1 | subset | 1.0 | 1.0 | 1.0 | 0.014 | 0.021 | 1.0 | 1.6 | 0 |
| 459 | single_small_doc | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.024 | 1.0 | 10.3 | 0 |
| 459 | single_large_doc | 114 | global | 0.889 | 1.0 | 0.889 | 0.07 | 0.111 | 50.0 | 12.3 | 0 |
| 459 | single_large_doc | 114 | adaptive | 1.0 | 1.0 | 1.0 | 0.079 | 0.204 | 87.0 | 12.2 | 0 |
| 459 | single_large_doc | 114 | subset | 1.0 | 1.0 | 1.0 | 0.037 | 0.062 | 114.0 | 11.3 | 0 |
| 459 | single_large_doc | 114 | exact | 1.0 | 1.0 | 1.0 | 0.09 | 0.135 | 114.0 | 955.0 | 0 |
| 459 | three_docs | 8 | global | 0.2238 | 0.7 | 0.2238 | 0.063 | 0.102 | 50.0 | 4.4 | 0 |
| 459 | three_docs | 8 | adaptive | 1.0 | 1.0 | 1.0 | 0.491 | 0.572 | 1062.7 | 35.5 | 0 |
| 459 | three_docs | 8 | subset | 1.0 | 1.0 | 1.0 | 0.018 | 0.024 | 8.0 | 2.5 | 0 |
| 459 | three_docs | 8 | exact | 1.0 | 1.0 | 1.0 | 0.018 | 0.029 | 8.0 | 98.8 | 0 |
| 459 | about_10pct | 54 | global | 0.667 | 0.92 | 0.667 | 0.068 | 0.107 | 50.0 | 5.4 | 0 |
| 459 | about_10pct | 54 | adaptive | 1.0 | 1.0 | 1.0 | 0.139 | 0.311 | 176.0 | 5.4 | 0 |
| 459 | about_10pct | 54 | subset | 1.0 | 1.0 | 1.0 | 0.028 | 0.048 | 54.0 | 4.6 | 0 |
| 459 | about_10pct | 54 | exact | 1.0 | 1.0 | 1.0 | 0.042 | 0.063 | 54.0 | 468.6 | 0 |
| 5000 | single_small_doc | 1 | global | 0.5 | 0.5 | 0.5 | 0.759 | 0.809 | 50.0 | 4.3 | 0 |
| 5000 | single_small_doc | 1 | adaptive | 1.0 | 1.0 | 1.0 | 1.552 | 8.827 | 3898.0 | 4.4 | 0 |
| 5000 | single_small_doc | 1 | subset | 1.0 | 1.0 | 1.0 | 0.025 | 0.03 | 1.0 | 1.6 | 0 |
| 5000 | single_small_doc | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.02 | 1.0 | 10.4 | 0 |
| 5000 | single_large_doc | 1250 | global | 0.692 | 0.81 | 0.692 | 0.866 | 1.392 | 50.0 | 160.6 | 0 |
| 5000 | single_large_doc | 1250 | adaptive | 1.0 | 1.0 | 1.0 | 1.085 | 5.297 | 339.0 | 160.6 | 0 |
| 5000 | single_large_doc | 1250 | subset | 1.0 | 1.0 | 1.0 | 0.463 | 0.524 | 1250.0 | 160.6 | 0 |
| 5000 | single_large_doc | 1250 | exact | 1.0 | 1.0 | 1.0 | 1.261 | 1.482 | 1250.0 | 10172.0 | 0 |
| 5000 | three_docs | 13 | global | 0.164 | 0.54 | 0.164 | 0.917 | 1.02 | 50.0 | 4.8 | 0 |
| 5000 | three_docs | 13 | adaptive | 1.0 | 1.0 | 1.0 | 8.374 | 10.387 | 7600.0 | 352.0 | 0 |
| 5000 | three_docs | 13 | subset | 1.0 | 1.0 | 1.0 | 0.03 | 0.053 | 13.0 | 2.9 | 0 |
| 5000 | three_docs | 13 | exact | 1.0 | 1.0 | 1.0 | 0.03 | 0.06 | 13.0 | 138.8 | 0 |
| 5000 | about_10pct | 627 | global | 0.598 | 0.75 | 0.598 | 0.906 | 0.966 | 50.0 | 40.6 | 0 |
| 5000 | about_10pct | 627 | adaptive | 1.0 | 1.0 | 1.0 | 1.368 | 4.826 | 510.0 | 40.6 | 0 |
| 5000 | about_10pct | 627 | subset | 1.0 | 1.0 | 1.0 | 0.226 | 0.297 | 627.0 | 42.4 | 0 |
| 5000 | about_10pct | 627 | exact | 1.0 | 1.0 | 1.0 | 0.871 | 1.142 | 627.0 | 5087.1 | 0 |
| 50000 | single_small_doc | 1 | global | 0.5 | 0.5 | 0.5 | 12.277 | 14.394 | 50.0 | 4.3 | 0 |
| 50000 | single_small_doc | 1 | adaptive | 1.0 | 1.0 | 1.0 | 53.146 | 186.016 | 36400.0 | 4.8 | 0 |
| 50000 | single_small_doc | 1 | subset | 1.0 | 1.0 | 1.0 | 0.136 | 0.162 | 1.0 | 1.6 | 0 |
| 50000 | single_small_doc | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.021 | 1.0 | 10.3 | 0 |
| 50000 | single_large_doc | 12500 | global | 0.694 | 0.78 | 0.694 | 13.296 | 17.128 | 50.0 | 640.6 | 0 |
| 50000 | single_large_doc | 12500 | adaptive | 1.0 | 1.0 | 1.0 | 13.717 | 92.636 | 988.0 | 640.6 | 0 |
| 50000 | single_large_doc | 12500 | subset | 1.0 | 1.0 | 1.0 | 3.546 | 4.697 | 12500.0 | 707.9 | 0 |
| 50000 | single_large_doc | 12500 | exact | 1.0 | 1.0 | 1.0 | 13.333 | 15.292 | 12500.0 | 100762.8 | 0 |
| 50000 | three_docs | 3 | global | 0.1733 | 0.5 | 0.1733 | 12.535 | 15.402 | 50.0 | 4.4 | 0 |
| 50000 | three_docs | 3 | adaptive | 1.0 | 1.0 | 1.0 | 185.125 | 222.066 | 83590.0 | 3713.2 | 0 |
| 50000 | three_docs | 3 | subset | 1.0 | 1.0 | 1.0 | 0.134 | 0.156 | 3.0 | 1.8 | 0 |
| 50000 | three_docs | 3 | exact | 1.0 | 1.0 | 1.0 | 0.014 | 0.019 | 3.0 | 38.2 | 0 |
| 50000 | about_10pct | 5932 | global | 0.593 | 0.72 | 0.593 | 12.373 | 14.751 | 50.0 | 640.6 | 0 |
| 50000 | about_10pct | 5932 | adaptive | 1.0 | 1.0 | 1.0 | 15.843 | 104.679 | 1435.0 | 640.6 | 0 |
| 50000 | about_10pct | 5932 | subset | 1.0 | 1.0 | 1.0 | 1.798 | 1.909 | 5932.0 | 640.6 | 0 |
| 50000 | about_10pct | 5932 | exact | 1.0 | 1.0 | 1.0 | 5.438 | 6.446 | 5932.0 | 48090.4 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk30 | 1 | global | 0.0 | 0.0 | 0.0 | 0.057 | 0.115 | 30.0 | 2.6 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk30 | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.115 | 0.195 | 90.0 | 3.7 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk30 | 1 | subset | 1.0 | 1.0 | 1.0 | 0.013 | 0.024 | 1.0 | 1.6 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk30 | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.016 | 1.0 | 10.4 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk50 | 1 | global | 1.0 | 1.0 | 1.0 | 0.061 | 0.112 | 50.0 | 3.0 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk50 | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.059 | 0.104 | 50.0 | 3.1 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk50 | 1 | subset | 1.0 | 1.0 | 1.0 | 0.013 | 0.02 | 1.0 | 1.7 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk50 | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.015 | 1.0 | 10.5 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk30 | 1 | global | 0.0 | 0.0 | 0.0 | 0.098 | 0.172 | 30.0 | 2.2 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk30 | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.506 | 0.617 | 450.0 | 14.7 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk30 | 1 | subset | 1.0 | 1.0 | 1.0 | 0.014 | 0.024 | 1.0 | 1.7 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk30 | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.017 | 1.0 | 10.5 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk50 | 1 | global | 0.0 | 0.0 | 0.0 | 0.102 | 0.163 | 50.0 | 2.9 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk50 | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.574 | 0.652 | 750.0 | 29.9 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk50 | 1 | subset | 1.0 | 1.0 | 1.0 | 0.014 | 0.02 | 1.0 | 1.6 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk50 | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.022 | 1.0 | 10.5 | 0 |
| 5000 | idmap_sparse_ids_three_docs | 1292 | global | 0.994 | 1.0 | 0.994 | 0.99 | 1.039 | 50.0 | 160.6 | 0 |
| 5000 | idmap_sparse_ids_three_docs | 1292 | adaptive | 1.0 | 1.0 | 1.0 | 0.998 | 1.046 | 53.0 | 160.6 | 0 |
| 5000 | idmap_sparse_ids_three_docs | 1292 | subset | 1.0 | 1.0 | 1.0 | 0.483 | 0.537 | 1292.0 | 160.6 | 0 |
| 5000 | idmap_sparse_ids_three_docs | 1292 | exact | 1.0 | 1.0 | 1.0 | 2.099 | 2.268 | 1292.0 | 11037.8 | 0 |

Allowed-set build from a LangChain docstore, production predicate (per scoped query):

| Docs | p50 ms | p95 ms |
|---:|---:|---:|
| 459 | 1.587 | 1.642 |
| 5000 | 17.463 | 31.74 |
| 50000 | 176.488 | 180.586 |

## Verdict

- **A loses in-scope results in every scope shape.** Recall@10 falls to 0.16–0.22 for
  three small documents and to 0.0 in the required adversarial case whenever Doc B has
  more chunks than A's window (40 B chunks at window 30; 200 B chunks at 30 and 50).
  A never leaks out-of-scope chunks (0 violations); what it loses is recall.
- **C (subset) and D (exact) match the full-scan ground truth in every case** (Recall@10
  1.0, 0 violations), including `IndexIDMap` with non-positional ids.
- **Speed depends on the scope size.** For tiny scopes D is fastest (50 000 chunks, three
  allowed: D 0.014 ms, C 0.134 ms, A 12.5 ms). For large scopes C is fastest (12 500
  allowed: C 3.5 ms, D 13.3 ms, A 13.3 ms). D's traced memory grows with the scope, about
  100 MB for 12 500 allowed vectors at dim 1024; C's stays under 1 MB.
- **B is correct but its cost is unbounded for small scopes**: at 50 000 chunks a
  three-chunk scope took p50 185 ms and returned 83 590 candidates.

Decision: **C is the default** (`RAG_SCOPED_FAISS_STRATEGY=subset`): exact, bounded memory,
sub-millisecond for small scopes. D stays the oracle and the fallback when an index type
refuses a selector. `global` stays selectable only for comparison. Unscoped queries (auth
off, no source picked) keep the old global search.

## Production cost of building the allowed set

On the LangChain path the allowed positions are rebuilt from the docstore for every
scoped query, with the production predicate (canonical stem plus timestamp alias): about
1.6 ms at 459 chunks (production today), 17 ms at 5 000 and 176 ms at 50 000 (table
above). This dominates the search itself above a few thousand chunks, so a cache of the
allowed set per store snapshot is needed before the corpus grows past a few thousand
chunks. Recorded in ROUND4-READINESS.

## Safety

- The allowed set is read from the document metadata of the same store object that is
  searched. A document without `source_stem` or `chunk_id` is never in scope.
- After the search each hit is mapped back and its source re-checked against the
  scope. A store changed between the two steps can lose a hit but cannot leak one
  (tests `test_lc_snapshot_change_between_filter_and_map`,
  `test_lc_concurrent_store_replacement_never_leaks`).

## Tests

`BE/tests/test_mr_r3_scoped_faiss.py` (32 tests): Doc A vs 40 closer Doc B chunks for every
strategy and through `HybridRetriever` on both the LangChain and the legacy paths, the old
strategy reproducing RET-01, empty scope, single and multiple sources, timestamped stem
aliases, deleted source, missing metadata, `IndexIDMap` external ids, selector fallback,
adaptive bound fallback, a 20 000-vector corpus against the oracle, every strategy
against an independent full scan (L2, inner product, sparse `IndexIDMap` ids), stale
`index.json` source re-checked, legacy non-positional chunk ids, a snapshot change
between filter and mapping, and concurrent store replacement.

## Limitations

- Precision@K counts an empty result as 0; with every returned id in scope, Fill and
  Recall carry the information.
- Category/language filters are still applied after a scoped top-K (`retrieve_scored`
  and the LangChain path), so the same crowding can happen inside one source when a
  metadata filter is set. Pre-existing; Round 4.
- Memory Tree candidate search (`memory/tree.py`) is still a global search plus a
  post-filter. Not changed by this PR; Round 4.
- `faiss-cpu` is unpinned. Selector search needs faiss >= 1.7.3; on an older build C falls
  back to D automatically (tested).

- Synthetic vectors only. The real recall effect on Vietnamese documents with bge-m3 or
  FPT embeddings is NOT RUN; it needs the baseline track.
- Latency is from a shared cloud container, single process, no concurrent load.
- `IndexFlatL2` only. An IVF or HNSW index would need its own measurement (selectors
  work there, but recall is no longer exact).
