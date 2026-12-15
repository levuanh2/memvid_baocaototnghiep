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
| Smoke script | `BE/scripts/m1_rg01_worker_smoke.py`, sha256 `7fabe48b…93dc6c` (recorded in the report) |

## Isolation (attested before anything starts)

- The script checks isolation first, before it checks out the app or starts a database: only
  `lo` may be listed in the process's own `/proc/self/net/dev`, and outbound connects to
  1.1.1.1:443 and 8.8.8.8:53 must both fail with `ENETUNREACH`. A timeout, a refusal or a
  connection is not isolation, and the script then stops with exit 1. Run inside a new network
  namespace with only loopback up, the report shows `["lo"]` and `ENETUNREACH` twice.
- Control: the same script outside the namespace refused to start (`eth0` present, one probe
  connected) and checked out nothing:
  `evidence/rg01-worker-smoke-refused-not-isolated.json`.
- Fresh PostgreSQL 16 cluster (initdb in the work directory, trust auth), `listen_addresses`
  `127.0.0.1`, database `m1_rg01_worker_test`, migrated with the app's own Alembic to
  `20261208_v7_preferences`, stopped at the end. No hosted or production database, no paid
  resource.
- Child environment built from scratch: 12 keys, no inherited secrets and no `DATABASE_URL`;
  only `JOBS_DATABASE_URL` points at the throwaway database.

## Results (`evidence/rg01-worker-smoke-f82f3c6c.json`, result `pass`, exit 0)

One pure function, `evaluate`, decides the result from the report, and any unmet check makes the
script exit 1. `BE/tests/test_m1_rg01_worker_smoke_contract.py` feeds it 19 invented records
that must fail (wrong or extra refusal reason, wrong exit, a heartbeat during refusal, a missing
case, a timed-out, refused or connected probe, a missing probe or attestation, an extra
interface, a non-loopback database, no first-heartbeat time, no advance, an unclean exit, a
heartbeat or connection after exit) and one complete record that passes.

**Invalid posture first.** Seven cases, each with its expected code checked exactly: auth unset
or false give `AUTH_NOT_EXPLICITLY_ON`; HITL unset or on give `HITL_NOT_EXPLICITLY_OFF`; role
unset, role `web`, and the `web` argument with a worker environment give `ROLE_UNVERIFIED`.
Each exits 2 before the worker starts, and the heartbeat and job tables stay empty.

**Positive.**
- The wrapper replaced itself with `python -m app.jobs.guided_worker` (same PID, read from `/proc`).
- The first heartbeat was seen 0.5 s after start (taken when first seen, polling every 0.5 s, so
  an upper bound). One worker row (`mindmap-worker:…`), and its heartbeat time advanced over one
  database connection.
- SIGTERM: exit 0. No heartbeat after exit, no connection left, no job row touched.

## Not covered

The web role under the wrapper, a real job through the worker, migration or restore behaviour,
activation, rollback, the production image or Compose command, and any security failure
reproduction (none was attempted). RG-01 stays open.

Self-review only; independent review still needed.
