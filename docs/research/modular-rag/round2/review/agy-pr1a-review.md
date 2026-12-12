# PR #285 Review — `fix/mr-pr1a-correctness` @ `97e8a8cd`

- **PR / Branch:** `#285` (`fix/mr-pr1a-correctness`), commit `97e8a8cd0a066bb763fdc1d842b0730854b23e7e`
- **Base:** `origin/integ/modular-rag` @ `dd3427e1`
- **Worktree Reviewed (read-only):** `E:\memvid_NCKH\MemVid_BaoCaoTotNghiep\.worktrees\mr-pr1a`
- **Reviewer:** agy
- **Verdict:** **APPROVE** *(with P2/nit follow-ups; see P2-1/P2-2 before ever enabling Redis L2 cache)*

---

## 1. Test Verification (`C:\Users\Vu Anh\.venvs\studymap-eval\Scripts\python.exe`, run from `BE/`)

1. **Targeted PR #285 suite (`test_mr_pr1a_correctness.py`, `test_rerank_graph.py`, `test_crag_graph.py`):**
   - Result: **36 passed, 2 warnings in 27.69s**
2. **Broader non-DB regression run (`test_rerank.py`, `test_nli_graph.py`, `test_grading.py`, `test_llm_cache.py`, `test_single_flight.py`, `test_conversation_context.py`, `test_conversation_cache_safety.py`, `test_delete_source.py`, `test_evidence_span_projection.py`, `test_provenance.py`, `test_memory_tree_parallel.py`, `test_memory_rebuild_ownership.py`, `test_sessions_store_chu_so_huu.py` + the 3 files above):**
   - Result: **154 passed, 2 failed, 2 warnings in 38.58s**
   - The 2 failures (`tests/test_memory_rebuild_ownership.py::test_memory_tree_status_owner_scoped` and `::test_memory_tree_get_owner_isolation`) failed because `TEST_DATABASE_URL` is unset in this local review environment (`_stem_owner_map` refuses to touch production `DATABASE_URL`).

---

## 2. Focus-by-Focus Assessment

### (1) `POST-01` `_project_parallel` in `BE/app/graphs/query_graph.py`
- `query_graph.py:130-165`: `_project_parallel(state, idxs)` projects `retrieved_chunks`, `retrieved_chunk_ids`, `retrieved_stems`, and `rerank_scores` with one index sequence, checks length alignment against `len(chunks)` (resetting misaligned auxiliary lists to `[]` rather than indexing out of alignment), and reconstructs `retrieved_sources` in first-appearance order.
- Checked every path modifying retrieved lists:
  - `RerankDocuments` normal (`514-526`) and `except` (`548-558`): both project all parallel lists via `_project_parallel`; `TimeoutError` (`491-494`) and all-invalid indices (`497-500`) keep top-N order cleanly.
  - `VerifyContext` (`571-615`): builds `text_pos` for non-empty chunks and remaps `nli.resolve_conflicts` indices back to `chunks` before calling `_project_parallel`. No-conflict (`595-596`) and `except` (`616-619`) paths do not mutate or misalign lists.
  - `RetrieveFAISS` empty (`417-421`) and `RewriteQuery` normal + `except` (`944-978`): reset `retrieved_chunks`, `retrieved_chunk_ids`, `retrieved_sources`, `retrieved_stems`, and `rerank_scores` together (fixing the missing `retrieved_chunk_ids: []` reset in `RewriteQuery`).
  - `Finalize` (`826-855`): skips semantic/L1 caching (`write_skipped_no_evidence`) when non-cache runtime answers have no `evaluation_provenance.chunk_ids` / `retrieved_chunk_ids`.
- **Gap found:** See **P2-3** (`retrieved_sources` omitted when `out["retrieved_stems"]` is `[]`).

### (2) `rerank.py` Status Vocabulary & Score Scale (`POST-07`)
- `rerank.py:324-395`: introduces explicit status (`RERANK_APPLIED`, `RERANK_SKIPPED`, `RERANK_FALLBACK`, `RERANK_FAILED`) and score scale (`SCORE_LOGIT`, `SCORE_PROBABILITY`, `SCORE_SCALE_0_10`).
- `to_unit_interval()` (`356-365`) passes `[0, 1]` probabilities from `FptReranker` / `CohereReranker` without re-applying `sigmoid` (fixing compression into `[0.5, 0.73]`), divides `LLMReranker` `0-10` scores by `10`, and applies clamped `sigmoid` only to logits.
- Verified against installed `sentence-transformers 6.3.0`: `CrossEncoder.__init__` / `get_default_activation_fn()` resolves dotted strings or defaults to `nn.Sigmoid()` (`num_labels=1`) / `nn.Identity()`, matching `type(act).__name__.lower()` on `nn.Sigmoid` (`SCORE_PROBABILITY`) vs `nn.Identity` (`SCORE_LOGIT`). See **Nit-1** for plain function callables (e.g. `torch.sigmoid`).
- Verified no fallback score leaks into CRAG (`query_graph.py:505, 521, 553` and `grading.py:53-57`): `score_by_idx` is populated **only** when `status == RERANK_APPLIED`, and `RewriteQuery` clears `rerank_scores: []` across corrective retries (`954, 972`).

