# Round 2 Observability Audit: `node_logs` (7-Day Production Window = 0 Rows)

- **Scope:** Local code audit + non-network local reproduction against branch `audit/mr-r2-observability-checkpoint` (`integ/modular-rag` @ `dd3427e1`).
- **Status:** Read-only audit deliverable. No runtime files (`BE/app/**`), production hosts, or `.playbook` main files were modified.

---

## 1. Verified Codebase Facts (`path:line`)

### 1.1 Writer, Reader, and Path Resolution (`logs.sqlite` / `node_logs`)
- `BE/app/graphs/logger.py:116-128`: `_data_dir()` resolves `DATA_DIR` env (trimmed) or falls back to `Path(__file__).resolve().parent.parent` (`BE/app`). `log_db_path()` checks `LOG_DB_PATH` env first and otherwise falls back to `_data_dir() / "logs.sqlite"`.
- `BE/app/graphs/logger.py:131-171`: `log_node_event(job_id, node_name, status, duration_ms=0.0, metadata=None)` acquires module `_lock`, calls `p.parent.mkdir(parents=True, exist_ok=True)`, opens `sqlite3.connect(str(p), timeout=5.0)`, sets `PRAGMA journal_mode=WAL` (`147`) and `PRAGMA busy_timeout=5000` (`148`), creates `node_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, node TEXT, status TEXT, duration_ms REAL, ts TEXT, metadata TEXT)`, and inserts `datetime('now')` (UTC). **There is no `try/except` inside `log_node_event()`** (`143-171`): any filesystem/SQLite error propagates to the caller.
- `BE/app/graphs/logger.py:74-83`: `flush_llm_count(job_id, counter)` calls `log_node_event(job_id, "LLMCalls", "ok", 0.0, {"llm_calls": int(counter.get("calls", 0))})` **inside `try / except Exception: pass` (`79-83`)**. Any write failure in `flush_llm_count` is silently swallowed.
- `BE/app/graphs/logger.py:86-113`: `read_job_events(job_id)` reads `node_logs` from `log_db_path()` and returns `[]` on missing file or any exception (`112-113`). It powers `GET /jobs/<job_id>/timeline` (`BE/app/main.py:1216-1228`, `BE/app/application/jobs.py:177-196`).
- `BE/app/main.py:1136-1192`: `GET /stats` reports in-memory per-worker metrics (`llm.calls_local`, `cache`, `single_flight`, `overload`, `queue`) and Redis aggregates (`aggregate: None` when `REDIS_URL` is blank); `/stats` does not read `logs.sqlite` or `node_logs`.

### 1.2 Production Environment & Container Mounts
- `docker-compose.prod.yml:40,46,53-55`: `backend` (`memvid_backend`) hardcodes `DATA_DIR: /app` and `LOG_DB_PATH: /app/memory/logs.sqlite`, and bind-mounts `/opt/memvid/data/memory:/app/memory`.
- `docker-compose.prod.yml:88,91-95,100`: `mindmap-worker` (`memvid_mindmap_worker`) sets `DATA_DIR: /app`, `LOG_DB_PATH: /app/memory/logs.sqlite`, and mounts `/opt/memvid/data/memory:/app/memory`. Lines `91-94` explicitly note that omitting `LOG_DB_PATH` causes `log_db_path()` to fall back to `/app/logs.sqlite` (container-local, ephemeral, invisible to `backend`).
- `.env.example.aws:20,75-98`: production template sets `DATA_DIR=/app`, `SKIP_MODEL_LOAD=1`, `RERANK_ENABLED=1`, `RERANK_BACKEND=fpt`, `NLI_ENABLED=0`, `LATE_CHUNKING=0`, `CRAG_ENABLED=0`, `HITL_ENABLED=0`, `REDIS_URL=` (empty), `QUEUE_ENABLED=false`, `LOG_DB_PATH=/app/memory/logs.sqlite`.
- `BE/Dockerfile:43,57-68`: container runs as UID 0 (`root`), `WORKDIR /app`, `DATA_DIR=/app`, single Gunicorn worker (`-w 1 -k gthread`).
- `BE/scripts/perf/baseline_concurrency.py:125-133` vs `BE/scripts/perf/cache_latency.py:116-123`: in-repo diagnostic split — `baseline_concurrency.py:129` hardcodes `sqlite3.connect('/app/logs.sqlite')`, whereas `cache_latency.py:119` reads `os.environ.get('LOG_DB_PATH') or '/app/memory/logs.sqlite'`.

