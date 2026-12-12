# Round 3 PR-R3-04 — evaluation runs mutated production store paths (2026-12-12)

- **Symptom (latent):** while `GraphEvaluationAdapter.run()` was inside the graph, any other
  thread in the same process (a `/query` job, a second evaluation) read the evaluation copy
  of `index.json` and `chunks.sqlite` instead of production. The negative-control test
  `test_negative_control_global_mutation_leaks_to_other_threads` reproduces it.
- **Root cause:** the adapter assigned `store.INDEX_DIR`, `store.META_PATH`,
  `store.INDEX_PATH` and swapped the single `chunk_text_store._conn` for the run, then
  restored them in `finally`. Module globals are process-wide. `build_query_graph` also
  captured the `llm_cache` module object as the `cache_facade` default at import time, so
  a test or eval that rebound `query_graph.llm_cache` was silently ignored.
- **Fix:**
  - `store.read_only_index_override(dir)`: a `ContextVar` override read through
    `active_index_dir()` / `active_meta_path()`. It is visible only in the context that
    entered it (and threads/tasks copied from it). Meta and chunk-text writes raise
    `RuntimeError` under an override.
  - `chunk_text_store` keeps one sqlite handle per path; `reset_cache(index_dir)` closes
    only that path.
  - `cache_facade` defaults to `None` and resolves to a late-bound proxy of `llm_cache`.
  - The adapter holds a process-wide `_RUN_LOCK` for the env/`shared.config` section,
    because `os.environ` is still process-wide. Evaluations therefore run one at a time.
- **Regression:** `tests/test_mr_r3_dependency_isolation.py` (production reader during an
  eval, production files byte- and mtime-identical, writes refused, two concurrent evals,
  serialization, late-bound cache, two negative controls) and the updated
  `tests/test_mr_pr4_graph_eval.py`.
- **Prevention:** never redirect a shared dependency by assigning module globals in
  request or evaluation code. Use a context-local override, and make it read-only.
- **Known limits:** `os.environ` flags set by the adapter are still visible to other
  threads for the duration of a run (the lock only stops two evals overlapping). Do not
  run evaluation inside the serving process; the adapter is for the offline harness.
  FAISS index objects loaded by `HybridRetriever` are per-instance and already private.
- **Review fix (independent review of PR #303, P1-1):** the first version guarded only
  `_save_meta` and `chunk_text_store.put_many`. Every other index writer
  (`save_index_with_backup`, `append_chunks_to_lc_index`, the rebuild/remove functions,
  `append_to_index`, `_load_index`'s delete branches, `persistence.publish/restore`,
  `dong_bo` and `rebuild` writers) still targeted the production globals and could
  write production half-way before a guard raised. Each now calls
  `store.refuse_writes()` as its first statement (`@_index_writer` in `store.py`).
  `_load_meta`, `load_vectorstore` and `chunk_text_store` read the override copy under
  an override, never sync from the remote store, and open sqlite read-only (no file,
  WAL or table created). Test: `test_every_index_writer_refuses_under_override`
  (24 writers; 23 fail with the guard disabled, `put_many` has its own guard).