### (3) `main.py` Cache Versioning, `invalidate_query_caches`, and Race Audit
- `llm_cache.py:186-219`: `index_version()` now hashes `mtime_ns-size` of `index.json`, `memory_index.json`, and `memory_trees.json` (preserving legacy single-part format when Memory Tree files are absent).
- `main.py:387-392, 417-477`: `_make_query_cache_key` captures `"index_version"` and `"gen"`. `_set_cached_query` re-checks `_cache_key_is_current(cache_key)` **inside `_query_cache_lock`** (`463-467`), completely preventing an in-flight query started before `invalidate_query_caches` or before an index/tree change from committing stale results to L1 `_query_cache`.
- `invalidate_query_caches` is wired in all 4 delete handlers: `api_documents_delete` (`3092`), `api_documents_bulk` delete branch (`3521`), `delete_source` (`5711`), and `delete_source_v2` success (`6942`) + `except` rollback (`6979`).
- Other checked mutation paths:
  - Ingest (`ingest_graph.py:380-394`, `vectorstore/store.py:823`) updates `index.json` (plus `memory_trees.json` / `memory_index.json` in `BuildMemoryTree`), automatically changing `index_version()`.
  - `api_documents_patch` (`main.py:3239-3307`) and `api_collections_delete` (`3472-3483`) do not exclude documents from `all_rows()` or AI retrieval (`3244-3246`, `3474`).
- **Gaps found:** See **P2-1** (L2 Redis TOCTOU + `gen` absent from `llm_cache._bucket_id`, plus `delete_source_v2` rollback / soft-delete micro-windows) and **P2-2** (`test_delete_routes_call_invalidation` missing `api_documents_bulk`).

### (4) `SEC-06` Fail-Closed Conversation History
- `main.py:4965-4998`: previously, when `build_recent_conversation_context` raised an exception, `history` retained the unscoped session history loaded from `sessions_store.get_history` at `4967`. Lines `4991-4998` now reset `history = []` and log `context_builder_failed_fail_closed`.
- Checked all other `sessions_store.get_history` callers: `_get_session_history_safe` (`1824-1830`, called only by `_single_flight_try` at `635-640`) uses `history` strictly as a conservative coalescing-bypass signal, never injecting it into prompts. `_finalize_query_job` (`2150`) and `_finalize_from_cache` (`582`) only append turns. See **Nit-2** / **Nit-3**.

### (5) `memory/tree.py` Identity Check & Legacy Production Meta (`IDX-07`)
- `tree.py:794-867`: `_load_memory_index()` checks `_current_embedding_identity()` (`llm_factory.embedding_identity()`, config-only, no model `.encode()` call) and caches `(index, meta)` under `_MEM_INDEX_LOCK` keyed on `(_file_sig(MEMORY_INDEX_PATH), _file_sig(MEMORY_INDEX_META_PATH), _get_current_model_name(), ident)`.
- `_load_memory_index_uncached()` (`825-867`) no longer calls `_get_current_embedding_dim()` per query (`0` `.encode("dimension_check")` calls on load).
- For production's legacy `memory_index.json` (contains `"dim": 1024`, `"embedding_model_name": "sentence-transformers/all-MiniLM-L6-v2"`, and **no** `"embedding_identity"` dict):
  1. `stored_ident` is absent (`840-841`), so `MEMORY_INDEX_IDENTITY_STATUS` is set to `"unknown"` (`853`).
  2. Falls through to legacy label check (`856-862`): `stored_model == _get_current_model_name()` passes (`EMBEDDING_MODEL_NAME` unset -> `MODEL_NAME`), `stored_dim == index.d` passes (`835`), and `(index, meta)` loads identically to before — **no relabel, no `.encode()`, no rebuild triggered**.
  3. When `"embedding_identity"` *is* present (written by `_rebuild_memory_index` at `716-719`) and differs even with matching 1024-d (`BAAI/bge-m3` vs FPT `Vietnamese_Embedding`), `_load_memory_index_uncached` logs a mismatch (`846-848`) and returns `(None, None)` without auto-rebuilding. `_get_current_embedding_dim()` (`746-766`, build/rebuild paths only) caches dim once per identity in `_DIM_BY_IDENTITY`.

