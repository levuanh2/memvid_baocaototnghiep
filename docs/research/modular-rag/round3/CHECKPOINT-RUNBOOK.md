# Round 3 Checkpoint Lifecycle Runbook (PR-R3-09)

- **Base:** `integ/modular-rag` @ `1a46623` (Merge PR #299). **Branch:** `feat/mr-r3-checkpoint-runbook`.
- **Scope:** inventory of every LangGraph checkpointer user in `BE/`, a tool for **copies** of the checkpoint DB (`BE/scripts/checkpoint_lifecycle.py`), its tests (`BE/tests/test_mr_r3_checkpoint_lifecycle.py`), and the procedure below.
- **Not done:** nothing was run against production. No production file was read, copied, deleted, vacuumed or `VACUUM INTO`-ed. Running the procedure on production is an owner decision (section 8).
- **History:** `docs/research/modular-rag/round2/CHECKPOINT-LIFECYCLE.md` (the 309 MB file, 99.2 % free pages, 6 orphan September threads, and the 2026-12-11 probe that created sidecars) and `.playbook/known-issues.d/mr-r2-audit-checkpoint-report-wal.md`.
- **Installed versions the tool and tests were checked against:** langgraph 1.3.3, langgraph-checkpoint 4.3.2, langgraph-checkpoint-sqlite 3.2.0, SQLite 3.45.1 (venv `be311`). The 0.2.x fixture `BE/tests/fixtures/checkpoints_lg0257_cp2021.sqlite` is also covered.

## 1. Inventory: who uses the checkpointer

All four graphs open the same file, `DATA_DIR/checkpoints.sqlite`, through `sqlite_saver_from_path` (`BE/app/graphs/sqlite_checkpointer.py:131-135`: `sqlite3.connect(..., check_same_thread=False, timeout=5)`, `busy_timeout=5000`, `SqliteSaver(conn, serde=HardenedJsonPlusSerializer())`). `SqliteSaver.setup()` sets `journal_mode=WAL`. Production sets `DATA_DIR=/app` (`docker-compose.prod.yml:40`, `.env.example.aws:20`); the code default is `BE_ROOT` (`BE/app/main.py:180-183`).

| User | Where | DB path setting | Creates pending interrupts? |
|---|---|---|---|
| Query graph (`/query`) | `BE/app/graphs/query_graph.py:1179-1188`, compiled in `BE/app/wiring.py:75-95` | `data_dir / "checkpoints.sqlite"`, or `checkpointer_factory(ck_path)` (tests only). If the saver fails it compiles **without** a checkpointer, unless `HITL_ENABLED`, which then raises | **Yes, only when `HITL_ENABLED=1`**: `review_gate_node` calls `interrupt()` (`query_graph.py:1110-1119`). With HITL off (production) it still writes every superstep of every request (fresh UUID `thread_id` per `/query`) |
| `/query-resume/<job_id>` | `BE/app/main.py:5219-5282` | same `QUERY_GRAPH` | Resumes one with `Command(resume=...)`; a resumed run may pause again (`_detect_query_interrupt`, `main.py:5278`) |
| HITL read path | `BE/app/graphs/hitl.py:17-74` (`pending_review`), `main.py:2032-2037`, `main.py:5088` | same `QUERY_GRAPH` | Reads only (`get_state`, then `checkpointer.get_tuple` for 0.2.x rows) |
| Graph invoke helper | `BE/app/application/shared.py:43-50` (`_langgraph_invoke`) | n/a | Passes `thread_id` (job id) |
| Ingest graph | `BE/app/graphs/ingest_graph.py:549-550` | `data_dir / "checkpoints.sqlite"` | No (no `interrupt()` in the graph) |
| Mind map graph | `BE/app/graphs/mindmap_graph.py:286` | `data_dir / "checkpoints.sqlite"` | No |
| Summary graph | `BE/app/graphs/summary_graph.py:282` | `data_dir / "checkpoints.sqlite"` | No |
| Retention delete | `BE/app/domains/jobs/jobs_store.py:455-509` (`_delete_checkpoints_for_threads`, `cleanup_terminal_jobs`), called from `_run_jobs_maintenance` (`main.py:240-280`, at import `main.py:2004` and rate-limited on status routes) | `_data_dir() / "checkpoints.sqlite"` | No. **Writer:** `DELETE ... WHERE thread_id IN (pruned job ids)` without `VACUUM`. Threads with no row in `jobs.sqlite` are never deleted (round 2 finding) |
| Guided mind map worker | `BE/app/jobs/guided_worker.py:59` imports `app.main`, which builds all graphs and runs `_run_jobs_maintenance(force=True)` | `DATA_DIR=/app` (`docker-compose.prod.yml:88`) → `/app/checkpoints.sqlite`, which this container does **not** bind-mount (`docker-compose.prod.yml:96-101`): a container-local file | No. Read from code and compose; not verified on a host |
| Round 2 report | `BE/scripts/checkpoint_lifecycle_report.py` | positional path or `DATA_DIR/checkpoints.sqlite` | No (read-only) |
| This tool | `BE/scripts/checkpoint_lifecycle.py` | positional path to a **copy**; production and app-default paths refused | No |
| Tests | `BE/tests/_qg_build.py` (temp `data_dir`), `test_hitl_*`, `test_query_resume_endpoint.py`, `test_checkpoint_*`; `test_mr_pr3_adapters.py:171` is the only `MemorySaver` user | temp dirs | Yes (HITL tests) |

No app code uses `MemorySaver`/`InMemorySaver`.

**Deployment layout** (`docker-compose.prod.yml:55-61`): the backend bind-mounts the single file `/opt/memvid/data/memory/checkpoints.sqlite` to `/app/checkpoints.sqlite`. SQLite puts `-wal` and `-shm` next to the path it opened, so the live WAL is in the backend container's own layer (`/app/checkpoints.sqlite-wal`), not in `/opt/memvid/data/memory/`.

## 2. Schema actually used, and the pending rule

Read from the installed `langgraph/checkpoint/sqlite/__init__.py` (`setup()`, `get_tuple()`), not guessed:

- `checkpoints(thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata)`, PK `(thread_id, checkpoint_ns, checkpoint_id)`.
- `writes(thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, idx, channel, type, value)`. `task_path` is added by `ALTER TABLE` on newer versions; the 0.2.x fixture lacks it, so the tool treats it as optional.
- `get_tuple()` without a `checkpoint_id` reads `ORDER BY checkpoint_id DESC LIMIT 1` per `(thread_id, checkpoint_ns)`. That row is the **head**.
- Checkpoint ids are UUIDv6 from `langgraph.checkpoint.base.id.uuid6` (`time.time_ns()`); the tool reads a thread's age from its head id. There is no timestamp column.

Observed on a DB written by the real query graph with HITL on (test `test_pending_vs_historical_classification`):

- A paused thread: the head checkpoint has a `__interrupt__` write (`idx=-3`).
- A resumed and finished thread: the `__interrupt__` and `__resume__` writes stay on an **older** checkpoint, and newer checkpoints follow. A global `SELECT DISTINCT thread_id FROM writes WHERE channel='__interrupt__'` therefore counts finished reviews as pending.

**Rule used by the tool:** a thread is PENDING when the head of any of its namespaces carries a `__interrupt__` write. Everything else is HISTORICAL (finished, abandoned or errored; `__error__` on the head is counted separately). The test checks this rule against LangGraph's own answer, `graph.get_state(...).next`, for every thread.

The tool never selects the `checkpoint`, `metadata` or `writes.value` blobs (only `length()`), so it never deserializes anything (V93-SEC-3) and prints no question or document text. Thread ids are printed only as a 12-hex sha256 prefix, and only with `--show-threads`.

## 3. The tool: `BE/scripts/checkpoint_lifecycle.py`

```
python scripts/checkpoint_lifecycle.py inspect  COPY [--keep-last N] [--older-than-days D] [--now ISO] [--show-threads] [--immutable]
python scripts/checkpoint_lifecycle.py simulate COPY [same options]
python scripts/checkpoint_lifecycle.py apply    COPY --output NEW_FILE [same options]
python scripts/checkpoint_lifecycle.py backup   COPY --output NEW_FILE [--method backup-api|vacuum-into]
```

Exit codes: `0` ok, `1` error or failed integrity check, `2` refused, `3` apply verification failed (the output is removed).

| Mode | Writes | What it reports |
|---|---|---|
| `inspect` (dry-run) | nothing | `PRAGMA integrity_check`, file size, `page_count`, `page_size`, `freelist_count`, schema columns, pending vs historical counts, and what the policy WOULD delete (`dry_run_plan.deleted_anything: false`) |
| `simulate` | a private temp dir, removed at exit | inspect + size before, after a plain `VACUUM INTO`, and after the plan + `VACUUM`, with a verification of the result |
| `apply` | only `NEW_FILE`, which must not exist | `VACUUM INTO NEW_FILE` from the copy, the plan's deletes and `VACUUM` on `NEW_FILE` only, then integrity check and verification: same pending threads with the same head ids, exactly the planned rows gone |
| `backup` | only `NEW_FILE` | SQLite backup API (default) or `VACUUM INTO`, integrity check of the result, sha256 |

**Retention policy** (defaults `--keep-last 1 --older-than-days 7`; both must be ≥ 1):
1. A pending thread is kept whole, whatever its age.
2. A historical thread whose head is older than D days is deleted whole.
3. A recent historical thread keeps its last N checkpoints per namespace (and their writes). Its older checkpoints go; `get_state` still works because it reads the head, but `get_state_history` of that thread becomes short.
4. A thread whose age cannot be decoded is kept (fail closed).
5. Writes with no checkpoint row are reported and kept.

**Safety rules built in:**
- Refuses, before reading a byte, any input or output that is `/app/checkpoints.sqlite`, `/app/memory/checkpoints.sqlite`, `/opt/memvid/data/memory/checkpoints.sqlite`, anything under `/app` or `/opt/memvid`, the app default `DATA_DIR/checkpoints.sqlite` or `BE_ROOT/checkpoints.sqlite`, or a symlink or hard link to that default.
- Never writes the input. Every run records the sha256 of the input DB and each sidecar before and after and fails if anything changed (`input_unchanged`).
- `apply` and `backup` refuse an existing output, the input itself, the input's sidecar names, and an input with a non-empty `-journal`.
- `VACUUM INTO` runs on a connection opened `mode=ro` (SQLite cannot write the source); `query_only` is lifted only for that one statement, because `query_only` blocks `VACUUM INTO` too.

**How the input is opened (and what the report may claim):**

| Input | Open mode | `input.wal.latest_wal_state_visible` |
|---|---|---|
| no `-wal`, or an empty one | `mode=ro&immutable=1` on the input; nothing is created beside it | `null` (no WAL to see) |
| non-empty `-wal` | copy DB + `-wal` into a private temp dir, refuse if either changes during the copy, open the copy | `true`, and `freshness` says it is a point-in-time copy, current only if nothing was writing |
| non-empty `-wal` with `--immutable` | `mode=ro&immutable=1` on the input | `false`, `freshness: "NOT latest: immutable=1 ignores the -wal"`, plus a note; `apply` and `backup` refuse this combination |

## 4. Why file copies and `immutable=1` are not consistent snapshots

- **`cp` of a live DB + `-wal` is not a snapshot.** A committed transaction may exist only as frames in `-wal`. The writer (or an auto-checkpoint) can copy frames into the main file and reset the WAL at any moment. Two `cp` commands read the two files at different times, so the pair can mix an old main file with a newer or restarted WAL (lost commits) or a main file that is half-way through a checkpoint (torn pages). Copying `-shm` is never useful: it is a cache that is rebuilt. Copying only the main file drops every commit still in the WAL (`test_main_file_copy_without_wal_misses_committed_rows`: all threads were in the WAL; the main file alone had no tables yet).
- **The SQLite backup API and `VACUUM INTO` are consistent**: they read the whole database inside one read transaction, WAL frames included, so the result is one committed state. `scripts/backup.sh:37-48` already uses the backup API for production snapshots.
- **`immutable=1` does not show the latest WAL state.** It tells SQLite the file cannot change, so SQLite skips locking and ignores `-wal` and `-shm`. A read with `immutable=1` shows the main file only. It is the right way to read without creating sidecars (round 2 incident), and the wrong way to read the newest commits. The tool says which case applies and never claims WAL freshness for an immutable open.
- **The bind mount makes this concrete.** The backend's WAL is in the container; the host path has no `-wal` beside it. A host-side reader (for example `backup.sh` on `/opt/memvid/data/memory/checkpoints.sqlite`) does not see the backend's uncheckpointed commits. Reproduced locally across two processes with a hard link standing in for the bind mount (`test_second_path_to_the_live_file_misses_the_writers_wal`): the writer had 50 committed rows, the host-side backup API saw **0**, and created its own `-wal`/`-shm` on the host side; after the writer's clean close the main file held all 50. This means a consistent production checkpoint snapshot needs the backend stopped cleanly first (or the backup taken inside the backend container). This is recorded as an open finding for the owner in `.playbook/known-issues.d/mr-r3-checkpoint-bind-mount-wal-backup.md`; `scripts/backup.sh` was not changed (backup gates are out of scope).

## 5. Procedure (on a copy)

1. **Get a quiesced, consistent copy.** On production this is the owner's step (section 8). Locally: stop every writer, or use `python scripts/checkpoint_lifecycle.py backup SOURCE_COPY --output /tmp/ckpt/work.sqlite`. Never `cp` a live DB.
2. **Record the copy:** `sha256sum work.sqlite*` and `ls -la --time-style=full-iso` of its directory.
3. **Integrity + dry run:** `python scripts/checkpoint_lifecycle.py inspect /tmp/ckpt/work.sqlite --show-threads`. Stop if `integrity.ok` is false (exit 1) or `input.wal.latest_wal_state_visible` is `false`. Read `threads.pending_interrupt` and `dry_run_plan.would`.
4. **Size simulation:** `python scripts/checkpoint_lifecycle.py simulate /tmp/ckpt/work.sqlite`. Read `vacuum_simulation.size_after_vacuum_into` (compaction only) and `size_after_retention_and_vacuum` (with the plan). `verification_problems` must be empty.
5. **Build the candidate:** `python scripts/checkpoint_lifecycle.py apply /tmp/ckpt/work.sqlite --output /tmp/ckpt/candidate.sqlite`. Requires `apply.ok: true` and `input_unchanged: true`. For compaction without deleting anything use `backup --method vacuum-into` instead.
6. **Check the candidate:** `inspect /tmp/ckpt/candidate.sqlite` must show `integrity.ok: true`, `freelist_count: 0`, and the same `pending_interrupt` count as step 3. The test `test_apply_writes_only_a_new_verified_file` also opens such a candidate with the app's `sqlite_saver_from_path` and resumes a pending review on it.
7. **Repeat steps 2-3 on the input** to confirm its sha256 did not change.

## 6. Backup and rollback

- **Backup:** before any swap, keep the untouched original. On production that is `scripts/backup.sh` (backup API + `integrity_check`) **with the backend stopped**, because of the bind-mount finding in section 4, plus a plain copy of the stopped file kept beside the archive. Locally: `checkpoint_lifecycle.py backup COPY --output BACKUP` and record its sha256.
- **Swap (owner only, backend stopped):** replace the main file with the verified candidate, keep the original under a new name, start the backend, check `/health` and one `/query`.
- **Rollback:** stop the backend, put the original file back (same sha256 as recorded), make sure no `-wal`/`-shm` from the candidate is left beside it, start the backend. Because the candidate is a new file and the original is never written, rollback is a file swap and needs no SQL.
- `VACUUM INTO` output is in rollback-journal mode; the tool's `backup` sets its backup-API output to `journal_mode=DELETE` (as `scripts/backup.sh` does), so each is one self-contained file. LangGraph switches the file back to WAL on its first connection (`SqliteSaver.setup()`).

## 7. What is NOT done on production

- No `DELETE`, no `VACUUM`, no `VACUUM INTO`, no `wal_checkpoint`, no `integrity_check` run on production files by this work.
- No read of production files at all in this PR; the tool refuses production paths, so it cannot be pointed at them by mistake.
- No change to `jobs_store.py` retention, to the checkpointer wiring, to `HITL_ENABLED`, to `scripts/backup.sh` or to any deploy/backup gate.
- No deletion of the sidecars the 2026-12-11 probe created (round 2 decision stands).

## 8. Owner decisions

1. Whether and when to run sections 5-6 on production (maintenance window, backend stopped). Round 2 numbers suggest a plain `VACUUM INTO` alone would take the 309 MB file to a few MB; that was not re-measured here.
2. How to make production checkpoint backups consistent given the single-file bind mount (stop the backend for `backup.sh`, back up inside the container, or bind-mount the directory instead of the file). Open finding, not fixed.
3. Whether to gate the query checkpointer behind `HITL_ENABLED` so HITL-off traffic stops writing checkpoints (round 2 item 5, unchanged).
4. The retention values (`--keep-last`, `--older-than-days`); the defaults (1, 7) follow `JOB_RETENTION_DAYS=7`.

## 9. Tests and results

Environment: `source /home/claude/venvs/env3.sh` (own Postgres DB `studymap3_test`, Redis db 3), `python scripts/build_proto.py` once, in `BE/`.

- `python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider tests/test_mr_r3_checkpoint_lifecycle.py`: **28 passed**.
- Full suite `python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider`: **3611 passed, 102 skipped, 0 failed** (224.73 s). The first run gave 93 failed / 289 errors, all `relation "users" does not exist`: the env's own test DB `studymap3_test` had an `alembic_version` stamp and no tables. After dropping that stale stamp and running `alembic upgrade head` on that test DB (the CI step), the suite passed. No test or app code was changed for this.

What the new tests cover: pending vs historical against `get_state().next`; resumed threads keep an old `__interrupt__` write and are still historical; dry run leaves the directory byte-identical (sha256 of every file, mtime); policy categories (old pending kept, old finished deleted whole, recent trimmed); no question text and no raw thread id in output; `simulate` sizes and no leftover files; `apply` output verified and usable by the app's checkpointer (pending review resumes, expired thread gone), input unchanged; refusal of bad outputs and of production / default / symlinked / hard-linked paths; integrity failure on a corrupted copy and on a non-database file, with no output created; WAL-mode copy read through a private snapshot with no `-shm` created beside it; `--immutable` never claims WAL state; main-file-only copy misses WAL commits; refusal when the input changes during the snapshot; the 0.2.x fixture; bad policy values; the CLI as a plain script; the bind-mount WAL reproduction.

Mutation check (run by hand, reverted): classifying pending from all writes of a thread instead of the head made 5 tests fail; a dry run that deleted from its input made 8 tests fail.

## 10. Verdict and limitations

- **Verdict:** the tool and procedure are ready for an owner-run maintenance on a copy. Nothing was measured on production; no RAG quality claim is made.
- **Limitations:** "historical" cannot tell finished from abandoned without deserializing checkpoints, which the tool refuses to do. Age comes from the head checkpoint's UUIDv6; a clock jump on the writer would shift it. Thread sizes in the dry run are blob lengths, not page usage. The bind-mount finding is reproduced with a hard link on one host kernel, not on the production Docker host. The guided worker's container-local checkpoint file is inferred from code and compose.
