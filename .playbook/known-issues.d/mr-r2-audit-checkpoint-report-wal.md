# Round 2 audit — checkpoint report could write -shm beside a live WAL DB (2026-12-12)

- **Symptom:** the script and its doc said "never writes", but inspecting a DB with a non-empty `-wal` and no `-shm` created `checkpoints.sqlite-shm` next to the source. Reproduced locally with Python's sqlite3.
- **Root cause:** `mode=ro` stops writes to the database, but SQLite still maintains the WAL index (`-shm`) for a WAL reader. `PRAGMA query_only` does not prevent this. Only `immutable=1` does, and `immutable=1` ignores the WAL.
- **Fix:** with a live WAL, copy the DB and its `-wal` into a private temp dir and open the copy. No WAL: keep `mode=ro&immutable=1` on the source. A copy taken during writes is a point-in-time snapshot, so counts are approximate.
- **Regression:** `test_live_wal_without_shm_never_writes_beside_the_source` hashes every file in the directory before and after; no new or changed file is allowed.
- **Prevention:** "read-only" against SQLite must be proven by listing the files on disk before and after, not inferred from URI flags. Test the case where the sidecar is missing.

## Incident: the 2026-12-11 production probe wrote sidecars

The ad-hoc EC2 probe (not this script) used `mode=ro`. It created `/app/checkpoints.sqlite-wal` (0 B) and `/app/checkpoints.sqlite-shm`, and updated `/app/memory/logs.sqlite-shm`, inside the backend container. No main database changed.
- Found by `ls --time-style=full-iso` a day later, after the Codex review of this script.
- Left in place.
- Rule: production SQLite reads use `immutable=1` (or a temp copy), and `ls` before and after is part of the probe.
