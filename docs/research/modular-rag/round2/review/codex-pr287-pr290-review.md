# Read-only reviews: PR #287 and PR #290

## PR #287 — `91b23aee` vs `dd3427e1`

**Verdict: REQUEST_CHANGES**

1. **P1 — Active-WAL inspection can write a SQLite sidecar.** `BE/scripts/checkpoint_lifecycle_report.py:45-69` chooses `mode=ro` (without `immutable=1`) whenever a nonempty `-wal` exists. A SQLite read-only WAL connection may create or update a missing `-shm` file when the directory is writable; `PRAGMA query_only` does not prohibit SQLite's sidecar maintenance. This violates the script's “never writes” claim and `docs/research/modular-rag/round2/CHECKPOINT-LIFECYCLE.md:65-70` assertion that the live-WAL command creates no sidecars. The active-WAL test at `BE/tests/test_checkpoint_lifecycle_report.py:274-325` keeps a writer connection open, so its `-shm` already exists, and it checks the DB and WAL hashes but not `-shm` creation or modification. Add a missing-`-shm` active-WAL case and make the inspection refuse or use a proven sidecar-free read path. Do not claim zero file writes until that case is covered.

The report queries structural columns and `length(...)` of checkpoint, metadata, and write blobs; it does not select or print payload bytes (`checkpoint_lifecycle_report.py:229-276`). `--plan` computes counts and byte estimates only; no DELETE or VACUUM is executed (`checkpoint_lifecycle_report.py:372-568`). The documentation labels retention and VACUUM as proposals requiring owner approval (`CHECKPOINT-LIFECYCLE.md:74-88,113`), and §5 of `OBSERVABILITY.md` presents the `node_logs` conclusion as an inference while stating production path mix cannot be measured from the existing logs (`OBSERVABILITY.md:154-173`). No new production tracing is enabled by this diff.

Requested test from `BE/`: `python -m pytest tests/test_checkpoint_lifecycle_report.py -q` — **5 passed**.

**Nit:** `git diff dd3427e1..91b23aee --check` reports a new blank line at EOF in `BE/tests/test_checkpoint_lifecycle_report.py:501`. PR #290's diff check is clean.

## PR #290 — `9921c201` worktree

**Verdict: APPROVE**

The only change adds `integ/modular-rag` to the `pull_request.branches` trigger in `.github/workflows/ci.yml:12`. Existing PR event types, jobs, path filters, permissions, and main push trigger are unchanged. `.github/workflows/deploy.yml` has no diff; its `workflow_run` trigger remains restricted to `main` and its deployment gate remains intact. No finding.

CODEX REVIEW5 DONE.

## Delta review 49565e5d

**Verdict: APPROVE.** The live-WAL branch now copies the database and its WAL into a private temporary directory before opening with `mode=ro` (`BE/scripts/checkpoint_lifecycle_report.py:45-78`), so any SQLite `-shm` creation stays away from the source. The new test exercises a nonempty WAL with no source `-shm`, checks WAL visibility, and hashes every source-directory entry before and after (`BE/tests/test_checkpoint_lifecycle_report.py:502-537`). The no-WAL path still uses `mode=ro&immutable=1`. The report remains a read-only planner; no DELETE or VACUUM path was introduced.

The docs now state that live-WAL results are approximate on a busy database, describe the temp-copy behavior, and correct the earlier production probe's sidecar writes (`CHECKPOINT-LIFECYCLE.md:65-70,114-128`; `OBSERVABILITY.md:175`). No further blocking finding in this delta. Requested test from `BE/`: **6 passed** (`tests/test_checkpoint_lifecycle_report.py -q`).
