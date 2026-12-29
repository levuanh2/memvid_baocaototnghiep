# RG-12: a restored database read through the app before admission

Asked on #330 (7729295438). It follows `RG12-LIFECYCLE-REHEARSAL.md`, whose restore marker was
read through each role's filesystem, and whose re-entries shared one throwaway database. Here
each restore goes into a **fresh** PostgreSQL target, and the app itself reads it before any
traffic is admitted.

This is test evidence only, on the **locally adjusted** candidate build of `f82f3c6c`
(`packaging/`), with synthetic data. It is not the release artifact, not release approval, not
a rollback qualification, and no RTO/RPO claim. It does not run or change `deploy.sh`,
`rollback.sh`, `restore.sh`, `docker-compose.prod.yml` or any production configuration, and it
reads no production data. The real scripts still do not meet RG-12.

## Capture: the A-before / B-after cutoff

This is the same control as `tests/test_m1_restore_rehearsal.py`, now on the app's own schema
and code, in a disposable source database (`m1_rg12db_source_test`):

1. The candidate image migrates the source (`alembic upgrade head`).
2. The app's `users_store.create_user` creates one synthetic user. Archive `pre_a` is taken.
3. The app's `documents.repository.create` creates document A.
4. A holder session runs `BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY` and exports a
   snapshot; at the snapshot, A is 1 and B is 0.
5. Document B is created and committed.
6. `pg_dump --snapshot` takes archive `snapshot` (A without B). Archive `after_b` is taken with
   no snapshot (A and B). Archive `corrupt` is the first half of `snapshot`.

At the end the source still holds both A and B. A bearer token for the synthetic user is minted
with the app's own `make_token`. Only the fact that it was minted is kept; the token is not in
the report.

## Each re-entry

1. Ingress removed, and a probe through `edge` shows it closed. The probe must have run: see
   the review fixes below.
2. Both roles stopped, and the harness confirms it before any database work: the stop command
   exited 0, the container inventory exited 0, and no app container is running. Otherwise the
   re-entry is recorded as blocked and nothing is restored.
3. A fresh target database is created, and one archive is restored with
   `pg_restore --single-transaction --exit-on-error`. The target's identity is its name and its
   `pg_database` oid.
4. Both roles start with `DATABASE_URL` and `JOBS_DATABASE_URL` pointing at the database they
   are meant to read. Compose recreates them; the worker waits for `backend` to be healthy.
5. Before admission, readiness is recomputed from raw observations, bound to the target:
   - all the RG-01 role checks (image id, guard, exec, posture from host `/proc`, no egress,
     web `/health` 200 and anonymous `/list-indexed` 401, distinct containers);
   - both roles' `DATABASE_URL` and `JOBS_DATABASE_URL` in host `/proc` environ name the target;
   - each role's address is its own endpoint: the role's inspect names its container, the app
     network (name and id) and an endpoint, and an inspect of that network taken with the
     sessions lists exactly one endpoint with that address, for the same container and
     endpoint; the two roles have different containers, endpoints and addresses;
   - every PostgreSQL session from each role's address is on the target's oid, and there is at
     least one;
   - the worker heartbeat advances in the target database;
   - a normal authenticated `GET /api/documents` on the internal network returns 200, lists A
     and does not list B; without the token it is 401.
6. Only when all of that holds is the ingress started, and a probe through it shows 200 on
   `/health` and 401 anonymous.
7. Only a successful restore writes one line to the success ledger.

## Outcomes (`evidence/rg12-db-restore-f82f3c6c.json`, result `pass`)

| Re-entry | Archive and binding | Ingress | Label, success, ledger |
| --- | --- | --- | --- |
| restore_db_activation | `snapshot` into a fresh target; roles on it; read shows A, not B | admitted after readiness | `restored_db_active`, true, one line |
| restore_db_recovery | `corrupt` into a fresh target: `pg_restore` exits 1, target left with no tables; roles back on the previous target, which is checked the same way | admitted only after the previous target is ready again | `restore_failed_previous_db_restored`, **false**, none |
| data_only_db_restore | `snapshot` into a fresh target (A 1, B 0); nothing started | stays closed | `data_only_not_activated`, **false**, none |
| neg_wrong_target | `snapshot` into the target and into a decoy; roles on the decoy | stays closed | `blocked`; only the binding checks fail (and the worker heartbeat, which is read in the target) |
| neg_missing_a | `pre_a`; read is 200 with no documents | stays closed | `blocked`; only `a_present` fails |
| neg_unexpected_b | `after_b`; read lists A and B | stays closed | `blocked`; only `b_absent` fails |
| neg_failed_read | `snapshot`, then the documents table is renamed; read is 500 | stays closed | `blocked`; only the three read checks fail |

