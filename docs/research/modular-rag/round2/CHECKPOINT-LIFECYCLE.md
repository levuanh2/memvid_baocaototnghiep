# Round 2 Checkpoint Lifecycle Audit (`checkpoints.sqlite` = 309 MB with HITL Off)

- **Scope:** Local code audit, schema inspection of `BE/tests/fixtures/checkpoints_lg0257_cp2021.sqlite`, and read-only tooling (`BE/scripts/checkpoint_lifecycle_report.py` + `BE/tests/test_checkpoint_lifecycle_report.py`) on branch `audit/mr-r2-observability-checkpoint` (`integ/modular-rag` @ `dd3427e1`).
- **Status:** Read-only analysis and dry-run tooling only. No `BE/app/**` files or production data were modified.

---

## 1. Why `checkpoints.sqlite` Reaches 309 MB While `HITL_ENABLED=0`

### 1.1 Checkpointer Is Compiled and Written Unconditionally
- `BE/app/graphs/query_graph.py:1024-1033, 1181-1182`: `build_query_graph` unconditionally constructs `ck_path = data_dir / "checkpoints.sqlite"`, opens `checkpointer = sqlite_saver_from_path(ck_path)` (`BE/app/graphs/sqlite_checkpointer.py:131-135`), and passes `checkpointer=checkpointer` to `g.compile(...)`. `HITL_ENABLED` (`0` in `.env.example.aws:87`) only controls `hitl_on` / adding `ReviewGate` (`1032-1033, 1073-1074`); it does **not** disable checkpoint writes.
- Three sibling pipelines also compile unconditionally against `data_dir / "checkpoints.sqlite"`:
  - `BE/app/graphs/ingest_graph.py:549-550`
  - `BE/app/graphs/mindmap_graph.py:286`
  - `BE/app/graphs/summary_graph.py:282`

### 1.2 Per-Request Unique `thread_id` + Multi-Step Full-State Serialization
- `BE/app/main.py:4755, 5003`: every `/query` request allocates a fresh UUID `job_id` and invokes `QUERY_GRAPH` with `thread_id = jid` (`_langgraph_invoke`, `BE/app/application/shared.py:43-50`). Thread IDs are never reused across requests.
- Each superstep writes a row to `checkpoints` (`metadata` JSON also duplicates step `writes`) and step channel records to `writes`. For `QueryState` (`BE/app/graphs/state.py:40-100`), those blobs include `conversation_history`, `conversation_context`, `retrieved_chunks`, `context`, and `payload` (`answer` + chunks). Ingest, summary, and mindmap runs likewise serialize `raw_docs`, `chunks`, `markdown`, and `mm_input`.

### 1.3 Retention Cleanup Leaves Orphans and Never Reclaims Free Pages
- `BE/app/domains/jobs/jobs_store.py:455-509`: `cleanup_terminal_jobs()` (triggered at startup `BE/app/main.py:1942` and every 300s on status polls `238-276`, default `JOB_RETENTION_DAYS=7`) only deletes rows from `checkpoints` and `writes` for `job_id` values **currently pruned from `/app/memory/jobs.sqlite` (`495-506`)**:
  1. **Orphan / legacy threads are never deleted:** any `thread_id` in `checkpoints.sqlite` that lacks a matching aged terminal row in `/app/memory/jobs.sqlite` (e.g. historical runs prior to retention shipping or prior to `JOBS_DB_PATH` moving to `/app/memory/jobs.sqlite`, crashed/non-terminal jobs never cleaned, or threads missing from `jobs.sqlite`) remains in `checkpoints.sqlite` permanently.
  2. **`DELETE` without `VACUUM` leaves size at high-water mark:** `_delete_checkpoints_for_threads()` (`jobs_store.py:465-476`) runs `DELETE FROM checkpoints` and `DELETE FROM writes` only. SQLite moves freed B-tree pages onto the internal freelist (`PRAGMA freelist_count`) instead of shrinking the file on disk. Without an offline `VACUUM` (or incremental auto-vacuum), a database that peaked at 309 MB stays 309 MB on disk even after rows are deleted.
