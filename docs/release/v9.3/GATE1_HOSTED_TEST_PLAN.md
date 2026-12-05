# GATE-1: disposable hosted Supabase test plan (preparation only)

Status 2026-12-03: **plan only.** No hosted project has been created or accessed. Every hosted
step below needs the owner's separate, explicit approval before it runs.

Tooling reviewed against the integration tree (integ `65d0dae`):
- **#196** (least-privilege roles: owner / `studymap_app` / `studymap_readonly`) is already in integ:
  `BE/shared/db_roles.py`, `BE/scripts/db_roles.py`, `docs/RUNBOOK_DB_ROLES.md`.
- **#199** (fail-closed Supabase test probe, strict Storage env, offline fake model) was 3 commits
  ahead of integ. It is integrated in Draft PR #244, with integ's stricter local-only E2E guards
  kept, so in V9.3 the E2E server and fake model run only against a loopback `*_test` database.
  #244 also makes the fake model drive the Quiz, Mind Map and Summary success paths.

## 1. Identity safeguards (production vs test)

| Safeguard | Where enforced |
|---|---|
| Test project ref given explicitly (`--expect-ref`), production ref given explicitly (`--deny-ref`); they must differ; the production ref may appear in no value | `scripts/supabase_test_probe.py` `env_problems`, `shared/e2e_guard.py` |
| Every DB URL structurally checked before any connection: Supavisor pooler host, port 5432 (session) / 6543 (transaction), database `postgres`, no query string, user exactly `<role>.<expect-ref>` | `pooler_url_problems` |
| `SUPABASE_URL` must be exactly `https://<expect-ref>.supabase.co` | probe `env_problems` |
| Storage requires all of URL, secret key and bucket, or none (strict env) | `test_storage_strict_env.py` |
| E2E server: loopback `*_test` only in V9.3; hosted branch refused by `kiem_tra_dich` | `BE/scripts/run_e2e_server.py` |
| Fake model refuses to start beside any real provider key, outside the E2E harness, or without a verified test database | `llm_factory` `E2E_FAKE_LLM` block |
| Deploy scripts refuse E2E flags | `scripts/_lib.sh`, `scripts/tests/test_deploy_pinning.sh` |

Operator rule: the test project lives in a **separate Supabase organization or at least a
separately named project**, and its env file is a separate file (`.env.gate1-test`) never
loaded by the app's normal startup.

## 2. Credentials and least-privilege roles

- Separate passwords for `postgres` (owner), `studymap_app`, `studymap_readonly`, created by an
  administrator as in `docs/RUNBOOK_DB_ROLES.md`; none reused from production.
- Separate Storage secret key and bucket for the test project.
- No provider (LLM) keys at all in the test env; the offline fake model is the only model.
- Keys are read from the env file only; the probe prints no URL, password or key.

## 3. Run order (each step a separate approval)

| Step | Command (from `BE/`) | Pass condition |
|---|---|---|
| G0 local dry run | `python -m scripts.supabase_test_probe ... --local` against local PG17 `*_test` | exit 0 |
| G0b preflight | `supabase_test_probe preflight` (owner) | no API-role grant the owner cannot revoke |
| G1 migrate | `python -m scripts.run_migrations --moi-truong test` | head revision reached |
| G2 roles | `python -m scripts.db_roles apply --moi-truong test`, then `verify` | `role_problems()` empty |
| G3 identity | `supabase_test_probe identity` | role, db, oid, server start agree; session mode keeps the backend pid, transaction mode recorded |
| G4 RLS | `supabase_test_probe rls` | equal row counts as owner, app, read-only on every contract table |
| G5 forbidden ops | `supabase_test_probe deny` | every forbidden statement as app fails with 42501 |
| G6 REST API denial | `supabase_test_probe restapi` | secret and publishable key both get only 401/403 + PostgREST 42501 |
| G7 Storage | `python -m scripts.verify_supabase_storage` (test bucket; `--ensure-bucket` only if approved) | probe object written, read, deleted under `_index_persistence_probe/` |
| G8 app flows | `run_e2e_server` with `E2E_REAL_GRAPHS=1` + Playwright critical flows | ingest, Summary, Mind Map, Quiz succeed with the fake model; rows written as `studymap_app` |
| G9 backup / restore | see section 5 | restored copy passes G4 counts and app smoke |
| G10 rollback | `python -m scripts.rollback_preflight --moi-truong test`, then a rollback rehearsal to the previous SHA | preflight line parsed; rehearsal refuses or proceeds exactly as documented |
| G11 cleanup | section 7 | nothing left |

Note: enabling G8 against the hosted test project is a code change, part of the GATE-1 approval
and not done now. `shared/e2e_guard.py` already understands `E2E_HOSTED_TEST=1`, but
`run_e2e_server.py` keeps two local-only database checks and blanks the Storage URL and key; all
three must accept the hosted test project (both refs checked) for G8 to upload files.

