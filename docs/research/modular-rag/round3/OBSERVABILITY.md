# Round 3 PR-R3-10: `node_logs` root cause and local opt-in query tracing

- **Base:** `integ/modular-rag` @ `1a466235cfb7d6ab022f09a20aef8231f41bdfac`
- **Branch:** `feat/mr-r3-observability`
- **Scope:** local code and local runs only. No production host, file, service or data was
  read or changed. No network call to any model provider. Production defaults unchanged.
- **Verdict:** the query graph's log sink is **not broken**. An empty `node_logs` means that
  no query job thread wrote inside the 7-day retention window (or the reader opened another
  file). A local, opt-in, allowlist-only JSONL trace is added behind `RAG_LOCAL_TRACE=1`.

---

## 1. Root cause of the empty `node_logs`

Round 2 (`round2/OBSERVABILITY.md`) ranked hypotheses from reading the code. This round runs
the chain and pins each step with a test in `BE/tests/test_mr_r3_observability.py`.

### 1.1 The chain, executed

| Step | Evidence | Test |
|---|---|---|
| `main.py` calls `_build_graphs(...)` with no `log_sink` and no `query_deps` | AST of `app/main.py` and `app/wiring.py` | `test_main_composition_passes_no_log_sink` |
| `wiring.build_graphs` → `build_query_graph` → default sink (late-bound wrapper around `log_node_event`, `query_graph.py:176-178`) → `logger.log_db_path()` → `LOG_DB_PATH` | executed with stub callbacks: rows `CheckSources, CacheLookup, RetrieveFAISS, ContextBuilder, GenerateAnswer, Finalize` in `LOG_DB_PATH`; `DATA_DIR/logs.sqlite` stays absent | `test_wiring_graph_writes_node_logs_through_default_sink` |
| Real `app.main` import, real `QUERY_GRAPH` (not the conftest mock), `POST /query` through the Flask test client, `REDIS_URL` empty | rows `CheckSources`, `CacheLookup`, `RetrieveFAISS`, `LLMCalls` written for the job id; `/jobs/<id>/timeline` 200 | local run, script not committed (section 1.3) |
| Every graph run writes `CheckSources`, also on a short-circuit (empty scope) | `CheckSources, Finalize` | `test_every_graph_run_writes_check_sources_even_when_it_short_circuits` |
| A broken log file (path is a directory) makes the graph run **raise** `sqlite3.OperationalError`; only `flush_llm_count` swallows it | | `test_broken_log_file_fails_the_query_loudly_but_flush_is_silent` |
| Every query job thread writes `LLMCalls` in `finally`, even with 0 calls (this covers a single-flight cache serve, which never reaches the graph) | row `("LLMCalls", "ok", {"llm_calls": 0})` | `test_every_job_thread_writes_llmcalls_even_with_zero_calls` |
| A request rejected before the job thread writes nothing (`POST /query` with a blank question → 400) | 0 rows | `test_pre_thread_rejection_writes_no_rows` |
| Rows older than `LOG_RETENTION_DAYS` (7) are deleted | 8-day-old row pruned | `test_retention_deletes_rows_older_than_the_window` |

**Conclusion (proven locally):** a query job that reaches the job thread always leaves at
least one row, and a write failure in a graph run is loud, not silent. So 0 rows is not
caused by `log_sink` wiring. It can only come from: no job thread ran within the retention
window (no traffic, or every request was rejected before the thread: 400/401/403/429/quota,
or a 500 from usage reservation), or the reader looked at a different file.
Uncached ingest, summary and mindmap runs also call `log_node_event`, so they did not run
either within that window.

**Why no test caught the empty table:** the session `client` fixture in `tests/conftest.py`
replaces `QUERY_GRAPH` with `_MockQueryGraph`. No route test ever ran the real graph
against `node_logs`.

### 1.2 Narrowing the production window (inference, not proof)

Round 2's read-only probe (2026-12-11) found 0 rows, the main file mtime at
2026-12-07 09:25 UTC, a 0-byte `-wal`, and 38 of 41 pages on the freelist. With the facts
above:
- any INSERT checkpoints into the main file on connection close and moves its mtime;
- a row written at time t can only be pruned by a DELETE at t + 7 days or later, which also
  moves the mtime; a DELETE that matches nothing writes no page.

