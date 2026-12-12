# Round 2 PR-1a — evidence alignment, rerank status, cache staleness, history fail-open, embedding probe (2026-12-11)

Source: the Modular RAG Round 1 audit (`docs/research/modular-rag/`, PR #284) at `dd3427e1`.
Regression tests: `BE/tests/test_mr_pr1a_correctness.py`.

## POST-01 — "Bằng chứng" named the wrong document after rerank (P0)

- **Symptom:** with chunks from two or more documents and `INCLUDE_CHUNK_SOURCE_TAGS=0` (production), `payload.chunks[i].stem` could name a different document from the snippet next to it.
- **Root cause:** `RerankDocuments` reordered `retrieved_chunks` and `retrieved_chunk_ids` but not `retrieved_stems`. `_attach_evidence` reads all three by the same index `i`. The NLI node reordered stems, but it built `texts` without empty chunks and then indexed `chunks` with text positions.
- **Fix:** `_project_parallel(state, idxs)` in `query_graph.py` applies one permutation to chunks, ids, stems and scores. A side list whose length differs from `retrieved_chunks` becomes `[]` (unknown) instead of a wrong mapping. Rerank, NLI and the rerank error path all use it. The NLI node maps text positions back to chunk positions.
- **Prevention:** a node that filters or reorders chunks goes through `_project_parallel`. Never index one parallel list with another list's positions.

## POST-07 — rerank failure reported as "applied" and fed fake relevance to CRAG

- **Root cause:**
  - `rerank_texts` swallowed provider errors and returned identity order with score 0.0, so the graph logged `applied`;
  - every score went through a sigmoid, but FPT/Cohere already return 0–1 and the LLM reranker returns 0–10. sigmoid(0.0) = 0.5, which is above the CRAG `correct` threshold.
- **Fix:**
  - `rerank_texts_with_status` returns `(ranked, status, score_kind)`. Status is one of `applied` / `skipped` / `fallback` / `failed`;
  - scores reach state only when the status is `applied`;
  - `to_unit_interval` normalizes per backend scale. `rerank_texts` keeps its old contract for other callers.
- **Prevention:** a fallback result never carries scores. Normalize by the backend's declared scale, never with one formula for every backend.

## GEN-05 — "Không tìm thấy" was cached for 30 minutes

- **Root cause:** Finalize refused only empty answers. The empty-retrieval message is not empty.
- **Fix:**
  - empty retrieval sets `cache_write_allowed=False` and clears the retrieval lists;
  - Finalize refuses to cache any non-cache-hit answer that has no evidence chunk ids;
  - `RewriteQuery` now also clears `retrieved_chunk_ids`.

## GEN-06 / RET-04 / SEC-08 — stale answers after delete or reindex

- **Root cause:**
  - the L1 key had no data version;
  - `index_version()` looked only at `index.json`, not the Memory Tree files;
  - `DELETE /sources/<id>` (the FE route) invalidated nothing;
  - `/delete-source` cleared only Redis, which production does not run.
- **Fix:**
  - `index_version()` includes `memory_index.json` and `memory_trees.json`;
  - the L1 key carries `index_version` and a cache generation;
  - `invalidate_query_caches(reason)` bumps the generation, clears L1 and calls `llm_cache.invalidate_all()`. It runs on delete_source, delete_source_v2 (success and failure) and both soft-delete routes;
  - `_set_cached_query` refuses a key whose generation or index version is no longer current. The check runs inside the L1 lock, so a query that started before the change cannot write back.
- **Known ceiling:**
  - the generation is per-process. Production runs one gunicorn process by design; adding workers means moving it to Redis;
  - **Redis L2 is not safe to enable yet** (review agy P2-1a). The semantic bucket uses the live `index_version()` but not the generation, and the stale check runs before `semantic_store` instead of inside it. A soft delete leaves `index.json` unchanged, so a query paused across `invalidate_all()` can write a pre-delete answer into L2 for up to its TTL. Production runs without Redis. Before setting `REDIS_URL`, add the generation (or a Redis-side epoch) to `_bucket_id` and `_retrieval_key`, and re-check the version inside `semantic_store`;
  - a soft delete has a micro-window between `_docs.soft_delete()` and `invalidate_query_caches()` in which an L1 hit can still be served.
- **Side effect:** any upload changes `index.json`, so every L1 entry is orphaned on upload. L2 buckets already behaved this way.

## SEC-06 — conversation history failed open

- **Root cause:** when `build_recent_conversation_context` raised, `/query` kept the legacy session history. That history is filtered by session and user, not by the selected sources or the Clear-context cutoff.
- **Fix:** a builder error sets `history = []`.

## IDX-07 — one paid embedding call per Memory Tree question

- **Root cause:** `_load_memory_index()` ran on every question, re-read FAISS and JSON, and called `encode(["dimension_check"])` through `_get_current_embedding_dim()`. The result was never used. With FPT this is a paid API call per question.
- **Fix:**
  - the load is cached by `(mtime_ns, size)` of both files plus the current identity;
  - the dimension is measured once per embedding identity per process;
  - a new index writes `embedding_identity` (provider, model, strategy).
- **Identity policy:**
  - full triple that matches: `verified`;
  - full triple that differs: `mismatch`. Memory Tree is skipped; no automatic rebuild, which would cost embeddings;
  - label-only meta (the production index says MiniLM while its vectors are FPT 1024-d): `unknown`, and the old label comparison is kept unchanged. Production keeps working, nothing is relabelled from dimension alone, and nothing is rebuilt.
