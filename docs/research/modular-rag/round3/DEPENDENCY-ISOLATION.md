# Round 3 — Dependency isolation (PR-R3-04)

Base: `integ/modular-rag` at `62673b2d1c5c4196e164e45b7d53291328bc8e33`, synced with
`08a088a1f0ebef2156d09d7facbc74018debcd6e` (after #298, #299, #300).
Branch: `feat/mr-r3-dependency-isolation`.

## Verdict

**FIXED for store paths, chunk-text handles and the cache default. PARTIAL for
environment flags** (still process-wide, now serialized, documented as a limit).

## Findings and changes

| Item | Before | After | Evidence |
|---|---|---|---|
| Vector-store paths during evaluation | `GraphEvaluationAdapter` assigned `store.INDEX_DIR`, `META_PATH`, `INDEX_PATH` for the run. Every thread in the process saw the evaluation copy. | `store.read_only_index_override(dir)` sets a `ContextVar`. Only the evaluation context (and LangGraph node threads copied from it) sees the copy. | `test_concurrent_production_reader_keeps_production_paths`; negative control `test_negative_control_global_mutation_leaks_to_other_threads` |
| Chunk-text sqlite handle | One module-level `_conn`, swapped and closed by the adapter. Closing it also closed production's handle. | One handle per path; `reset_cache(index_dir)` closes only that path. | `test_production_index_files_unchanged`, updated `test_store_paths_env_and_chunk_handle_are_restored` |
| Writes under an override | Not prevented. | Every index writer (24, in `store`, `chunk_text_store`, `persistence`, `dong_bo`, `rebuild`) calls `store.refuse_writes()` as its first statement and raises `RuntimeError` before touching any file. Readers under an override read the copy, never sync from the remote store, and open sqlite read-only. | `test_writes_refused_under_override`, `test_every_index_writer_refuses_under_override` (23 of 24 fail with the guard disabled; `put_many` has its own guard), `test_readers_under_override_read_the_copy_and_write_nothing` |
| Production files | Not checked. | SHA-256 and mtime of every file in the stand-in production directory are identical after two evaluation runs; the frozen evaluation index is copied, never opened. | `test_production_index_files_unchanged` |
| `cache_facade` default | `build_query_graph(cache_facade=llm_cache)` captured the module object at import. | Default `None`, resolved to a late-bound proxy (`_LateBoundCacheFacade`) that reads `query_graph.llm_cache` on each access. | `test_cache_facade_default_is_late_bound` (graph built with the default sees a rebound `llm_cache`); `test_negative_control_module_default_is_frozen` (the old default misses it) |
| Concurrent evaluations | Two runs interleaved their `os.environ` flag sets and store paths. | A process-wide `_RUN_LOCK` serializes runs; each run reads its own index. | `test_two_concurrent_evaluations_get_their_own_index`, `test_runs_are_serialized` |

## Test results

- Targeted: `tests/test_mr_r3_dependency_isolation.py` + `tests/test_mr_pr4_graph_eval.py`:
  44 passed.
- Full backend suite (local PostgreSQL 16 + Redis, `--timeout=60`) on the branch synced
  with `08a088a`: **3649 passed, 102 skipped, 0 failed**. Base `62673b2`: 3550 passed,
  102 skipped, 0 failed; `08a088a` before this PR: 3623 passed (with #299/#300 tests).
  No new regression.

## Limitations

- `os.environ` and `shared.config` are still process-wide. During a run, another thread
  in the same process sees the evaluation flags (for example `USE_LC_VECTOR_STORE=0`).
  The lock prevents two evaluations overlapping, not a serving request overlapping an
  evaluation. **Evaluation must not run inside the serving process.** Moving the flags to
  a per-run config object is Round 4 work.
- The override is a context variable. Code that starts a raw `threading.Thread` without
  copying the context falls back to production paths, and writes are then not refused.
  The graph's node execution was verified to carry the context (the concurrent test
  reads the evaluation path inside the retrieve node).
- No production store, index or cache was touched; all tests use temporary directories.
