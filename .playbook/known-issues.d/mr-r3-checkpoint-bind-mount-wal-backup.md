# Round 3 — host-side backup of checkpoints.sqlite misses the backend's WAL (OPEN, 2026-12-12)

- **Status:** open finding, not fixed. Reproduced locally only; not observed on the production host.
- **Symptom (expected):** `docker-compose.prod.yml:61` bind-mounts the single file `/opt/memvid/data/memory/checkpoints.sqlite` to `/app/checkpoints.sqlite`. SQLite keeps `-wal` and `-shm` beside the path it opened, so the backend's live WAL is in the container layer. `scripts/backup.sh` runs on the host against `/opt/memvid/data/memory/checkpoints.sqlite` and cannot see that WAL, although its header says the snapshot "includes rows still in the -wal file".
- **Reproduction:** `BE/tests/test_mr_r3_checkpoint_lifecycle.py::test_second_path_to_the_live_file_misses_the_writers_wal`. A writer process commits 50 rows into its WAL; a second process opens the same inode under another path (hard link, standing in for the bind mount) and runs the backup API: it sees 0 rows and creates its own `-wal`/`-shm` on its side. After the writer's clean close the main file holds all 50.
- **Root cause:** a WAL database must be opened through one path by every process; a single-file bind mount gives it two.
- **Not changed here:** `scripts/backup.sh` and the compose file (backup and release gates are out of Round 3 scope). Options for the owner are in `docs/research/modular-rag/round3/CHECKPOINT-RUNBOOK.md` section 8: stop the backend before backing up the checkpoint DB, back it up inside the backend container, or bind-mount the directory instead of the file.
- **Prevention:** a "consistent snapshot" claim must name which process's WAL it reads; test it across two processes, not with two connections in one process (in one process SQLite shares lock state per inode and fails differently, with `disk I/O error`).

Review fixes (PR #304): `backup --immutable` now refuses an input with a non-empty `-wal`
(it used to exit 0 with the WAL frames dropped), and the production-path refusal also
covers `DATA_DIR/memory/checkpoints.sqlite`, `BE_ROOT/memory/checkpoints.sqlite` and hard
links to every production path.