- **Note on container volume layout (`docker-compose.prod.yml:61,97-101`):**
  - `memvid_backend` single-file bind-mounts `/opt/memvid/data/memory/checkpoints.sqlite:/app/checkpoints.sqlite` (`docker-compose.prod.yml:61`), while `langgraph-checkpoint-sqlite` sets `journal_mode=wal` (confirmed on `BE/tests/fixtures/checkpoints_lg0257_cp2021.sqlite` header bytes `18:20` = `(2, 2)`). Consequently, active `-wal` and `-shm` sidecar files live on `memvid_backend`'s container filesystem (`/app/checkpoints.sqlite-wal`) rather than `/opt/memvid/data/memory/` until SQLite checkpoints back into the main file (important when reading `/opt/memvid/data/memory/checkpoints.sqlite` from the host vs inside `memvid_backend`, and noted in `scripts/backup.sh:37-48` / `V94-BACKUP-1`).
  - `memvid_mindmap_worker` mounts `/opt/memvid/data/memory:/app/memory`, `/app/index`, `/app/input_docs` (`docker-compose.prod.yml:97-101`), without `/app/checkpoints.sqlite` bind-mounted.

---

## 2. Read-Only Schema & Safety Verification (`V93-SEC-3`)

Inspected `BE/tests/fixtures/checkpoints_lg0257_cp2021.sqlite` (`langgraph 0.2.76`, `langgraph-checkpoint 2.0.21`, `langgraph-checkpoint-sqlite 2.0.10`) without modifying it:

- **`checkpoints` table columns:** `thread_id`, `checkpoint_ns`, `checkpoint_id`, `parent_checkpoint_id`, `type`, `checkpoint`, `metadata`.
  - There is **no `ts` column** in LangGraph's schema.
  - Both `checkpoint` (`msgpack`/`json` BLOB) and `metadata` (`json` BLOB — verified to contain raw user questions and retrieved `Document` content!) must never be parsed or returned.
  - Every LangGraph `checkpoint_id` in the fixture is an **RFC 9562 UUIDv6** encoding a 60-bit 100 ns Gregorian timestamp (epoch `1582-10-15T00:00:00Z`), e.g. `1f1ef025-9ff3-668f-bfff-bbcf76b85071` -> `2026-12-03T10:14:40.406696+00:00`.
- **`writes` table columns:** `thread_id`, `checkpoint_ns`, `checkpoint_id`, `task_id`, `idx`, `channel`, `type`, `value`.
  - **Important pending-interrupt subtlety (verified by resuming the fixture on a temp copy):** When a thread hits `interrupt()`, LangGraph writes `channel = '__interrupt__'` to `writes` keyed on the current head `checkpoint_id`. When the thread later resumes via `Command(resume=...)` (`BE/app/main.py:5163`) and completes to `END`, LangGraph creates a new child `checkpoint_id` (`parent_checkpoint_id` -> old paused checkpoint), **while leaving the historical `channel = '__interrupt__'` row intact in `writes` on the parent checkpoint**.
  - Therefore, a global `SELECT DISTINCT thread_id FROM writes WHERE channel = '__interrupt__'` **misclassifies resumed/completed threads as pending interrupts**. Pending interrupts must be detected strictly on each `(thread_id, checkpoint_ns)`'s **head/latest** `checkpoint_id` (leaf checkpoint / `MAX(checkpoint_id)`, matching `SqliteSaver.get_tuple()` and `BE/app/graphs/hitl.py:52-56`), using only column values (`channel = '__interrupt__'`).
- **`V93-SEC-3` serde hardening compliance:** `BE/scripts/checkpoint_lifecycle_report.py` never imports LangGraph serializers and never even `SELECT`s `checkpoint`, `metadata`, or `writes.value` columns (only `length(...)`), making arbitrary constructor revival and payload leakage impossible.
- **Sidecar-clean read-only opening:** Opening a WAL-mode SQLite file in a writable directory with bare `?mode=ro` causes SQLite to create 0-byte `-wal` / 32 KB `-shm` sidecar files if absent. `checkpoint_lifecycle_report.py` checks for a non-empty `-wal` first: if live `-wal` exists it opens `?mode=ro` (falling back to `?mode=ro&immutable=1` if the dir is read-only), and if idle/no `-wal` exists it opens `?mode=ro&immutable=1` while reading header bytes `18:20` directly for true on-disk WAL mode (`PRAGMA query_only = ON` on all connections).

---

## 3. Read-Only Dry-Run Tool (`BE/scripts/checkpoint_lifecycle_report.py`)

