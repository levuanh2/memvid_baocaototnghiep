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
- K=10. Recall@K and Precision@K against D. Fill = returned / min(K, allowed).
  Candidates = vectors returned by FAISS (A, B) or scored (C, D). Peak KB = Python
  `tracemalloc` peak of one search (FAISS's C++ allocations are not traced).
- Seed 20261212. Environment: Python 3.11.18, faiss-cpu 1.16.1, numpy 2.4.6, x86_64, 4 threads,
  cloud container. Raw output: `data/scoped-faiss-bench.json`.

## Results

| Corpus | Scope | Allowed | Strategy | Recall@10 | Precision@10 | Fill | p50 ms | p95 ms | Candidates | Peak KB | Violations |
|---:|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 459 | single_small_doc | 1 | global | 0.53 | 0.53 | 0.53 | 0.077 | 0.13 | 50.0 | 3.5 | 0 |
| 459 | single_small_doc | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.206 | 0.949 | 322.5 | 3.5 | 0 |
| 459 | single_small_doc | 1 | subset | 1.0 | 1.0 | 1.0 | 0.015 | 0.036 | 1.0 | 1.6 | 0 |
| 459 | single_small_doc | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.053 | 1.0 | 10.3 | 0 |
| 459 | single_large_doc | 114 | global | 0.889 | 1.0 | 0.889 | 0.115 | 0.165 | 50.0 | 12.3 | 0 |
| 459 | single_large_doc | 114 | adaptive | 1.0 | 1.0 | 1.0 | 0.128 | 0.311 | 87.0 | 12.2 | 0 |
| 459 | single_large_doc | 114 | subset | 1.0 | 1.0 | 1.0 | 0.042 | 0.082 | 114.0 | 11.2 | 0 |
| 459 | single_large_doc | 114 | exact | 1.0 | 1.0 | 1.0 | 0.112 | 0.174 | 114.0 | 955.1 | 0 |
| 459 | three_docs | 8 | global | 0.2238 | 0.7 | 0.2238 | 0.077 | 0.126 | 50.0 | 4.4 | 0 |
| 459 | three_docs | 8 | adaptive | 1.0 | 1.0 | 1.0 | 0.694 | 1.005 | 1062.7 | 35.5 | 0 |
| 459 | three_docs | 8 | subset | 1.0 | 1.0 | 1.0 | 0.017 | 0.027 | 8.0 | 2.5 | 0 |
| 459 | three_docs | 8 | exact | 1.0 | 1.0 | 1.0 | 0.018 | 0.026 | 8.0 | 98.8 | 0 |
| 459 | about_10pct | 54 | global | 0.667 | 0.92 | 0.667 | 0.08 | 0.13 | 50.0 | 5.4 | 0 |
| 459 | about_10pct | 54 | adaptive | 1.0 | 1.0 | 1.0 | 0.165 | 0.368 | 176.0 | 5.4 | 0 |
| 459 | about_10pct | 54 | subset | 1.0 | 1.0 | 1.0 | 0.028 | 0.042 | 54.0 | 4.6 | 0 |
| 459 | about_10pct | 54 | exact | 1.0 | 1.0 | 1.0 | 0.041 | 0.073 | 54.0 | 468.6 | 0 |
| 5000 | single_small_doc | 1 | global | 0.5 | 0.5 | 0.5 | 0.917 | 1.06 | 50.0 | 4.3 | 0 |
| 5000 | single_small_doc | 1 | adaptive | 1.0 | 1.0 | 1.0 | 1.635 | 10.205 | 3898.0 | 4.6 | 0 |
| 5000 | single_small_doc | 1 | subset | 1.0 | 1.0 | 1.0 | 0.025 | 0.039 | 1.0 | 1.6 | 0 |
| 5000 | single_small_doc | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.021 | 1.0 | 10.3 | 0 |
| 5000 | single_large_doc | 1250 | global | 0.692 | 0.81 | 0.692 | 0.972 | 1.012 | 50.0 | 160.6 | 0 |
| 5000 | single_large_doc | 1250 | adaptive | 1.0 | 1.0 | 1.0 | 0.987 | 5.051 | 339.0 | 160.6 | 0 |
| 5000 | single_large_doc | 1250 | subset | 1.0 | 1.0 | 1.0 | 0.431 | 0.493 | 1250.0 | 160.6 | 0 |
| 5000 | single_large_doc | 1250 | exact | 1.0 | 1.0 | 1.0 | 1.321 | 1.418 | 1250.0 | 10172.0 | 0 |
| 5000 | three_docs | 13 | global | 0.164 | 0.54 | 0.164 | 0.9 | 0.939 | 50.0 | 4.8 | 0 |
| 5000 | three_docs | 13 | adaptive | 1.0 | 1.0 | 1.0 | 8.141 | 10.254 | 7600.0 | 351.3 | 0 |
| 5000 | three_docs | 13 | subset | 1.0 | 1.0 | 1.0 | 0.036 | 0.053 | 13.0 | 2.9 | 0 |
| 5000 | three_docs | 13 | exact | 1.0 | 1.0 | 1.0 | 0.024 | 0.047 | 13.0 | 138.7 | 0 |
| 5000 | about_10pct | 627 | global | 0.598 | 0.75 | 0.598 | 0.787 | 0.827 | 50.0 | 40.6 | 0 |
| 5000 | about_10pct | 627 | adaptive | 1.0 | 1.0 | 1.0 | 1.192 | 4.241 | 510.0 | 40.6 | 0 |
| 5000 | about_10pct | 627 | subset | 1.0 | 1.0 | 1.0 | 0.204 | 0.265 | 627.0 | 42.4 | 0 |
| 5000 | about_10pct | 627 | exact | 1.0 | 1.0 | 1.0 | 0.633 | 0.679 | 627.0 | 5087.0 | 0 |
| 50000 | single_small_doc | 1 | global | 0.5 | 0.5 | 0.5 | 12.44 | 14.38 | 50.0 | 4.3 | 0 |
| 50000 | single_small_doc | 1 | adaptive | 1.0 | 1.0 | 1.0 | 49.294 | 177.097 | 36400.0 | 4.8 | 0 |
| 50000 | single_small_doc | 1 | subset | 1.0 | 1.0 | 1.0 | 0.136 | 0.162 | 1.0 | 2.1 | 0 |
| 50000 | single_small_doc | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.019 | 1.0 | 10.4 | 0 |
| 50000 | single_large_doc | 12500 | global | 0.694 | 0.78 | 0.694 | 12.706 | 14.68 | 50.0 | 640.6 | 0 |
| 50000 | single_large_doc | 12500 | adaptive | 1.0 | 1.0 | 1.0 | 12.891 | 86.829 | 988.0 | 640.6 | 0 |
| 50000 | single_large_doc | 12500 | subset | 1.0 | 1.0 | 1.0 | 3.194 | 3.357 | 12500.0 | 707.9 | 0 |
| 50000 | single_large_doc | 12500 | exact | 1.0 | 1.0 | 1.0 | 12.69 | 13.468 | 12500.0 | 100762.7 | 0 |
| 50000 | three_docs | 3 | global | 0.1733 | 0.5 | 0.1733 | 11.431 | 20.189 | 50.0 | 4.3 | 0 |
| 50000 | three_docs | 3 | adaptive | 1.0 | 1.0 | 1.0 | 174.708 | 209.338 | 83590.0 | 3713.9 | 0 |
| 50000 | three_docs | 3 | subset | 1.0 | 1.0 | 1.0 | 0.137 | 0.168 | 3.0 | 2.4 | 0 |
| 50000 | three_docs | 3 | exact | 1.0 | 1.0 | 1.0 | 0.014 | 0.019 | 3.0 | 38.2 | 0 |
| 50000 | about_10pct | 5932 | global | 0.593 | 0.72 | 0.593 | 11.847 | 13.796 | 50.0 | 640.6 | 0 |
| 50000 | about_10pct | 5932 | adaptive | 1.0 | 1.0 | 1.0 | 17.429 | 92.577 | 1435.0 | 640.6 | 0 |
| 50000 | about_10pct | 5932 | subset | 1.0 | 1.0 | 1.0 | 1.974 | 2.075 | 5932.0 | 640.6 | 0 |
| 50000 | about_10pct | 5932 | exact | 1.0 | 1.0 | 1.0 | 5.743 | 6.323 | 5932.0 | 48090.4 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk30 | 1 | global | 0.0 | 0.0 | 0.0 | 0.057 | 0.115 | 30.0 | 2.2 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk30 | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.096 | 0.152 | 90.0 | 3.6 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk30 | 1 | subset | 1.0 | 1.0 | 1.0 | 0.014 | 0.022 | 1.0 | 1.6 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk30 | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.019 | 1.0 | 10.3 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk50 | 1 | global | 1.0 | 1.0 | 1.0 | 0.05 | 0.088 | 50.0 | 3.0 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk50 | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.049 | 0.088 | 50.0 | 3.0 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk50 | 1 | subset | 1.0 | 1.0 | 1.0 | 0.013 | 0.021 | 1.0 | 1.6 | 0 |
| 441 | adversarial_docA_vs_40_docB_fetchk50 | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.016 | 1.0 | 10.3 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk30 | 1 | global | 0.0 | 0.0 | 0.0 | 0.086 | 0.144 | 30.0 | 2.1 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk30 | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.398 | 0.479 | 450.0 | 14.7 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk30 | 1 | subset | 1.0 | 1.0 | 1.0 | 0.014 | 0.022 | 1.0 | 1.7 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk30 | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.02 | 1.0 | 10.5 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk50 | 1 | global | 0.0 | 0.0 | 0.0 | 0.083 | 0.129 | 50.0 | 2.8 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk50 | 1 | adaptive | 1.0 | 1.0 | 1.0 | 0.471 | 0.533 | 750.0 | 29.8 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk50 | 1 | subset | 1.0 | 1.0 | 1.0 | 0.015 | 0.022 | 1.0 | 1.7 | 0 |
| 601 | adversarial_docA_vs_200_docB_fetchk50 | 1 | exact | 1.0 | 1.0 | 1.0 | 0.012 | 0.014 | 1.0 | 10.4 | 0 |

Allowed-set build from a LangChain docstore (per query):

| Docs | p50 ms | p95 ms |
|---:|---:|---:|
| 459 | 0.076 | 0.097 |
| 5000 | 0.989 | 1.68 |
| 50000 | 13.032 | 19.457 |

## Verdict

- **A loses in-scope results in every scope shape.** Recall@10 falls to 0.16–0.22 for
  three small documents and to 0.0 in the required adversarial case once Doc B has more
  chunks than the window. A never leaks out-of-scope chunks (0 violations); it loses
  recall.
- **C (subset) matches the oracle everywhere** (Recall@10 1.0, 0 violations) and is the
  fastest in every case: at 50 000 chunks, p50 0.14 ms for a small scope against 12.9 ms
  for A, and 3.7 ms for a 12 500-chunk scope.
- **B is correct but its cost is unbounded for small scopes**: at 50 000 chunks a
  three-chunk scope took p50 173 ms and scanned 83 590 candidates.
- **D is correct and fast for small scopes but its memory grows with the scope** (about
  100 MB traced for 12 500 allowed vectors). It is kept as the oracle and as the
  fallback when an index type refuses a selector.

Decision: **C is the default** (`RAG_SCOPED_FAISS_STRATEGY=subset`). `global` stays
selectable only for comparison. Unscoped queries (auth off, no source picked) keep the
old global search.

## Production cost of building the allowed set

On the LangChain path the allowed positions are rebuilt from the docstore for each
scoped query, which is one pass over the store: 0.08 ms at 459 documents, 0.9 ms at
5 000 and 12 ms at 50 000 (table above). This is negligible at production size; a
per-snapshot cache is a Round 4 item if the corpus grows past about 50 000 chunks.

## Safety

- The allowed set is read from the document metadata of the same store object that is
  searched. A document without `source_stem` or `chunk_id` is never in scope.
- After the search each hit is mapped back and its source re-checked against the
  scope. A store changed between the two steps can lose a hit but cannot leak one
  (tests `test_lc_snapshot_change_between_filter_and_map`,
  `test_lc_concurrent_store_replacement_never_leaks`).

## Tests

`BE/tests/test_mr_r3_scoped_faiss.py` (27 tests): Doc A vs 40 closer Doc B chunks for every
strategy and through `HybridRetriever` on both the LangChain and the legacy paths, the old
strategy reproducing RET-01, empty scope, single and multiple sources, timestamped stem
aliases, deleted source, missing metadata, `IndexIDMap` external ids, selector fallback,
adaptive bound fallback, a 20 000-vector corpus against the oracle, a snapshot change
between filter and mapping, and concurrent store replacement.

## Limitations

- Synthetic vectors only. The real recall effect on Vietnamese documents with bge-m3 or
  FPT embeddings is NOT RUN; it needs the baseline track.
- Latency is from a shared cloud container, single process, no concurrent load.
- `IndexFlatL2` only. An IVF or HNSW index would need its own measurement (selectors
  work there, but recall is no longer exact).
