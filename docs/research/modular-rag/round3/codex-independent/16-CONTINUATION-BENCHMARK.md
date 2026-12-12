# Independent PR300 acceptance and benchmark

Reviewer: Codex independent QA. Tested exact head `3e083b0356bddccb35020af299e6685983e2ab2f`, base `62673b2d1c5c4196e164e45b7d53291328bc8e33`. Earlier head `f421d5b2` failed PR300-MAPPING-01: scoped LC result ID resolved through `_by_id` to another source. Delta now revalidates final mapped chunk scope; independent reproduction passes. Technical APPROVE posted as COMMENT review #6314736507; COMMENT is not GitHub approval.

69 acceptance tests passed: 32 author tests, 11 independent implementation tests, 26 oracle tests. Both historical RET-01 cases pass as ordinary regressions on this head. QA marks apply only to the pre-fix base; strict failures remain active if implementation is present and regresses. Tests exercise FlatL2/IDMap, non-contiguous external IDs, duplicate vectors, distance ties, aliases, deleted/missing metadata, empty scope, atomic snapshot replacement and adversarial final mapping. Equal-distance ordering is backend-dependent; tied valid neighbors are not falsely counted as scope failures.

## Measurement contract

Actual Claude implementation is imported from the exact review checkout. Synthetic 1024-dimensional corpora contain 459, 5,000 and 50,000 vectors; one percent allowed scope; 11 seeded queries; FAISS one thread. NumPy float64 exact oracle is independently implemented, with stable external-ID tie breaking, and cross-checked against PR301 Python oracle on 459x16. All strategies use the same frozen corpus/query/scope. Adaptive cap=256 falls back to allowed subset when exhausted; global window=50 is the historical negative control.

Timed regions include allowed-ID construction, metadata scan, external-ID mapping, search and final scoped materialization. Embedding/provider calls and index load/build are excluded equally. Candidate counts are cumulative examined candidates, including adaptive work/fallback. Allocation peaks use Python tracemalloc: they do not measure per-strategy native FAISS allocation; process RSS high-water is shared and cannot establish a native-memory advantage. Eleven samples provide descriptive p95, not a production SLO. Metadata scanning dominates several cases; search-only timing must not be presented as whole-query latency.

| N | Index | Strategy | Recall@10 | Violations | p50 ms | p95 ms | Candidates | Python peak MiB |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 459 | flat | global | 0.1636 | 0 | 0.162 | 0.215 | 50.0 | 0.018 |
| 459 | flat | adaptive | 1.0000 | 0 | 0.640 | 0.950 | 610.1 | 0.021 |
| 459 | flat | subset | 1.0000 | 0 | 0.099 | 0.243 | 5.0 | 0.018 |
| 459 | flat | exact | 1.0000 | 0 | 0.090 | 0.154 | 5.0 | 0.061 |
| 459 | flat | independent_numpy | 1.0000 | 0 | 0.116 | 0.176 | 5.0 | 0.156 |
| 459 | idmap | global | 0.1818 | 0 | 0.167 | 0.265 | 50.0 | 0.018 |
| 459 | idmap | adaptive | 1.0000 | 0 | 0.637 | 0.783 | 587.3 | 0.025 |
| 459 | idmap | subset | 1.0000 | 0 | 0.105 | 0.343 | 5.0 | 0.018 |
| 459 | idmap | exact | 1.0000 | 0 | 0.182 | 0.367 | 5.0 | 0.102 |
| 459 | idmap | independent_numpy | 1.0000 | 0 | 0.133 | 0.246 | 5.0 | 0.163 |
| 5000 | flat | global | 0.0636 | 0 | 1.827 | 2.140 | 50.0 | 0.144 |
| 5000 | flat | adaptive | 1.0000 | 0 | 4.468 | 5.069 | 656.0 | 0.144 |
| 5000 | flat | subset | 1.0000 | 0 | 1.126 | 1.696 | 50.0 | 0.144 |
| 5000 | flat | exact | 1.0000 | 0 | 1.185 | 1.316 | 50.0 | 0.429 |
| 5000 | flat | independent_numpy | 1.0000 | 0 | 1.386 | 1.757 | 50.0 | 1.268 |
| 5000 | idmap | global | 0.0818 | 0 | 1.738 | 2.184 | 50.0 | 0.144 |
| 5000 | idmap | adaptive | 1.0000 | 0 | 4.566 | 5.654 | 656.0 | 0.144 |
| 5000 | idmap | subset | 1.0000 | 0 | 0.990 | 1.108 | 50.0 | 0.144 |
| 5000 | idmap | exact | 1.0000 | 0 | 1.523 | 1.998 | 50.0 | 0.889 |
| 5000 | idmap | independent_numpy | 1.0000 | 0 | 1.709 | 1.895 | 50.0 | 1.275 |
| 50000 | flat | global | 0.0273 | 0 | 24.915 | 28.036 | 50.0 | 2.527 |
| 50000 | flat | adaptive | 1.0000 | 0 | 57.316 | 58.802 | 1106.0 | 2.527 |
| 50000 | flat | subset | 1.0000 | 0 | 12.079 | 15.448 | 500.0 | 2.527 |
| 50000 | flat | exact | 1.0000 | 0 | 12.281 | 13.659 | 500.0 | 3.992 |
| 50000 | flat | independent_numpy | 1.0000 | 0 | 20.492 | 28.997 | 500.0 | 13.256 |
| 50000 | idmap | global | 0.0818 | 0 | 26.436 | 30.614 | 50.0 | 2.527 |
| 50000 | idmap | adaptive | 1.0000 | 0 | 62.089 | 73.925 | 1106.0 | 2.527 |
| 50000 | idmap | subset | 1.0000 | 0 | 13.178 | 15.494 | 500.0 | 2.527 |
| 50000 | idmap | exact | 1.0000 | 0 | 17.346 | 19.034 | 500.0 | 9.751 |
| 50000 | idmap | independent_numpy | 1.0000 | 0 | 17.909 | 19.477 | 500.0 | 13.263 |

Raw evidence: `evidence/continuation/pr300-3e083b03-benchmark.json`; old-head benchmark is retained separately. All adaptive/subset/exact strategies and NumPy oracle achieve recall 1 and zero scope violations on these corpora. This is scoped correctness evidence, not production data or ANN/IVF coverage. Benchmark invocation:

```sh
python BE/evaluation/independent_qa/benchmark_pr300.py --review-be ../review-300-delta/BE --output benchmark.json
```