### 3.1 Capabilities
- Collects metadata JSON only (zero thread IDs, zero message/document text):
  - `database`: `size_bytes`, `mtime_utc`, `wal` (`present`, `size_bytes`, `included_in_scan`), `shm`, `pragmas` (`page_count`, `page_size`, `freelist_count`, `journal_mode`, `logical_db_bytes`, `reclaimable_freelist_bytes`, `freelist_ratio`), `schema` (`tables`, column names).
  - `threads`: `thread_count`, `pending_interrupt_threads`, `completed_threads`, `threads_with_historical_interrupt_writes`, `unknown_age_threads`, `orphan_write_threads`.
  - `checkpoints`: `checkpoint_count`, `writes_count`, `checkpoints_per_thread` (`min`, `median`, `mean`, `p95`, `p99`, `max`, `histogram`), `payload_bytes` (blob byte totals).
  - `age`: `timestamp_sources` (`uuidv6`, `uuidv1`, `uuidv7`, `ts_column`, `unparseable`), `oldest_checkpoint_utc`, `newest_checkpoint_utc`, `thread_age_days` stats & buckets (`<1d`, `1-7d`, `7-30d`, `30-90d`, `>90d`, `unknown`).
- `--plan` mode (`--keep-latest-days N`, `--delete-after-days X`, defaults `7` / `7`): emits read-only **counts only** (`would_preserve`, `would_delete`, `estimated_reclaimable_freelist_bytes`, `estimated_deleted_payload_bytes`, `vacuum_recommended`, `vacuum_executed: false`).

### 3.2 Read-Only EC2 Inspection Commands for Claude
Check inside `memvid_backend` (where active `/app/checkpoints.sqlite-wal` is visible if present) and compare against the host mount:

