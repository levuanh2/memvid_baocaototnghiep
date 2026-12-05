# Backup runbook: PostgreSQL, Storage, EC2 data, deploy config (V9.5)

Production runs on the Supabase **Free plan**. There is no PITR and no managed or Storage backup.
Everything below is a manual operator step until the owner approves a schedule. Nothing here
deletes a backup automatically.

## What a full backup is made of

| Part | Tool | Output | Holds personal data |
|---|---|---|---|
| PostgreSQL (`public`) | `python -m scripts.pg_restore_drill --source-label production ...` (dump-only mode) | `studymap-production-<utc>-<rand>.dump` plus report `.json` | yes |
| Supabase Storage bucket | `python -m scripts.storage_backup backup --expect-ref <prod ref> --out <dir>` | `storage-<ref>-<utc>-<rand>/` (`objects/`, private `manifest.jsonl`, `summary.json`) | yes |
| EC2 local state (`/opt/memvid/data`) | `scripts/backup.sh` on the instance | `memvid-data-<stamp>-<rand>.tar.gz` plus `.sha256` | yes (SQLite checkpoints, uploads) |
| Deploy config | copy of `/opt/memvid/deploy.env` and `docker-compose.prod.yml` | the two files | **secrets** |

Every output stays **outside the Git checkout** (the tools refuse otherwise). Encrypt each one
before it leaves the machine that made it. Use a passphrase held in the owner's password manager:

```bash
tar -C <out> -cf - <run-name> | gpg --symmetric --cipher-algo AES256 -o <run-name>.tar.gpg
gpg --decrypt <run-name>.tar.gpg | tar -xf -        # restore side
```

## Order and consistency

The three data sources share no transaction, so **three separate backups are not one snapshot**.

**PostgreSQL** is internally consistent: one REPEATABLE READ snapshot, and `pg_dump --snapshot`.

**Storage** is a listing followed by downloads.
- An object uploaded after its prefix was listed is missed.
- An object deleted after listing fails to download. The run stays `.partial` and must be resumed.

**EC2 SQLite** comes from the online backup API: each file is consistent with itself.

Smallest gap order, with uploads paused if possible (maintenance window):

1. `scripts/backup.sh` on EC2. It holds the deploy lock, so no deploy or restore runs alongside it.
2. Storage backup.
3. PostgreSQL dump. It runs last, so the DB can only be **newer** than Storage:
   - A row may point at an object missing from the Storage backup. This is detectable: run the SEC-4 reconciliation in detect mode on the restored copy.
   - An object with no row is harmless.

Note the UTC start time of each step in the backup log. A restore that needs the three parts to
agree must use one window's set and run reconciliation in **detect-only** mode afterwards. It
never deletes.

## Proposed schedule (needs owner approval; not enabled)

- **Daily, every 24 h:** all three parts. Keep **7 daily** and **4 weekly** (the Sunday set).
- **Storage location:** outside the server's failure domain. That means neither the EC2 disk nor the same Supabase project. Example: an encrypted copy on the owner's own storage.
- **Pruning:** by hand, and only after the newest set has passed `storage_backup verify`, `pg_restore --list` and `sha256sum -c`. A failed or `.partial` run never counts toward retention.

## Verify and restore (test targets only)

- **Storage**
  - Check a run: `python -m scripts.storage_backup verify <run>`. Every object is re-hashed against the manifest.
  - Restore with `python -m scripts.storage_backup restore <run> --expect-ref <TEST ref> --deny-ref <PROD ref>`. `--deny-ref` must be the project the backup came from (its `summary.json`), and the target must be another project **and listed in `APPROVED_TEST_REFS`** (in `storage_backup.py`, empty as shipped, so every restore is refused until the owner adds a free test project through a reviewed PR). It runs only into an **empty** bucket of that project, with `x-upsert: false`. A `.partial`, tampered, count-mismatched or unsafe-key run is refused.
- **PostgreSQL:** restore with `pg_restore_drill` into an approved disposable cluster (`--target-cluster-id`). See `docs/release/v9.3/GATE1_HOSTED_TEST_PLAN.md`.
- **EC2:** `scripts/restore.sh <archive>` on a test instance.

No tool here restores into production. A production restore is an owner decision with its own
runbook. This one is not it.

## RPO / RTO

| | Measured | Source |
|---|---|---|
| Storage backup / restore throughput | fake storage only (unit tests); **not measured on a hosted project** | `BE/tests/test_storage_backup.py` |
| PostgreSQL dump + restore | 27 tables / 490 rows: dump 1.08 s, restore 1.02 s, verify 0.17 s (local PG17) | V9.4 `evidence/pg-drill/drill-run2.txt` |
| RPO with the proposed schedule | up to 24 h of data loss | schedule above |
| RTO | not measured end to end. It needs GATE-1 on a hosted test project (blocked: no test project) | V9.5 `gate1-hosted-results.md` |
