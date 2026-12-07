# Pre-migration backup gate and forward recovery (V9.5 Phase D)

## The gate

`scripts/deploy.sh` runs `python3 scripts/backup_gate.py check` after the build. It runs before
**any** migration (step 5a). There is no override: break-glass does not bypass it either. When the
gate refuses, the migration does not run, the new backend does not start, and the running backend
is left as it is.

The gate reads `$MEMVID_BACKUP_MANIFEST` (default `/opt/memvid/backups/release-backup.json`). It
refuses unless all of these hold:

| Check | Refuses |
|---|---|
| `project_ref` equals the ref in `SUPABASE_URL` of the deploy env | a backup of another project, or an env with no Supabase ref |
| `release_sha` equals the SHA being deployed (full 40 hex) | a backup taken for another release |
| `created_utc` is no older than 24 h and not in the future | stale or forward-dated manifests |
| Every artifact and the PostgreSQL report are younger than 24 h, measured from **now** | an old artifact under a fresh manifest (before the V9.5 review fix the window was ~48 h) |
| PostgreSQL: the `pg_restore_drill` report says `mode: dump`, `source_label: production` and `result: PASS`, names the dump, and the dump hashes to the recorded sha256 | missing, failed, non-production or altered dumps |
| PostgreSQL content: the file starts with `PGDMP` (custom format), its size equals the report's `dump_bytes`, the report lists at least one table, and its `source_ref` (written by `pg_restore_drill` from the host `db.<ref>.supabase.co` or the pooler user `postgres.<ref>`) is this project | fabricated bytes; a real dump of another project |
| Storage: a `storage_backup` run that is not `.partial`, with `status: complete` for the same ref, at least one object, and a clean `storage_backup.verify` (re-hash, counts, safe keys) | missing, unfinished, empty or tampered Storage backups, or ones from another project |
| EC2: a `backup.sh` archive whose `.sha256` names it and matches, and which decompresses to the end as tar.gz with at least one member and no absolute or `..` names | missing, tampered, truncated or non-tar archives |

The operator records the manifest on the EC2 host once the three backups are copied there. All
four paths must be on the host:

```bash
python3 scripts/backup_gate.py record --project-ref <prod ref> --release-sha <full sha> \
  --pg-report <dir>/studymap-production-<...>.json --pg-dump <dir>/studymap-production-<...>.dump \
  --storage-run <dir>/storage-<ref>-<...> --ec2-archive /opt/memvid/backups/memvid-data-<...>.tar.gz \
  --out /opt/memvid/backups/release-backup.json
```

`record` runs the same checks and refuses to overwrite an existing manifest.

**Limit (owner decision):** the gate stops missing, stale, partial, corrupt and wrong-project
backups. It cannot stop someone with root on the EC2 host from fabricating a consistent set on
purpose: the reports are written by the operator's own tools. Closing that needs signed
provenance (for example the backup host signs the manifest with a key the deploy host only
verifies).

The gate imports `BE/scripts/storage_backup.py`, so it needs PR #254 merged first. `python3`
must exist on the host; if it does not, the gate call fails and the deploy stops.

**Tests**
- `BE/tests/test_backup_gate.py`: 27 cases: fake, stale (manifest and artifacts), future, missing, wrong-project (env and dump source), wrong-release, altered, partial, empty, non-PGDMP, truncated or unsafe archives, plus no overwrite.
- `scripts/tests/test_deploy_pinning.sh`:
  - the gate runs before the migration, with the release SHA;
  - a refused gate means no migration and no activation;
  - break-glass does not bypass it.

The rollback floor of `scripts/rollback.sh`, which refuses to go below an archive migration, is
unchanged.

## Deploy ordering finding (owner decision, not changed here)

Both deploys start independently once CI passes on `main`:
- **Frontend:** Render `studymap-web` uses `autoDeployTrigger: checksPass` in `render.yaml`.
- **Backend:** `.github/workflows/deploy.yml` runs after CI, then the EC2 deploy runs.

So when the backend deploy stops (backup gate, migration failure, health check), the **new
frontend is still published against the old backend**.

Options for the owner:
- (a) set the Render service to manual deploy and trigger its deploy hook from `deploy.yml` only after the backend health check passes;
- (b) keep it as is and make every release's frontend backward compatible with the previous backend.

Changing the Render production setting is outside the agent's permissions.

## Forward-recovery runbook

The rule: never revert #198 or downgrade the schema after archive migrations ran. Recover forward.
No production restore is part of these steps.

| Situation | What happens automatically | Operator steps |
|---|---|---|
| Backup gate refuses | nothing migrates; old backend keeps serving | take the missing backup (`BACKUP_RUNBOOK.md`), `record`, rerun the deploy |
| Migration fails | `deploy.sh` stops; old containers keep serving; `run_migrations` is transactional per revision | read the error; fix forward in a new commit; do not downgrade. The backup taken for the gate is the recovery point if data was damaged (owner decision) |
| Migration passes, backend does not start | health check fails, deploy reported failed | `scripts/rollback.sh <previous sha>` only if the rollback preflight allows it (archive floor); otherwise fix forward |
| New backend, old frontend | Render publishes after checks; old frontend may call removed endpoints | ship a frontend fix; keep endpoints backward compatible for one release |
| New frontend, old backend | see the ordering finding above | option (a) prevents it; otherwise redeploy the backend or ship a compatible frontend |
| Storage object lost | the app shows a missing-file error for that document | restore that object from the Storage backup into a **test** project, verify, then the owner decides on the production upload (no tool here writes production) |
| SQLite checkpoint corrupt | `restore.sh` refuses archives that fail `integrity_check` | restore the latest archive that verifies; pending HITL reviews after that point are lost (report them) |
| Backup archive corrupt | `verify` / `sha256sum -c` / gate refuse it | use the previous complete set; never prune it before a newer set verifies |
| Provider outage (Supabase, Render, AWS) | health checks fail | wait and communicate; no restore into another provider without an owner decision |

## Drills

| Drill | Where | Status |
|---|---|---|
| gate refusal blocks migration | `test_deploy_pinning.sh` (CI) | automated |
| fake, stale, missing or wrong-project backup | `test_backup_gate.py` (CI) | automated |
| corrupt or partial EC2 archive, link members, aside collision | `scripts/tests/test_backup_restore.sh` (CI) | automated |
| corrupt or partial Storage backup | `BE/tests/test_storage_backup.py` (CI) | automated |
| PostgreSQL restore into an approved empty cluster; server switch | `BE/tests/test_pg_restore_drill_live.py` (CI PostgreSQL) | automated |
| full forward recovery on a hosted test project | GATE-1 | **NOT RUN**: no hosted test project |