---

## 3. Findings Table

| ID | Severity | Location | Failure Scenario / Issue | Suggested Fix |
|---|---|---|---|---|
| **P2-1** | **P2** *(P1 if Redis enabled)* | `BE/app/main.py:473-477`, `433-449`, `3091-3092`, `6979-6987`; `BE/app/domains/cache/llm_cache.py:251-265`, `641`, `704-718` | **(a) Redis L2 TOCTOU & missing `gen`:** `_set_cached_query` checks `_cache_key_is_current()` outside `_query_cache_lock` (`476`) before `semantic_store` (`477`), and `llm_cache._bucket_id()` hashes live `index_version()` without `"gen"` from `cache_key` (and `retrieval_put` likewise lacks `gen`). On soft-delete (`index.json` unchanged), if Redis is enabled, an in-flight query paused between `476` and `r.setex()` (`llm_cache.py:650`) writes pre-delete answers after `invalidate_all()` finishes, poisoning L2 for `gen+1` up to 48h. Safe today only because `.env.example.aws:90` keeps `REDIS_URL=` empty.<br>**(b) Narrow L1 windows:** (i) Between `_docs.soft_delete()` (`3091`) and `invalidate_query_caches()` (`3092`), a new `sources=[]` query can hit pre-delete L1; (ii) in `delete_source_v2` `except` (`6979-6987`), `invalidate_query_caches()` runs *before* restoring `.bak` files rather than *after*. | Before enabling `REDIS_URL`, pass `gen` (or explicit Redis cache-epoch key) into `llm_cache._bucket_id` / `_retrieval_key` and validate `d["index_version"] == index_version()` inside `semantic_store`. For L1 rollback hygiene, also call `invalidate_query_caches("delete_source_v2_rollback_done")` *after* the `.bak` restore loop at `6987`. |
| **P2-2** | **P2** | `BE/tests/test_mr_pr1a_correctness.py:308-318` | `test_delete_routes_call_invalidation` checks `delete_source_v2`, `delete_source`, and `api_documents_delete`, but omits `api_documents_bulk` (`BE/app/main.py:3521`, bulk soft delete) and `delete_source_v2`'s rollback branch (`6979`). A future refactor could drop invalidation on bulk delete unnoticed. | Add `(main.api_documents_bulk, "document_bulk_soft_delete")` to `test_delete_routes_call_invalidation`, plus a behavioral test calling `DELETE /api/documents/<id>` and `POST /api/documents/bulk` with an active L1 entry. |
| **P2-3** | **P2** | `BE/app/graphs/query_graph.py:157-164` | In `_project_parallel`, `"retrieved_sources"` is only written `if stems:`. If `retrieved_stems` hits the length-mismatch reset (`154`, setting `out["retrieved_stems"] = []`) or a downstream filter produces `idxs = []`, `out` omits `"retrieved_sources"`, leaving the stale unfiltered `state["retrieved_sources"]` in `{**state, **patch}` (`543`, `615`) and in `payload["sources"]` (`main.py:2063-2071`). Currently masked because rerank falls back to `>=1` candidate and `nli.resolve_conflicts` keeps index `0`. | Update `query_graph.py:163` to assign `out["retrieved_sources"] = sources` unconditionally whenever `"retrieved_stems" in out` (or when `not idxs`). |
| **Nit-1** | **nit** | `BE/app/domains/retrieval/rerank.py:350-352` | `score_kind_of` inspects `type(act).__name__.lower()`. That works for `nn.Sigmoid` / `nn.Identity`, but if a `CrossEncoder` is initialized with a plain function (`activation_fn=torch.sigmoid`), `type(act).__name__` is `builtin_function_or_method` and falls back to `SCORE_LOGIT`. | Check `f"{type(act).__name__} {getattr(act, '__name__', '')}".lower()` for `"sigmoid"`. |
| **Nit-2** | **nit** | `BE/app/main.py:4965-4998` | When `CONVERSATION_CONTEXT_ENABLED` is `True`, `4966-4968` still queries `sessions.sqlite` via `sessions_store.get_history` unconditionally even though lines `4987-4997` unconditionally overwrite `history` (either with scoped turns, `[]` on empty, or `[]` fail-closed on exception). | Guard the legacy `_ss_get` read under `else:` when `not (_conversation_enabled() and not (conv_enforce and not req_user_id))`. |
| **Nit-3** | **nit** | `BE/app/domains/memory/tree.py:802, 815-821` | (a) On `_MEM_INDEX_CACHE` hit (`816`), `MEMORY_INDEX_IDENTITY_STATUS` is not refreshed per-call if mutated externally. (b) Pre-existing `SKIP_MODEL_LOAD=1` short-circuit at `802` still returns `(None, None)` even when `fpt_embedding_enabled()` is True (worth keeping in mind alongside `.env.example.aws:75` during production audit, though untouched by PR #285). | Store `identity_status` inside `_MEM_INDEX_CACHE["value"]` or update on cache hit if telemetry reads `MEMORY_INDEX_IDENTITY_STATUS`. |

---

## 4. Verdict Rationale

**APPROVE.** All five Round 2 correctness/cache/security/cost objectives in `97e8a8cd` (`POST-01`, `POST-07`, `GEN-05`, `GEN-06`/`RET-04`, `SEC-06`, `SEC-08`, `IDX-07`) are cleanly implemented, verified by code inspection, and covered by 36 passing tests in `test_mr_pr1a_correctness.py`, `test_rerank_graph.py`, and `test_crag_graph.py` (plus 154 passing across the broader non-DB suite). None of the three P2 gaps introduce a regression under current production single-process / Redis-off runtime settings, though **P2-1** should be resolved before turning on Redis L2 cache (`REDIS_URL`).

---

## Delta review d805b118

- **Commit reviewed:** `d805b118dee62bbb2b9e39f96baa34ac0209c86e` (`git diff 97e8a8cd..d805b118`, worktree `E:\memvid_NCKH\MemVid_BaoCaoTotNghiep\.worktrees\mr-pr1a`, 5 files changed, 40 insertions, 4 deletions).
- **Re-test command (`BE/` with `C:\Users\Vu Anh\.venvs\studymap-eval\Scripts\python.exe`):**
  `python -m pytest tests/test_mr_pr1a_correctness.py tests/test_rerank_graph.py tests/test_crag_graph.py -q`
  Result: **`38 passed, 2 warnings in 21.07s`** (36 existing tests + 2 new delta tests).

| Prior ID | Disposition | Verified Evidence in `d805b118` | Status |
|---|---|---|---|
| **P2-3** | **FIXED** | `BE/app/graphs/query_graph.py:109-111` updates `_project_parallel` to set `out["retrieved_sources"] = sources` whenever `stems or state.get("retrieved_stems")`, preventing stale `retrieved_sources` when stems are emptied or reset on length mismatch; regression covered by `test_projection_that_empties_stems_also_resets_sources` (`BE/tests/test_mr_pr1a_correctness.py:450-465`). | Verified |
| **P2-1b** | **FIXED** | `BE/app/main.py:6988-6990` calls `invalidate_query_caches("delete_source_v2_rollback_done")` in the `delete_source_v2` `except` block after the `.bak` restore loop completes. | Verified |
| **P2-2** | **FIXED** | `BE/tests/test_mr_pr1a_correctness.py:295-297` adds `(main.api_documents_bulk, "document_bulk_soft_delete")` plus assertions for `"delete_source_v2_failed"` and `"delete_source_v2_rollback_done"` to `test_delete_routes_call_invalidation`. | Verified |
| **Nit-1** | **FIXED** | `BE/app/domains/retrieval/rerank.py:351-352` inspects `f"{type(act).__name__} {getattr(act, '__name__', '')}".lower()` for `"sigmoid"`, handling plain function activations such as `torch.sigmoid`; regression covered by `test_cross_encoder_function_activation_is_probability` (`BE/tests/test_mr_pr1a_correctness.py:466-475`). | Verified |
| **P2-1a** | **DOCUMENTED** | `.playbook/known-issues.d/mr-r2-pr1a-correctness-cache-cost.md` documents the Redis L2 ceiling (live `index_version()` + missing `gen` epoch in `_bucket_id` / `_retrieval_key` and out-of-lock stale check before `semantic_store`) as a known issue to address before enabling `REDIS_URL`. | Verified |

### Delta Verdict

**APPROVE.** All targeted code fixes (`P2-3`, `P2-1b`, `P2-2`, `Nit-1`) cleanly match the requested remediation, `P2-1a` is explicitly tracked in `.playbook/known-issues.d/mr-r2-pr1a-correctness-cache-cost.md` with `REDIS_URL` disabled in production, and the 38-test suite passes without regression.