### 1.3 Write Conditions, Bypasses, and Swallowed Errors in Request/Graph Paths
- `BE/app/main.py:4707-4819` (`POST /query`): request validation & admission gates run **before** spawning the worker thread (`4734` `_require_app_user()`, `4741` `_resolve_owned_query_sources()`, `4746` `_rate_limit_check()`, `4751` `_query_semaphore.acquire(blocking=False)`, `4778` `_reserve_usage_context()`). Any `401`, `403`, `429`, or `QuotaExceeded` exits before `process_query_job` starts, writing `0` `node_logs` rows.
- `BE/app/main.py:4820-5079` (`process_query_job`):
  - `4838`: calls `begin_llm_count()` and (`5054`) always runs `flush_llm_count(jid, _llm_counter)` in `finally:`.
  - `4844-4845`: if `QUERY_GRAPH is None` (e.g. `build_query_graph` failed at startup and was caught by `BE/app/wiring.py:86-88` setting `QUERY_GRAPH_BUILD_ERROR`), `process_query_job` raises immediately; **no** graph nodes run, and only `flush_llm_count` runs in `finally` (inside `try/except: pass`).
  - `4853-4870` & `547-664` (`_single_flight_try`): when `SINGLE_FLIGHT_ENABLED` is true (default `True` at `486`) AND Redis is available (`584-588`), a warm cache hit (`603-609`) or leader-populated cache hit (`637-659`) calls `_finalize_from_cache()` and returns at `4870` **without invoking `QUERY_GRAPH`**. Only `finally: flush_llm_count` (`5054`) attempts a write (`LLMCalls` = `0`). Note: if `REDIS_URL` is blank per `.env.example.aws:90`, `_single_flight_try` fails open (`585-588`) and proceeds to `QUERY_GRAPH`.
  - `5003`: invokes `QUERY_GRAPH` (`BE/app/application/shared.py:43-55`).
- `BE/app/graphs/query_graph.py`:
  - `CacheLookup` (`202-252`) skips `log_node_event` when `processing_message` is truthy (`206-207`) or when a follow-up with `conversation_history` bypasses cache (`214-217`); otherwise logs `CacheLookup` (`234, 244, 249`).
  - `RetrieveMemory` (`254-296`) skips `log_node_event` when `use_memory_tree=False` (`258-259`) or metadata filters (`category`/`language`) are present (`262-263`).
  - `Evaluate` (`728-741`) and `FeedbackLoop` (`743-762`) skip `log_node_event` when `EVAL_ENABLED=0` (`732-733, 747-748`).
  - `CheckSources` (`196`), `RetrieveFAISS` (`358/379`), `ContextBuilder` (`595`), `GenerateAnswer` (`722`), and `Finalize` (`797`) **do** call `log_node_event` on every completed RAG answer path. Crucially, `CheckSources` (`198-200`) calls `log_node_event` again inside `except`, and `Finalize` (`797`) has **no** `try/except` — so if `log_node_event` raises during a graph run, the entire query fails as `status="error"` (`BE/app/main.py:5031-5042`).
- `BE/app/main.py:5488-5498` (`POST /generate-summary`) and `5926-5942` (`POST /generate-mindmap`): non-forced cache hits return HTTP `200` synchronously **before** enqueueing or creating a job, invoking neither `SUMMARY_GRAPH`/`MINDMAP_GRAPH` nor `log_node_event`. Uncached summary/mindmap/ingest runs all log node events (`BE/app/graphs/summary_graph.py:68,71`, `BE/app/graphs/mindmap_graph.py:69,72`, `BE/app/graphs/ingest_graph.py:72-513`).

### 1.4 Retention / Pruning
- `BE/app/graphs/logger.py:174-201`: `cleanup_old_node_logs(retention_days=None)` reads `LOG_RETENTION_DAYS` (defaults to `7`; values `<= 0` disable pruning at `182-183`) and deletes rows with `ts < datetime('now', '-{retention_days} days')`.
- `BE/app/main.py:238-276, 1942`: `_run_jobs_maintenance(force=False)` executes once at startup (`1942`) and every `JOB_SWEEP_INTERVAL_SECONDS=300` (`244-251`) on status endpoints (`3714, 3901, 4153, 4614, 5090, 5529, 6017, 6481`), calling `cleanup_terminal_jobs()` (`264`) and `cleanup_old_node_logs()` (`265-266`) under `try / except Exception: pass` (`275-276`).