A row inserted after 2026-12-07 09:25 would have moved the mtime. A row inserted between
2026-11-30 09:25 and 2026-12-07 09:25 would still be present on 2026-12-11, or its pruning
DELETE would have moved the mtime past 2026-12-07. Therefore, **if** the mtime is reliable
and nothing else rewrote the file, no `node_logs` row was inserted from about
**2026-11-30 09:25 UTC until the probe**, and the last write on 2026-12-07 was the retention
DELETE of older rows. This does not tell which of "no traffic" and "rejected before the job
thread" is true. Next step (owner, read-only): access log status codes for `POST /query`
and `usage_reservations` rows for `feature='chat'` over 2026-11-30..2026-12-11.

### 1.3 Reproduction commands (local)

```
source /home/claude/venvs/env4.sh   # this helper's env (own Postgres DB, Redis db 4)
cd BE && python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider \
  tests/test_mr_r3_observability.py
```

The real-`app.main` `/query` run used a temporary `DATA_DIR`, `LOG_DB_PATH` under it,
`SKIP_MODEL_LOAD=1`, `AUTH_PROTECT_APP_APIS=false`, `REDIS_URL=` and an unreachable
`OLLAMA_HOST`; the job ended `interrupted` (HITL defaults on in code without `.env`), after
writing the four rows listed above. That script is not committed because it imports the full
app with module-level side effects; the committed tests cover the same steps.

---

## 2. What `node_logs` stores (privacy check)

- Normal path: node name, status, duration and metadata of counts/codes (`hit`, `chunks`,
  `chars`, rerank `candidates/kept/backend/status`, route codes). The marker test
  `test_node_logs_normal_path_holds_no_raw_text` puts a marker in the question, chunk text,
  stem and answer: none appears in `node_logs`.
- **FINDING (not fixed):** error metadata stores `str(exception)` (`{"error": ...}` in
  ~15 nodes, and `ErrorHandler` also stores `user_message`). An exception message can carry
  query or document text. Pinned by the strict xfail
  `test_node_logs_error_metadata_holds_no_raw_text` (a retriever error containing the
  question puts the marker in `node_logs`). Redacting it changes production node logs and
  the `/jobs/<id>/timeline` payload at ~15 call sites, so it is left to the owner.
- **FINDING (not fixed):** application logs print the raw question:
  `main.py` `conversation_rewrite ... q=... -> ...` (also the rewritten question),
  `query_graph.py` `cache_miss_empty_cached_answer q=%r` and
  `cache_write_skipped_empty_answer q=%r`, `llm_cache.py` cache lines with `q=%r` /
  `cached_q=%r`, `memory/tree.py` `classify_query_type ... q=%r`. These break the
  "never log raw questions" rule and need an owner decision on production logging.

---

## 3. Local opt-in trace

### 3.1 How to enable (local only)

```
export RAG_LOCAL_TRACE=1
export RAG_LOCAL_TRACE_PATH=/tmp/rag-trace.jsonl   # a local file; a URL disables tracing
export RAG_LOCAL_TRACE_SALT=some-local-salt         # optional; default is a random per-process salt
```

The flag is read when the query graph is **built** (process start). Without both variables
the graph, its nodes, its log sink and the compiled object are exactly what they were before.
No production config, compose file, `.env.example`, Langfuse or LangSmith setting was changed.

### 3.2 Where it hooks

| Change | Effect when off |
|---|---|
| `app/graphs/local_trace.py` (new) | not imported by anything that runs unless a hook calls it |
| `query_graph.py`: if enabled, wrap `log_sink` (tee), `retrieval_cache_get`, each node (inside `_boc_huy`), and return a `TracedGraph` proxy | `_trace_on` is False: original objects |
| `logger.note_llm_call`, `llm_factory.encode_query_cached`, two direct query encodes in `hybrid.py`, the Memory Tree query encode in `tree.py`: `note_provider_call(kind)` | reads a ContextVar that is `None`, returns |
| `main.py` single-flight serve: `record_pre_graph(jid, "single_flight_cache")` | `enabled()` is False, returns |

### 3.3 One record per graph invoke (one JSON line)

