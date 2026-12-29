# M1 store inventory: capture, restore and code-only rollback

Base: `integ/modular-rag` at `3d8e1b7ea7d2422350ac218ca1142865387badd6`. Sources are the
compose file, `scripts/backup.sh`, `scripts/restore.sh`, `scripts/backup_gate.py`,
`docs/release/v9.5/BACKUP_RUNBOOK.md` and the app readers named below. Everything here is
from code and synthetic runs. Nothing was read from production, and no row states a
production RTO or RPO.

"A" is a marker written before capture, "B" one written after. Restore must return A and
drop B. Code-only rollback must let the known-good app read what the candidate wrote
(including B) without deleting it.

| Store | Where (production) | Capture | Restore and cutoff | Pending state | Code-only rollback concern | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Postgres (documents, users, quizzes, practice, review, usage, guided jobs, collections) | Supabase, external | `pg_dump` from one exported `REPEATABLE READ READ ONLY` snapshot (`pg_restore_drill.py`) | Snapshot is the cutoff: commits after it are not in the dump | Guided job rows that were mid-run at capture come back mid-run; their recovery path is not rehearsed here | Alembic heads must match, or candidate revisions must be expand-only. Static report shows equal heads for the harness pair | `test_postgres_snapshot_capture_excludes_a_commit_made_after_the_snapshot` |
| Supabase Storage (original uploads, optional index persistence) | External bucket | Storage run manifest, verified by the gate | Object-level; no shared cutoff with the dump | none | Object keys unchanged between harness refs | Not rehearsed here (needs a bucket; out of synthetic scope) |
| `index/` (FAISS `index.faiss`, `index.json`, `chunks.sqlite`) | `/opt/memvid/data/index` bind mount | `backup.sh` tar, SQLite files through the backup API | Archive time is the cutoff. Restored `index.json` mtime is truncated to whole seconds, so `index_version()` changes and caches go cold (safe direction) | Ingest in flight at capture is lost; its document row says processing | Candidate reads `chunks.sqlite` via `store.active_index_dir()`; same file name and table. Dynamic reader check still needed | restore test 1 (index version assertion) |
| `memory/jobs.sqlite` | bind mount | backup API | Archive cutoff | `running`/`pending` rows survive restore and are turned `interrupted` by `mark_interrupted_jobs()` at startup | Candidate result rows carry `_publication` metadata (`evidence-publication-v2`). Known-good `main` has no egress filter for it; see RG-07 | restore tests 1 and 3 |
| `memory/conversations.sqlite`, `logs.sqlite`, `users.sqlite`, summaries, mind maps | bind mount | backup API | Archive cutoff | none | No DDL difference between harness refs | restore test 1 (conversations) |
| `memory/memory_index.json`, `memory_trees.json` (Memory Tree) | bind mount | tar | Archive cutoff | none | Candidate adds `embedding_identity` to the index metadata. Additive; reader check needed | static report |
| `checkpoints.sqlite` (LangGraph `SqliteSaver`) | single-file bind mount `/opt/memvid/data/memory/checkpoints.sqlite` → `/app/checkpoints.sqlite` | tar of the host path | **Gap M1-RB-01**: commits still in the container's WAL are not in the archive | Pending HITL interrupts live here. `HITL_ENABLED` defaults to **on** in code (`shared/config.py`); production value not visible from the repo (RG-02) | LangGraph checkpoint format follows the installed library; requirements are ranges with no lock (RG-05) | `test_checkpoint_committed_through_the_bind_mount_path_is_in_the_archive` (strict xfail) |
| Worker container checkpoints | container-local (`DATA_DIR=/app`, file not mounted in `mindmap-worker`) | none | Lost on every container recreate | Guided mind-map graph state | Not restorable by design; record as excluded | code reading |
| Redis (cache epoch counters, semantic and retrieval cache, RQ queue) | Not in `docker-compose.prod.yml` | none | Epoch counters are monotonic and not backed up. Restoring data while Redis keeps a later epoch is safe (misses), never a stale hit | RQ jobs if `QUEUE_ENABLED` | Excluded from the authenticated-only release scope while Redis and queue mode are off in production; must be revisited before enabling either | code reading |
| In-process L1 cache, in-memory `query_jobs` | process memory | none | Lost on restart | Query jobs in flight are lost; clients poll 404 | Lost on rollback restart; no compatibility issue | code reading |

## Scope exclusions for the authenticated-only release

- Anonymous runtime: excluded (D3). `AUTH_PROTECT_APP_APIS=true` is the release posture.
- Adaptive Router and adaptive serving: not wired (`ADAPTIVE-SERVING-CONTRACT.md`,
  acceptance test `test_no_adaptive_router_is_wired_into_the_release`).
- Redis, RQ queue mode, index persistence: outside this release's data plane unless the
  owner turns them on; each needs its own capture story first.
- Benchmark: NOT RUN (D5).

## What a code-only rollback must still prove dynamically

The static report (`BE/scripts/m1_rollback_compat.py`) finds schema, DDL, artifact and
constant differences only. With both exact refs from Dot Business, the reader check runs
the candidate on a disposable data directory and test database, writes B through normal
routes, stops it, then opens the same directory and database with the known-good code and
reads B through its own readers and routes (documents, jobs poll, conversations, chunk
text, Memory Tree, summaries, mind maps). Nothing is deleted to make it pass. See
`ROLLBACK-HARNESS.md`.

### Offline first-cutover evidence contract

`BE/tests/test_m1_first_cutover_store_evidence.py` checks invented local, PostgreSQL and
object-store archives against separate source journals. Each receipt names its store, SHA-256
and store-local cutoff. An explicit empty-store exclusion requires a separate inventory
showing zero entries through that store's cutoff. These positions establish no shared
recovery point. The fixture models evidence completeness only. The RG-12 admitted PostgreSQL
case and the candidate worker-stall STOP case cover admission ordering separately.
Operational qualification still requires verified owner-held backups or verified exclusions.

A shared recovery point is rehearsed separately in `COMMON-CUTOFF-RESTORE.md`: PostgreSQL, the
data directory and a labelled local stand-in for Supabase Storage captured at one declared
cutoff, restored into fresh targets and read through the app before admission. The stand-in is
not Supabase evidence.