## 4. Session vs transaction pooler

- Session mode (5432): one backend per client session; prepared statements and `SET` persist.
  Probe asserts a stable backend pid across 3 transactions.
- Transaction mode (6543): backend may change per transaction; the app must not rely on session
  state. Probe records the pid only. Migrations and `db_roles apply` use session mode as owner.

## 5. Backup, restore and PITR

- Supabase Free plan: no managed daily backups and no PITR. Pro plan: daily backups; PITR is a
  paid add-on. **Production is on the Free plan (owner, 2026-12-03)**, so nothing backs up
  production Postgres or Storage automatically. **The disposable test project should stay on
  Free (no cost)**, so GATE-1 verifies the restore *procedure* with a logical backup.
- Tool (V9.4): `python -m scripts.pg_restore_drill` (from `BE/`). One REPEATABLE READ snapshot
  gives the Alembic revision and the row count of every `public` table, and `pg_dump --snapshot`
  dumps exactly that state; the drill restores into an **empty loopback `*_test`** database
  (`pg_restore --no-owner --no-acl --single-transaction`) and requires the same revision and the
  same row count in every table. Refusals (exit 2): target not loopback / not `*_test` / equal to
  the source or `DATABASE_URL` / not empty (any object owned by `public` in any catalog) / not
  the cluster named by `--target-cluster-id` (the operator reads `system_identifier` from
  `pg_control_system()` on the disposable server; loopback alone could be a port forward);
  hosted-test source without distinct refs or not the
  owner on the session pooler; production source not matching `ALEMBIC_PRODUCTION_HOST/DB`;
  `--out` inside the repository; `DATABASE_URL` named as source or target. URLs come only from
  env vars named on the command line and are never printed with a password.
  1. G9 (hosted test project): `--source-label hosted-test --source-env GATE1_OWNER_URL
     --expect-ref <test ref> --deny-ref <production ref> --target-env RESTORE_URL
     --target-cluster-id <id of the local server> --out <private dir>`.
  Roles are cluster-wide and are not in the dump, but the dump's RLS policies name
  `studymap_app` / `studymap_readonly`: the target cluster must already have those roles, or the
  single-transaction restore fails and leaves the target empty.
  2. Restored copy: `python -m scripts.db_roles apply --moi-truong test` (grants are not in the
     dump), `verify`, `python -m scripts.verify_db_schema`, then the Critical Flows against it.
  3. Local rehearsal 2026-12-03 on `c4b203f` (PG17, synthetic data, no hosted system): drill
     PASS (27 tables, 490 rows, same revision); roles and `verify_db_schema` ok on the restored
     copy; Critical Flows on the restored copy: protected auth 51/51, default auth 50 passed +
     1 designed skip on the second attempt (the first never ran a test: the E2E web server missed
     its 60 s start window). Details: V9.4 QA record `03-gate1-test-harness.md` (evidence `v9.4/evidence/pg-drill/`).
- **Production pre-release backup (owner, before merging #198):** `--source-label production
  --source-env PROD_OWNER_URL --out <private dir>` = dump only; production rows are never restored
  by this tool. It checks the dump's table of contents (`pg_restore --list`) has a data entry for
  every source table and records the sha256. Keep the file off the repository and off shared
  drives (personal data). Storage has no backup on the Free plan and the repository has **no
  Storage export tool** (`scripts.doi_soat_object_storage` prints labels, not keys or bytes): a
  copy of the bucket is an open owner item (dashboard download or a reviewed read-only script).
- Production PITR: **not available** on the Free plan. "PITR PASS" cannot be claimed.

## 6. Test data isolation

- Only synthetic users and documents created by the E2E flows; no copy of production data.
- All rows carry test accounts with a fixed email domain (e.g. `@gate1.invalid`).
- Storage objects only under the test bucket.

## 7. Cleanup

1. Download the probe JSON outputs (sensitive metadata; keep in the private QA folder).
2. Delete the test project (dashboard), or pause it if the owner wants a re-run within a week.
3. Revoke the test Storage key; delete `.env.gate1-test`.
4. Record the deletion time in the GATE-1 report.

## 8. Cost and quota

- Supabase Free: 2 free projects per organization, 500 MB database, 1 GB Storage, project pauses
  after a week of inactivity. GATE-1 data is a few MB. Expected cost: **0**, provided no paid
  add-on (PITR, compute upgrade) is enabled. Check current pricing on the day of approval.
- No LLM cost: offline fake model only.
- GitHub Actions: none required; probes run from a developer machine.

## 9. Not done in V9.3 without approval

Creating the project, any hosted connection, enabling the hosted E2E branch, Storage bucket
creation, deletion of the project.