| Field | Content |
|---|---|
| `schema`, `ts` (UTC, seconds) | `rag_local_trace/v1` |
| `job` | `sha256(salt:job_id)[:16]` |
| `app_version` | `APP_BUILD_SHA` / `RENDER_GIT_COMMIT` / `GIT_SHA` if hex-shaped, else local `git rev-parse HEAD`, else `unknown` |
| `runtime_path` | `cache`, `memory_tree`, `full_retrieval`, `empty_scope`, `invalid_scope`, `retrieval_empty`, `single_flight_cache`, `cancelled`, `interrupted` (HITL), `error` |
| `status_code`, `graph_ms`, `resumed` | |
| `nodes` | per executed node: `node`, `ms`, `status` (`ok` or the exception class name) |
| `cache` | `answer`: hit / miss / bypassed / error / not_reached; `retrieval`: hit / miss / not_reached; `layer`: answer_cache / retrieval_cache / single_flight / null |
| `rerank` | `status` (applied / fallback / skipped / not_run), `candidates`, `kept`, `backend` |
| `nli_status`, `crag_status` | applied / fallback / not_run |
| `evidence_count` | `len(retrieved_chunk_ids)` |
| `scope` | `status` OK / EMPTY_SCOPE / INVALID_SCOPE, `invalid_scope_count`, `reason` (a `query_scope.SCOPE_*` code). No stems |
| `fallback_codes` | e.g. `rerank_fallback`, `nli_fallback`, `crag_fallback`, `gen_fallback`, `retrieval_empty`, `<node>_timeout`, `<node>_error`, `memory_route:<code>`, `error:<MA_LOI code>` |
| `provider_calls` | `llm`, `embedding`, `embedding_cache_hit`, `rerank` (counts only) |
| `timeouts`, `cancelled`, `cancelled_at` | node names |
| `error_type` | exception class name when `invoke` raised |

Every string value must match `^[A-Za-z0-9_.:\-]{1,64}$` or it becomes `other`; event
metadata keys are copied only from an explicit allowlist (`_EVENT_KEYS`). Raw events,
`error`/`user_message` text, questions, chunks, answers, stems, user ids, session ids and
exception messages are never part of the record. Tracer warnings name only exception types.

### 3.4 Redaction evidence

`test_redaction_marker_never_reaches_trace_or_tracer_logs` puts `zqxmarker7731` in the
question, the standalone question, chunk text, stems, an out-of-scope stem, the answer, the
job id, the user id, the session id, a retriever exception message and the log file path. It
runs five paths (full retrieval, answer-cache hit, invalid scope, node error, exception
escaping `invoke`) plus a forced trace-write failure, then asserts the marker (any case) and
the Vietnamese question/chunk phrases are absent from the trace file and from every record of
the `app.graphs.local_trace` logger, and that the write-failure warning was emitted.

Negative control (run once, not committed): with the allowlist widened to `error`, the code
regex relaxed and raw events added to the record, the same test **fails** on the marker. The
test therefore detects a leak of this kind.

Full-suite run with `RAG_LOCAL_TRACE=1`: 105 records were written by graph tests across
nine runtime paths (`full_retrieval` 79, `interrupted` 8, `cache` 4, `retrieval_empty` 4,
`memory_tree` 3, `invalid_scope` 3, `cancelled` 2, `error` 1, `empty_scope` 1). Every string
value in them matched the code regex except the fixed `schema` value.

### 3.5 Limitations

- One record per `invoke`. A HITL pause gives an `interrupted` record and the resume a second
  record (`resumed: true`) under the same job hash.
- Jobs rejected before the job thread (400/401/403/429/quota) produce no record, as with
  `node_logs`. Single-flight serves get a minimal `single_flight_cache` record.
- Embedding counts cover `encode_query_cached`, the two direct query encodes in
  `HybridRetriever` and the Memory Tree query encode. The LangChain ensemble / LC vector
  store path, and work inside `run_with_timeout` without `propagate_ctx` (rerank), are not
  counted by hooks. Rerank calls are counted from the `RerankDocuments` event (applied,
  fallback or error = 1 call); a rerank timeout is reported as `fallback`, not as a timeout.
- `app_version` from `git rev-parse` describes the checkout, not necessarily the running code.
- The file is append-only with no rotation or retention. It is meant for local runs only.
- The trace reads its flag at graph build time; flipping the env later has no effect until
  the graph is rebuilt.

---

## 4. Tests run

All with `source /home/claude/venvs/env4.sh`, in `BE`, after `python scripts/build_proto.py`.

| Run | Result |
|---|---|
| `tests/test_mr_r3_observability.py` | 22 passed, 1 xfailed (the strict xfail finding) |
| Full suite, default env | **3605 passed, 102 skipped, 1 xfailed, 0 failed** |
| Full suite with `RAG_LOCAL_TRACE=1`, `RAG_LOCAL_TRACE_PATH=/tmp/...` | **3605 passed, 102 skipped, 1 xfailed, 0 failed** |

Note: the first full-suite run hit 93 failures and 289 errors because this helper's test
database `studymap4_test` held only `alembic_version` (stamped, no tables). It was dropped,
recreated and migrated with `python -m scripts.setup_test_db`; both runs above are after that.

## 5. NOT RUN

- Any production check (no access by design). The production window in 1.2 is an inference
  from Round 2's probe numbers.
- Any benchmark: this PR measures nothing about RAG quality.