---

## 2. Root-Cause Hypotheses Ranked by Codebase Evidence

Do **not** assume "nobody used RAG": `node_logs` can read `0` rows across a 7-day window for several concrete, code-verified reasons even while users hit the backend.

| Rank | Hypothesis | Mechanism in Code | Strength of Evidence |
|---:|---|---|---|
| **1** | **Path mismatch or uncheckpointed WAL during inspection (`/app/logs.sqlite` vs `/app/memory/logs.sqlite`)** | `logger.log_db_path()` falls back to `DATA_DIR/logs.sqlite` (`/app/logs.sqlite`) unless `LOG_DB_PATH` is set (`BE/app/graphs/logger.py:123-128`). Production compose sets `LOG_DB_PATH=/app/memory/logs.sqlite` (`docker-compose.prod.yml:46,95`), whereas older scripts like `BE/scripts/perf/baseline_concurrency.py:129` still query `/app/logs.sqlite`. If the 0-row check queried `/app/logs.sqlite` (or `logs.sqlite` copied without its `-wal` sidecar per `logger.py:147` and `V94-BACKUP-1`), active rows in `/opt/memvid/data/memory/logs.sqlite` (`-wal`) are missed completely. | **High** — verified path divergence directly present in repo (`baseline_concurrency.py:129` vs `docker-compose.prod.yml:46`). |
| **2** | **7-day retention pruned historical runs + recent traffic hit non-graph/cached paths or pre-graph gates** | `_run_jobs_maintenance` runs `cleanup_old_node_logs()` on boot (`BE/app/main.py:1942`) and every 300s (`238-266`), deleting rows older than `LOG_RETENTION_DAYS` (7d). If recent 7-day traffic consisted of cached `/generate-summary` (`5491-5498`), cached `/generate-mindmap` (`5936-5942`), quiz/attempt/study-map APIs (no `node_logs`), single-flight warm hits when Redis is up (`4853-4870`), or pre-graph rejections (`401`/`403`/`429`/`QuotaExceeded`), zero graph nodes executed within the 7-day window. Additionally, if `LOG_RETENTION_DAYS` was overridden to e.g. `1` in `/opt/memvid/env/.env`, rows older than 1 day vanish on the next status poll. | **High** — explains empty 7-day table even when users actively used cached summary/mindmap/quiz features or hit auth/quota gates, and when earlier RAG rows were pruned at 7d. |
| **3** | **`LOG_DB_PATH` target unwritable / mis-typed (e.g. directory or permissions) while `flush_llm_count` swallows error** | If `LOG_DB_PATH` points to an unwritable path or a directory, `flush_llm_count` silently swallows `sqlite3.OperationalError` (`BE/app/graphs/logger.py:79-83`). **Crucial discriminator:** `CheckSources`, `RetrieveFAISS`, `GenerateAnswer`, and `Finalize` do **not** swallow `log_node_event` errors (`query_graph.py:196, 797`) — so if any un-cached `/query` returned `"done"` during the 7-day window, writes *did* succeed to `log_db_path()`, ruling out global write failure. Write failure explains `0` rows **only** paired with failing `/query` jobs, `QUERY_GRAPH is None`, or `single-flight` cache hits. | **Medium** — proved fail-silent for `flush_llm_count`, loud fail for `QUERY_GRAPH` nodes. |
| **4** | **`QUERY_GRAPH` failed to compile at boot (`QUERY_GRAPH is None`) or image/dependency drift** | `BE/app/wiring.py:86-88` catches any exception in `build_query_graph()`, logs it, sets `g.query_build_error`, and leaves `QUERY_GRAPH = None`. Subsequent `/query` requests fail at `BE/app/main.py:4844-4845` without invoking graph nodes, leaving only `flush_llm_count` in `finally:` (`5054`). Verified locally in `.venv`: `query_graph.py` import raised `ModuleNotFoundError: No module named 'langchain_classic'` (`BE/app/domains/retrieval/ensemble_retriever.py:10`). | **Low–Medium** (easily confirmed/eliminated from `/health` or container startup logs / `QUERY_GRAPH_BUILD_ERROR`). |

