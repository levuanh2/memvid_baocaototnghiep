# RG-01 guarded worker heartbeat smoke

Asked by Dot Business on #330 (comment 7719578253). Test evidence only. A heartbeat here shows
one supervised worker loop running against a throwaway database. It is **not** activation,
rollback or restore readiness, it covers the worker role only, and nothing is wired to Docker,
Compose or deployment.

## Inputs

| Input | Identity |
|---|---|
| App | composed commit `f82f3c6c71636f187a1533d897cad5572028ac75`, tree `a1feacaf192bb14a40a63edafc633a48548e6e66` (see `RG11-ACCEPTANCE-337-334.md`); clean detached worktree |
| Wrapper | commit `747f81bb9938a4a43b67ae2e597221828e82ab29` (fixture branch); `guarded_entry.py` blob `795f5663`, `posture.py` blob `e3959130`, copied byte for byte and checked by `git hash-object` |
| Smoke script | `BE/scripts/m1_rg01_worker_smoke.py`, sha256 recorded in the report |

## Isolation

- Run in a new network namespace with only loopback up: outbound connects to 1.1.1.1:443 and
  8.8.8.8:53 failed with "Network is unreachable".
- Fresh PostgreSQL 16 cluster (initdb in the work directory, trust auth), `listen_addresses`
  `127.0.0.1`, database `m1_rg01_worker_test`, migrated with the app's own Alembic to
  `20261208_v7_preferences`, stopped at the end. No hosted or production database, no paid
  resource.
- Child environment built from scratch: 12 keys, no inherited secrets and no `DATABASE_URL`;
  only `JOBS_DATABASE_URL` points at the throwaway database.

## Results (`evidence/rg01-worker-smoke-f82f3c6c.json`, result `pass`)

**Invalid posture first.** Seven cases (auth unset or false, HITL unset or on, role unset, role
`web`, and the `web` argument with a worker environment): each wrapper exits 2 with its code
(`AUTH_NOT_EXPLICITLY_ON`, `HITL_NOT_EXPLICITLY_OFF`, `ROLE_UNVERIFIED`) before the worker
starts, and the heartbeat and job tables stay empty.

**Positive.**
- The wrapper replaced itself with `python -m app.jobs.guided_worker` (same PID, read from `/proc`).
- One worker row (`mindmap-worker:…`) appeared, and its heartbeat time advanced while the worker
  ran, over one database connection.
- SIGTERM: exit 0. No heartbeat after exit, no connection left, no job row touched.

## Not covered

The web role under the wrapper, a real job through the worker, migration or restore behaviour,
activation, rollback, the production image or Compose command, and any security failure
reproduction (none was attempted). RG-01 stays open.

Self-review only; independent review still needed.
