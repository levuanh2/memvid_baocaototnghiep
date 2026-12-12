# Round 3 PR-R3-03 — FAISS filtered the user's sources after a global top-K (RET-01, 2026-12-12)

- **Symptom:** a user who selected their own document could get "not found" or a weaker
  answer when another document had many chunks closer to the question. Synthetic benchmark:
  Recall@10 0.16–0.22 for three small documents, 0.0 for Doc A (1 chunk) against Doc B
  (40 closer chunks) at the LangChain window of 30.
- **Root cause:** all three FAISS paths in `HybridRetriever` searched a fixed global window
  (`max(30, 5k)`, `max(10, 2k)`, `10`) and post-filtered by source.
- **Fix:** `app/domains/retrieval/scoped_faiss.py`. Scoped queries search only the allowed
  ids (`IDSelectorBatch`, exact for `IndexFlatL2`), with an exact numpy fallback.
  The allowed set comes from the searched store's own metadata; every hit is re-checked
  after mapping back. Unscoped queries are unchanged. `RAG_SCOPED_FAISS_STRATEGY` selects
  `subset` (default), `adaptive`, `exact` or the old `global` for comparison.
- **Regression:** `tests/test_mr_r3_scoped_faiss.py`; benchmark
  `scripts/bench_scoped_faiss.py`, results in
  `docs/research/modular-rag/round3/SCOPED-RETRIEVAL-BENCHMARK.md`.
- **Prevention:** never filter a vector search by scope after a fixed top-K. Search inside
  the scope, then re-check the scope on the mapped result.
- **Review fixes (independent review, 2026-12-12):** the LangChain path now also
  re-checks the `index.json` record it emits (stale meta could name another source);
  tests and benchmark compare against an independent full scan; the allowed-set cost
  is measured with the production predicate (1.6 ms at 459 chunks, 176 ms at 50 000), so
  a per-snapshot cache is required before the corpus grows past a few thousand chunks.