---

## 3. Local Reproduction Evidence (No Network / No EC2)

1. **Existing unit suite (passed):**
   Running `python -m pytest tests/test_checkpoint_legacy_rows.py tests/test_jobs_retention.py tests/test_sqlite_reliability.py -q` in `BE/` passed **25 passed in 5.16s**, including `test_old_node_logs_pruned_recent_kept` (`BE/tests/test_jobs_retention.py:189-203`) confirming 10-day-old `node_logs` rows are deleted by `cleanup_old_node_logs(retention_days=7)`.
2. **Minimal fake-graph step reproduction (`app.graphs.logger` + LangGraph `StateGraph` + `sqlite_saver_from_path`):**
   - Configured `DATA_DIR=<tmp>/app` and `LOG_DB_PATH=<tmp>/app/memory/logs.sqlite` (matching `docker-compose.prod.yml:40,46`).
   - Ran a 1-node `StateGraph` calling `lg.note_llm_call()` and `lg.log_node_event("j1", "GenerateAnswer", "ok", ...)`, followed by `lg.flush_llm_count("j1", counter)`.
   - Observed:
     - `DATA_DIR/logs.sqlite` (`/app/logs.sqlite` fallback) stayed absent (`False`).
     - `LOG_DB_PATH` (`memory/logs.sqlite`) recorded `[('GenerateAnswer', 'ok', {}), ('LLMCalls', 'ok', {'llm_calls': 1})]`.
     - Backdating `ts` by `-8 days` and calling `lg.cleanup_old_node_logs(retention_days=7)` deleted both rows (`pruned=2`, `read_job_events('j1') == []`).
     - Re-pointing `LOG_DB_PATH` to a directory: `flush_llm_count("j2", counter)` returned normally (error swallowed at `logger.py:82-83`), while direct `log_node_event(...)` raised `sqlite3.OperationalError`.

---

## 4. Read-Only EC2 Checks for Claude

Run these read-only inspection commands on the EC2 host (`memvid_backend` / `memvid_mindmap_worker` / `/opt/memvid/data`) without modifying files or restarting containers:

1. **Inspect active logger/feature env flags inside both running containers (keys/values excluding secrets):**
   ```bash
   docker exec memvid_backend env | grep -E '^(DATA_DIR|LOG_DB_PATH|LOG_RETENTION_DAYS|JOBS_DB_PATH|JOB_RETENTION_DAYS|JOB_SWEEP_INTERVAL_SECONDS|SINGLE_FLIGHT_ENABLED|REDIS_URL|HITL_ENABLED|CRAG_ENABLED|NLI_ENABLED|RERANK_ENABLED|RERANK_BACKEND|AUTH_PROTECT_APP_APIS|QUEUE_ENABLED)=' | sort
   docker exec memvid_mindmap_worker env | grep -E '^(DATA_DIR|LOG_DB_PATH|LOG_RETENTION_DAYS|GUIDED_JOB_STORE_BACKEND|PROCESS_ROLE)=' | sort
   ```
   *(Mask `REDIS_URL` credentials if non-empty; check whether `LOG_RETENTION_DAYS` is overridden in `/opt/memvid/env/.env`.)*

2. **Check all `logs.sqlite*` paths, sizes, WAL sidecars, and `mtime` on host and inside containers:**
   ```bash
   ls -la --full-time /opt/memvid/data/memory/logs.sqlite* /opt/memvid/data/ 2>&1
   docker exec memvid_backend ls -la --full-time /app/logs.sqlite* /app/memory/logs.sqlite* 2>&1
   docker exec memvid_mindmap_worker ls -la --full-time /app/logs.sqlite* /app/memory/logs.sqlite* 2>&1
   ```