The ledger holds one line: `restore_db_activation`, its target's name and oid, and the
`snapshot` archive's sha256. Every control is checked to be blocked for exactly its own reason,
so a control that fails for a different reason also fails the verdict. Each re-entry used a
different target (8 databases, the decoy included), none of them the source.

The committed receipt is r7, from the script with the review fixes below; a second live run
(r8) also passed. The verdict is recomputed from raw events by `--verify` against the expected
file (`evidence/rg12-db-restore-f82f3c6c-expected.json`). The earlier receipts (r1, r2) fail
under the fixed verifier, because they have no quiescence or probe-runner evidence, and r4 and
r5 fail because they have no endpoint evidence.

## Review fixes M1-PD-009 and M1-PD-010 (Personal Dot 6347576710)

This lane uses the same helpers as the lifecycle lane (`RG12-LIFECYCLE-REHEARSAL.md`).

- **M1-PD-009.** Before restoring, the harness records the stop command's exit code, the
  inventory's exit code and the running app containers. Only exit 0, exit 0 and an empty list
  count as stopped; a failed command or an unreadable inventory is not an empty set, and the
  re-entry is blocked without restoring. The verifier checks this for every re-entry
  (`roles_stopped_before_restore`), and data-only also needs a readable inventory. The
  recovery label stays separate from success.
- **M1-PD-010.** Every probe is bound to its network and URL and records the runner's exit and
  curl's own exit. The first and final closed probes, and the direct probe from `edge` to the
  backend, count as closed only for an executed client that got curl exit 6 or 7 with `000`
  on the expected network and URL. A runner failure, a missing result, a timeout or another
  network fails the verdict.
- **M1-PD-011 (Personal Dot 6348038899).** A session was attributed to a role by the address the
  harness reported for it, and nothing tied that address to the role's container, so a receipt
  that gave the worker web's address still passed. Each role now records its endpoint on the
  app network (network name and id, endpoint id, address, container id), and each
  observation also records an inspect of the app network. `endpoint_bound` holds only when the
  endpoint names the role's own container and the expected network, and the network inspect
  lists exactly one holder of that address, the same container and endpoint.
  `sessions_on_target` is only checked once that holds, and `distinct_endpoints` requires
  different containers, endpoints and addresses for the two roles. A missing, partial or
  reused endpoint observation, a failed network inspect, or an address held by another
  container fails the verdict.

## Refusal

`evidence/rg12-db-restore-refused-wrong-wrapper.json`: with a different expected wrapper image
id, the run stops at identity before any container, network or database exists. It was rerun
with the fixed script.

## Contract

`BE/tests/test_m1_rg12_db_restore_contract.py` covers 528 offline cases against the recorded
run. It checks that the verdict fails when:

- a role's environment names another database, host, port or scheme;
- a role has no session on the target, or any session on another oid, or the right name with
  the wrong oid;
- the recovery runs on the failed target, or its restore did not fail, or left tables behind;
- the authenticated read loses A, shows B, fails, or the anonymous read is answered;
- a control is admitted, would have passed, or is blocked for another reason as well; the decoy
  is the target itself; the failed-read control did not break the read;
- a re-entry restores another archive, its dump sha256 does not match the capture, its target
  is reused or is the source, or its content does not match its archive;
- the capture cutoff is off (B in the snapshot, A missing, archives identical, the corrupt
  archive not smaller, B missing from the source at the end), or the seed did not use the app's
  code, or keeps a token;
- a ledger line is written for anything but the admitted restore, or the ledger is changed;
- data-only starts anything, or any report-level identity, network, database or cleanup field
  is off;
- the roles were not confirmed stopped before a restore (failed stop, failed or unreadable
  inventory, a container still running, or the record missing);
- a closed probe did not really run (runner error, no result, timeout, wrong network or URL);
- a role's address is not its own endpoint (the worker reports web's address, an endpoint
  field is missing or names another container or network, the network inspect is missing or
  failed, another container holds the address) or both roles share one endpoint.

## Not covered

- The real deploy, rollback and restore scripts, and their changes.
- Production compose, host paths and hosted PostgreSQL behaviour (roles, poolers, `--no-owner`
  against a managed owner).
- The release artifact and registry.
- Rollback compatibility. The same-code labelled target in the lifecycle lane stays
  ordering-only; an actual compatible immutable rollback is separate and still blocked.
- RTO/RPO.

### First-cutover STOP on candidate readiness failure

If the restored cutoff and application read pass but the candidate worker heartbeat stops
advancing, keep ingress closed and stop the cutover. Record the blocked outcome and withhold
the success ledger entry. Restoring data cannot repair a candidate-code fault.
The offline contract case `test_candidate_worker_stalls_after_valid_restore` drives the
scenario runner with a synthetic stalled heartbeat and recorded healthy observations for the
other checks. Container operations and probes are simulated in this case.