```bash
# 1. Host vs container sizes (including container-local -wal/-shm)
ls -lh /opt/memvid/data/memory/checkpoints.sqlite* 2>&1
docker exec memvid_backend ls -lh /app/checkpoints.sqlite* 2>&1

# 2. Run read-only report + --plan dry-run on EC2 via stdin (writes nothing beside the DB; with a live -wal it uses a temp copy in the container's /tmp):
docker exec -i memvid_backend python - /app/checkpoints.sqlite --plan --keep-latest-days 7 --delete-after-days 7 < BE/scripts/checkpoint_lifecycle_report.py
```
*(With no live `-wal`, the source is opened `mode=ro&immutable=1`, which creates no file. With a non-empty `-wal`, even `mode=ro` can create or update `-shm` beside the source (review Codex P1, reproduced locally). The script therefore copies the DB and its `-wal` into a private temp dir and inspects the copy, so nothing is written next to `/app/checkpoints.sqlite`. The temp copy lives inside the container's `/tmp` and is removed at exit. On a busy DB the copy is a point-in-time snapshot, so counts are approximate.)*

---

## 4. Proposed Retention & Maintenance Policy

> **Governance Gate:** Policy implementation (scheduled deletes or conditional checkpointer flag) is **not enabled in production without owner approval**. Never auto-run `VACUUM` from request paths or `_run_jobs_maintenance`.

1. **Invariant 1 — Never delete pending interrupts:**
   Any `thread_id` having `writes.channel = '__interrupt__'` on the head `checkpoint_id` of any `checkpoint_ns` is permanently exempt from automatic pruning (`unknown_age` threads are also preserved fail-closed).
2. **Invariant 2 — Keep the latest checkpoint per completed thread for `N` days (`N = 7`, aligned with `JOB_RETENTION_DAYS=7`):**
   Once a thread completes (no pending interrupt on head checkpoint), all superseded intermediate superstep checkpoints (`checkpoint_id != head_checkpoint_id`) and their `writes` are eligible for compaction immediately or at short cadence, leaving only the single head checkpoint per `(thread_id, checkpoint_ns)` for `N` days. (With ~7–10 checkpoints per `/query`, this alone removes ~80–90% of redundant intra-thread step rows for recent completed runs.)
3. **Invariant 3 — Delete only completed threads older than `X` days (`X >= N`, default `X = 7` or `30`):**
   Delete all `checkpoints` and `writes` rows by `thread_id` strictly for verified completed threads whose head timestamp age exceeds `X` days, independent of `jobs.sqlite` row presence so legacy/orphan threads are bounded too. Run deletions in bounded batches (e.g. `200`–`500` threads per transaction) with `busy_timeout=5000`.
4. **Invariant 4 — Human-operated `VACUUM` only during a scheduled maintenance window:**
   - **Why manual/windowed:** `VACUUM` locks the entire SQLite database exclusively and rewrites up to 309 MB+ synchronously on disk; running it inside `_run_jobs_maintenance` or a web worker would stall concurrent `/query` / `/upload` requests past gunicorn/healthcheck timeouts.
   - **Safe operator sequence (only if `--plan` shows `freelist_ratio >= 0.25` or substantial reclaimed bytes):**
     1. Run `checkpoint_lifecycle_report.py /app/checkpoints.sqlite --plan` to confirm counts & freelist size.
     2. Put backend in maintenance / stop `memvid_backend` cleanly (`docker compose -f docker-compose.prod.yml stop backend` — clean close checkpoints `/app/checkpoints.sqlite-wal` into the host file).
     3. Run `scripts/backup.sh` to archive a verified pre-compaction snapshot.
     4. Execute approved retention delete + `PRAGMA wal_checkpoint(TRUNCATE); VACUUM; PRAGMA integrity_check;` on `/opt/memvid/data/memory/checkpoints.sqlite`, verify `checkpoint_lifecycle_report.py` shows `freelist_count == 0` and `pending_interrupt_threads` unchanged, then `docker compose -f docker-compose.prod.yml start backend`.
5. **Architectural follow-up for owner review (separate change):**
   Gate `sqlite_saver_from_path` compilation behind `HITL_ENABLED` (or an explicit `CHECKPOINTER_ENABLED` flag) when multi-turn graph resume is off (`BE/app/graphs/query_graph.py:1024-1033`), so stateless single-shot `/query` traffic stops serializing full `QueryState` chunks on every request when HITL is disabled.

---

## Production read-only evidence (Claude, 2026-12-11)

`/app/checkpoints.sqlite` (bind-mounted from `/opt/memvid/data/memory/checkpoints.sqlite`), opened `mode=ro`:

| Metric | Value |
|---|---|
| File size | 309 719 040 B (host mtime 2026-11-01) |
| Pages / freelist / page size | 75 615 / **74 997** / 4096. **99.2 % of the file is free pages** |
| Threads / checkpoints / writes | 6 / 43 / 673 |
| `__interrupt__` writes | 0 (no pending HITL interrupt) |
| Live blob bytes (checkpoint + metadata + writes) | ≈ 2.2 MB |
| Checkpoint time range (UUIDv6 decode) | 2026-09-16 → 2026-09-18 |
| `-wal` / `-shm` in the container | none before the probe. **The probe itself created them**, see the correction below |

Reading:
- The 309 MB is almost entirely high-water mark left by `DELETE` without `VACUUM`.
- The 6 remaining threads are September orphans that retention cannot see, because their job ids are not in `jobs.sqlite`.
- An offline `VACUUM INTO` a copy would shrink the file to a few MB.

**Not done:** owner D6 forbids deleting the file, and this audit does not VACUUM automatically. Proposal for the owner: during a maintenance window with the backend stopped, run `VACUUM INTO` a new file, verify it with this script, then swap it in. Keep the original as a backup.

### Correction (2026-12-12): the 2026-12-11 probe was not write-free

The production probe opened the SQLite files with `mode=ro`, not `mode=ro&immutable=1`. A `ls` on 2026-12-12 found sidecars whose timestamps match the probe:

| File (container layer) | Size | mtime (UTC) | Cause |
|---|---|---|---|
| `/app/checkpoints.sqlite-wal` | 0 B | 2026-12-11 07:41:37 | created by the probe's read |
| `/app/checkpoints.sqlite-shm` | 32 KB | 2026-12-11 07:42:08 | created by the probe's read |
| `/app/memory/logs.sqlite-shm` | 32 KB | 2026-12-11 07:42:08 | updated by the probe's read |

- The main database files are unchanged (`checkpoints.sqlite` mtime 2026-11-01, `logs.sqlite` 2026-12-07).
- The host directory `/opt/memvid/data/memory` has no new checkpoint sidecar. The two checkpoint files live in the container layer and disappear when the container is recreated.
- They were **not** deleted: deleting a `-shm` that a process may hold open is riskier than leaving an empty WAL index.
- Every future production read must use `mode=ro&immutable=1`, or this script, which copies live-WAL databases to a temp dir. See `.playbook/known-issues.d/mr-r2-audit-checkpoint-report-wal.md`.