3. **Read-only SQLite counts across every existing `logs.sqlite` and `jobs.sqlite` (URI `mode=ro`, metadata/counts only — no payload text):**
   ```bash
   docker exec memvid_backend python -c "
   import os, sqlite3, pathlib
   for p in ['/app/logs.sqlite', '/app/memory/logs.sqlite', os.environ.get('LOG_DB_PATH', '')]:
       if not p or not pathlib.Path(p).is_file():
           print(p, 'MISSING'); continue
       c = sqlite3.connect(f'file:{p}?mode=ro', uri=True)
       print('=== LOG DB:', p, 'journal:', c.execute('PRAGMA journal_mode').fetchall())
       print('tables:', c.execute(\"SELECT name FROM sqlite_master WHERE type='table'\").fetchall())
       try:
           print('total_and_range:', c.execute('SELECT COUNT(*), MIN(ts), MAX(ts) FROM node_logs').fetchall())
           print('by_node_status:', c.execute('SELECT node, status, COUNT(*), MAX(ts) FROM node_logs GROUP BY node, status ORDER BY MAX(ts) DESC').fetchall())
       except Exception as e:
           print('query err:', e)
       c.close()
   jp = os.environ.get('JOBS_DB_PATH') or '/app/memory/jobs.sqlite'
   if pathlib.Path(jp).is_file():
       jc = sqlite3.connect(f'file:{jp}?mode=ro', uri=True)
       print('=== JOBS DB:', jp)
       print('jobs_summary:', jc.execute('SELECT job_type, status, COUNT(*), MIN(created_at), MAX(updated_at) FROM jobs GROUP BY job_type, status').fetchall())
       print('jobs_last_7d:', jc.execute(\"SELECT job_type, status, COUNT(*) FROM jobs WHERE updated_at >= datetime('now', '-7 days') GROUP BY job_type, status\").fetchall())
       jc.close()
   "
   ```

4. **Confirm startup state & recent maintenance/query logs (read-only Docker logs):**
   ```bash
   docker logs memvid_backend 2>&1 | grep -E 'DATA_DIR:|QUERY_GRAPH|jobs_maintenance|singleflight|checkpoint SqliteSaver' | tail -n 50
   docker exec memvid_backend python -c "import app.main as m; print('QUERY_GRAPH_BUILD_ERROR=', getattr(m, 'QUERY_GRAPH_BUILD_ERROR', None), 'QUERY_GRAPH_SET=', m.QUERY_GRAPH is not None)"
   ```
   *(Caution: avoid triggering extra HTTP imports inside `memvid_backend` if memory is tight; prefer checking startup logs + `/stats` via authenticated `curl` if enabled rather than importing `app.main` a second time.)*

5. **Cross-check Postgres `documents` / `usage_events` / `usage_reservations` row timestamps for `chat` in the last 7 days (read-only):**
   Confirm via `SELECT operation, status, COUNT(*), MAX(created_at) FROM usage_events ...` or `usage_reservations` whether any `/query` (`feature='chat', operation='ask'`) reservations were created in the past 7 days even if `node_logs` is empty.

---

## 5. Minimal Tracing Proposal

> **Governance Gate:** **NOT enabled in production without owner approval.** Must ship behind an explicit opt-in flag (e.g. `TRACE_SPANS_ENABLED=0`, default OFF) with strict payload redaction before any rollout.

### 5.1 Design Goals & Privacy Invariants
- Zero new infrastructure (writes to the existing `LOG_DB_PATH` SQLite file on the durable `/app/memory` mount alongside bounded `LOG_RETENTION_DAYS` cleanup).
- **Strict zero-content rule:** Never store or emit `q`, `question`, `original_question`, `standalone_question`, `rewritten_query`, `retrieved_chunks`, `context`, `conversation_history`, `answer`, or raw tokens.
- Closes the four blind spots found above: (1) pre-graph `/query` exits (`single_flight_warm_hit`, admission/rate rejections, `QUERY_GRAPH is None`), (2) skipped nodes (`RetrieveMemory` skipped when filter present, `CacheLookup` skipped on follow-up), (3) per-request `runtime_path` + `fallback_reason` correlation across `jobs_store` and `node_logs`, and (4) path/write errors surfaced via structured counter + bounded stdout warning instead of silent `pass` in `flush_llm_count`.

### 5.2 Proposed Structured Trace Record (`query_traces` table or `TraceSummary` row in `node_logs`)
One summary record per request/job (`job_id` = `correlation_id`), emitted on exit from `process_query_job` (including single-flight hits) and optionally at route admission rejection:

| Field | Type / Values | Source / Notes |
|---|---|---|
| `correlation_id` | `TEXT` (UUID `job_id` / `X-Request-ID`) | Generated at route entry (`BE/app/main.py:4755,4783`). |
| `ts_utc` | `TEXT` (ISO-8601 UTC) | Timestamp at span completion; subject to `LOG_RETENTION_DAYS` purge. |
| `runtime_path` | Bounded enum | One of: `single_flight_warm_hit`, `single_flight_leader_hit`, `cache`, `memory_tree`, `full_retrieval`, `crag_rewrite`, `crag_fallback`, `error`, `cancelled`, `pre_graph_reject`. |
| `module_status` | JSON object (bounded enums) | `{"rerank": "applied\|fallback\|off", "nli": "applied\|fallback\|off", "crag": "applied\|fallback\|off", "hitl": "paused\|resumed\|off", "eval": "applied\|off", "memory_tree": "hit\|miss\|skipped\|timeout\|error"}` (directly using state status fields in `BE/app/graphs/state.py:64-66` and `query_graph.py`). |
| `cache_hit` | Bounded enum | `single_flight_warm` \| `single_flight_leader` \| `semantic_cache` \| `retrieval_cache` \| `miss` \| `bypassed`. |
| `durations_ms` | JSON object (`float` map) | `{"total": ..., "queue_wait": ..., "check_sources": ..., "cache_lookup": ..., "retrieve_memory": ..., "retrieve_faiss": ..., "rerank": ..., "nli": ..., "generate": ...}` (non-zero stages only). |
| `fallback_reason` | Bounded enum/code | `none` \| `timeout` \| `empty_retrieval` \| `crag_max_retry` \| `redis_unavailable` \| `guardrail` \| `<MA_LOI error_code>` (never arbitrary exception text). |
| `provider_call_count` | `INTEGER` | Total real LLM/provider invocations from `begin_llm_count()` (`logger.py:36-54`). |
| `log_write_failures` | In-memory counter (surfaced in `/stats`) | Increment on `flush_llm_count` / trace write exception instead of silent `except Exception: pass` (`logger.py:82-83`), while staying fail-open to the user answer path. |

---

## 5. Production read-only evidence (Claude, 2026-12-11)

Probe: one Python script run with `docker exec -i memvid_backend python -`. Every SQLite file was opened `mode=ro`; only counts, sizes and mtimes were printed. Raw output is kept in the session scratchpad, not in the repo.

| Check | Result |
|---|---|
| Logger env (backend and mindmap worker) | `DATA_DIR=/app`, `LOG_DB_PATH=/app/memory/logs.sqlite`, `LOG_RETENTION_DAYS` unset (7), `REDIS_URL` empty |
| `/app/logs.sqlite` (fallback path) | absent in both containers. **Hypothesis 1 (path split) ruled out for the running app** |
| `/app/memory/logs.sqlite` | 0 rows; 41 pages, 38 on the freelist (rows were deleted earlier); main file mtime **2026-12-07 09:25 UTC**; `-wal` 0 bytes (mtime = container start 2026-12-11 06:09 UTC) |
| `jobs.sqlite` | 0 rows. **Not evidence about chat:** `/query` keeps its jobs in memory (`query_jobs`), and only ingest, study-map, summary, mindmap and export jobs are persisted |
| Graph build | container `healthy`; `QUERY_GRAPH_BUILD_ERROR` not checked directly |

Inference, not proof:
- `CheckSources` calls `log_node_event` on **every** query-graph run, with no try/except.
- `log_node_event` closes its connection after each insert, which checkpoints the WAL into the main file and updates its mtime.
- A main-file mtime of Dec 7 with an empty WAL therefore means **no query-graph run wrote a row after 2026-12-07 09:25 UTC**. The last write was most likely a retention DELETE.
- Requests rejected before the graph (401/403/429/quota) leave no row and cannot be excluded.
- Ranking update: hypothesis 2 (no graph traffic in the window, plus retention) is the best supported. Hypotheses 1 and 3 are not supported by production state.

Consequence for Round 2: the production path mix (Memory Tree vs hybrid) **cannot be measured from existing logs**. D1 test cases must produce their own rows, and the probe must be re-run right after them.

**Correction (2026-12-12):** the probe used `mode=ro` without `immutable=1`. It updated `/app/memory/logs.sqlite-shm` (mtime 2026-12-11 07:42:08 UTC) and created checkpoint sidecars. The `logs.sqlite` main file and its 0-byte `-wal` are unchanged, so the inference above stands. Details: CHECKPOINT-LIFECYCLE.md, "Correction".
