# Round 3 PR-R3-10 — empty `node_logs` is not a broken sink; raw text in logs (2026-12-12)

- **Symptom:** production `/app/memory/logs.sqlite` `node_logs` had 0 rows (Round 2 probe,
  2026-12-11), so the production path mix could not be measured.
- **Root cause (proven locally, no production access):** the sink chain is intact.
  `main.py` calls `wiring.build_graphs` with no `log_sink`; `build_query_graph` then uses its
  late-bound default, `log_node_event`, which writes `LOG_DB_PATH`. Every graph run writes at
  least `CheckSources`; every query job thread writes `LLMCalls` in `finally`, even a
  single-flight cache serve with 0 calls; a broken log file makes the graph run raise, so it
  cannot be silently empty. Requests rejected before the job thread (400/401/403/429/quota)
  write nothing, and rows older than `LOG_RETENTION_DAYS` (7) are deleted. An empty table
  therefore means no query job thread ran inside the window, or the reader opened another file.
  Combined with the Round 2 mtime evidence this narrows to: no `node_logs` insert from about
  2026-11-30 09:25 UTC until the probe (inference, see round3/OBSERVABILITY.md).
- **Why no test caught it:** the session `client` fixture replaces `QUERY_GRAPH` with a mock,
  so no route test ever ran the real graph against `node_logs`.
- **Fix:** none needed in the sink. Added a local opt-in trace (`app/graphs/local_trace.py`,
  `RAG_LOCAL_TRACE=1` + `RAG_LOCAL_TRACE_PATH`), off by default.
- **Open findings, NOT fixed (production logging, owner decision):**
  - `node_logs` error metadata stores `str(exception)` (`{"error": ...}`, `ErrorHandler`
    `user_message`). An exception message can carry query or document text. Pinned by the
    strict xfail `test_node_logs_error_metadata_holds_no_raw_text`.
  - App logs print the raw question: `main.py` `conversation_rewrite ... q=` (and the
    rewritten question), `query_graph.py` cache lines `q=%r`, `llm_cache.py` cache lines
    `q=%r`/`cached_q=%r`, `memory/tree.py` `classify_query_type ... q=%r`.
- **Regression:** `tests/test_mr_r3_observability.py` (Part A: chain, loud failure,
  LLMCalls row, pre-thread rejection, retention; Part B: trace fields and redaction).
- **Prevention:** a route test that claims observability must run the real graph, not the
  conftest mock. A trace field is added to the allowlist in `local_trace.py` on purpose, and
  the redaction test must still pass.
